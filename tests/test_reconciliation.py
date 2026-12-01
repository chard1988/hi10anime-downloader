import hashlib
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from hi10_downloader.cli import file_folder, save_json
from hi10_downloader.content_identity import content_id, select_content
from hi10_downloader.parsing import parse_project
from hi10_downloader.web import Application, ident
from test_web import wait, PAGE, URL


class IdentityTests(unittest.TestCase):
    def test_quality_release_and_uploader_differences_do_not_duplicate_episode(self):
        names = ['(Hl10)_Aquarion_EVOL_-_26_(BD_1080p)_(FFF)_(3FBF8849).mkv',
                 '(Hi10)_Aquarion_EVOL_-_26_(720p)_(gg).mkv']
        p = parse_project('<h1>Show</h1>' + ''.join(f'<a href="https://fixture.invalid/{n}">Download</a>' for n in names), URL)
        selected = select_content(p['variants'], ident(URL))
        self.assertEqual(len(selected), 1)
        self.assertEqual(selected[0]['resolution'], 1080)
        self.assertNotIn('mirrors', selected[0])

    def test_specials_and_projects_are_distinct(self):
        regular = {'filename': '(Hi10)_Amagami_SS_Plus_-_01_(BD_1080p)_(Final8).mkv'}
        special = {'filename': '(Hi10)_Amagami_SS_Plus_Special_-_01_(BD_1080p)_(Final8).mkv'}
        self.assertNotEqual(content_id('a', regular), content_id('a', special))
        self.assertNotEqual(content_id('a', regular), content_id('b', regular))

    def test_suffix_kind_language_and_season_are_never_discarded(self):
        names = ['Show_-_01_(1080p).mkv', 'Show_-_01_(OVA_1080p).mkv',
                 'Show_-_01_(English_1080p).mkv', 'Show_-_01_(Japanese_1080p).mkv',
                 'Show_-_01_(S2_1080p).mkv']
        self.assertEqual(len({content_id('show', {'filename': name}) for name in names}), len(names))

    def test_title_alias_requires_an_explicit_scoped_mapping(self):
        a = {'filename': '(Hi10)_Aoi_Bungaku_Series_-_12_(BD_1080p)_(YSAnime).mkv'}
        b = {'filename': '(Hi10)_Aoi_Bungaku_-_12_(BD_720p)_(Coalgirls).mkv'}
        self.assertNotEqual(content_id('a', a), content_id('a', b))
        aliases = {'aoi bungaku series': 'aoi bungaku'}
        self.assertEqual(content_id('a', a, aliases), content_id('a', b, aliases))

    def test_supplied_amagami_page_and_historical_links_choose_twenty_1080p_items(self):
        html = (Path(__file__).parent / 'fixtures/amagami_ss_plus.html').read_text()
        for page in (html, html.replace('data-href=', 'href=')):
            project = parse_project(page, 'https://hi10anime.com/archives/22917')
            selected = select_content(project['variants'], 'amagami')
            self.assertEqual(len(selected), 20)
            self.assertTrue(all(item['resolution'] == 1080 for item in selected))
            self.assertEqual(sum('Special' in item['filename'] for item in selected), 7)

    def test_generic_episode_names_in_different_source_collections_stay_distinct(self):
        html = '<h1>Collection</h1>' + ''.join(f'<a href="https://fixture.invalid/{folder}/01_{quality}p.mkv">Download</a>'
            for folder, quality in [('A', 720), ('A', 1080), ('B', 1080)])
        project = parse_project(html, URL)
        files = select_content(project['variants'], 'collection')
        self.assertEqual(len(files), 2)
        self.assertEqual(len({item['filename'] for item in files}), 2)
        selected_a = next(item for item in files if '/A/' in item['url'])
        selected_b = next(item for item in files if '/B/' in item['url'])
        changed = select_content(project['variants'], 'collection', choices={selected_a['content_id']: 720})
        self.assertEqual(next(item for item in changed if '/B/' in item['url'])['filename'], selected_b['filename'])
        self.assertEqual(next(item for item in changed if '/A/' in item['url'])['resolution'], 720)

    def test_different_crc_releases_are_not_download_mirrors(self):
        html = '<h1>Show</h1>' + ''.join(f'<a href="https://fixture.invalid/Show_-_01_(1080p)_({crc}).mkv">Download</a>' for crc in ['AAAAAAAA', 'BBBBBBBB'])
        project = parse_project(html, URL)
        files = select_content(project['variants'], 'show')
        self.assertEqual(len(files), 1)
        self.assertNotIn('mirrors', files[0])


class ReconciliationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        with patch.dict(os.environ, {'HI10_RECONCILIATION': '1'}):
            self.app = Application(root / 'config', root / 'downloads', password='test-password')
        self.p = parse_project(PAGE, URL)
        self.p.update(id=ident(URL), scanned=True, choices={})
        self.app.catalog['projects'] = [self.p]
        self.service = self.app.reconciliation

    def tearDown(self):
        self.app.cancel.set()
        self.app.shutdown.set()
        self.app.scheduler_wake.set()
        wait(self.app)
        self.temp.cleanup()

    def local(self, trusted=True, moved=False):
        item = self.app.selected(self.p)[0]
        folder = file_folder(self.app.output, self.p['folder'], item)
        folder.mkdir(parents=True, exist_ok=True)
        target = folder / item['filename']
        data = b'\x1a\x45\xdf\xa3fixture-video'
        target.write_bytes(data)
        key = str(target.relative_to(self.app.output))
        if trusted:
            save_json(self.app.output / 'hi10-manifest.json', {key: {'url': item['url'], 'size': len(data), 'sha256': hashlib.sha256(data).hexdigest()}})
        if moved:
            destination = self.app.output / 'moved'
            destination.mkdir()
            target = target.rename(destination / target.name)
        return target

    def discover(self):
        result = self.app.action('/api/library/reconcile/start', {'confirm_root': True})
        wait(self.app)
        job = self.service.status(result['id'])
        self.assertEqual(job['state'], 'awaiting_review', job)
        return job

    def rows(self, job):
        return self.service.inventory.results(job['id'])['rows']

    def test_discovery_reads_metadata_and_keeps_unknown_file_held(self):
        target = self.local(trusted=False)
        before = target.read_bytes()
        job = self.discover()
        row = next(r for r in self.rows(job) if r.get('path'))
        self.assertEqual(row['outcome'], 'needs_verification')
        self.assertEqual(target.read_bytes(), before)
        self.assertFalse((self.app.output / 'hi10-manifest.json').exists())

    def test_apply_restores_completion_and_holds_unknown_files(self):
        self.local()
        job = self.discover()
        response = self.app.action('/api/library/reconcile/apply', {'job_id': job['id'], 'revision': job['revision'], 'confirm': True})
        wait(self.app)
        self.assertEqual(self.service.status(response['id'])['state'], 'complete')
        self.assertEqual(self.app.summary_for(self.p)['complete'], 1)
        self.assertEqual(self.app.queue([self.p['id']])['added'], 1)
        self.assertEqual(json.loads((self.app.config / 'state-format.json').read_text())['version'], 4)

    def test_moved_file_needs_trusted_checksum_verification(self):
        target = self.local(moved=True)
        job = self.discover()
        row = next(r for r in self.rows(job) if r.get('path'))
        self.assertEqual(row['outcome'], 'needs_verification')
        job = self.service.resolve({'job_id': job['id'], 'revision': job['revision'], 'ids': [row['id']], 'action': 'assign', 'path': row['path']})
        self.app.action('/api/library/reconcile/start', {'mode': 'verify_selected', 'job_id': job['id'], 'revision': job['revision'], 'ids': [row['id']]})
        wait(self.app)
        row = next(r for r in self.rows(job) if r.get('path'))
        self.assertEqual(row['outcome'], 'verified_complete')
        self.assertTrue(target.exists())

    def test_same_size_corruption_fails_strict_verification(self):
        target = self.local()
        target.write_bytes(b'x' * target.stat().st_size)
        job = self.discover()
        row = next(r for r in self.rows(job) if r.get('path'))
        self.app.action('/api/library/reconcile/start', {'mode': 'verify_selected', 'job_id': job['id'], 'revision': job['revision'], 'ids': [row['id']]})
        wait(self.app)
        self.assertEqual(next(r for r in self.rows(job) if r.get('path'))['outcome'], 'incomplete')
        again = self.discover()
        self.assertEqual(next(r for r in self.rows(again) if r.get('content_id') and r.get('path'))['outcome'], 'incomplete')

    def test_stale_preview_and_changed_file_cannot_apply(self):
        target = self.local()
        job = self.discover()
        target.write_bytes(b'changed')
        self.app.action('/api/library/reconcile/apply', {'job_id': job['id'], 'revision': job['revision'], 'confirm': True})
        wait(self.app)
        self.assertEqual(self.service.status(job['id'])['state'], 'failed')
        self.assertEqual(target.read_bytes(), b'changed')

    def test_root_marker_loss_does_not_reset_inventory(self):
        self.local()
        self.discover()
        (self.app.output / '.hi10-library-root.json').unlink()
        job = self.app.action('/api/library/reconcile/start', {'confirm_root': True})
        wait(self.app)
        self.assertEqual(self.service.status(job['id'])['state'], 'failed')

    def test_symlink_video_is_not_imported(self):
        outside = Path(self.temp.name) / 'external.mkv'
        outside.write_bytes(b'private')
        (self.app.output / 'link.mkv').symlink_to(outside)
        job = self.discover()
        self.assertEqual(job['discovered'], 0)
        self.assertEqual(outside.read_bytes(), b'private')

    def test_unknown_hash_cannot_be_used_as_completion_evidence(self):
        self.local(trusted=False)
        job = self.discover()
        row = next(r for r in self.rows(job) if r.get('path'))
        with self.assertRaises(ValueError):
            self.service.verify({'job_id': job['id'], 'revision': job['revision'], 'ids': [row['id']]})

    def test_partial_mkv_is_held_and_cannot_be_owner_accepted(self):
        target = self.local(trusted=True)
        target.write_bytes(b'\x1a\x45\xdf\xa3')
        job = self.discover()
        row = next(r for r in self.rows(job) if r.get('path'))
        self.assertEqual(row['outcome'], 'incomplete')
        with self.assertRaises(ValueError):
            self.service.resolve({'job_id': job['id'], 'revision': job['revision'], 'ids': [row['id']], 'action': 'accept_existing', 'confirm_unverified': True})

    def test_owner_acceptance_remains_distinct_and_does_not_create_manifest(self):
        self.local(trusted=False)
        job = self.discover()
        row = next(r for r in self.rows(job) if r.get('path'))
        job = self.service.resolve({'job_id': job['id'], 'revision': job['revision'], 'ids': [row['id']], 'action': 'accept_existing', 'confirm_unverified': True})
        self.service.apply({'job_id': job['id'], 'revision': job['revision'], 'confirm': True})
        wait(self.app)
        evidence = self.service.lookup(self.p, self.app.selected(self.p)[0])
        self.assertEqual(evidence['outcome'], 'owner_accepted')
        self.assertFalse((self.app.output / 'hi10-manifest.json').exists())
        again = self.discover()
        retained = next(row for row in self.rows(again) if row.get('content_id') and row.get('path'))
        self.assertEqual(retained['outcome'], 'owner_accepted')
        self.assertTrue(retained['approval'])

    def test_stale_queue_revision_rejects_apply(self):
        self.local()
        job = self.discover()
        self.app.items.append({'id': 'new', 'status': 'queued', 'filename': 'new.mkv'})
        with self.assertRaisesRegex(ValueError, 'stale'):
            self.service.apply({'job_id': job['id'], 'revision': job['revision'], 'confirm': True})

    def test_existing_lower_quality_queue_entry_is_not_eligible(self):
        names = ['(Hi10)_Amagami_SS_Plus_-_13_(BD_1080p)_(Final8).mkv', '(Hi10)_Amagami_SS_Plus_-_13_(720p)_(UTW).mkv']
        self.p = parse_project('<h1>Amagami</h1>' + ''.join(f'<a href="https://fixture.invalid/{name}">Download</a>' for name in names), URL)
        self.p.update(id=ident(URL), scanned=True, choices={})
        self.app.catalog['projects'] = [self.p]
        old = self.p['variants'][1]
        entry = {'id': 'old', 'project_id': self.p['id'], 'filename': old['filename'], 'file': old, 'status': 'failed'}
        self.app.items.append(entry)
        self.assertFalse(self.app.entry_eligible(entry))
        self.assertEqual(self.app.pending_count(), 0)
        self.assertEqual(len(self.app.details(self.p['id'])['files']), 1)

    def test_apply_crash_recovers_both_storage_forms(self):
        self.local()
        job = self.discover()
        with patch('hi10_downloader.reconciliation.transaction', side_effect=OSError('injected transaction fault')):
            self.service.apply({'job_id': job['id'], 'revision': job['revision'], 'confirm': True})
            wait(self.app)
        self.assertTrue(self.service.journal.exists())
        with patch.dict(os.environ, {'HI10_RECONCILIATION': '1'}):
            restored = Application(self.app.config, self.app.output, password='test-password')
        self.assertFalse(restored.reconciliation.journal.exists())
        self.assertEqual(restored.reconciliation.status(job['id'])['state'], 'complete')
        self.app = restored
        self.assertEqual(self.app.summary_for(self.p)['complete'], 1)

    def test_rebuild_keeps_old_catalog_until_commit_and_survives_restart(self):
        self.local()
        fresh = parse_project(PAGE.replace('Test project', 'Fresh project'), URL)
        fresh.update(id=ident(URL), scanned=True, choices={}, folder=self.p['folder'])
        with patch.object(self.service, '_rebuild_projects', return_value=[fresh]):
            job = self.service.start({'confirm_root': True, 'confirm': True}, rebuild=True)
            wait(self.app)
        self.assertEqual(self.app.get_project(self.p['id'])['title'], 'Test project')
        self.assertEqual(self.app.items, [])
        job = self.service.status(job['id'])
        self.service.apply({'job_id': job['id'], 'revision': job['revision'], 'confirm': True}, rebuild=True)
        wait(self.app)
        with patch.dict(os.environ, {'HI10_RECONCILIATION': '1'}):
            restored = Application(self.app.config, self.app.output, password='test-password')
        self.app = restored
        self.assertEqual(restored.get_project(self.p['id'])['title'], 'Fresh project')
        self.assertEqual(restored.summary_for(restored.get_project(self.p['id']))['complete'], 1)

    def test_maintenance_conflicts_and_pagination_are_rejected(self):
        self.app.download_job['running'] = True
        try:
            with self.assertRaises(ValueError):
                self.service.start({'confirm_root': True})
        finally:
            self.app.download_job['running'] = False
        job = self.discover()
        with self.assertRaises(ValueError):
            self.service.inventory.results(job['id'], page=-1)
        with self.assertRaises(ValueError):
            self.service.inventory.results(job['id'], size=5000)

    def test_resuming_completed_verification_does_not_reread_files(self):
        self.local()
        job = self.discover()
        row = next(r for r in self.rows(job) if r.get('content_id') and r.get('path'))
        self.service.verify({'job_id': job['id'], 'revision': job['revision'], 'ids': [row['id']]})
        wait(self.app)
        interrupted = self.service.inventory.job(job['id'])
        interrupted.update(state='interrupted', resume_phase='verifying')
        self.service.inventory.save_job(interrupted)
        with patch.object(self.service, 'verify', side_effect=AssertionError('Verified files must not be reread')):
            result = self.service.resume({'job_id': job['id']})
        self.assertEqual(result['state'], 'awaiting_review')

    def test_missing_index_after_activation_refuses_empty_library_start(self):
        self.local()
        job = self.discover()
        self.service.apply({'job_id': job['id'], 'revision': job['revision'], 'confirm': True})
        wait(self.app)
        self.service.inventory.path.rename(self.service.inventory.path.with_suffix('.saved'))
        with self.assertRaisesRegex(ValueError, 'index is missing'):
            Application(self.app.config, self.app.output, password='test-password')

    def test_duplicate_apply_returns_existing_operation_without_new_backup(self):
        self.local()
        job = self.discover()
        data = {'job_id': job['id'], 'revision': job['revision'], 'confirm': True}
        self.service.apply(data)
        wait(self.app)
        backups = list((self.app.config / 'library-backups').iterdir())
        self.assertEqual(self.service.apply(data)['state'], 'complete')
        self.assertEqual(list((self.app.config / 'library-backups').iterdir()), backups)

    def test_new_higher_quality_is_not_satisfied_by_previous_association(self):
        self.local()
        job = self.discover()
        self.service.apply({'job_id': job['id'], 'revision': job['revision'], 'confirm': True})
        wait(self.app)
        item = dict(self.app.selected(self.p)[0], resolution=2160, filename='01_2160p.mkv', url='https://fixture.invalid/01_2160p.mkv')
        self.assertFalse(self.app.is_complete(self.p, item, self.app.manifest()))

    def test_maintenance_holds_automatic_starts_until_explicit_resume(self):
        self.app.schedule = {'starts_at': 1, 'message': 'Scheduled'}
        job = self.discover()
        self.assertTrue(self.service.status(job['id'])['automatic_work_held'])
        self.assertFalse(self.app.start_due(now=100))
        self.assertEqual(self.app.schedule['starts_at'], 1)
        self.app.action('/api/library/reconcile/resume-automatic', {})
        self.assertFalse(self.service.status(job['id'])['automatic_work_held'])

    def test_repeated_queue_checks_do_not_reparse_project_for_every_item(self):
        item = self.app.selected(self.p)[0]
        with patch.object(self.app, 'selected', wraps=self.app.selected) as selected:
            for number in range(100):
                entry = {'id': str(number), 'project_id': self.p['id'], 'file': item, 'status': 'queued'}
                self.assertTrue(self.app.entry_eligible(entry))
            self.assertEqual(selected.call_count, 1)

    def test_results_do_not_expose_signed_source_urls(self):
        self.local()
        path = self.app.output / 'hi10-manifest.json'
        manifest = json.loads(path.read_text())
        next(iter(manifest.values()))['url'] = 'https://private.invalid/video.mkv?token=SECRET'
        save_json(path, manifest)
        job = self.discover()
        self.assertNotIn('SECRET', json.dumps(self.rows(job)))
        self.assertNotIn('SECRET', json.dumps(self.service.status(job['id'])))

    def test_unmapped_saved_quality_choice_blocks_automatic_fallback(self):
        self.p['choices'] = {'unmapped-old-key': 720}
        summary = self.app.summary_for(self.p)
        self.assertEqual(summary['eligible_missing'], 0)
        self.assertIn('no longer map', summary['identity_error'])
        with self.assertRaisesRegex(ValueError, 'no longer map'):
            self.app.queue([self.p['id']])

    def test_pathless_ambiguous_content_remains_held_after_apply(self):
        first = self.local(moved=True)
        duplicate = self.app.output / 'duplicate'
        duplicate.mkdir()
        (duplicate / first.name).write_bytes(first.read_bytes())
        job = self.discover()
        ambiguous = next(row for row in self.rows(job) if row.get('content_id') and row['outcome'] == 'ambiguous')
        self.assertNotIn('path', ambiguous)
        self.service.apply({'job_id': job['id'], 'revision': job['revision'], 'confirm': True})
        wait(self.app)
        self.assertEqual(self.service.lookup(self.p, self.app.selected(self.p)[0])['outcome'], 'ambiguous')
        self.assertEqual(self.app.queue([self.p['id']])['added'], 1)

    def test_generic_moved_episode_requires_explicit_project_assignment(self):
        target = self.local(moved=True)
        old = next(iter(json.loads((self.app.output / 'hi10-manifest.json').read_text()).values()))
        save_json(self.app.output / 'hi10-manifest.json', {str(target.relative_to(self.app.output)): old})
        job = self.discover()
        row = next(row for row in self.rows(job) if row.get('content_id') and row.get('path'))
        self.assertTrue(row['identity_approval_required'])
        self.assertEqual(row['outcome'], 'needs_verification')
        self.service.apply({'job_id': job['id'], 'revision': job['revision'], 'confirm': True})
        wait(self.app)
        self.assertFalse(self.app.is_complete(self.p, self.app.selected(self.p)[0], self.app.manifest()))

    def test_new_inventory_invalidates_an_older_preview(self):
        old = self.discover()
        self.discover()
        with self.assertRaisesRegex(ValueError, 'newer inventory'):
            self.service.apply({'job_id': old['id'], 'revision': old['revision'], 'confirm': True})

    def test_revoking_identity_approval_keeps_file_held(self):
        target = self.local(moved=True)
        original = next(iter(json.loads((self.app.output / 'hi10-manifest.json').read_text()).values()))
        save_json(self.app.output / 'hi10-manifest.json', {str(target.relative_to(self.app.output)): original})
        job = self.discover()
        row = next(row for row in self.rows(job) if row.get('content_id') and row.get('path'))
        job = self.service.resolve({'job_id': job['id'], 'revision': job['revision'], 'ids': [row['id']], 'action': 'assign', 'path': row['path']})
        job = self.service.resolve({'job_id': job['id'], 'revision': job['revision'], 'ids': [row['id']], 'action': 'leave_unresolved'})
        self.service.apply({'job_id': job['id'], 'revision': job['revision'], 'confirm': True})
        wait(self.app)
        self.assertFalse(self.app.is_complete(self.p, self.app.selected(self.p)[0], self.app.manifest()))

    def test_subtree_inventory_does_not_mark_other_projects_missing(self):
        self.local()
        first = self.discover()
        self.service.apply({'job_id': first['id'], 'revision': first['revision'], 'confirm': True})
        wait(self.app)
        (self.app.output / 'another-folder').mkdir()
        job = self.service.start({'confirm_root': True, 'subtree': 'another-folder'})
        wait(self.app)
        job = self.service.status(job['id'])
        self.assertTrue(all(row['outcome'] == 'outside_scope' for row in self.rows(job)))
        self.service.apply({'job_id': job['id'], 'revision': job['revision'], 'confirm': True})
        wait(self.app)
        self.assertTrue(self.app.is_complete(self.p, self.app.selected(self.p)[0], self.app.manifest()))

    def test_new_file_after_preview_invalidates_missing_results(self):
        job = self.discover()
        (self.app.output / 'added-after-discovery.mkv').write_bytes(b'new')
        self.service.apply({'job_id': job['id'], 'revision': job['revision'], 'confirm': True})
        wait(self.app)
        self.assertEqual(self.service.status(job['id'])['state'], 'failed')
        self.assertFalse((self.app.config / 'library-generation.json').exists())

    def test_leaving_incomplete_file_unresolved_cannot_enable_acceptance(self):
        target = self.local(trusted=False)
        target.write_bytes(b'')
        job = self.discover()
        row = next(row for row in self.rows(job) if row.get('content_id') and row.get('path'))
        self.assertEqual(row['outcome'], 'incomplete')
        job = self.service.resolve({'job_id': job['id'], 'revision': job['revision'], 'ids': [row['id']], 'action': 'leave_unresolved'})
        with self.assertRaises(ValueError):
            self.service.resolve({'job_id': job['id'], 'revision': job['revision'], 'ids': [row['id']], 'action': 'accept_existing', 'confirm_unverified': True})

    def test_mount_reconfirmation_requires_matching_persistent_marker(self):
        self.discover()
        root = self.service.inventory.setting('root')
        self.service.inventory.set_setting('root', dict(root, device=root['device'] + 1))
        with self.assertRaisesRegex(ValueError, 'mount identity changed'):
            self.service.inventory.confirm_root()
        self.discover()
        self.assertEqual(self.service.inventory.setting('root')['device'], root['device'])
        marker = self.app.output / '.hi10-library-root.json'
        marker.write_text(json.dumps({'id': 'different-library'}))
        with self.assertRaises(ValueError):
            self.service.inventory.confirm_root(reconfirm=True)

    def test_scoped_apply_preserves_unaffected_project_summaries(self):
        self.local()
        self.app.manifest()
        other = dict(self.p, id='unaffected-project', scanned=False, variants=[], files=[])
        self.app.catalog['projects'].append(other)
        preserved = self.app.summary_for(other)
        self.app.summary_for(self.p)
        result = self.service.start({'confirm_root': True, 'project_ids': [self.p['id']]})
        wait(self.app)
        job = self.service.status(result['id'])
        self.service.apply({'job_id': job['id'], 'revision': job['revision'], 'confirm': True})
        wait(self.app)
        self.assertEqual(self.service.status(job['id'])['state'], 'complete')
        self.assertIs(self.app._summaries.get(other['id']), preserved)
        self.assertNotIn(self.p['id'], self.app._summaries)

    def test_catalog_reset_backups_preserves_media_and_refreshes_without_stale_scan(self):
        target = self.local()
        self.p['preferred'] = 1080
        self.app.catalog['excluded_ids'] = [self.p['id']]
        self.app.save_catalog()
        original = target.read_bytes()
        manifest = (self.app.output / 'hi10-manifest.json').read_bytes()
        job = self.app.action('/api/library/catalog/reset', {'confirm': 'REMOVE PROJECTS'})
        wait(self.app)
        result = self.service.status(job['id'])
        self.assertEqual(result['state'], 'complete')
        self.assertTrue(result['automatic_work_held'])
        self.assertEqual(self.app.catalog['projects'], [])
        self.assertTrue((self.app.config / 'library-backups' / result['backup_id'] / 'library.json').exists())
        self.assertEqual(target.read_bytes(), original)
        self.assertEqual((self.app.output / 'hi10-manifest.json').read_bytes(), manifest)
        with patch.dict(os.environ, {'HI10_RECONCILIATION': '1'}):
            restored = Application(self.app.config, self.app.output, password='test-password')
        self.assertEqual(restored.catalog['projects'], [])
        save_json(restored.state_path, {'cookies': [], 'origins': []})
        listing = f'<div id="urlContainer"><a href="{URL}">Fresh title</a></div>'
        with patch.object(restored, 'verify', return_value=listing), patch('hi10_downloader.web.load_project_list', return_value=listing):
            restored.refresh()
        project = restored.load_project(restored.catalog['projects'][0])
        self.assertFalse(project['scanned'])
        self.assertEqual(project['variants'], [])
        self.assertEqual(project['title'], 'Fresh title')
        self.assertEqual(project['folder'], self.p['folder'])
        self.assertEqual(project['preferred'], 1080)
        self.assertEqual(restored.catalog['excluded_ids'], [self.p['id']])

    def test_catalog_reset_requires_confirmation_and_successful_backup(self):
        self.app.save_catalog()
        with self.assertRaises(ValueError):
            self.app.action('/api/library/catalog/reset', {'confirm': True})
        with patch.object(self.service, 'backup', side_effect=OSError('No space')):
            job = self.app.action('/api/library/catalog/reset', {'confirm': 'REMOVE PROJECTS'})
            wait(self.app)
        self.assertEqual(self.service.status(job['id'])['state'], 'failed')
        self.assertEqual(len(self.app.catalog['projects']), 1)
        self.assertEqual(len(json.loads(self.app.catalog_path.read_text())['projects']), 1)

    def test_catalog_reset_refuses_running_downloads(self):
        self.app.download_job['running'] = True
        try:
            with self.assertRaises(ValueError):
                self.app.action('/api/library/catalog/reset', {'confirm': 'REMOVE PROJECTS'})
        finally:
            self.app.download_job['running'] = False

    def test_catalog_reset_recovers_committed_marker_and_retains_backup(self):
        self.app.save_catalog()
        job = self.app.action('/api/library/catalog/reset', {'confirm': 'REMOVE PROJECTS'})
        wait(self.app)
        saved = self.service.inventory.job(job['id'])
        backup = saved['backup_id']
        saved['state'] = 'applying'
        self.service.inventory.save_job(saved)
        with patch.dict(os.environ, {'HI10_RECONCILIATION': '1'}):
            restored = Application(self.app.config, self.app.output, password='test-password')
        recovered = restored.reconciliation.status(job['id'])
        self.assertEqual(recovered['state'], 'complete')
        self.assertEqual(recovered['backup_id'], backup)
        self.assertEqual(restored.catalog['projects'], [])
        saved['state'] = 'interrupted'
        self.service.inventory.save_job(saved)
        with self.assertRaisesRegex(ValueError, 'Remove Projects again'):
            self.service.resume({'job_id': job['id']})

    def test_storage_measurement_stop_sets_cancellation_via_public_action(self):
        self.app.job.update(kind='storage', running=True)
        try:
            self.app.action('/api/stop', {'target': 'scan'})
            self.assertTrue(self.app.cancel.is_set())
        finally:
            self.app.job['running'] = False

    def test_selected_catalog_removal_preserves_other_projects_media_and_queue(self):
        target = self.local()
        other = parse_project(PAGE.replace('Test project', 'Keep project'), URL + '-keep')
        other.update(id=ident(other['url']), scanned=True, choices={})
        self.app.catalog['projects'].append(other)
        self.app.save_catalog()
        self.app.queue([self.p['id']])
        queue_before = json.dumps(self.app.items, sort_keys=True)
        other_path = self.app.project_dir / (other['id'] + '.json')
        other_before = other_path.read_bytes()
        media_before = target.read_bytes()
        job = self.app.action('/api/library/catalog/reset', {'confirm': 'REMOVE PROJECTS', 'ids': [self.p['id']]})
        wait(self.app)
        result = self.service.status(job['id'])
        self.assertEqual(result['state'], 'complete')
        self.assertEqual([p['id'] for p in self.app.catalog['projects']], [other['id']])
        self.assertEqual(other_path.read_bytes(), other_before)
        self.assertTrue(self.app.get_project(other['id'])['scanned'])
        self.assertEqual(target.read_bytes(), media_before)
        self.assertEqual(json.dumps(self.app.items, sort_keys=True), queue_before)
        self.assertTrue((self.app.config / 'library-backups' / result['backup_id'] / 'library.json').exists())
        self.assertTrue(result['automatic_work_held'])
        stub = json.loads((self.app.project_dir / (self.p['id'] + '.json')).read_text())
        self.assertFalse(stub['scanned'])

    def test_selected_catalog_removal_rejects_invalid_selections(self):
        for ids in ([], ['unknown'], 'all', [True]):
            with self.subTest(ids=ids), self.assertRaises(ValueError):
                self.app.action('/api/library/catalog/reset', {'confirm': 'REMOVE PROJECTS', 'ids': ids})
        self.assertEqual(len(self.app.catalog['projects']), 1)


