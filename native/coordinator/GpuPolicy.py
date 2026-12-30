"""HLV's scheduled GPU policy. Keep the reviewed AWAC controller and WhisperSubs adapters."""
import ctypes
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import time
import traceback

STATE = Path(r'C:\Program Files\HomeLab\AWAC\Controller\state')
RECEIPT = STATE / 'gaming-whispersubs-pause.json'
SAMPLE = STATE / 'gaming-pressure.json'


def load_adapter():
    path = STATE / 'Manage-AwacGamingPressure.py'
    if hashlib.sha256(path.read_bytes()).hexdigest() != 'e107d1c8c4067b08443297445f6ae03a4f4e38ece10fa1293545136246565cd7':
        raise RuntimeError('AWAC GPU adapter changed')
    spec = importlib.util.spec_from_file_location('gpu_worker', path)
    adapter = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(adapter)
    return adapter


def large_loaded(residency):
    return residency['profile'] == 'large' and residency['state'] == 'loaded'


def decide(previous, now, playing, ram, gpu, residency, receipt):
    if large_loaded(residency):
        return 'Whisper paused' if receipt is not None else 'Pause whisper'
    # Keep the pressure fallback for a large profile if the desktop watcher is unavailable.
    gap = now - previous.get('at', 0)
    if not 0 < gap <= 300:
        previous = {}
    low = ram < 4096 or gpu < 2048
    critical = ram < 1024 or gpu < 512
    stable = (residency.get('state') == 'unloaded' and residency.get('target') == 'normal'
              and residency.get('profile') == 'normal' and not residency.get('stage')
              and not residency.get('rp_frontend_cleanup_pending'))
    if receipt is not None:
        if playing:
            return 'Whisper paused'
        # The lazy adapter starts without loading the GPU model.
        if (ram < 1536 or gpu < 512 or residency.get('pressure_hold')
                or residency['state'] in ('loading', 'unloading', 'recovering')):
            return 'Whisper paused'
        return 'Resume whisper'
    if playing and stable and residency.get('desired') is False:
        return 'Pause whisper'
    if not playing or not low:
        return 'Normal'
    if not critical and previous.get('stage') not in ('Observing', 'Return to 4B', 'Waiting for 4B'):
        return 'Observing'
    if residency.get('state') == 'loaded' and residency.get('target') in ('large', 'rp'):
        return 'Return to 4B' if residency.get('can_change') else 'Waiting for 4B'
    return 'Waiting for 4B'


def run(adapter):
    api = adapter.API()
    lock = api.CreateFileW(r'D:\Docker\Maintenance\WUD-Custom-Updates\managed-update.lock',
                           0xC0000000, 0, None, 4, 0x80, None)
    if lock in (None, ctypes.c_void_p(-1).value):
        return
    try:
        if adapter.controller('AWAC-Production', 'status') != {'mode': 'normal', 'target': None, 'ready': True, 'fault': False}:
            return
        current = adapter.controller('AWAC-Production', 'native-storage-status')
        if current['fenced'] or not current['gateway']['admitting']:
            return
        playing = adapter.gaming()
        # A stale observation can be discarded. The ownership receipt below must stay intact.
        try:
            previous = json.loads(SAMPLE.read_bytes())
            if not isinstance(previous, dict) or type(previous.get('at')) not in (int, float):
                previous = {}
        except (FileNotFoundError, ValueError):
            previous = {}
        data = adapter.controller('AWAC-Telemetry', 'telemetry')
        if data.get('Training lease') != 'None recorded':
            return
        telemetry = data['Native residency']
        record = json.loads(RECEIPT.read_text(encoding='utf-8')) if RECEIPT.exists() else None
        large = large_loaded(telemetry)
        if not large and record is None and (current['gateway']['active'] or
                (not playing and previous.get('stage', 'Normal') == 'Normal')):
            return
        now = int(time.time())
        available = adapter.gpu_free()
        ram = adapter.free_ram()
        sample = dict(at=now, ramMiB=ram, gpuMiB=available, gaming=playing, large=large)
        stage = decide(previous, now, playing, ram, available, telemetry, record)
        if record is not None:
            owner = record['worker']
            current_worker = adapter.worker()
            if current_worker['Id'] != owner:
                adapter.kuma(False)
                raise RuntimeError('WhisperSubs pause owner changed')
            state = current_worker['State']
            if not state['Running'] and (state['Status'] != 'exited' or state['ExitCode'] != 0 or state['OOMKilled']):
                raise RuntimeError('WhisperSubs did not exit cleanly')
            boundary = adapter.Boundary(STATE / 'whisper.db')
            if stage != 'Resume whisper':
                # Controller recovery can reopen admission while our reservation still exists.
                boundary.pause()
            if boundary.active():
                adapter.publish(sample, 'Draining whisper')
            elif stage == 'Resume whisper':
                adapter.restore(owner, boundary)
                adapter.publish(sample, 'Normal')
            elif current_worker['State']['Running']:
                if boundary.paused():
                    adapter.stop_worker(owner, boundary, sample)
                else:
                    adapter.publish(sample, 'Draining whisper')
            else:
                adapter.publish(sample, stage)
            return
        if not large and stage in ('Return to 4B', 'Pause whisper') and any(
                gate.get('active') != 0 or gate.get('closed') is not False
                for gate in current['gates'].values()):
            adapter.publish(sample, 'Waiting for idle workloads')
            return
        if stage == 'Return to 4B':
            if adapter.controller('AWAC-Production', 'residency-unload').get('accepted') is not True:
                raise RuntimeError('AWAC did not accept 4B fallback')
        if stage != 'Pause whisper':
            adapter.publish(sample, stage)
            return
        if not large and data.get('WhisperSubs') != 'Open | 0 ticket(s)':
            adapter.publish(sample, 'Waiting for idle Whisper')
            return
        boundary = adapter.Boundary(STATE / 'whisper.db')
        current_worker = adapter.worker()
        if not current_worker['State']['Running'] or current_worker['State'].get('Health', {}).get('Status') != 'healthy':
            return
        if json.loads(adapter.docker('exec', 'local-uptime-kuma', 'sqlite3', '-readonly', '-json', '/app/data/kuma.db',
                             'SELECT active FROM maintenance WHERE id=5;')) != [{'active': 0}]:
            return
        owner = current_worker['Id']
        with boundary.tx() as db:
            if db.execute('SELECT closed FROM gate WHERE id=1').fetchone()[0]:
                return
            if not large and db.execute('SELECT 1 FROM tickets LIMIT 1').fetchone():
                return
            with RECEIPT.open('x', encoding='utf-8') as stream:
                json.dump({'worker': owner, 'started': time.time()}, stream)
            db.execute('UPDATE gate SET closed=1 WHERE id=1')
        if not boundary.paused():
            adapter.publish(sample, 'Draining whisper')
            return
        adapter.stop_worker(owner, boundary, sample)
    finally:
        api.CloseHandle(lock)


if __name__ == '__main__':
    if len(sys.argv) != 1:
        raise SystemExit(2)
    from contextlib import redirect_stderr, redirect_stdout
    with (STATE / 'gaming-whispersubs-latest.log').open('w', encoding='utf-8') as log, redirect_stdout(log), redirect_stderr(log):
        try:
            run(load_adapter())
        except Exception:
            traceback.print_exc()
            raise SystemExit(1)
