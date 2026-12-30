"""HLV workload policy. Hosted in the single controller thread that owns the journal."""
import json
import os
import re
import sqlite3
import subprocess
import time
from contextlib import closing, contextmanager
from pathlib import Path

MAINTENANCE_TASKS = (
    r'\HomeLab\AI\Ollama\VerifyInferenceReadiness',
    r'\HomeLab\Services\PhotoPrism\ProcessMetadata',
)
TRAINING_TASKS = (
    r'\HomeLab\Media\HEVC\CoordinateEncoding',
    r'\HomeLab\Media\HEVC\ValidateEncoding',
    r'\HomeLab\Media\HEVC\ConvertNextcloudMedia',
)
_ALLOWED = frozenset(MAINTENANCE_TASKS + TRAINING_TASKS)
_ACTIONS = {
    MAINTENANCE_TASKS[0]: (r'C:\Windows\System32\wscript.exe', r'"D:\Docker\Maintenance\Kuma-Collectors\Run-Ollama-Inference-Hidden.vbs"'),
    MAINTENANCE_TASKS[1]: (r'C:\Windows\System32\wscript.exe', r'//B //Nologo "D:\Docker\Automation\PhotoPrism-AI\Run-PhotoPrism-AI-Hidden.vbs"'),
    TRAINING_TASKS[0]: (r'D:\Services\HEVC\Workers\HEVCBackgroundSupervisor.exe', r'--config "D:\Services\HEVC\Configuration\Tasks\HEVCUnattendedCoordinator.xml"'),
    TRAINING_TASKS[1]: (r'D:\Services\HEVC\Workers\HEVCBackgroundSupervisor.exe', r'--config "D:\Services\HEVC\Configuration\Tasks\HEVCValidationWorker.xml"'),
    TRAINING_TASKS[2]: (r'C:\Windows\System32\wscript.exe', r'"D:\Docker\Automation\Nextcloud-Media\OneWay-HEVC\OneWay-HEVC-Hidden.vbs"'),
}

# Validate the entire batch before making any changes. Never stop running jobs.
_TASK_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
$service = New-Object -ComObject Schedule.Service
$service.Connect()
$batch = ConvertFrom-Json -AsHashtable -InputObject $env:HLV_WORKLOAD_TASKS
$tasks = @{}
foreach ($path in $batch.Keys) {
    $task = $service.GetFolder([IO.Path]::GetDirectoryName($path)).GetTask([IO.Path]::GetFileName($path))
    $def = $task.Definition
    $spec = $batch[$path]
    if ($task.Path -cne $path -or $def.Principal.RunLevel -ne 0 -or $def.Actions.Count -ne 1 -or
        $def.Actions.Item(1).Type -ne 0 -or $def.Actions.Item(1).Path -ine $spec.exe -or
        $def.Actions.Item(1).Arguments -cne $spec.args) { throw "Task identity changed: $path" }
    $tasks[$path] = $task
}
$result = @{}
foreach ($path in $batch.Keys) {
    $task = $tasks[$path]
    $wanted = $batch[$path].enabled
    if ($null -ne $wanted -and $task.Enabled -ne $wanted) { $task.Enabled = $wanted }
    $result[$path] = @{enabled=$task.Enabled; state=@('Unknown','Disabled','Queued','Ready','Running')[$task.State]}
}
ConvertTo-Json -Compress -InputObject $result
"""


class ProductionTasks:
    def __init__(self, names, runner=subprocess.run):
        self.names = tuple(names)
        self.runner = runner
        if not self.names or len(set(self.names)) != len(self.names) or not set(self.names) <= _ALLOWED:
            raise ValueError('Invalid production task scope')

    def _batch(self, names, wanted=None):
        spec = {n: dict(exe=_ACTIONS[n][0], args=_ACTIONS[n][1], enabled=wanted[n] if wanted else None)
                for n in names}
        reply = self.runner([r'C:\Program Files\PowerShell\7\pwsh.exe', '-NoProfile', '-NonInteractive',
                             '-Command', _TASK_SCRIPT], env=dict(os.environ, HLV_WORKLOAD_TASKS=json.dumps(spec)),
                            creationflags=subprocess.CREATE_NO_WINDOW, capture_output=True, text=True,
                            timeout=15, check=True)
        rows = json.loads(reply.stdout)
        if set(rows) != set(names):
            raise RuntimeError('Task identity mismatch')
        for name, row in rows.items():
            if type(row['enabled']) is not bool or row['state'] not in ('Ready', 'Running', 'Disabled', 'Queued'):
                raise RuntimeError('Invalid task evidence: ' + name)
            if wanted and row['enabled'] is not wanted[name]:
                raise RuntimeError('Task readback mismatch: ' + name)
        return rows

    def evidence(self, name):
        if name not in self.names:
            raise PermissionError('Task outside scope')
        return self._batch((name,))[name]

    def snapshot(self):
        return {name: row['enabled'] for name, row in self._batch(self.names).items()}

    def restore(self, snapshot):
        if set(snapshot) != set(self.names) or any(type(v) is not bool for v in snapshot.values()):
            raise ValueError('Invalid task snapshot')
        self._batch(self.names, snapshot)

    def pause(self):
        self.restore(dict.fromkeys(self.names, False))

    def paused(self):
        return all(not row['enabled'] and row['state'] == 'Disabled' for row in self._batch(self.names).values())


class MediaListener:
    """Keep the worker endpoint independent of the model listener's lifetime."""

    def __init__(self, create):
        self.create = create
        self.pipe = None
        self.retry_at = 0

    def ensure(self):
        if self.pipe is not None:
            if self.pipe.thread.is_alive():
                return self.pipe.failure is None
            print('HLV media listener stopped:', type(self.pipe.failure).__name__, flush=True)
            self.close()
        now = time.monotonic()
        if now < self.retry_at:
            return False
        self.retry_at = now + 15
        try:
            self.pipe = self.create()
            self.pipe.start()
        except (OSError, RuntimeError) as exc:
            self.close()
            print('HLV media listener unavailable:', type(exc).__name__, flush=True)
            return False
        return True

    def close(self):
        if self.pipe is not None:
            self.pipe.close()
            self.pipe = None


