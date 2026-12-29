"""Summary: Fault injection for the dashboard dispatcher. No daemon or controller calls.
Description: Exercise recovery paths with local fixtures and simulated deployment failures.
Parameters: Optional unittest selectors and flags.
Example: python -B test_manual.py -v

Name: test_manual.py
Component: HomeLabVisualiser
Maintainer: HomeLab
Execution: Developer test
Trigger: Developer
Dependencies: Python 3 and the local dispatcher
Permissions: Local test account
Inputs: Local fixtures and simulated failures
Outputs: Unit test results
Logging: Standard output and errors
ExitCodes: Zero on success. Failures raise an exception or return a nonzero status.
SideEffects: Uses isolated test state.
Recovery: Correct the failing case and rerun the tests.
"""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parent))
import Manual as m
import Aio as aio


class AioSafety(unittest.TestCase):
    def test_restore_only_prior_network_members(self):
        name = 'nextcloud-aio-redis'
        prior = {name: dict(network='shared', image='redis', alias=True)}
        row = dict(Id='id', Config=dict(Image='redis'), HostConfig=dict(NetworkMode='nextcloud-aio'),
                   NetworkSettings=dict(Networks={}))
        with patch.object(aio, 'inspect', return_value=row), patch.object(aio, 'healthy', return_value=True), \
                patch.object(aio, 'docker') as docker:
            with self.assertRaises(RuntimeError):
                aio.restore_links({'nextcloud-aio-borgbackup': prior[name]})
            docker.assert_not_called()
            networks = row['NetworkSettings']['Networks']
            docker.side_effect = lambda *args: networks.update({'homelab-network': dict(NetworkID='shared')})
            aio.restore_links(prior)
            aio.restore_links(prior)
            docker.assert_called_once_with('network', 'connect', '--alias', name, 'shared', 'id')

    def test_backup_must_create_one_checked_archive(self):
        for values, calls in (([set(), set()], 1), ([set(), {'new'}, set()], 2)):
            with patch.object(aio, 'archives', side_effect=values), patch.object(aio, 'borg') as job:
                with self.assertRaises(RuntimeError):
                    aio.backup()
                self.assertEqual(job.call_count, calls)
        with patch.object(aio, 'archives', side_effect=[set(), {'new'}, {'new'}]), \
                patch.object(aio, 'borg', side_effect=['backup', 'check']):
            self.assertEqual(aio.backup(), dict(archive='new', backup='backup', check='check'))

    def test_resume_only_on_verified_replacement(self):
        for image, count in [('new', 2), ('other', 1)]:
            with patch.object(aio, 'daily', side_effect=[RuntimeError(), None]) as daily, \
                    patch.object(aio, 'running', return_value={aio.MASTER}), \
                    patch.object(aio, 'inspect', return_value=dict(Id='replacement', Image=image)), \
                    patch.object(aio, 'healthy', return_value=True), \
                    patch.object(aio, 'until', lambda check, _, reason: aio.require(check(), reason)):
                if count == 2:
                    aio.upgrade(dict(Id='old'), 'new')
                else:
                    with self.assertRaises(RuntimeError):
                        aio.upgrade(dict(Id='old'), 'new')
                self.assertEqual(daily.call_count, count)


