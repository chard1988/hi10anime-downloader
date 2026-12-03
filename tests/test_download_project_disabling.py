from copy import deepcopy
import unittest
from unittest.mock import patch
import test_runtime
from test_web import wait
from hi10_downloader.web import Application


class DisabledProjectDownloadsTests(unittest.TestCase):
    setUp = test_runtime.RuntimeTests.setUp
    tearDown = test_runtime.RuntimeTests.tearDown

    def toggle(self, ids, enabled=False):
        self.app.action('/api/downloads/projects/enabled', {'ids': ids, 'enabled': enabled})

    def test_disabled_project_retains_queue_files_and_survives_restart(self):
        self.app.queue([self.p['id']])
        self.app.items[0].update(status='failed', message='HTTP 404', bytes=123)
        self.app.save_queue()
        before = deepcopy(self.app.items)
        target = self.app.output / 'keep.mkv'
        target.write_bytes(b'keep')
        self.toggle([self.p['id']])
        self.assertEqual(self.app.items, before)
        self.assertEqual(target.read_bytes(), b'keep')
        self.assertEqual(self.app.pending_count(), 0)
        self.assertEqual(self.app.snapshot(download_filter='superseded')['download_filtered_total'], 0)
        restored = Application(self.app.config, self.app.output, password='test-password')
        self.assertEqual(restored.pending_count(), 0)
        state = restored.snapshot(grouped=True, group_pages={self.p['id']: 0})
        self.assertTrue(state['download_groups'][0]['download_disabled'])
        self.assertTrue(state['downloads'][0]['download_disabled'])
        self.assertIn('Downloads disabled', state['downloads'][0]['held_reason'])
        self.toggle([self.p['id']], enabled=True)
        self.assertEqual(self.app.pending_count(), 2)
        self.assertEqual(self.app.items, before)
        self.assertNotIn(self.p['id'], self.app.catalog.get('excluded_ids', []))

    def test_start_all_skips_disabled_failed_project_but_starts_new_project(self):
        self.app.queue([self.p['id']])
        for e in self.app.items:
            e['status'] = 'failed'
        failed = deepcopy(self.app.items)
        self.toggle([self.p['id']])
        fresh = deepcopy(self.app.items[0])
        fresh.update(id='fresh', project_id='new-project', status='queued')
        self.app.items.append(fresh)
        with patch.object(self.app, 'verify'), patch.object(self.app, 'run_downloads') as run:
            self.app.start_downloads()
            wait(self.app)
        self.assertEqual([e['id'] for e in run.call_args.args[0]], ['fresh'])
        self.assertEqual(self.app.items[:2], failed)
        for path, body in [('/api/downloads/retry', {'id': failed[0]['id']}),
                           ('/api/downloads/start-selected', {'ids': [failed[0]['id']]})]:
            with self.assertRaisesRegex(ValueError, 'No eligible'):
                self.app.action(path, body)

    def test_orphan_groups_and_all_pages_are_disabled(self):
        self.app.items = [{'id': str(i), 'project': 'Removed project', 'filename': f'{i}.mkv', 'status': 'failed'} for i in range(60)]
        group = self.app.snapshot(grouped=True)['download_groups'][0]['id']
        self.toggle([group])
        self.assertEqual(len(self.app.items), 60)
        self.assertEqual(self.app.pending_count(), 0)
        self.toggle([group], enabled=True)
        self.assertEqual(self.app.pending_count(), 60)

    def test_invalid_selection_and_active_work_do_not_change_state(self):
        self.app.queue([self.p['id']])
        for body in ({'ids': []}, {'ids': [None], 'enabled': False},
                     {'ids': [self.p['id'], 'missing'], 'enabled': False},
                     {'ids': [self.p['id']], 'enabled': 'false'}):
            with self.assertRaises(ValueError):
                self.app.action('/api/downloads/projects/enabled', body)
            self.assertEqual(self.app.catalog.get('disabled_download_projects', []), [])
        for job in (self.app.job, self.app.download_job):
            job['running'] = True
            try:
                with self.assertRaises(ValueError):
                    self.toggle([self.p['id']])
            finally:
                job['running'] = False

    def test_schedule_and_monitor_do_not_start_disabled_entries(self):
        self.app.queue([self.p['id']])
        self.toggle([self.p['id']])
        self.app.schedule['starts_at'] = 1
        with patch.object(self.app, 'start_downloads') as start:
            self.assertFalse(self.app.start_due(now=2))
            start.assert_not_called()
        self.app.connected = True
        self.app.session_status = 'connected'
        self.app.monitoring.set_projects([self.p['id']], True)
        self.app.monitoring.state['projects'][self.p['id']]['next_check'] = 9999999999
        for entry in self.app.items:
            entry['monitor_auto'] = True
        with patch.object(self.app, 'start_downloads') as start:
            self.app.monitoring.tick(now=3)
            start.assert_not_called()

    def test_new_entries_for_disabled_project_stay_disabled_and_parallel_runner_skips_them(self):
        self.app.queue([self.p['id']])
        self.toggle([self.p['id']])
        self.app.items = []
        self.app.queue([self.p['id']])
        self.assertEqual(self.app.pending_count(), 0)
        for entry in self.app.items:
            entry.update(status='failed', message='keep this failure')
        before = deepcopy(self.app.items)
        for parallel in (1, 2):
            self.app.transfer_settings['parallel_downloads'] = parallel
            with patch('hi10_downloader.web.download_one') as transfer:
                self.app.run_downloads(self.app.items)
                transfer.assert_not_called()
            self.assertEqual(self.app.items, before)