class MediaAdmission:
    """HLV owns media admission. The host supplies the pipe, AI and update interlocks."""
    groups = {'photoprism': 'photoprism', 'hevc': 'hevc', 'hevc-validation': 'hevc', 'nextcloud-hevc': 'hevc'}

    def __init__(self, journal, boundaries, operators, lock, ready, reserved, ai_enabled):
        self.journal = Path(journal).resolve().as_uri() + '?mode=ro'
        self.gates = {name: boundaries[name] for name in set(self.groups.values())}
        self.operators = frozenset(operators)
        self.lock, self.ready, self.reserved, self.ai_enabled = lock, ready, reserved, ai_enabled

    @classmethod
    def pending_releases(cls, state):
        """Only resume a previously initialized gate. Never create a missing database."""
        marker = state/'initial-normal.json'
        if not marker.is_file() or not (state/'controller.db').is_file():
            return False
        if json.loads(marker.read_text()) != {'state': 'Initialized'}:
            raise RuntimeError('Invalid initialization receipt')
        paths = [state/(group+'.db') for group in sorted(set(cls.groups.values()))]
        if not all(path.is_file() for path in paths):
            return False
        for path in paths:
            with closing(sqlite3.connect(path.resolve().as_uri()+'?mode=ro', uri=True, timeout=1)) as db:
                if db.execute('SELECT 1 FROM tickets LIMIT 1').fetchone():
                    return True
        return False

    def permits(self, group):
        # Read the transition and lease together. Never hold the journal while calling a worker.
        with closing(sqlite3.connect(self.journal, uri=True, timeout=1)) as db:
            row = db.execute('''SELECT data, EXISTS(SELECT 1 FROM ownership), EXISTS(SELECT 1 FROM lease_intent)
                                FROM coordination WHERE id=1''').fetchone()
        if row is None or row[1] or row[2]:
            return False
        state = json.loads(row[0])
        if not isinstance(state, dict) or state.get('target', True) is not None or not isinstance(state.get('snapshots'), dict):
            return False
        if state.get('mode') == 'maintenance':
            return group == 'hevc' and set(state['snapshots']) == {'kuma', 'photo', 'ollama'}
        return state.get('mode') == 'normal' and state['snapshots'] == {} and (group != 'photoprism' or self.ai_enabled())

    def dispatch(self, identity, request):
        if identity not in self.operators or not isinstance(request, dict):
            raise PermissionError('Media worker denied')
        producer = request.get('producer')
        if not isinstance(producer, str) or producer not in self.groups:
            raise PermissionError('Unknown media worker')
        group = self.groups[producer]
        gate = self.gates[group]
        if request.get('action') in ('worker-leave', 'worker-confirm-release'):
            # Outstanding jobs must be able to drain even while a mode change holds the admission lock.
            ticket = request.get('token')
            if set(request) != {'action', 'producer', 'token'} or not isinstance(ticket, str) or not re.fullmatch('[0-9a-f]{32}', ticket):
                raise ValueError('Invalid media ticket')
            try:
                gate.leave(ticket, producer)
            except PermissionError:
                if request['action'] != 'worker-confirm-release':
                    raise
                # A lost reply can leave a completion queued after the delete committed.
                # Never acknowledge a ticket still owned by a different producer.
                with gate.tx() as db:
                    if db.execute('SELECT 1 FROM tickets WHERE token=?', (ticket,)).fetchone():
                        raise
            return {'released': True}
        if request.get('action') != 'worker-enter' or set(request) != {'action', 'producer'}:
            raise ValueError('Expected media worker entry or release')
        # A queued entry must not monopolize the worker pipe while recovery waits for releases.
        if not self.lock.acquire(blocking=False):
            return {'admitted': False}
        try:
            if not self.ready() or self.reserved() or not self.permits(group):
                return {'admitted': False}
            try:
                return {'admitted': True, 'token': gate.enter(producer)}
            except PermissionError:
                return {'admitted': False}
        finally:
            self.lock.release()


