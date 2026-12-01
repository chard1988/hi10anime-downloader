"""Explicit discovery, evidence review and recoverable library reconciliation."""
from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import time
import uuid

from .content_identity import content_id, describe, selection_issue
from .inventory import Inventory, fingerprint, open_relative
from .storage import load_json, save_json, transaction
from .completion import HELD, SATISFIED

RUNNING = {'queued', 'discovering', 'matching', 'verifying', 'applying'}


class LibraryConflict(ValueError):
    status = 409


class Reconciliation:
    def __init__(self, app):
        self.app = app
        self.inventory = Inventory(app.config, app.output)
        self._aliases = {}
        self._active_operation = self.inventory.setting('active_operation', '')
        self._root_confirmed = bool(self.inventory.setting('root'))
        self._root_checked_at = 0
        if self.inventory.setting('maintenance_hold') is None:
            self.inventory.set_setting('maintenance_hold', True)
        self.journal = app.config / 'library-apply.json'
        self.recover()
        job = self.inventory.job()
        if job and job['state'] in RUNNING:
            applied = (self.inventory.setting('active_operation') == job['id'] or
                       job.get('mode') == 'catalog_reset' and app.catalog.get('catalog_reset') == job['id'])
            job['resume_phase'] = job['state']
            job.update(state='complete' if applied else 'interrupted', message='Recovered applied library changes' if applied else 'Server restarted. Restart discovery or verification before applying.')
            self.inventory.save_job(job)

    def aliases(self, project_id):
        if project_id not in self._aliases:
            self._aliases[project_id] = self.inventory.setting('aliases:' + project_id, {})
        return self._aliases[project_id]

    def check_root(self, force=False):
        if self._root_confirmed and (force or time.monotonic() - self._root_checked_at >= 1):
            self.inventory.confirm_root()
            self._root_checked_at = time.monotonic()

    def action(self, path, data):
        with self.app.lock:
            if self.app.shutdown.is_set():
                raise ValueError('The service is shutting down.')
            if not path.endswith('/cancel') and (self.app.job['running'] or self.app.download_job['running']):
                raise LibraryConflict('Wait for the current operation or cancel it before starting library maintenance.')
            if path == '/api/library/reconcile/start':
                if data.get('mode') == 'resume':
                    return self.resume(data)
                if data.get('mode') == 'verify_selected':
                    return self.verify(data)
                return self.start(data)
            if path == '/api/library/reconcile/resume-automatic':
                self.inventory.confirm_root()
                self.inventory.set_setting('maintenance_hold', False)
                self.app.scheduler_wake.set()
                return {'automatic_work_held': False}
            if path == '/api/library/catalog/reset':
                return self.reset_catalog(data)
            if path == '/api/library/rebuild/start':
                return self.start(data, rebuild=True)
            if path == '/api/library/reconcile/cancel':
                job = self.inventory.job(data.get('job_id'))
                if job and job['state'] in RUNNING:
                    self.app.cancel.set()
                return {'requested': True}
            if path == '/api/library/reconcile/resolve':
                return self.resolve(data)
            if path in {'/api/library/reconcile/apply', '/api/library/rebuild/commit'}:
                return self.apply(data, rebuild=path.endswith('/commit'))
            if path == '/api/library/rebuild/discard':
                self.app.idle()
                job = self.inventory.job(data.get('job_id'))
                if not job or job['mode'] != 'rebuild' or job['state'] == 'complete':
                    raise ValueError('Only an unactivated rebuild can be discarded.')
                self._save(job, state='cancelled', message='Staged catalog discarded; active catalog retained')
                return self.status(job['id'])
            raise ValueError('Unknown library action.')

    def reset_catalog(self, data):
        self.app.idle()
        if data.get('confirm') != 'REMOVE PROJECTS':
            raise ValueError('Type REMOVE PROJECTS to back up and remove the project catalog.')
        if not self.app.catalog['projects']:
            raise ValueError('The project catalog is already empty.')
        ids = data.get('ids')
        known = {p['id'] for p in self.app.catalog['projects']}
        if ids is not None and (not isinstance(ids, list) or not ids or len(ids) > len(known) or any(not isinstance(pid, str) or pid not in known for pid in ids)):
            raise ValueError('Select valid projects to remove.')
        targets = set(ids) if ids is not None else known
        if shutil.disk_usage(self.app.config).free < 1024**3:
            raise ValueError('Keep at least 1 GiB free in appdata before catalog removal.')
        job = {'id': uuid.uuid4().hex, 'state': 'applying', 'revision': 1, 'mode': 'catalog_reset',
               'created_at': time.time(), 'message': 'Backing up the project catalog', 'planned_backup_id': uuid.uuid4().hex, 'project_ids': sorted(targets)}
        self.inventory.save_job(job)
        self.inventory.set_setting('maintenance_hold', True)
        self.inventory.set_setting('latest_preview', job['id'])
        def run():
            try:
                backup_id = self.backup(job['id'])
                self._save(job, backup_id=backup_id)
                self._cancel()
                with self.app.lock:
                    stubs = []
                    for entry in self.app.catalog['projects']:
                        if entry['id'] not in targets:
                            continue
                        project = self.app.load_project(entry)
                        stub = {key: project[key] for key in ('id', 'url', 'title', 'folder', 'preferred', 'choices', 'selected_sections', 'section_qualities') if key in project}
                        stub.update(scanned=False, variants=[], files=[], sections=[], error=None)
                        stubs.append(stub)
                    catalog = dict(self.app.catalog, projects=[p for p in self.app.catalog['projects'] if p['id'] not in targets], catalog_reset=job['id'])
                    with transaction(self.app.config, self.app.output):
                        for stub in stubs:
                            save_json(self.app.project_dir / (stub['id'] + '.json'), stub)
                        save_json(self.app.catalog_path, catalog)
                    self.app.catalog = catalog
                    self.app._details.clear()
                    self.app._positions.clear()
                    for project_id in targets:
                        self.app._summaries.pop(project_id, None)
                    self.app.touch_library()
                self._save(job, state='complete', backup_id=backup_id,
                           message='Projects removed. Refresh projects to fetch a fresh list, then scan pages. Videos and completion records retained.')
            except Exception:
                self._save(job, state='failed', message='Catalog removal stopped. Review the backup before retrying; videos are retained.')
                if (self.app.config / 'pending-transaction.json').exists():
                    self.app.request_shutdown()
                raise
        self.app.start_job('reconcile', run)
        return self.status(job['id'])

    def revision(self):
        # Hash state, never return private queue URLs in the status response.
        with self.app.lock:
            catalog = {key: self.app.catalog.get(key) for key in ('default_quality', 'excluded_ids')}
            catalog['projects'] = [{key: project.get(key) for key in ('id', 'url', 'title', 'folder', 'scanned', 'preferred')} for project in self.app.catalog['projects']]
            data = [catalog, self.app.items, self.app.manifest_signature(), self.inventory.setting('alias_revision', 0),
                    sorted((p.name, p.stat().st_mtime_ns, p.stat().st_size) for p in self.app.project_dir.glob('*.json'))]
        return hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()

    def status(self, job_id=None):
        job = self.inventory.job(job_id)
        if not job:
            return None
        public = {k: v for k, v in job.items() if k not in {'projects', 'manifest', 'source_revision'}}
        public['automatic_work_held'] = self.inventory.setting('maintenance_hold', False)
        with self.inventory.connect() as db:
            public['counts'] = {row[0]: row[1] for row in db.execute('SELECT outcome,count(*) FROM proposals WHERE job=? GROUP BY outcome', (job['id'],))}
        return public

    def _save(self, job, **changes):
        job.update(changes)
        job['updated_at'] = time.time()
        self.inventory.save_job(job)
        with self.app.lock:
            self.app.job.update(done=job.get('discovered', 0), message=job.get('message', 'Working'))

    def _cancel(self):
        if self.app.cancel.is_set() or self.app.shutdown.is_set():
            from .web import Cancelled
            raise Cancelled()

    def start(self, data, rebuild=False):
        self.app.idle()
        if rebuild and data.get('confirm') is not True:
            raise ValueError('Confirm staging a fresh catalog before scanning every project.')
        if data.get('confirm_root') is not True:
            raise ValueError('Confirm that /downloads is the existing download mount before discovery.')
        if shutil.disk_usage(self.app.config).free < 1024**3:
            raise ValueError('Keep at least 1 GiB free in appdata before library maintenance.')
        old = self.inventory.job()
        if old and old['state'] in RUNNING:
            raise ValueError('A library maintenance job is already running.')
        subtree = data.get('subtree', '')
        if not isinstance(subtree, str) or len(subtree) > 1000:
            raise ValueError('Choose a valid relative subtree.')
        projects = []
        ids = data.get('project_ids')
        if ids is not None and (not isinstance(ids, list) or any(not isinstance(pid, str) for pid in ids)):
            raise ValueError('Choose valid project IDs.')
        for entry in self.app.catalog['projects']:
            if ids is None or entry['id'] in ids:
                projects.append(deepcopy(self.app.load_project(entry)))
        job = {'id': uuid.uuid4().hex, 'state': 'queued', 'revision': 1, 'mode': 'rebuild' if rebuild else 'reconcile',
               'subtree': subtree, 'project_ids': ids, 'discovered': 0, 'matched': 0, 'bytes_read': 0, 'authoritative': False,
               'created_at': time.time(), 'message': 'Starting discovery', 'source_revision': self.revision()}
        job['backup_estimate_bytes'] = 0
        job['planned_backup_id'] = uuid.uuid4().hex
        for directory, folders, names in os.walk(self.app.config):
            folders[:] = [name for name in folders if name != 'library-backups' and not (Path(directory) / name).is_symlink()]
            job['backup_estimate_bytes'] += sum((Path(directory) / name).stat().st_size for name in names if not (Path(directory) / name).is_symlink())
        self.inventory.save_job(job)
        self.inventory.set_setting('maintenance_hold', True)
        self.inventory.set_setting('latest_preview', job['id'])
        def run():
            try:
                if rebuild:
                    projects[:] = self._rebuild_projects(job)
                self._save(job, state='discovering', message='Discovering local files; video contents are not being read')
                self.inventory.discover(job['id'], self._cancel, lambda count: self._save(job, discovered=count), subtree)
                self._root_confirmed = True
                self._save(job, state='matching', authoritative=True, message='Matching local files to selected episodes')
                self._match(job, projects)
                self.inventory.set_setting('projects:' + job['id'], projects)
                self._save(job, state='awaiting_review', message='Review matches before applying any changes')
            except Exception as error:
                from .web import Cancelled
                detail = str(error)[:300] if isinstance(error, ValueError) and 'http' not in str(error) else 'Discovery failed. Check mount access and retry.'
                self._save(job, state='cancelled' if isinstance(error, Cancelled) else 'failed', authoritative=False,
                           message='Discovery stopped; previous completion records are retained' if isinstance(error, Cancelled) else detail, error=type(error).__name__)
                raise
        self.app.start_job('rebuild' if rebuild else 'reconcile', run)
        return self.status(job['id'])

    def _rebuild_projects(self, job):
        from .cli import make_client, LIST_URL, fetch_page
        from .sources import load_project_list
        from .parsing import project_links, parse_project
        from .web import ident
        from urllib.parse import urlsplit
        self.app.verify()
        old = {p['url']: deepcopy(self.app.load_project(p)) for p in self.app.catalog['projects']}
        self._save(job, message='Scanning pages into a separate catalog; your active library is retained')
        projects = []
        with make_client(self.app.state_path) as client:
            for url in project_links(load_project_list(client), LIST_URL):
                self._cancel()
                if urlsplit(url).hostname != 'hi10anime.com' or urlsplit(url).scheme != 'https':
                    continue
                previous = old.get(url, {})
                if ident(url) in self.app.catalog.get('excluded_ids', []):
                    projects.append(dict(previous) if previous else {'id': ident(url), 'url': url, 'title': url, 'scanned': False, 'variants': []})
                    continue
                parsed = parse_project(fetch_page(client, url), url)
                parsed.update(id=ident(url), scanned=True, choices=previous.get('choices', {}),
                              preferred=previous.get('preferred', self.app.catalog.get('default_quality', 0)))
                for key in ('folder', 'selected_sections', 'section_qualities'):
                    if key in previous:
                        parsed[key] = previous[key]
                projects.append(parsed)
                self._save(job, message=f'Scanned {len(projects)} pages into the staged catalog')
                if self.app.cancel.wait(1):
                    self._cancel()
        return projects

    def _matches(self, generation, item, project):
        from .cli import file_folder
        expected = str((file_folder(self.app.output, project['folder'], item) / item['filename']).relative_to(self.app.output))
        with self.inventory.connect() as db:
            direct = db.execute('SELECT * FROM files WHERE generation=? AND path=?', (generation, expected)).fetchall()
            if direct:
                return [dict(row, expected_context=True) for row in direct]
            descriptor = describe(item)
            identities = []
            if descriptor:
                aliases = self.aliases(project['id'])
                canonical = aliases.get(descriptor['title'], descriptor['title'])
                titles = {descriptor['title'], canonical, *(title for title, target in aliases.items() if target == canonical)}
                for title in titles:
                    identities.append(json.dumps(dict(descriptor, title=title), sort_keys=True))
            condition = 'basename=?'
            params = [generation, item['filename']]
            if identities:
                condition += ' OR identity IN (' + ','.join('?' for _ in identities) + ')'
                params.extend(identities)
            rows = db.execute('SELECT * FROM files WHERE generation=? AND (' + condition + ') LIMIT 101', params).fetchall()
        return [dict(row, expected_context=False) for row in rows]

    def _evidence(self, local, manifest):
        path = local['path']
        if local['partial']:
            return 'incomplete', None, 'Temporary or empty file'
        record = manifest.get(path)
        if record is None:
            receipt = path + '.receipt.json'
            try:
                with open_relative(self.app.output, receipt) as (fd, info):
                    if info.st_size > 64 * 1024:
                        raise ValueError('Oversized receipt')
                    record = json.loads(os.read(fd, 64 * 1024))
                from .schema import manifest as validate
                if not validate({path: record}):
                    raise ValueError('Invalid receipt')
            except FileNotFoundError:
                pass
            except (OSError, ValueError):
                return 'needs_verification', None, 'Receipt is unreadable or invalid; original retained'
        if record:
            if local['size'] != record['size']:
                return 'incomplete', record, 'Size differs from the trusted download record'
            previous = self._verification(local, record)
            if previous:
                return previous['outcome'], record, 'Previous trusted checksum verification: ' + previous['outcome'].replace('_', ' ')
            return 'recorded_complete', record, 'Original path and recorded size match; full checksum not yet checked'
        # Moved files may use a historical record only after strict hash verification.
        records = [value for name, value in manifest.items() if Path(name).name == local['basename'] and value['size'] == local['size']]
        if len({r['sha256'] for r in records}) == 1 and records:
            previous = self._verification(local, records[0])
            if previous:
                return previous['outcome'], records[0], 'Previous trusted checksum verification: ' + previous['outcome'].replace('_', ' ')
            return 'needs_verification', records[0], 'Possible moved file; verify against the historical checksum'
        return 'needs_verification', None, 'No trusted completion evidence. Filename and size do not prove completion'

    def _verification(self, local, record):
        with self.inventory.connect() as db:
            saved = db.execute('SELECT data FROM verifications WHERE path=? AND fingerprint=?', (local['path'], local['fingerprint'])).fetchone()
        result = json.loads(saved[0]) if saved else None
        return result if result and result['expected_sha256'] == record['sha256'] else None

    def _match(self, job, projects):
        manifest = deepcopy(self.app.manifest())
        batch = []
        for project in projects:
            self._cancel()
            if not project.get('scanned') or project['id'] in self.app.catalog.get('excluded_ids', []):
                continue
            issue = selection_issue(project, self.aliases(project['id']))
            selected = self.app.selected(project)
            if issue and not selected:
                self.inventory.proposal(job['id'], {'id': 'project:' + project['id'], 'project': project['title'],
                    'filename': 'Project selection needs review', 'outcome': 'ambiguous', 'reason': issue, 'paths': []})
            for item in selected:
                self._cancel()
                identity = content_id(project['id'], item, self.aliases(project['id']))
                from .cli import file_folder
                expected = str((file_folder(self.app.output, project['folder'], item) / item['filename']).relative_to(self.app.output))
                in_scope = not job['subtree'] or PurePosixPath(expected).is_relative_to(PurePosixPath(job['subtree']))
                if not in_scope and not job.get('project_ids'):
                    self.inventory.proposal(job['id'], {'id': identity, 'content_id': identity, 'project_id': project['id'],
                        'project': project['title'], 'filename': item['filename'], 'outcome': 'outside_scope',
                        'reason': 'Expected destination was outside the inventoried subtree. Existing completion is retained', 'paths': []})
                    continue
                matches = self._matches(job['id'], item, project)
                explicit = self.explicit(project, item)
                suitable = [row for row in matches if self._quality(row, item, explicit)]
                row = {'id': identity, 'project_id': project['id'], 'project': project['title'], 'filename': item['filename'],
                       'content_id': identity, 'resolution': item.get('resolution', 0), 'outcome': 'missing',
                       'reason': 'No matching local file', 'paths': [m['path'] for m in suitable], 'approval': False}
                if not in_scope and not suitable:
                    row.update(outcome='outside_scope', reason='Expected destination was outside the inventoried subtree. Existing completion is retained')
                if len(suitable) > 1:
                    row.update(outcome='ambiguous', reason='Multiple local candidates. Choose an actual path before applying')
                elif suitable:
                    local = suitable[0]
                    previous = self.lookup(project, item)
                    approved = bool(previous and previous['outcome'] in SATISFIED and previous.get('approval')
                                    and previous.get('path') == local['path'] and previous.get('fingerprint') == json.loads(local['fingerprint']))
                    if approved:
                        row.update(approval=True, accepted_at=previous.get('accepted_at'))
                    if approved and previous['outcome'] == 'owner_accepted':
                        outcome, evidence, reason = 'owner_accepted', None, 'Prior owner acceptance retained for this unchanged file; not independently verified'
                    else:
                        outcome, evidence, reason = self._evidence(local, manifest)
                    row.update(outcome=outcome, reason=reason, path=local['path'], fingerprint=json.loads(local['fingerprint']), evidence=evidence,
                               expected_context=local.get('expected_context', False))
                    if not local.get('expected_context'):
                        row['identity_approval_required'] = True
                        if outcome in SATISFIED and not row.get('approval'):
                            row.update(outcome='needs_verification', reason='Confirm the project and collection assignment for this file outside the expected destination')
                if issue:
                    row.update(outcome='ambiguous', reason=issue, identity_issue=issue)
                batch.append(row)
                job['matched'] += 1
                if job['matched'] % 100 == 0:
                    self.inventory.proposals(job['id'], batch)
                    batch.clear()
                    self._save(job)
        self.inventory.proposals(job['id'], batch)
        # One physical file must not silently satisfy several collections or episodes.
        with self.inventory.connect() as db:
            duplicates = db.execute('''SELECT local_path FROM proposals
                WHERE job=? AND local_path IS NOT NULL
                GROUP BY local_path HAVING count(*)>1''', (job['id'],)).fetchall()
            for duplicate in duplicates:
                colliding = [json.loads(saved[0]) for saved in db.execute("SELECT data FROM proposals WHERE job=? AND local_path=?", (job['id'], duplicate[0])).fetchall()]
                known_context = sum(bool(row.get('expected_context')) for row in colliding)
                for row in colliding:
                    if known_context == 1 and row.get('expected_context'):
                        continue
                    row.update(outcome='ambiguous', reason='This local file matches more than one selected content item. Resolve collection identity before applying')
                    db.execute('UPDATE proposals SET outcome=?,data=? WHERE job=? AND id=?', ('ambiguous', json.dumps(row), job['id'], row['id']))
        cursor = ''
        while True:
            self._cancel()
            with self.inventory.connect() as db:
                unmatched = db.execute('''SELECT * FROM files WHERE generation=? AND path>?
                    AND NOT EXISTS(SELECT 1 FROM proposals WHERE job=? AND local_path=files.path)
                    ORDER BY path LIMIT 250''', (job['id'], cursor, job['id'])).fetchall()
            if not unmatched:
                break
            self.inventory.proposals(job['id'], [{'id': 'file:' + row['path'], 'project': 'Unmatched local file',
                'filename': row['basename'], 'path': row['path'], 'paths': [row['path']], 'outcome': 'unmatched',
                'reason': 'Partial artifact without a content assignment' if row['partial'] else 'No unique scanned episode assignment',
                'fingerprint': json.loads(row['fingerprint'])} for row in unmatched])
            cursor = unmatched[-1]['path']

    def explicit(self, project, item):
        return bool(item.get('selection_quality_explicit') or project.get('choices', {}).get(item.get('content_id')) or project.get('choices', {}).get(item.get('key')) or project.get('section_qualities', {}).get(item.get('section_id')) or project.get('preferred', self.app.catalog.get('default_quality', 0)))

    @staticmethod
    def _quality(local, item, explicit):
        from .parsing import resolution
        quality = resolution(local['basename'])
        target = item.get('resolution', 0)
        return quality == target if explicit else quality >= target if target else local['basename'] == item['filename']

    def _review_job(self, data):
        job = self.inventory.job(data.get('job_id'))
        if not job or job['state'] not in {'awaiting_review', 'ready_to_apply'}:
            raise ValueError('Finish discovery and review before changing or applying results.')
        if data.get('revision') != job['revision'] or self.revision() != job['source_revision']:
            raise LibraryConflict('This preview is stale. Run discovery again before applying.')
        if self.inventory.setting('latest_preview') != job['id']:
            raise LibraryConflict('A newer inventory superseded this preview. Review the latest discovery.')
        self.inventory.confirm_root()
        return job

    def resolve(self, data):
        self.app.idle()
        job = self._review_job(data)
        ids = data.get('ids')
        action = data.get('action')
        if not isinstance(ids, list) or not ids or len(ids) > 100 or any(not isinstance(i, str) for i in ids):
            raise ValueError('Select between 1 and 100 review rows.')
        for row_id in ids:
            with self.inventory.connect() as db:
                saved = db.execute('SELECT data FROM proposals WHERE job=? AND id=?', (job['id'], row_id)).fetchone()
            if not saved:
                raise ValueError('A selected review row is no longer available.')
            row = json.loads(saved[0])
            if row.get('identity_issue') and action in {'assign', 'accept_existing'}:
                raise ValueError(row['identity_issue'])
            if action == 'alias':
                from .content_identity import normalize
                source, target = data.get('source'), data.get('target')
                if not isinstance(source, str) or not isinstance(target, str) or not source.strip() or not target.strip() or max(len(source), len(target)) > 200:
                    raise ValueError('Enter the two title labels for this project only.')
                source, target = normalize(source), normalize(target)
                aliases = self.aliases(row['project_id'])
                if source == target or target in aliases or source in aliases.values():
                    raise ValueError('Choose distinct labels without a cyclic alias.')
                aliases[source] = target
                self.inventory.set_setting('aliases:' + row['project_id'], aliases)
                self._aliases[row['project_id']] = aliases
                self.inventory.set_setting('alias_revision', self.inventory.setting('alias_revision', 0) + 1)
                self._save(job, message='Project title alias saved. Restart discovery to preview updated matches')
                self.app._summaries.clear()
                self.app.touch_library()
                return self.status(job['id'])
            elif action == 'accept_existing':
                if data.get('confirm_unverified') is not True or row['outcome'] != 'needs_verification' or row.get('evidence'):
                    raise ValueError('Only unknown stable files without failed trusted evidence can be explicitly accepted.')
                name = row.get('path', '').lower()
                if not name.endswith('.mkv') or name.endswith(('.part.mkv', '.partial.mkv', '.tmp.mkv')) or not row.get('fingerprint') or row['fingerprint'][2] <= 0:
                    raise ValueError('Known partial, temporary or empty files cannot be accepted as complete.')
                self._stable(row)
                row.update(outcome='owner_accepted', approval=True, accepted_at=time.time(), reason='Owner accepted; completeness has not been verified')
            elif action == 'leave_unresolved':
                row['approval'] = False
                if row['outcome'] in SATISFIED:
                    row.update(outcome='needs_verification', reason='Review decision cleared. This file remains held until resolved')
                row.pop('accepted_at', None)
            elif action == 'assign':
                if data.get('path') not in row['paths']:
                    raise ValueError('Choose one of the actual inventoried candidate paths.')
                with self.inventory.connect() as db:
                    local = db.execute('SELECT * FROM files WHERE path=? AND generation=?', (data['path'], job['id'])).fetchone()
                if not local:
                    raise ValueError('The selected file is no longer inventoried.')
                outcome, evidence, reason = self._evidence(dict(local), self.app.manifest())
                row.update(path=local['path'], fingerprint=json.loads(local['fingerprint']), outcome=outcome, evidence=evidence, approval=True, reason=reason,
                           identity_approval_required=True)
                self._stable(row)
            else:
                raise ValueError('Choose a supported review action.')
            self.inventory.proposal(job['id'], row)
        self._save(job, revision=job['revision'] + 1)
        return self.status(job['id'])

    def _stable(self, row):
        with open_relative(self.app.output, row['path']) as (_, info):
            if fingerprint(info) != row['fingerprint']:
                raise ValueError('A local file changed after preview. Run discovery again.')

    def verify(self, data):
        self.app.idle()
        job = self._review_job(data)
        rate = data.get('hash_rate_mib', 25)
        if type(rate) is not int or not 1 <= rate <= 250:
            raise ValueError('Choose a verification read cap from 1 to 250 MiB/s.')
        ids = data.get('ids')
        if not isinstance(ids, list) or not ids or len(ids) > 100:
            raise ValueError('Select 1 to 100 files to verify.')
        rows = []
        with self.inventory.connect() as db:
            for row_id in ids:
                saved = db.execute('SELECT data FROM proposals WHERE job=? AND id=?', (job['id'], row_id)).fetchone()
                row = json.loads(saved[0]) if saved else None
                if not row or not row.get('evidence') or row['outcome'] not in {'needs_verification', 'recorded_complete', 'verified_complete'}:
                    raise ValueError('Selected files must have a trusted historical checksum to verify.')
                rows.append(row)
        self._save(job, state='verifying', hash_rate_mib=rate, bytes_read=0,
                   verification_ids=ids, resume_phase='verifying',
                   bytes_to_read=sum(r['fingerprint'][2] for r in rows), message='Verifying selected files against trusted checksums')
        self.inventory.set_setting('maintenance_hold', True)
        def run():
            started = time.monotonic()
            try:
                self.inventory.validate_directories(job['id'], self._cancel)
                for row in rows:
                    self._cancel()
                    self._stable(row)
                    checksum = hashlib.sha256()
                    with open_relative(self.app.output, row['path']) as (fd, before):
                        while chunk := os.read(fd, 1024**2):
                            self._cancel()
                            checksum.update(chunk)
                            job['bytes_read'] += len(chunk)
                            wait = job['bytes_read'] / (rate * 1024**2) - (time.monotonic() - started)
                            if wait > 0 and self.app.cancel.wait(wait):
                                self._cancel()
                            self._save(job)
                        if fingerprint(os.fstat(fd)) != fingerprint(before):
                            raise ValueError('File changed during verification. Result discarded.')
                    self._stable(row)
                    valid = checksum.hexdigest() == row['evidence']['sha256']
                    row.update(outcome='verified_complete' if valid else 'incomplete',
                               reason='Trusted SHA256 matches' if valid else 'SHA256 differs from the trusted download record', verified_at=time.time())
                    with self.inventory.connect() as db:
                        db.execute('INSERT OR REPLACE INTO verifications VALUES (?,?,?)', (row['path'], json.dumps(row['fingerprint']),
                            json.dumps({'outcome': row['outcome'], 'expected_sha256': row['evidence']['sha256'], 'verified_at': row['verified_at']})))
                    if valid and row.get('identity_approval_required') and not row.get('approval'):
                        row.update(outcome='needs_verification', reason='Trusted SHA256 matches; confirm the project and collection assignment before applying')
                    self.inventory.proposal(job['id'], row)
                self._save(job, state='awaiting_review', revision=job['revision'] + 1, message='Verification finished. Review the results before applying')
            except Exception:
                self._save(job, state='interrupted', revision=job['revision'] + 1, message='Verification interrupted. Restart discovery to recheck files')
                raise
        self.app.start_job('reconcile', run)
        return self.status(job['id'])

    def resume(self, data):
        self.app.idle()
        job = self.inventory.job(data.get('job_id'))
        if job and job.get('mode') == 'catalog_reset':
            raise ValueError('Review the catalog and its backup, then use Remove Projects again if removal is still needed.')
        if not job or job['state'] not in {'interrupted', 'cancelled', 'failed'}:
            raise ValueError('Only an interrupted maintenance job can be restarted.')
        self.inventory.confirm_root()
        if job.get('resume_phase') == 'verifying' and self.revision() == job['source_revision']:
            remaining = []
            with self.inventory.connect() as db:
                for row_id in job.get('verification_ids', []):
                    saved = db.execute('SELECT outcome FROM proposals WHERE job=? AND id=?', (job['id'], row_id)).fetchone()
                    if saved and saved[0] not in {'verified_complete', 'incomplete'}:
                        remaining.append(row_id)
            self._save(job, state='awaiting_review')
            if remaining:
                return self.verify({'job_id': job['id'], 'revision': job['revision'], 'ids': remaining, 'hash_rate_mib': job.get('hash_rate_mib', 25)})
            return self.status(job['id'])
        # A directory walk restarts safely from the beginning; completed evidence is retained.
        return self.start({'confirm_root': True, 'confirm': True, 'subtree': job.get('subtree', ''), 'project_ids': job.get('project_ids')}, rebuild=job['mode'] == 'rebuild')

    def backup(self, job_id):
        destination = self.app.config / 'library-backups' / self.inventory.job(job_id)['planned_backup_id']
        destination.mkdir(parents=True, mode=0o700)
        # All active work is gated; sqlite backup is consistent, not a live file copy.
        for path in self.app.config.iterdir():
            if path.name in {'library-backups', 'library-index.sqlite3', 'library-index.sqlite3-journal', '.hi10-service.lock'}:
                continue
            if path.is_symlink():
                raise ValueError('Appdata backup contains a symlink. Review it before continuing.')
            if path.is_dir():
                shutil.copytree(path, destination / path.name, symlinks=True)
            elif path.is_file():
                shutil.copy2(path, destination / path.name)
        self.inventory.backup(destination / 'library-index.sqlite3')
        manifest = self.app.output / 'hi10-manifest.json'
        if manifest.exists():
            shutil.copy2(manifest, destination / 'hi10-manifest.json')
        for local in self.inventory.files(job_id):
            relative = local['path'] + '.receipt.json'
            try:
                with open_relative(self.app.output, relative) as (fd, info):
                    if info.st_size > 64 * 1024:
                        raise ValueError('An oversized receipt must be reviewed before backup.')
                    value = json.loads(os.read(fd, 64 * 1024))
                save_json(destination / 'receipts' / relative, value)
            except FileNotFoundError:
                pass
        save_json(destination / 'backup-complete.json', {'created_at': time.time(), 'manifest_signature': self.app.manifest_signature()})
        return destination.name

    def apply(self, data, rebuild=False):
        self.app.idle()
        previous = self.inventory.job(data.get('job_id'))
        if previous and previous['state'] == 'complete' and data.get('revision') == previous['revision']:
            return self.status(previous['id'])
        job = self._review_job(data)
        if data.get('confirm') is not True or (job['mode'] == 'rebuild') != rebuild:
            raise ValueError('Confirm the reviewed operation before applying.')
        self._save(job, state='applying', message='Backing up private metadata before applying reviewed results')
        self.inventory.set_setting('maintenance_hold', True)
        def run():
            try:
                self.inventory.validate_directories(job['id'], self._cancel)
                with self.inventory.connect() as db:
                    duplicate = db.execute('''SELECT 1 FROM proposals WHERE job=? AND
                        outcome IN ('recorded_complete','verified_complete','owner_accepted')
                        GROUP BY local_path HAVING count(*)>1 LIMIT 1''', (job['id'],)).fetchone()
                    if duplicate:
                        raise ValueError('A physical file cannot satisfy several selected items without resolving their identity.')
                    for saved in db.execute('SELECT data FROM proposals WHERE job=?', (job['id'],)):
                        self._cancel()
                        row = json.loads(saved[0])
                        if row['outcome'] in SATISFIED and (row.get('identity_approval_required') or row['outcome'] == 'owner_accepted') and not row.get('approval'):
                            raise ValueError('A completion proposal is missing its required owner approval.')
                        if row.get('path') and row.get('content_id'):
                            self._stable(row)
                backup_id = self.backup(job['id'])
                self._cancel()
                self.inventory.validate_directories(job['id'], self._cancel)
                with self.app.lock:
                    if self.revision() != job['source_revision']:
                        raise ValueError('Library state changed during backup. Run discovery again.')
                    record = {'operation': job['id'], 'revision': job['revision'], 'backup_id': backup_id,
                              'rebuild': rebuild}
                    save_json(self.journal, record)
                    self._commit(record)
                self._save(job, state='complete', backup_id=backup_id, message='Reviewed completion records applied; no downloads started')
            except Exception:
                self._save(job, state='failed', message='Apply stopped. Original videos are retained; review metadata recovery before retrying')
                if self.journal.exists():
                    self.app.request_shutdown()
                raise
        self.app.start_job('reconcile', run)
        return self.status(job['id'])

    def _commit(self, record):
        previous = self.inventory.setting('active_operation', '')
        with self.inventory.connect() as db:
            if previous and previous != record['operation']:
                db.execute('INSERT OR IGNORE INTO associations SELECT content,path,data,? FROM associations WHERE operation=?', (record['operation'], previous))
            for saved in db.execute('SELECT data FROM proposals WHERE job=?', (record['operation'],)):
                row = json.loads(saved[0])
                if not row.get('content_id'):
                    continue
                if row['outcome'] == 'outside_scope':
                    continue
                if row.get('path') or row['outcome'] in HELD:
                    db.execute('INSERT OR REPLACE INTO associations VALUES (?,?,?,?)', (row['content_id'], row.get('path', ''), json.dumps(row), record['operation']))
                else:
                    db.execute('DELETE FROM associations WHERE content=? AND operation=?', (row['content_id'], record['operation']))
        with transaction(self.app.config, self.app.output):
            save_json(self.app.config / 'state-format.json', {'version': 4})
            if record['rebuild']:
                projects = self.inventory.setting('projects:' + record['operation'])
                entries = []
                for project in projects:
                    save_json(self.app.project_dir / (project['id'] + '.json'), project)
                    entries.append({k: v for k, v in project.items() if k != 'variants'} | {'_detail': True})
                catalog = dict(self.app.catalog, projects=entries)
                save_json(self.app.catalog_path, catalog)
            save_json(self.app.config / 'library-generation.json', {'operation': record['operation']})
        self.inventory.set_setting('active_operation', record['operation'])
        self._active_operation = record['operation']
        if record['rebuild']:
            self.app.catalog = load_json(self.app.catalog_path)
            self.app._details.clear()
            self.app._positions.clear()
        scope = self.inventory.job(record['operation']).get('project_ids')
        if record['rebuild'] or scope is None:
            self.app._summaries.clear()
        else:
            # Outside-scope associations are copied unchanged into this generation.
            # Keep their summaries so the next status poll does not rescan the library.
            for project_id in scope:
                self.app._summaries.pop(project_id, None)
        self.app.touch_library()
        self.journal.unlink(missing_ok=True)

    def recover(self):
        if self.journal.exists():
            record = load_json(self.journal)
            self._commit(record)
            job = self.inventory.job(record['operation'])
            self._save(job, state='complete', backup_id=record['backup_id'], message='Recovered interrupted library apply')

    def lookup(self, project, item):
        from .completion import lookup
        try:
            self.check_root()
        except (ValueError, OSError):
            return {'outcome': 'unreadable', 'reason': 'Download mount is unavailable or changed'}
        return lookup(self.inventory, project, item, self.app.catalog.get('default_quality', 0),
                      self.aliases(project['id']), self._active_operation, root_checked=True)
