"""Private, paged metadata inventory. Discovery never reads video contents."""
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import sqlite3
import stat
import shutil
import time
import uuid


def fingerprint(info):
    return [info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns]


@contextmanager
def open_relative(root, relative, directory=False):
    """Walk with directory descriptors so replaced symlinks cannot escape root."""
    parts = PurePosixPath(relative).parts
    if (not parts and not directory) or PurePosixPath(relative).is_absolute() or any(p in {'.', '..'} for p in parts):
        raise ValueError('Choose a safe relative path under the download folder.')
    descriptor = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        for index, part in enumerate(parts):
            flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
            if index < len(parts) - 1 or directory:
                flags |= os.O_DIRECTORY
            child = os.open(part, flags, dir_fd=descriptor)
            os.close(descriptor)
            descriptor = child
        info = os.fstat(descriptor)
        if not directory and not stat.S_ISREG(info.st_mode):
            raise ValueError('Only regular files can be inventoried.')
        yield descriptor, info
    finally:
        os.close(descriptor)


class Inventory:
    def __init__(self, config, root):
        self.path = Path(config) / 'library-index.sqlite3'
        self.root = Path(root).absolute()
        with self.connect() as db:
            version = db.execute('PRAGMA user_version').fetchone()[0]
            if version not in {0, 1}:
                raise ValueError('Unsupported library inventory version. Restore a compatible backup.')
            db.executescript('''
                CREATE TABLE IF NOT EXISTS files (
                    path TEXT PRIMARY KEY, basename TEXT NOT NULL, fingerprint TEXT NOT NULL,
                    size INTEGER NOT NULL, partial INTEGER NOT NULL, generation TEXT NOT NULL,
                    identity TEXT NOT NULL);
                CREATE INDEX IF NOT EXISTS file_basename ON files(basename);
                CREATE INDEX IF NOT EXISTS file_identity ON files(identity);
                CREATE INDEX IF NOT EXISTS file_generation ON files(generation,path);
                CREATE TABLE IF NOT EXISTS jobs (id TEXT PRIMARY KEY, data TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS proposals (
                    job TEXT NOT NULL, id TEXT NOT NULL, outcome TEXT NOT NULL,
                    search TEXT NOT NULL, data TEXT NOT NULL, local_path TEXT, PRIMARY KEY(job,id));
                CREATE TABLE IF NOT EXISTS associations (
                    content TEXT NOT NULL, path TEXT NOT NULL, data TEXT NOT NULL,
                    operation TEXT NOT NULL, PRIMARY KEY(content,operation));
                CREATE INDEX IF NOT EXISTS proposal_path ON proposals(job,local_path);
                CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, data TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS verifications (
                    path TEXT NOT NULL, fingerprint TEXT NOT NULL, data TEXT NOT NULL,
                    PRIMARY KEY(path,fingerprint));
                CREATE TABLE IF NOT EXISTS directories (
                    generation TEXT NOT NULL, path TEXT NOT NULL, fingerprint TEXT NOT NULL,
                    PRIMARY KEY(generation,path));
                PRAGMA user_version=1;
            ''')
        os.chmod(self.path, 0o600)

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.path, timeout=5)
        db.row_factory = sqlite3.Row
        db.execute('PRAGMA foreign_keys=ON')
        db.execute('PRAGMA synchronous=FULL')
        try:
            with db:
                yield db
        finally:
            db.close()

    def setting(self, key, default=None):
        with self.connect() as db:
            row = db.execute('SELECT data FROM settings WHERE key=?', (key,)).fetchone()
        return json.loads(row[0]) if row else default

    def set_setting(self, key, value):
        with self.connect() as db:
            db.execute('INSERT OR REPLACE INTO settings VALUES (?,?)', (key, json.dumps(value)))

    def save_job(self, job):
        with self.connect() as db:
            db.execute('INSERT OR REPLACE INTO jobs VALUES (?,?)', (job['id'], json.dumps(job)))

    def job(self, job_id=None):
        with self.connect() as db:
            row = db.execute('SELECT data FROM jobs WHERE id=?', (job_id,)).fetchone() if job_id else db.execute('SELECT data FROM jobs ORDER BY rowid DESC LIMIT 1').fetchone()
        if job_id and not row:
            raise ValueError('Unknown reconciliation job.')
        return json.loads(row[0]) if row else None

    def confirm_root(self, reconfirm=False):
        marker = self.root / '.hi10-library-root.json'
        expected = self.setting('root')
        info = self.root.stat()
        if expected:
            if not marker.is_file() or marker.is_symlink():
                raise ValueError('Download root marker is missing. Check the mount before continuing.')
            with open_relative(self.root, marker.name) as (fd, _):
                actual = json.loads(os.read(fd, 2048))
            if actual.get('id') != expected['id']:
                raise ValueError('The download mount changed. Restore the original mount before reconciliation.')
            if expected['device'] != info.st_dev or expected['inode'] != info.st_ino:
                if not reconfirm:
                    raise ValueError('The mount identity changed. Confirm the original download mount and run discovery again.')
                expected = dict(expected, device=info.st_dev, inode=info.st_ino)
                self.set_setting('root', expected)
            return expected
        # Confirmation of the existing /downloads mapping is required by the start API.
        root = {'id': uuid.uuid4().hex, 'device': info.st_dev, 'inode': info.st_ino}
        if marker.exists() or marker.is_symlink():
            with open_relative(self.root, marker.name) as (fd, _):
                old = json.loads(os.read(fd, 2048))
            if not isinstance(old.get('id'), str):
                raise ValueError('Invalid download root marker.')
            root['id'] = old['id']
        else:
            fd = os.open(marker, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
            with os.fdopen(fd, 'w') as stream:
                json.dump({'id': root['id']}, stream)
                stream.flush()
                os.fsync(stream.fileno())
        self.set_setting('root', root)
        return root

    def discover(self, generation, cancel, progress, subtree=''):
        self.confirm_root(reconfirm=True)
        count, batch, last = 0, [], time.monotonic()
        directories = 0
        if subtree:
            with open_relative(self.root, subtree, directory=True):
                pass
        pending = [subtree]
        while pending:
            cancel()
            directory = pending.pop()
            directories += 1
            if directories > 100000:
                raise ValueError('Directory inventory limit reached. Choose a smaller subtree.')
            try:
                with open_relative(self.root, directory, directory=True) as (folder_fd, before):
                    with os.scandir(folder_fd) as entries:
                      for entry in entries:
                        cancel()
                        relative = str(PurePosixPath(directory) / entry.name)
                        if entry.is_symlink():
                            continue
                        if entry.is_dir(follow_symlinks=False):
                            if len(pending) >= 10000:
                                raise ValueError('Too many directories awaiting discovery. Choose a smaller subtree.')
                            pending.append(relative)
                            continue
                        name = entry.name
                        if not name.lower().endswith(('.mkv', '.mkv.part', '.mkv.partial', '.mkv.tmp')):
                            continue
                        fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=folder_fd)
                        try:
                            info = os.fstat(fd)
                            if not stat.S_ISREG(info.st_mode):
                                raise ValueError('Only regular files may be inventoried.')
                        finally:
                            os.close(fd)
                        partial = not name.lower().endswith('.mkv') or name.lower().endswith(('.part.mkv', '.partial.mkv', '.tmp.mkv')) or info.st_size == 0
                        from .content_identity import describe
                        identity = json.dumps(describe({'filename': name}), sort_keys=True)
                        batch.append((relative, name, json.dumps(fingerprint(info)), info.st_size, int(partial), generation, identity))
                        count += 1
                        if count > 1_000_000:
                            raise ValueError('Inventory limit reached. Choose a smaller subtree.')
                        if len(batch) >= 250:
                            self._batch(batch)
                            batch.clear()
                        if time.monotonic() - last >= 2:
                            progress(count)
                            last = time.monotonic()
                    if fingerprint(before) != fingerprint(os.fstat(folder_fd)):
                        raise ValueError('A download directory changed during discovery. Stop other file writers and retry.')
                    with self.connect() as db:
                        db.execute('INSERT OR REPLACE INTO directories VALUES (?,?,?)', (generation, directory, json.dumps(fingerprint(before))))
            except OSError as error:
                raise ValueError('A download directory or file is unreadable or changed. Inventory is incomplete.') from error
        self._batch(batch)
        self.confirm_root()
        self.validate_directories(generation, cancel)
        progress(count)
        return count

    def validate_directories(self, generation, cancel=lambda: None):
        with self.connect() as db:
            for row in db.execute('SELECT path,fingerprint FROM directories WHERE generation=?', (generation,)):
                cancel()
                try:
                    with open_relative(self.root, row['path'], directory=True) as (_, info):
                        if fingerprint(info) != json.loads(row['fingerprint']):
                            raise ValueError('The download directory tree changed after discovery. Run discovery again.')
                except OSError as error:
                    raise ValueError('An inventoried directory became unavailable. Check the mount and retry.') from error

    def _batch(self, rows):
        if shutil.disk_usage(self.path.parent).free < 1024**3:
            raise ValueError('Keep at least 1 GiB free in appdata to continue inventory.')
        with self.connect() as db:
            db.executemany('INSERT OR REPLACE INTO files VALUES (?,?,?,?,?,?,?)', rows)

    def files(self, generation, basename=None):
        with self.connect() as db:
            if basename is None:
                cursor = db.execute('SELECT * FROM files WHERE generation=? ORDER BY path', (generation,))
            else:
                cursor = db.execute('SELECT * FROM files WHERE generation=? AND basename=?', (generation, basename))
            for row in cursor:
                yield dict(row)

    def proposal(self, job_id, row):
        self.proposals(job_id, [row])

    def proposals(self, job_id, rows):
        with self.connect() as db:
            db.executemany('INSERT OR REPLACE INTO proposals VALUES (?,?,?,?,?,?)',
                [(job_id, row['id'], row['outcome'], (row.get('project', '') + ' ' + row.get('filename', '')).casefold(), json.dumps(row), row.get('path')) for row in rows])

    def results(self, job_id, page=0, size=25, search='', outcome='all'):
        if type(page) is not int or page < 0 or size not in {10, 25, 50, 100} or len(search) > 200:
            raise ValueError('Choose a valid results page.')
        self.job(job_id)
        where, params = 'job=?', [job_id]
        if search:
            where += ' AND instr(search,?)>0'
            params.append(search.casefold())
        if outcome != 'all':
            where += ' AND outcome=?'
            params.append(outcome)
        with self.connect() as db:
            total = db.execute('SELECT count(*) FROM proposals WHERE ' + where, params).fetchone()[0]
            rows = db.execute('SELECT data FROM proposals WHERE ' + where + ' ORDER BY id LIMIT ? OFFSET ?', [*params, size, page * size])
            public = []
            for saved in rows:
                row = json.loads(saved[0])
                if row.get('evidence'):
                    row['evidence'] = {key: row['evidence'][key] for key in ('size', 'sha256') if key in row['evidence']}
                public.append(row)
            return {'rows': public, 'total': total, 'page': page, 'size': size}

    def backup(self, destination):
        with self.connect() as source:
            target = sqlite3.connect(destination)
            try:
                source.backup(target)
            finally:
                target.close()
