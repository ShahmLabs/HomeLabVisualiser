import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import MagicMock, patch

import GpuPolicy as policy


class ReservationTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        state = Path(directory.name)
        self.enterContext(patch.multiple(policy, STATE=state, SAMPLE=state/'sample', RECEIPT=state/'receipt'))
        self.adapter = a = MagicMock()
        a.API().CreateFileW.return_value = 1
        self.lease = {'Training lease':'None recorded', 'WhisperSubs':'Open | 0 ticket(s)',
                      'Native residency':dict(profile='large',state='loaded')}
        self.storage = dict(fenced=False, gateway=dict(admitting=True,active=0),gates={})
        a.controller.side_effect = lambda pipe, action: {
            'status':dict(mode='normal',ready=True,fault=False,target=None),
            'native-storage-status':self.storage, 'telemetry':self.lease
        }[action]
        a.gaming.return_value = False
        a.gpu_free.return_value = 4096
        a.free_ram.return_value = 8192
        a.worker.return_value = dict(Id='owner',State=dict(Running=False,Status='exited',ExitCode=0,OOMKilled=False))
        self.boundary = a.Boundary.return_value
        self.boundary.active.return_value = False
        self.boundary.paused.return_value = True
        policy.RECEIPT.write_text(json.dumps({'worker':'owner'}))

    def test_hold_survives_bad_observation_then_resumes_when_idle(self):
        policy.SAMPLE.write_text('{')
        policy.run(self.adapter)
        self.boundary.pause.assert_called_once()
        self.adapter.restore.assert_not_called()
        self.assertEqual(self.adapter.publish.call_args.args[1],'Whisper paused')
        self.lease['Native residency'].update(profile='normal',state='unloaded')
        self.adapter.gaming.return_value = True
        policy.run(self.adapter)
        self.adapter.restore.assert_not_called()
        self.adapter.gaming.return_value = False
        policy.run(self.adapter)
        self.adapter.restore.assert_called_once_with('owner',self.boundary)

    def test_do_not_interrupt_an_active_ticket(self):
        self.adapter.worker.return_value['State']['Running'] = True
        self.boundary.active.return_value = True
        policy.run(self.adapter)
        self.adapter.stop_worker.assert_not_called()
        self.assertEqual(self.adapter.publish.call_args.args[1],'Draining whisper')
        self.boundary.active.return_value = False
        policy.run(self.adapter)
        self.adapter.stop_worker.assert_called_once()

    def test_reject_abnormal_exit_and_foreign_owner(self):
        for status in ({'ExitCode':1},{'ExitCode':0,'OOMKilled':True}):
            self.adapter.worker.return_value['State'].update(status)
            with self.assertRaisesRegex(RuntimeError,'cleanly'):
                policy.run(self.adapter)
        self.adapter.worker.return_value['Id'] = 'replacement'
        with self.assertRaisesRegex(RuntimeError,'owner changed'):
            policy.run(self.adapter)
        self.adapter.stop_worker.assert_not_called()
        self.adapter.restore.assert_not_called()
        self.assertEqual(self.adapter.API().CloseHandle.call_count,3)

    def test_competing_work_blocks_policy(self):
        self.adapter.API().CreateFileW.return_value = None
        policy.run(self.adapter)
        self.adapter.controller.assert_not_called()
        self.adapter.API().CreateFileW.return_value = 1
        self.storage['fenced'] = True
        policy.run(self.adapter)
        self.storage['fenced'] = False
        self.lease['Training lease'] = 'active'
        policy.run(self.adapter)
        self.adapter.worker.assert_not_called()
        self.adapter.publish.assert_not_called()