class WorkloadPause:
    def __init__(self, tasks, boundary, quiescent, timeout=30, interval=.2):
        self.tasks, self.boundary, self.quiescent = tasks, boundary, quiescent
        self.timeout, self.interval = timeout, interval

    def snapshot(self):
        return {'tasks': self.tasks.snapshot(), 'closed': self.boundary.snapshot()}

    def paused(self):
        return self.boundary.paused() and self.tasks.paused() and self.quiescent() is True

    def pause(self):
        self.boundary.pause()
        self.tasks.pause()
        deadline = time.monotonic() + self.timeout
        while not self.paused():
            if time.monotonic() >= deadline:
                raise TimeoutError('Workload drain incomplete')
            time.sleep(self.interval)

    def restore(self, snapshot):
        if set(snapshot) != {'tasks', 'closed'} or type(snapshot['closed']) is not bool:
            raise ValueError('Invalid snapshot')
        current = self.snapshot()
        if current == snapshot:
            return
        if not self.boundary.paused() or self.quiescent() is not True:
            raise RuntimeError('Cannot restore an open or busy workload')
        if any(enabled and not snapshot['tasks'][name] for name, enabled in current['tasks'].items()):
            raise RuntimeError('Previously disabled task changed externally')
        self.tasks.restore(snapshot['tasks'])
        self.boundary.restore(snapshot['closed'])


class Coordination:
    """One writer, shared with the AI lease manager. Never hold SQLite across external calls."""
    def __init__(self, path, adapters, training_only=()):
        self.adapters = dict(adapters)
        self.training = frozenset(training_only)
        if not self.adapters or not self.training <= self.adapters.keys():
            raise ValueError('Invalid registry')
        self.db = sqlite3.connect(path, isolation_level=None, timeout=1)
        self.db.execute('CREATE TABLE IF NOT EXISTS coordination (id INTEGER PRIMARY KEY, data TEXT NOT NULL)')
        self.db.execute('CREATE TABLE IF NOT EXISTS events (seq INTEGER PRIMARY KEY, payload TEXT NOT NULL, delivered INTEGER NOT NULL DEFAULT 0)')
        initial = dict(mode='normal', target=None, snapshots={}, registry=list(self.adapters), training=sorted(self.training))
        self.db.execute('INSERT OR IGNORE INTO coordination VALUES (1,?)', (json.dumps(initial),))

    @contextmanager
    def transaction(self):
        self.db.execute('BEGIN IMMEDIATE')
        try:
            yield
            self.db.execute('COMMIT')
        except BaseException:
            self.db.execute('ROLLBACK')
            raise

    def status(self):
        state = json.loads(self.db.execute('SELECT data FROM coordination WHERE id=1').fetchone()[0])
        if state['registry'] != list(self.adapters) or state['training'] != sorted(self.training):
            raise RuntimeError('Registry drift')
        expected = set(self.required(state['mode']))
        if state['target'] is not None:
            expected.update(self.required(state['target']))
        if set(state['snapshots']) != expected:
            raise RuntimeError('Incomplete transition snapshots')
        return state

    def save(self, state):
        self.db.execute('UPDATE coordination SET data=? WHERE id=1', (json.dumps(state),))

    def required(self, mode):
        if mode not in ('normal', 'maintenance', 'training'):
            raise ValueError('Invalid mode')
        return [n for n in self.adapters if mode == 'training' or (mode == 'maintenance' and n not in self.training)]

    def request(self, target):
        desired = self.required(target)
        state = self.status()
        if state['target'] is not None:
            raise RuntimeError('Recovery required')
        if state['mode'] == target:
            return
        if {target, state['mode']} == {'normal', 'training'}:
            raise RuntimeError('Maintenance boundary required')
        added = {n: self.adapters[n].snapshot() for n in desired if n not in state['snapshots']}
        with self.transaction():
            if self.status() != state:
                raise RuntimeError('Mode changed during snapshot')
            state['snapshots'].update(added)
            state['target'] = target
            self.save(state)
        self.recover()

    def recover(self):
        state = self.status()
        target = state['target']
        if target is None:
            for name in self.required(state['mode']):
                if not self.adapters[name].paused():
                    raise RuntimeError('Committed pause drift: ' + name)
            return
        desired = self.required(target)
        for name in desired:
            adapter = self.adapters[name]
            adapter.pause()
            if not adapter.paused():
                raise RuntimeError('Pause verification failed: ' + name)
        for name in reversed(self.adapters):
            if name in desired or name not in state['snapshots']:
                continue
            adapter = self.adapters[name]
            before = state['snapshots'][name]
            # A retry may find the worker restored and its gate already open.
            # Unload-only models have no restorable snapshot and must always verify.
            if before is not None and adapter.snapshot() == before:
                continue
            adapter.restore(before)
            if adapter.snapshot() != before:
                raise RuntimeError('Restore verification failed: ' + name)
        with self.transaction():
            if self.status() != state:
                raise RuntimeError('Mode changed during recovery')
            state.update(mode=target, target=None, snapshots={n: state['snapshots'][n] for n in desired})
            self.save(state)
            # Preserve the existing ServiceAPI event contract and outbox sequence.
            self.db.execute('INSERT INTO events(payload) VALUES (?)', (json.dumps(dict(source='AWAC', mode=target)),))

    def close(self):
        self.db.close()


