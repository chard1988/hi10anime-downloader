"""Bounded observations and explicit metadata-only storage measurements."""
import os
from pathlib import Path
import shutil
import stat
from threading import RLock
import time

from .storage import load_json, save_json
from .inventory import open_relative


class Dashboard:
    def __init__(self, config, output):
        self.output = Path(output)
        self.path = Path(config) / 'dashboard-history.json'
        self.storage_path = Path(config) / 'storage-summary.json'
        self.lock = RLock()
        self.history = []
        self.storage = None
        self.history_error = None
        try:
            if self.path.exists():
                data = load_json(self.path)
                fields = ('at', 'projects', 'downloaded', 'ready_projects', 'ready_files')
                if not isinstance(data, list) or len(data) > 2160 or any(not isinstance(row, dict) or any(type(row.get(key)) is not int or row[key] < 0 for key in fields) for row in data):
                    raise ValueError('Invalid chart history')
                self.history = data
            if self.storage_path.exists():
                data = load_json(self.storage_path)
                if isinstance(data, dict) and all(type(data.get(k)) is int and data[k] >= 0 for k in ('anime_bytes', 'files', 'measured_at')):
                    self.storage = data
        except (ValueError, OSError):
            self.history_error = 'Saved dashboard measurements could not be restored.'
        self._capacity = None
        self._capacity_at = 0
        self._observed_at = 0

    def observe(self, projects):
        now = int(time.time())
        point = {'at': now // 3600 * 3600, 'projects': len(projects),
                 'downloaded': sum(bool(p.get('count')) and p.get('remaining') == 0 and not p.get('needs_verification') and not p.get('error') for p in projects),
                 'ready_projects': sum(not p.get('excluded') and (p.get('eligible_missing', p.get('remaining')) or 0) > 0 for p in projects),
                 'ready_files': sum((p.get('eligible_missing', p.get('remaining')) or 0) for p in projects if not p.get('excluded'))}
        with self.lock:
            if self.history and self.history[-1] == point:
                return
            if now - self._observed_at < 60 and self.history and self.history[-1]['at'] == point['at']:
                return
            history = [row for row in self.history if now - 90 * 86400 <= row['at'] < point['at']]
            history.append(point)
            try:
                save_json(self.path, history[-2160:])
            except OSError:
                self.history_error = 'Chart history could not be saved. Check appdata permissions and free space.'
                return
            self.history, self._observed_at = history[-2160:], now
            self.history_error = None

    def public(self):
        with self.lock:
            if self._capacity is None or time.monotonic() - self._capacity_at >= 30:
                try:
                    usage = shutil.disk_usage(self.output)
                    self._capacity = {'total': usage.total, 'used': usage.used, 'free': usage.free}
                except OSError:
                    self._capacity = {'error': 'Download filesystem capacity is unavailable.'}
                self._capacity_at = time.monotonic()
            return {'history': list(self.history), 'history_error': self.history_error,
                    'storage': dict(self.storage) if self.storage else None, 'capacity': dict(self._capacity)}

    def measure(self, cancel, progress):
        root = self.output.stat()
        seen, directories, pending = set(), 0, ['']
        total, files = 0, 0
        while pending:
            cancel()
            relative = pending.pop()
            directories += 1
            if directories > 100000 or len(pending) > 10000:
                raise ValueError('Storage measurement directory limit reached. Previous result retained.')
            with open_relative(self.output, relative, directory=True) as (fd, _):
                with os.scandir(fd) as entries:
                    for entry in entries:
                        cancel()
                        if entry.is_symlink():
                            continue
                        path = str(Path(relative) / entry.name)
                        info = entry.stat(follow_symlinks=False)
                        if stat.S_ISDIR(info.st_mode):
                            pending.append(path)
                            if len(pending) > 10000:
                                raise ValueError('Storage measurement directory limit reached. Previous result retained.')
                        elif stat.S_ISREG(info.st_mode) and entry.name.lower().endswith('.mkv') and not entry.name.lower().endswith(('.part.mkv', '.partial.mkv', '.tmp.mkv')):
                            identity = (info.st_dev, info.st_ino)
                            if identity in seen:
                                continue
                            seen.add(identity)
                            files += 1
                            if files > 1000000:
                                raise ValueError('Storage measurement file limit reached. Previous result retained.')
                            total += info.st_blocks * 512
                            if files % 250 == 0:
                                progress(files)
        after = self.output.stat()
        if (root.st_dev, root.st_ino) != (after.st_dev, after.st_ino):
            raise ValueError('Download mount changed during storage measurement. Previous result retained.')
        result = {'anime_bytes': total, 'files': files, 'measured_at': int(time.time())}
        with self.lock:
            save_json(self.storage_path, result)
            self.storage = result
            self._capacity_at = 0
        progress(files)
