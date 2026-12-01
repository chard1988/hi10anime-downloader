import unittest
from unittest.mock import patch

import httpx

import test_runtime
from test_web import PAGE


class RescanCompletedTests(unittest.TestCase):
    setUp = test_runtime.RuntimeTests.setUp
    tearDown = test_runtime.RuntimeTests.tearDown

    def finish_first_file(self):
        self.app.queue([self.p['id']])
        first = self.app.items[0]
        def respond(request):
            if str(request.url) == first['file']['url']:
                return httpx.Response(200, content=b'\x1a\x45\xdf\xa3fixture-video')
            return httpx.Response(404)
        with patch('hi10_downloader.web.make_client', return_value=httpx.Client(transport=httpx.MockTransport(respond))):
            self.app.run_downloads()
        self.assertEqual(first['status'], 'complete')
        self.assertEqual(self.app.items[1]['status'], 'failed')
        return first

    def test_rescan_after_clearing_history_only_queues_remaining_file(self):
        first = self.finish_first_file()
        self.app.items.remove(first)
        with patch.object(self.app, 'verify'), patch('hi10_downloader.web.make_client', return_value=httpx.Client()), \
                patch('hi10_downloader.web.fetch_page', return_value=PAGE), patch.object(self.app.cancel, 'wait', return_value=False):
            self.app.scan_projects([self.p['id']])
        result = self.app.queue([self.p['id']])
        self.assertEqual(result['added'], 0)
        self.assertEqual(len(self.app.items), 1)
        self.assertEqual(self.app.items[0]['status'], 'queued')

    def test_rescan_title_change_preserves_download_folder(self):
        self.finish_first_file()
        folder = self.p['folder']
        with patch.object(self.app, 'verify'), patch('hi10_downloader.web.make_client', return_value=httpx.Client()), \
                patch('hi10_downloader.web.fetch_page', return_value=PAGE.replace('Test project', 'Renamed project')), \
                patch.object(self.app.cancel, 'wait', return_value=False):
            self.app.scan_projects([self.p['id']])
        self.assertEqual(self.p['folder'], folder)
        self.app.items = [entry for entry in self.app.items if entry['status'] != 'complete']
        self.assertEqual(self.app.queue([self.p['id']])['added'], 0)

    def test_all_completed_is_a_noop_after_history_is_cleared(self):
        self.app.queue([self.p['id']])
        with patch('hi10_downloader.web.make_client', return_value=httpx.Client(transport=httpx.MockTransport(
                lambda request: httpx.Response(200, content=b'\x1a\x45\xdf\xa3fixture-video')))):
            self.app.run_downloads()
        self.assertTrue(all(entry['status'] == 'complete' for entry in self.app.items))
        self.app.items.clear()
        self.assertEqual(self.app.queue([self.p['id']]), {'added': 0, 'pending': 0})

    def test_missing_completed_file_can_be_queued_again(self):
        first = self.finish_first_file()
        (self.app.output / first['folder'] / first['filename']).unlink()
        self.app.items.remove(first)
        self.assertEqual(self.app.queue([self.p['id']])['added'], 1)

    def test_changed_mirror_does_not_erase_completed_status_after_rescan(self):
        first = self.finish_first_file()
        self.app.items.remove(first)
        changed_page = PAGE.replace('https://mirror.test/', 'https://replacement.test/')
        with patch.object(self.app, 'verify'), patch('hi10_downloader.web.make_client', return_value=httpx.Client()), \
                patch('hi10_downloader.web.fetch_page', return_value=changed_page), \
                patch.object(self.app.cancel, 'wait', return_value=False):
            self.app.scan_projects([self.p['id']])
        summary = self.app.summary_for(self.p)
        self.assertEqual(summary['complete'], 1)
        self.assertEqual(summary['remaining'], 1)
        self.assertEqual(self.app.queue([self.p['id']])['added'], 0)

    def test_existing_queue_verifies_local_file_when_mirror_changes(self):
        first = self.finish_first_file()
        first['file'] = dict(first['file'], url='https://replacement.test/01_1080p.mkv')
        first['status'] = 'failed'
        self.app.items = [first]
        with patch('hi10_downloader.web.make_client', return_value=httpx.Client(transport=httpx.MockTransport(
                lambda request: self.fail('Verified local file must not use a mirror')))):
            self.app.run_downloads()
        self.assertEqual(first['status'], 'complete')
        self.assertEqual(first['message'], 'Verified existing file')

    def test_changed_file_is_not_accepted_after_mirror_changes(self):
        first = self.finish_first_file()
        first['file'] = dict(first['file'], url='https://replacement.test/01_1080p.mkv')
        first['status'] = 'failed'
        self.app.items = [first]
        target = self.app.output / first['folder'] / first['filename']
        target.write_bytes(b'x' * target.stat().st_size)
        with patch('hi10_downloader.web.make_client', return_value=httpx.Client(transport=httpx.MockTransport(
                lambda request: self.fail('Changed local file must not be overwritten')))):
            self.app.run_downloads()
        self.assertEqual(first['status'], 'failed')
        self.assertIn('untracked or changed', first['message'])

    def test_successful_rescan_refreshes_failed_queue_urls_without_requeue(self):
        first = self.finish_first_file()
        failed = self.app.items[1]
        failed.update(bytes=123, message='Old failure')
        original_id = failed['id']
        original_name = failed['filename']
        changed_page = PAGE.replace('https://mirror.test/', 'https://replacement.test/')
        with patch.object(self.app, 'verify'), patch('hi10_downloader.web.make_client', return_value=httpx.Client()), \
                patch('hi10_downloader.web.fetch_page', return_value=changed_page), patch.object(self.app.cancel, 'wait', return_value=False):
            self.app.scan_projects([self.p['id']])
        self.assertTrue(failed['file']['url'].startswith('https://replacement.test/'))
        self.assertTrue(first['file']['url'].startswith('https://mirror.test/'))
        self.assertEqual((failed['id'], failed['filename'], failed['status'], failed['bytes'], failed['message']),
                         (original_id, original_name, 'failed', 123, 'Old failure'))
        self.assertEqual(len(self.app.items), 2)

    def test_url_refresh_preserves_manual_links_and_active_transfers(self):
        self.app.queue([self.p['id']])
        a, b = self.app.items
        a['url_override'] = 'https://manual.invalid/file.mkv'
        a['file'] = dict(a['file'], url=a['url_override'])
        b['status'] = 'downloading'
        old_b = b['file']['url']
        for variant in self.p['variants']:
            variant['url'] = variant['url'].replace('mirror.test', 'replacement.test')
        self.assertEqual(self.app.refresh_queued_links(self.p), 0)
        self.assertEqual(a['file']['url'], a['url_override'])
        self.assertEqual(b['file']['url'], old_b)

    def test_old_queue_refreshes_from_cached_scan_before_network_transfer(self):
        self.app.queue([self.p['id']])
        for variant in self.p['variants']:
            variant['url'] = variant['url'].replace('mirror.test', 'replacement.test')
        seen = []
        def respond(request):
            seen.append(request.url.host)
            return httpx.Response(200, content=b'\x1a\x45\xdf\xa3fixture-video')
        with patch('hi10_downloader.web.make_client', return_value=httpx.Client(transport=httpx.MockTransport(respond))):
            self.app.run_downloads()
        self.assertTrue(seen)
        self.assertEqual(set(seen), {'replacement.test'})
