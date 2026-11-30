import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from hi10_downloader.dashboard import Dashboard

class DashboardTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.output = self.root / 'downloads'
        self.output.mkdir()
        self.dashboard = Dashboard(self.root, self.output)

    def tearDown(self):
        self.temp.cleanup()

    def test_real_observations_are_hourly_persisted_and_never_count_excluded_ready(self):
        projects = [{'count':1, 'remaining':0}, {'count':2, 'remaining':2, 'excluded':True}, {'count':3, 'remaining':3}]
        with patch('hi10_downloader.dashboard.time.time', return_value=360000):
            self.dashboard.observe(projects)
        self.assertEqual(self.dashboard.history, [{'at':360000, 'projects':3, 'downloaded':1, 'ready_projects':1, 'ready_files':3}])
        self.assertEqual(Dashboard(self.root, self.output).history, self.dashboard.history)
        for hour in range(2200):
            with patch('hi10_downloader.dashboard.time.time', return_value=360000 + hour * 3600), patch('hi10_downloader.dashboard.save_json'):
                self.dashboard.observe(projects)
        self.assertLessEqual(len(self.dashboard.history), 2160)

    def test_storage_does_not_read_video_contents_or_follow_links_or_double_count(self):
        target = self.output / 'episode.mkv'
        target.write_bytes(b'x' * 8192)
        os.link(target, self.output / 'hardlink.mkv')
        (self.output / 'partial.part.mkv').write_bytes(b'x' * 100)
        (self.output / 'outside.mkv').symlink_to('/etc/passwd')
        with patch('os.read', side_effect=AssertionError('Video bytes must not be read')):
            self.dashboard.measure(lambda:None, lambda n:None)
        self.assertEqual(self.dashboard.storage['files'], 1)
        self.assertEqual(self.dashboard.storage['anime_bytes'], target.stat().st_blocks * 512)
        self.assertEqual(Dashboard(self.root, self.output).storage, self.dashboard.storage)

    def test_failed_or_cancelled_measurement_retains_previous_result(self):
        self.dashboard.measure(lambda:None, lambda n:None)
        previous = dict(self.dashboard.storage)
        with self.assertRaisesRegex(ValueError, 'cancelled'):
            self.dashboard.measure(lambda: (_ for _ in ()).throw(ValueError('cancelled')), lambda n:None)
        self.assertEqual(self.dashboard.storage, previous)

    def test_public_status_never_walks_files(self):
        with patch('os.scandir', side_effect=AssertionError('No filesystem walk on polling')):
            self.assertIn('capacity', self.dashboard.public())
