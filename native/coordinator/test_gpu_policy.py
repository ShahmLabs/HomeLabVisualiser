import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import MagicMock, call, patch

import GpuPolicy as policy


class ReservationTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        state = Path(directory.name)
        self.enterContext(patch.object(policy, 'coding_request', return_value=False))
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
        self.boundary.restore.assert_not_called()
        self.assertEqual(self.adapter.publish.call_args.args[1],'Whisper paused')
        self.lease['Native residency'].update(profile='normal',state='unloaded')
        self.adapter.gaming.return_value = True
        policy.run(self.adapter)
        self.boundary.restore.assert_not_called()
        self.adapter.gaming.return_value = False
        policy.run(self.adapter)
        self.adapter.docker.assert_called_once_with('start', 'owner')
        self.adapter.healthy.assert_called_once_with('owner')
        self.boundary.restore.assert_called_once_with(False)
        self.assertFalse(policy.RECEIPT.exists())

    def test_do_not_interrupt_an_active_ticket(self):
        state = self.running_worker()
        self.adapter.docker.side_effect = lambda *args: state.update(Running=False, Status='exited')
        self.boundary.active.return_value = True
        policy.run(self.adapter)
        self.adapter.docker.assert_not_called()
        self.assertEqual(self.adapter.publish.call_args.args[1],'Draining whisper')
        self.boundary.active.return_value = False
        policy.run(self.adapter)
        self.adapter.docker.assert_called_once_with('stop','--timeout','25','owner')
        self.adapter.save_receipt.assert_called_once()

    def test_reject_abnormal_exit_and_foreign_owner(self):
        for status in ({'ExitCode':1},{'ExitCode':0,'OOMKilled':True}):
            self.adapter.worker.return_value['State'].update(status)
            with self.assertRaisesRegex(RuntimeError,'cleanly'):
                policy.run(self.adapter)
        self.adapter.worker.return_value['Id'] = 'replacement'
        with self.assertRaisesRegex(RuntimeError,'owner changed'):
            policy.run(self.adapter)
        self.adapter.docker.assert_not_called()
        self.boundary.restore.assert_not_called()
        self.assertEqual(self.adapter.API().CloseHandle.call_count,3)

    def running_worker(self):
        state = self.adapter.worker.return_value['State']
        state.update(Running=True, Status='running', Paused=False, Restarting=False, Health={'Status':'healthy'})
        return state

    def test_failed_stop_is_visible_without_restarting_the_worker(self):
        state = self.running_worker()
        self.adapter.docker.side_effect = lambda *args: state.update(Running=False, Status='exited', ExitCode=137)
        with self.assertRaisesRegex(RuntimeError,'cleanly'):
            policy.run(self.adapter)
        self.adapter.docker.assert_called_once_with('stop','--timeout','25','owner')
        self.assertEqual(self.adapter.kuma.call_args_list, [call(True), call(False)])
        self.adapter.publish.assert_not_called()
        self.boundary.restore.assert_not_called()
        self.assertTrue(policy.RECEIPT.exists())

    def test_training_start_and_new_ticket_block_stop(self):
        self.running_worker()
        self.adapter.kuma.side_effect = lambda pause: self.lease.update({'Training lease':'active'})
        with self.assertRaisesRegex(RuntimeError,'training'):
            policy.run(self.adapter)
        self.lease['Training lease'] = 'None recorded'
        self.adapter.kuma.side_effect = None
        self.boundary.paused.return_value = False
        policy.run(self.adapter)
        self.adapter.docker.assert_not_called()
        self.assertEqual(self.adapter.publish.call_args.args[1], 'Draining whisper')

    def test_failed_start_keeps_receipt_and_gate_until_healthy(self):
        self.lease['Native residency'].update(profile='normal',state='unloaded')
        self.adapter.healthy.side_effect = RuntimeError('not healthy')
        with self.assertRaisesRegex(RuntimeError, 'not healthy'):
            policy.run(self.adapter)
        self.adapter.kuma.assert_called_once_with(False)
        self.boundary.restore.assert_not_called()
        self.assertTrue(policy.RECEIPT.exists())
        self.running_worker()
        self.adapter.healthy.side_effect = None
        policy.run(self.adapter)
        self.adapter.docker.assert_called_once_with('start', 'owner')
        self.boundary.restore.assert_called_once_with(False)
        self.assertFalse(policy.RECEIPT.exists())

    def test_lost_docker_reply_uses_observed_exit_without_repeating_stop(self):
        state = self.running_worker()

        def stop(*args):
            state.update(Running=False, Status='exited')
            raise TimeoutError()

        self.adapter.docker.side_effect = stop
        policy.run(self.adapter)
        self.adapter.docker.assert_called_once_with('stop','--timeout','25','owner')
        self.adapter.kuma.assert_called_once_with(True)
        self.adapter.save_receipt.assert_called_once()
        self.assertEqual(self.adapter.publish.call_args.args[1], 'Whisper paused')

    def test_worker_replaced_while_stopping_is_never_restarted(self):
        self.running_worker()
        self.adapter.docker.side_effect = lambda *args: self.adapter.worker.return_value.update(Id='other')
        with self.assertRaisesRegex(RuntimeError, 'owner changed'):
            policy.run(self.adapter)
        self.adapter.docker.assert_called_once_with('stop','--timeout','25','owner')
        self.boundary.restore.assert_not_called()
        self.assertTrue(policy.RECEIPT.exists())

    def test_preload_drains_before_load_and_holds_through_startup(self):
        self.lease['Native residency'].update(profile='normal', state='unloaded', target='normal')
        state = self.running_worker()
        self.adapter.docker.side_effect = lambda *args: state.update(Running=False, Status='exited')
        with patch.object(policy, 'coding_request', return_value=True):
            self.boundary.active.return_value = True
            policy.run(self.adapter)
            self.adapter.docker.assert_not_called()
            self.boundary.active.return_value = False
            policy.run(self.adapter)
        self.adapter.docker.assert_called_once_with('stop','--timeout','25','owner')
        sample, stage = self.adapter.publish.call_args.args
        self.assertEqual(stage, 'Whisper paused')
        self.assertGreater(sample['preload'], 0)
        self.lease['Native residency'].update(state='loading', target='large')
        policy.run(self.adapter)
        self.boundary.restore.assert_not_called()
        self.assertTrue(policy.RECEIPT.exists())

    def test_preload_does_not_claim_a_manually_stopped_worker(self):
        policy.RECEIPT.unlink()
        self.lease['Native residency'].update(profile='normal', state='unloaded')
        with patch.object(policy, 'coding_request', return_value=True):
            policy.run(self.adapter)
        self.assertEqual(self.adapter.publish.call_args.args[1], 'Whisper already stopped')
        self.assertFalse(policy.RECEIPT.exists())
        self.adapter.docker.assert_not_called()

    def test_vram_restore_reserves_gpu_only_for_a_pending_context(self):
        policy.RECEIPT.unlink()
        state = self.running_worker()
        def docker(action, *args):
            if action == 'exec':
                return '[{"active":0}]'
            state.update(Running=False, Status='exited')
        self.adapter.docker.side_effect = docker
        db = self.boundary.tx.return_value.__enter__.return_value
        db.execute.return_value.fetchone.return_value = (0,)
        residency = self.lease['Native residency']
        residency.update(profile='normal', state='unloaded', target='normal', pressure_hold=True)
        policy.run(self.adapter)
        self.adapter.docker.assert_not_called()
        residency['context'] = 131072
        policy.run(self.adapter)
        self.adapter.docker.assert_called_with('stop', '--timeout', '25', 'owner')
        self.assertTrue(policy.RECEIPT.exists())

    def test_manual_pause_is_left_alone(self):
        self.running_worker().update(Paused=True, Status='paused')
        with self.assertRaisesRegex(RuntimeError, 'not available'):
            policy.run(self.adapter)
        self.adapter.docker.assert_not_called()
        self.boundary.restore.assert_not_called()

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
