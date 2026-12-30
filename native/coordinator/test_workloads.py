import json
import sqlite3
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock
from types import SimpleNamespace
from unittest.mock import Mock, patch

from HlvWorkloads import (Coordination, MAINTENANCE_TASKS, MediaAdmission, MediaListener, ProductionTasks,
                          TRAINING_TASKS, WorkloadPause, held_tasks)


class MediaListenerTests(unittest.TestCase):
    def test_restart_requires_receipt_and_existing_media_ticket(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            self.assertFalse(MediaAdmission.pending_releases(root))
            self.assertEqual(list(root.iterdir()), [])
            marker = root/'initial-normal.json'
            marker.write_text('{"state":"Initialized"}')
            (root/'controller.db').touch()
            self.assertFalse(MediaAdmission.pending_releases(root))
            self.assertFalse((root/'hevc.db').exists())
            for name in ('hevc', 'photoprism'):
                with closing(sqlite3.connect(root/(name+'.db'))) as db:
                    db.execute('CREATE TABLE tickets(token TEXT PRIMARY KEY, producer TEXT)')
            self.assertFalse(MediaAdmission.pending_releases(root))
            for name in ('hevc', 'photoprism'):
                with closing(sqlite3.connect(root/(name+'.db'), isolation_level=None)) as db:
                    db.execute("INSERT INTO tickets VALUES ('test', ?)", (name,))
                    self.assertTrue(MediaAdmission.pending_releases(root))
                    self.assertEqual(db.execute('SELECT count(*) FROM tickets').fetchone(), (1,))
                    db.execute('DELETE FROM tickets')
            marker.write_text('{}')
            with self.assertRaises(RuntimeError):
                MediaAdmission.pending_releases(root)

    def test_stopped_listener_rebinds_without_duplicating_a_live_pipe(self):
        first, second = Mock(failure=None), Mock(failure=None)
        create = Mock(side_effect=[first, second])
        listener = MediaListener(create)
        with patch('HlvWorkloads.time.monotonic', side_effect=[0, 2, 15]):
            self.assertTrue(listener.ensure())
            self.assertTrue(listener.ensure())
            first.failure = OSError()
            self.assertFalse(listener.ensure())
            first.thread.is_alive.return_value = False
            self.assertFalse(listener.ensure())
            first.close.assert_called_once()
            self.assertTrue(listener.ensure())
            second.start.assert_called_once()
        listener.close()
        listener.close()
        second.close.assert_called_once()
        self.assertEqual(create.call_count, 2)

    def test_bind_and_thread_failures_retry_without_leaking_handles(self):
        broken, ready = Mock(), Mock()
        broken.start.side_effect = RuntimeError()
        create = Mock(side_effect=[OSError(), broken, ready])
        listener = MediaListener(create)
        with patch('HlvWorkloads.time.monotonic', side_effect=[1, 15, 16, 30, 31]):
            self.assertFalse(listener.ensure())
            self.assertFalse(listener.ensure())
            self.assertFalse(listener.ensure())
            broken.close.assert_called_once()
            self.assertFalse(listener.ensure())
            self.assertTrue(listener.ensure())
            ready.start.assert_called_once()
        listener.close()


class MediaAdmissionTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / 'controller.db'
        self.db = sqlite3.connect(self.path, isolation_level=None)
        self.addCleanup(self.db.close)
        self.db.executescript('CREATE TABLE coordination(id INTEGER PRIMARY KEY, data TEXT);'
                              'CREATE TABLE ownership(id INTEGER); CREATE TABLE lease_intent(id INTEGER);')
        self.mode('normal')
        self.lock = Lock()
        self.photo, self.hevc = Mock(), Mock()
        self.ticket = 'b' * 32
        self.photo.enter.return_value = self.hevc.enter.return_value = self.ticket
        self.ready, self.reserved, self.ai = Mock(return_value=True), Mock(return_value=False), Mock(return_value=True)
        self.policy = MediaAdmission(self.path, {'photoprism': self.photo, 'hevc': self.hevc}, ['operator'],
                                     self.lock, self.ready, self.reserved, self.ai)

    def mode(self, mode, target=None):
        snapshots = dict.fromkeys(('kuma', 'photo', 'ollama')) if mode == 'maintenance' else {}
        self.db.execute('INSERT OR REPLACE INTO coordination VALUES (1,?)',
                        (json.dumps(dict(mode=mode, target=target, snapshots=snapshots)),))

    def enter(self, name):
        return self.policy.dispatch('operator', dict(action='worker-enter', producer=name))['admitted']

    def test_ai_disable_only_blocks_photo_and_maintenance_keeps_hevc(self):
        self.assertTrue(self.enter('photoprism'))
        self.ai.return_value = False
        self.assertFalse(self.enter('photoprism'))
        self.assertTrue(self.enter('hevc'))
        self.ai.return_value = True
        self.mode('maintenance')
        self.assertFalse(self.enter('photoprism'))
        for name in ('hevc', 'hevc-validation', 'nextcloud-hevc'):
            self.assertTrue(self.enter(name))
            self.hevc.enter.assert_called_with(name)

    def test_transition_lease_recovery_and_update_exclude_new_work(self):
        for mode, target in [('normal', 'maintenance'), ('maintenance', 'normal'), ('maintenance', 'training'),
                             ('training', None), ('unknown', None)]:
            self.mode(mode, target)
            self.assertFalse(self.enter('hevc'))
        self.mode('normal')
        for table in ('ownership', 'lease_intent'):
            self.db.execute('INSERT INTO ' + table + ' VALUES (1)')
            self.assertFalse(self.enter('hevc'))
            self.db.execute('DELETE FROM ' + table)
        self.ready.return_value = False
        self.assertFalse(self.enter('hevc'))
        self.ready.return_value = True
        self.reserved.return_value = True
        self.assertFalse(self.enter('hevc'))
        self.hevc.enter.assert_not_called()
        self.reserved.return_value = False
        self.hevc.enter.side_effect = PermissionError('gate closed')
        self.assertFalse(self.enter('hevc'))

    def test_busy_controller_defers_entry_without_blocking_release_on_the_same_pipe(self):
        # The production pipe dispatches requests serially, including releases.
        with ThreadPoolExecutor(max_workers=1) as pipe:
            with self.lock:
                entry = pipe.submit(self.enter, 'hevc')
                leave = pipe.submit(self.policy.dispatch, 'operator',
                                    dict(action='worker-leave', producer='photoprism', token=self.ticket))
                self.assertEqual(leave.result(timeout=2), {'released': True})
                self.assertFalse(entry.result())
        self.hevc.enter.assert_not_called()
        self.photo.leave.assert_called_once_with(self.ticket, 'photoprism')
        self.ready.assert_not_called()
        self.assertTrue(self.enter('hevc'))

    def test_release_needs_neither_journal_nor_admission_lock(self):
        self.db.close()
        self.path.unlink()
        self.policy.lock = Mock()
        request = dict(action='worker-leave', producer='nextcloud-hevc', token=self.ticket)
        self.assertEqual(self.policy.dispatch('operator', request), {'released': True})
        self.hevc.leave.assert_called_once_with(self.ticket, 'nextcloud-hevc')
        self.ready.assert_not_called()
        with self.assertRaises(ValueError):
            self.policy.dispatch('operator', dict(request, token='invalid'))
        self.hevc.leave.assert_called_once()

    def test_completion_retry_confirms_absence_but_never_releases_another_producer(self):
        request = dict(action='worker-confirm-release', producer='hevc', token=self.ticket)
        self.hevc.leave.side_effect = PermissionError
        self.hevc.tx.return_value = self.db
        self.db.execute('CREATE TABLE tickets(token TEXT, producer TEXT)')
        self.db.execute("INSERT INTO tickets VALUES (?, 'hevc-validation')", (self.ticket,))
        with self.assertRaises(PermissionError):
            self.policy.dispatch('other', request)
        self.hevc.leave.assert_not_called()
        with self.assertRaises(PermissionError):
            self.policy.dispatch('operator', request)
        self.assertEqual(self.db.execute('SELECT COUNT(*) FROM tickets').fetchone()[0], 1)
        self.db.execute('DELETE FROM tickets')
        with self.lock:
            self.assertEqual(self.policy.dispatch('operator', request), {'released': True})
        with self.assertRaises(PermissionError):
            self.policy.dispatch('operator', dict(request, action='worker-leave'))
        self.ready.assert_not_called()

    def test_only_authorized_media_commands_reach_the_gate(self):
        request = dict(action='worker-enter', producer='hevc')
        with self.assertRaises(PermissionError):
            self.policy.dispatch('other', request)
        with self.assertRaises(PermissionError):
            self.enter('unknown')
        for change in (dict(action='normal'), dict(action='acquire'), dict(token=self.ticket)):
            with self.assertRaises(ValueError):
                self.policy.dispatch('operator', dict(request, **change))
        self.hevc.enter.assert_not_called()


class WorkloadTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.state = Path(folder.name)
        self.flags = dict(zip(TRAINING_TASKS, (True, False, False)))
        self.jobs = ProductionTasks(TRAINING_TASKS, self.scheduler)
        self.gate = Mock()
        self.gate.snapshot.return_value = False
        self.gate.paused.return_value = True
        self.work = WorkloadPause(self.jobs, self.gate, lambda: True)

    def scheduler(self, command, **kwargs):
        self.assertTrue(kwargs['creationflags'])
        batch = json.loads(kwargs['env']['HLV_WORKLOAD_TASKS'])
        rows = {}
        for name, spec in batch.items():
            if spec['enabled'] is not None:
                self.flags[name] = spec['enabled']
            on = self.flags[name]
            rows[name] = dict(enabled=on, state='Ready' if on else 'Disabled')
        return SimpleNamespace(stdout=json.dumps(rows))

    def test_scope_and_snapshot_rejected_before_mutation(self):
        with self.assertRaises(ValueError):
            ProductionTasks(['Custom - Media - HEVC Unattended Coordinator'])
        with self.assertRaises(PermissionError):
            self.jobs.evidence(MAINTENANCE_TASKS[0])
        with self.assertRaises(ValueError):
            self.jobs.restore(dict.fromkeys(TRAINING_TASKS, 0))
        self.assertTrue(self.flags[TRAINING_TASKS[0]])

    def test_restore_retries_gate_after_tasks_and_preserves_opt_outs(self):
        before = self.work.snapshot()
        self.work.pause()
        self.gate.snapshot.return_value = True
        self.gate.restore.side_effect = [OSError(), None]
        with self.assertRaises(OSError):
            self.work.restore(before)
        self.assertEqual(self.flags, before['tasks'])
        self.work.restore(before)
        self.assertEqual(self.gate.restore.call_count, 2)
        self.assertEqual(self.jobs.snapshot(), before['tasks'])

    def test_external_enable_or_active_tickets_block_reopening(self):
        before = self.work.snapshot()
        self.work.pause()
        self.gate.paused.return_value = False
        with self.assertRaises(RuntimeError):
            self.work.restore(before)
        self.gate.paused.return_value = True
        self.flags[TRAINING_TASKS[1]] = True
        with self.assertRaises(RuntimeError):
            self.work.restore(before)
        self.gate.restore.assert_not_called()

    def test_restart_does_not_restore_worker_twice_or_lock_other_writers(self):
        path = self.state / 'controller.db'
        values = {'photo': False, 'worker': False}
        adapters = {}
        for key in values:
            def pause(name=key):
                with closing(sqlite3.connect(path, timeout=0)) as other:
                    other.execute('BEGIN IMMEDIATE')
                values[name] = True
            adapter = adapters[key] = Mock()
            adapter.pause.side_effect = pause
            adapter.paused.side_effect = adapter.snapshot.side_effect = lambda name=key: values[name]
            adapter.restore.side_effect = lambda v, name=key: values.update({name: v})
        coordinator = Coordination(path, adapters)
        try:
            coordinator.request('maintenance')
            restore = adapters['photo'].restore.side_effect
            adapters['photo'].restore.side_effect = OSError()
            with self.assertRaises(OSError):
                coordinator.request('normal')
        finally:
            coordinator.close()
        adapters['photo'].restore.side_effect = restore
        coordinator = Coordination(path, adapters)
        self.addCleanup(coordinator.close)
        coordinator.recover()
        adapters['worker'].restore.assert_called_once()
        self.assertEqual(coordinator.status()['snapshots'], {})
        self.assertEqual(coordinator.db.execute('SELECT count(*) FROM events').fetchone()[0], 2)

    def test_hold_requires_committed_mode_enabled_snapshot_and_drained_gate(self):
        with closing(sqlite3.connect(self.state / 'controller.db', isolation_level=None)) as db:
            db.execute('CREATE TABLE coordination(id, data)')
            state = dict(mode='maintenance', target=None, snapshots={'photo': {'tasks': dict(zip(MAINTENANCE_TASKS, (True, False)))}})
            db.execute('INSERT INTO coordination VALUES (1, ?)', (json.dumps(state),))
            with closing(sqlite3.connect(self.state / 'photoprism.db', isolation_level=None)) as gate:
                gate.executescript('CREATE TABLE gate(id, closed); INSERT INTO gate VALUES(1,1); CREATE TABLE tickets(token);')
                self.assertEqual(held_tasks(self.state), {MAINTENANCE_TASKS[0]: 'maintenance'})
                gate.execute('INSERT INTO tickets VALUES(1)')
                self.assertFalse(held_tasks(self.state))
                gate.execute('DELETE FROM tickets')
                gate.execute('UPDATE gate SET closed=0')
                self.assertFalse(held_tasks(self.state))
                gate.execute('UPDATE gate SET closed=1')
                db.execute('UPDATE coordination SET data=?', (json.dumps(dict(state, target='normal')),))
                self.assertFalse(held_tasks(self.state))