class Rollback(unittest.TestCase):
    def test_dockge_archive_only_handles_application_data(self):
        for restore in (False, True):
            with patch.object(m, 'docker') as docker:
                m.archive('backup', 'dockge', restore)
                docker.assert_called_once()
                args = ' '.join(docker.call_args.args)
                self.assertIn('type=volume,src=dockge_dockge-data,dst=/data', args)
                self.assertNotIn('docker.sock', args)
                self.assertNotIn('DockgeStacks', args)

    def exercise(self, name, failure):
        policy = m.POLICY[name]
        service = policy['service']
        project = policy['project']
        events = []
        def inspect(n):
            rule = m.POLICY.get(n, policy)
            return dict(Id=n, Image='old', Config={'Image': rule['repo'] + ':' + rule['tag'], 'Labels': {'com.docker.compose.project': project}},
                        State={'Running': True}, Mounts=[
                            dict(Type='volume', Name=value, Destination=key, RW=True)
                            for key, value in rule['mounts'].items()])

        def docker(*args, **kwargs):
            if args[:2] == ('image', 'inspect'):
                return json.dumps([dict(RepoDigests=[policy.get('local', policy['repo']) + '@sha256:' + 'a'*64])])
            if args[:2] == ('volume', 'ls'):
                return ''
            if args[:2] == ('volume', 'create'):
                return args[-1]
            if args[:2] == ('container', 'ls'):
                return 'target'
            if args[0] == 'compose':
                self.assertEqual(args[-1], service)
                self.assertIn('--no-deps', args)
                events.append(Path(args[2]).stem)
                return ''
            self.fail(args)

        def resolve(cmd, _):
            image = 'old' if len(cmd) == 1 else json.loads(Path(cmd[-1]).read_text())['services'][service]['image']
            return dict(image=image), ['network']

        def archive(volume, target, restore=False):
            events.append(('restore' if restore else 'snapshot', target))
            if failure == 'backup':
                raise RuntimeError('snapshot failed')

        def wait(n, image, networks):
            events.append(('verify', image))
            if failure == 'health' and image == 'new':
                raise RuntimeError('candidate unhealthy')

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            mapping = [dict(Files=[])]
            path = root / 'map.json'
            path.write_text(json.dumps(mapping))
            beats = iter([{7: 1}, {7: 2}])
            with patch.multiple(m, MAP=path, docker=docker, inspect=inspect, resolve=resolve,
                                monitors=lambda ids: next(beats), kuma_status=lambda: ['page'],
                                canonical=lambda n: (['compose'], path.read_bytes(), mapping, mapping[0]),
                                check_live=lambda *a: None, check_idle=lambda n: None,
                                stop=lambda n, row: events.append(('stop', n)),
                                restart=lambda rows: events.append(('restart', list(rows))),
                                wait_service=wait, archive=archive):
                ok = m.deploy(name, inspect(name), 'new', 'candidate', root, 'volume', ['network'])
            if project == 'rustdesk':
                self.assertLess(events.index(('stop', policy['stop'][0])), events.index(('snapshot', name)))
                self.assertIn(('restart', policy['stop']), events)
            self.assertEqual(ok, not failure)
            self.assertIn(('snapshot', name), events)
            if failure == 'backup':
                self.assertNotIn('candidate', events)
                self.assertIn(('restart', [name]), events)
            else:
                self.assertLess(events.index(('snapshot', name)), events.index('candidate'))
                if failure == 'health':
                    self.assertLess(events.index(('restore', name)), events.index('rollback'))
                    self.assertIn(('verify', 'old'), events)
                    if name == 'photoprism':
                        self.assertIn(('restore', 'photoprism-mariadb'), events)
                else:
                    self.assertNotIn('rollback', events)

    def test_compose_targets(self):
        for name in m.POLICY.keys() - {'ollama', 'nextcloud-aio-mastercontainer'}:
            for failure in ('', 'backup', 'health'):
                with self.subTest(name=name, failure=failure):
                    self.exercise(name, failure)

    def test_controller_rollback(self):
        saved = dict(target='rp', profile='rp', draft=2, context=262144, compact_4b=True)
        for failure in ('', 'health', 'restart', 'preset', 'offline'):
            with self.subTest(failure=failure), tempfile.TemporaryDirectory() as folder:
                calls = []
                live = ['old']
                def send(action, **kw):
                    calls.append((action, kw.get('image')))
                    if action == 'status':
                        if failure == 'offline':
                            raise OSError()
                        return dict(mode='normal' if failure == 'preset' else 'maintenance', target=None)
                    if action == 'update':
                        live[0] = kw['image']
                    return kw

                def wait(_, image, networks):
                    self.assertEqual(live[0], image)
                    if image == 'new' and failure == 'health':
                        raise RuntimeError()

                def resume(p):
                    self.assertEqual(p, saved)
                    if failure == 'preset' and live[0] == 'new':
                        raise RuntimeError()

                def recover(*args):
                    live[0] = 'old'

                root = Path(folder)
                compose = root / 'compose.yaml'
                compose.write_bytes(b'original')
                with patch.dict(sys.modules, {'wud_baseline': unittest.mock.Mock(accepted=lambda s: None)}), \
                        patch.multiple(m, awac=send, inspect=lambda n: dict(Image=live[0]), mode=lambda s: None,
                                       check_idle=lambda n: None, wait_service=wait, preset=lambda: saved,
                                       Path=lambda p: compose if str(p).endswith('yaml') else root,
                                       offline_rollback=recover, resume_awac=resume), \
                        patch.object(m, 'restart_controller') as restart:
                    if failure in ('restart', 'offline'):
                        restart.side_effect = RuntimeError()
                    record = {}
                    self.assertEqual(m.run_ollama('new', 'old', [], saved, record), not failure)
                    self.assertEqual('Failure' in record, bool(failure))
                self.assertEqual(live[0], 'old' if failure else 'new')
                if failure and failure != 'offline':
                    self.assertIn(('update', 'old'), calls)
                if not failure:
                    restart.assert_called_once()

    def test_preserve_rp(self):
        saved = dict(target='rp', profile='rp', draft=2, context=262144, compact_4b=True)
        steps = [dict(state='unloaded', can_change=True), dict(state='loading'),
                 dict(saved, state='loaded', desired=True)]
        with patch.object(m, 'awac', return_value={'accepted': True}) as send, \
                patch.object(m, 'mode'), patch.object(m.time, 'sleep'), \
                patch.object(m, 'residency', side_effect=steps):
            m.resume_awac(saved)
            self.assertEqual([c.args[0] for c in send.call_args_list], ['normal', 'residency-load-rp-mtp2'])


if __name__ == '__main__':
    unittest.main()