class KumaPause:
    """Existing, dedicated manual maintenance record only. No creation/deletion.
    Transport contract: read returns exact normalized record; set_active performs RPC.
    """
    def __init__(self,read,set_active,record_id,monitor_ids,title):
        self.read,self.set_active=read,set_active
        self.id,self.ids,self.title=record_id,frozenset(monitor_ids),title
        if type(record_id) is not int or record_id<=0 or not self.ids or any(type(i) is not int or i<=0 for i in self.ids) or not title: raise ValueError('Invalid maintenance scope')
    def snapshot(self):
        data=self.read(self.id)
        if data.get('id')!=self.id or data.get('title')!=self.title or data.get('strategy')!='manual' or frozenset(data.get('monitors',[]))!=self.ids or type(data.get('active')) is not bool:
            raise RuntimeError('Kuma maintenance scope drift')
        return data['active']
    def paused(self): return self.snapshot()
    def restore(self,value):
        if type(value) is not bool: raise ValueError('Invalid snapshot')
        if self.snapshot()!=value: self.set_active(self.id,value)
        if self.snapshot()!=value: raise RuntimeError('Kuma readback failed')
    def pause(self): self.restore(True)


def held_tasks(state):
    """Only report confirmed holds on tasks that this journal found enabled."""
    def read_db(name, sql):
        with closing(sqlite3.connect((state / name).as_uri() + '?mode=ro', uri=True, timeout=1)) as db:
            return db.execute(sql).fetchone()[0]

    current = json.loads(read_db('controller.db', 'SELECT data FROM coordination WHERE id=1'))
    held = {}
    if current['target'] is not None:
        return held
    for group, names, db in [('photo', MAINTENANCE_TASKS, 'photoprism.db'), ('hevc', TRAINING_TASKS, 'hevc.db')]:
        mode = current['mode']
        if mode == 'training' or (mode == 'maintenance' and group == 'photo'):
            tasks = current['snapshots'][group]['tasks']
        elif mode == 'normal' and group == 'photo' and (state / 'ai-availability-r11.json').is_file():
            journal = json.loads((state / 'ai-availability-r11.json').read_text(encoding='utf8'))
            if journal['phase'] != 'Disabled' or not (journal['kuma_owned'] or journal['kuma_prior']):
                continue
            tasks = journal['tasks']
            mode = 'AI disabled'
        else:
            continue
        if set(tasks) != set(names) or any(type(flag) is not bool for flag in tasks.values()):
            raise ValueError('Invalid task journal')
        if read_db(db, 'SELECT closed AND NOT EXISTS(SELECT 1 FROM tickets) FROM gate WHERE id=1') == 1:
            held.update({name: mode for name in names if tasks[name]})
    return held


if __name__ == '__main__':
    print(json.dumps(held_tasks(Path(r'C:\Program Files\HomeLab\AWAC\Controller\state'))))
