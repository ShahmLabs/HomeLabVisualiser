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


class Rollback(unittest.TestCase):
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
                return json.dumps([dict(RepoDigests=[policy['repo'] + '@sha256:' + 'a'*64])])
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
            with patch.multiple(m, MAP=path, docker=docker, inspect=inspect, resolve=resolve,
                                canonical=lambda n: (['compose'], path.read_bytes(), mapping, mapping[0]),
                                check_live=lambda *a: None, check_idle=lambda n: None,
                                stop=lambda n, row: events.append(('stop', n)),
                                restart=lambda rows: events.append(('restart', list(rows))),
                                wait_service=wait, archive=archive):
                ok = m.deploy(name, inspect(name), 'new', 'candidate', root, 'volume', ['network'])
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
        for name in m.POLICY.keys() - {'ollama'}:
            for failure in ('', 'backup', 'health'):
                with self.subTest(name=name, failure=failure):
                    self.exercise(name, failure)

    def test_controller_rollback(self):
        calls = []
        def send(action, **kw):
            calls.append((action, kw.get('image')))
            return kw
        with tempfile.TemporaryDirectory() as folder, patch.dict(sys.modules, {'wud_baseline': unittest.mock.Mock(accepted=lambda s: None)}), \
                patch.multiple(m, awac=send, inspect=lambda n: dict(Image='old'), mode=lambda s: None,
                               check_idle=lambda n: None, wait_service=unittest.mock.Mock(side_effect=[RuntimeError(), None])):
            # An update which committed but failed subsequent health verification.
            with patch.object(m, 'inspect', side_effect=[dict(Image='old'), dict(Image='new')]), \
                    patch.object(m, 'Path', return_value=Path(folder)):
                self.assertFalse(m.run_ollama('new', 'old', []))
        self.assertEqual(calls, [('maintenance', None), ('update', 'new'), ('update', 'old'), ('normal', None)])


if __name__ == '__main__':
    unittest.main()
