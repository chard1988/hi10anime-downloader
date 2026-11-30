"""Disposable metadata-only reconciliation benchmark; never touches a real library."""
import argparse
import os
from pathlib import Path
import resource
import statistics
import tempfile
import time

from hi10_downloader.web import Application


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--files', type=int, default=100000)
    args = parser.parse_args()
    if not 1 <= args.files <= 100000:
        parser.error('Choose 1 to 100000 disposable files.')
    with tempfile.TemporaryDirectory(prefix='hi10-inventory-benchmark-') as temporary:
        root = Path(temporary)
        output = root / 'downloads'
        output.mkdir()
        for number in range(args.files):
            directory = output / str(number // 1000)
            if number % 1000 == 0:
                directory.mkdir()
            (directory / f'Synthetic_-_{number:06d}_(1080p).mkv').touch()
        os.environ['HI10_RECONCILIATION'] = '1'
        app = Application(root / 'config', output, password='benchmark-only')
        baseline = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        started = time.monotonic()
        job = app.action('/api/library/reconcile/start', {'confirm_root': True})
        latencies = []
        try:
            while app.job['running']:
                now = time.monotonic()
                app.reconciliation.status(job['id'])
                latencies.append(time.monotonic() - now)
                time.sleep(.05)
            final = app.reconciliation.status(job['id'])
            extra = max(0, resource.getrusage(resource.RUSAGE_SELF).ru_maxrss - baseline) / 1024
            p95 = sorted(latencies)[min(len(latencies) - 1, int(len(latencies) * .95))] * 1000 if latencies else 0
            print({'files': args.files, 'state': final['state'], 'discovered': final['discovered'],
                   'elapsed_seconds': round(time.monotonic() - started, 2), 'extra_peak_rss_mib': round(extra, 2),
                   'status_operation_p95_ms': round(p95, 2), 'bytes_hashed': final['bytes_read']}, flush=True)
            if final['state'] != 'awaiting_review' or final['discovered'] != args.files or extra >= 256 or p95 >= 500:
                raise SystemExit('Reconciliation benchmark gate failed.')
        finally:
            app.cancel.set()
            app.shutdown.set()
            for worker in app.workers:
                worker.join(timeout=10)


if __name__ == '__main__':
    main()