class EquivalentSectionTests(unittest.TestCase):
    def project(self):
        html = '''<h1>Akame collection</h1>
        <h2>Akame ga Kill</h2><a href="https://fresh.invalid/(Hi10)_Akame_ga_Kill!_-_01_(BD_1080p)_(New).mkv">1080p</a>
        <h2>Akame ga Kill!!</h2><a href="https://old.invalid/(Hi10)_Akame_ga_Kill!_-_01_(BD_720p)_(Old).mkv">720p</a>
        <h2>Akame ga Kill Theater</h2><a href="https://fresh.invalid/(Hi10)_Akame_ga_Kill_Theater_-_01_(BD_1080p)_(New).mkv">1080p</a>
        <h2>Akame Ga Kill! Theater Episodes</h2><a href="https://old.invalid/(Hi10)_Akame_ga_Kill!_Theater_-_01_(BD_720p)_(Old).mkv">720p</a>'''
        p = parse_project(html, URL)
        p.update(id=ident(URL), scanned=True, choices={})
        return p

    def test_equivalent_heading_punctuation_and_episode_suffix_do_not_duplicate_quality(self):
        p = self.project()
        files = select_content(p['variants'], p['id'])
        self.assertEqual(len(files), 2)
        self.assertTrue(all(item['resolution'] == 1080 for item in files))
        for item in files:
            original = next(v for v in p['variants'] if v['url'] == item['url'])
            self.assertEqual(item['content_id'], content_id(p['id'], original))
            self.assertEqual(item['subfolder'], original['subfolder'])

    def test_explicit_content_quality_can_choose_equivalent_lower_section(self):
        p = self.project()
        high = next(v for v in p['variants'] if v['resolution'] == 1080)
        files = select_content(p['variants'], p['id'], choices={content_id(p['id'], high): 720})
        chosen = next(v for v in files if 'Theater' not in v['filename'])
        self.assertEqual(chosen['resolution'], 720)

    def test_distinct_collection_and_edition_headings_remain_distinct(self):
        html = '<h1>Collection</h1>' + ''.join(f'<h2>{title}</h2><a href="https://fixture.invalid/{number}/Show_-_01_(1080p).mkv">1080p</a>' for number,title in enumerate(['Collection A','Collection B','Show English','Show Japanese']))
        p = parse_project(html, URL)
        self.assertEqual(len(select_content(p['variants'], ident(URL))), 4)

    def test_equivalent_group_details_and_file_choice_keep_stable_completion_ids(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {'HI10_RECONCILIATION': '1'}):
            root = Path(directory)
            app = Application(root / 'config', root / 'downloads', password='test-password')
            p = self.project()
            app.catalog['projects'] = [p]
            detail = app.details(p['id'])
            self.assertEqual(len(detail['files']), 2)
            self.assertTrue(all(set(row['qualities']) == {720, 1080} for row in detail['files']))
            key = detail['files'][0]['key']
            app.action('/api/project/settings', {'id': p['id'], 'choices': {key: 720}})
            item = next(v for v in app.selected(app.get_project(p['id'])) if 'Theater' not in v['filename'])
            self.assertEqual(item['resolution'], 720)
            self.assertTrue(item['selection_quality_explicit'])
            app.shutdown.set()

    def test_conflicting_equivalent_section_preferences_require_review(self):
        from hi10_downloader.content_identity import selection_issue
        p = self.project()
        p['section_qualities'] = {v['section_id']:v['resolution'] for v in p['variants']}
        self.assertIn('conflicting quality choices', selection_issue(p))

    def test_old_lower_quality_queue_is_superseded_without_changing_its_history(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {'HI10_RECONCILIATION': '1'}):
            root = Path(directory)
            app = Application(root / 'config', root / 'downloads', password='test-password')
            p = self.project()
            all_variants = p['variants']
            p['variants'] = [v for v in all_variants if v['resolution'] == 720]
            app.catalog['projects'] = [p]
            app.queue([p['id']])
            old = [(row['id'],row['filename'],row['file']['url']) for row in app.items]
            p['variants'] = all_variants
            app.touch_library()
            self.assertEqual(app.pending_count(), 0)
            self.assertEqual([(row['id'],row['filename'],row['file']['url']) for row in app.items], old)
            app.shutdown.set()

    def test_creditless_special_separator_variants_group_without_merging_regular_episodes(self):
        names = [
            '(Hi10)_Akame_ga_Kill!_-_01_(BD_1080p)_(New).mkv',
            '(Hi10)_Akame_ga_Kill!_-_NCED02_(BD_1080p)_(New).mkv',
            '(Hi10)_Akame_ga_Kill!_-_NCED_-_02_(BD_720p)_(Old).mkv',
            '(Hi10)_Akame_ga_Kill!_-_NCED_-0_2_(BD_720p)_(Old).mkv',
            '(Hi10)_Akame_ga_Kill!_-_NCOP02_(BD_1080p)_(New).mkv',
            '(Hi10)_Akame_ga_Kill!_-_NCOP_-_02_(BD_720p)_(Old).mkv',
        ]
        p = parse_project('<h1>Show</h1>' + ''.join(f'<a href="https://fixture.invalid/{name}">Download</a>' for name in names), URL)
        files = select_content(p['variants'], ident(URL))
        self.assertEqual(len(files), 3)
        self.assertTrue(all(v['resolution'] == 1080 for v in files))
        for item in files:
            self.assertEqual(item['content_id'], content_id(ident(URL), item))

    def test_disabled_section_quality_preferences_do_not_block_enabled_selection(self):
        from hi10_downloader.content_identity import selection_issue
        p = self.project()
        p['selected_sections'] = [v['section_id'] for v in p['variants'] if v['resolution'] == 1080]
        p['section_qualities'] = {v['section_id']: v['resolution'] for v in p['variants']}
        self.assertIsNone(selection_issue(p))

    def test_equivalent_file_preference_roundtrip_720_1080_and_default(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {'HI10_RECONCILIATION': '1'}):
            root = Path(directory)
            app = Application(root/'config',root/'downloads',password='test-password')
            p = self.project()
            app.catalog['projects'] = [p]
            key = app.details(p['id'])['files'][0]['key']
            for quality in (720,1080,0):
                app.action('/api/project/settings', {'id':p['id'],'choices':{key:quality}})
                detail=app.details(p['id'])
                row=next(row for row in detail['files'] if 'Theater' not in row['filename'])
                self.assertEqual(row['key'],key)
                self.assertEqual(detail['choices'].get(key,0),quality)
                from hi10_downloader.content_identity import selection_issue
                self.assertIsNone(selection_issue(app.get_project(p['id'])))
                self.assertEqual(row['selected'], quality or 1080)
            app.shutdown.set()

    def test_ambiguous_old_quality_key_is_not_silently_assigned_to_one_collection(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {'HI10_RECONCILIATION': '1'}):
            root=Path(directory)
            app=Application(root/'config',root/'downloads',password='test-password')
            p=parse_project('<h1>Collection</h1><a href="https://fixture.invalid/A/01_720p.mkv">720p</a><a href="https://fixture.invalid/B/01_1080p.mkv">1080p</a>',URL)
            p.update(id=ident(URL),scanned=True,choices={})
            app.catalog['projects']=[p]
            with self.assertRaisesRegex(ValueError,'several collections'):
                app.action('/api/project/settings',{'id':p['id'],'choices':{p['variants'][0]['key']:720}})
            self.assertEqual(p['choices'],{})
            app.shutdown.set()

    def test_actual_akame_section_fixture_selects_52_existing_high_quality_releases(self):
        p=json.loads((Path(__file__).parent/'fixtures/akame_sections.json').read_text())
        files=select_content(p['variants'],p['id'])
        self.assertEqual(len(files),52)
        self.assertTrue(all(v['resolution']==1080 and v['url'].startswith('https://fresh.invalid/') for v in files))
        for item in files:
            original=next(v for v in p['variants'] if v['url']==item['url'])
            self.assertEqual(item['content_id'],content_id(p['id'],original))
            self.assertEqual(item['subfolder'],original['subfolder'])
