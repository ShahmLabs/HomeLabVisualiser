import json
import sqlite3
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import Mock

from HlvWorkloads import (Coordination, MAINTENANCE_TASKS, ProductionTasks,
                          TRAINING_TASKS, WorkloadPause, held_tasks)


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
