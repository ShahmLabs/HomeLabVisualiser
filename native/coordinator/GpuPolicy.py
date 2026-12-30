"""HLV's scheduled GPU policy. Keep the reviewed AWAC controller and WhisperSubs adapters."""
import ctypes
import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess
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


def coding_request():
    # The desktop holds this session-local event only while submitting a coding load.
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.OpenEventW.restype = ctypes.c_void_p
    handle = kernel.OpenEventW(0x100000, False, r'Local\HomeLab.AWAC.ReserveCodingGpu')
    if not handle:
        if ctypes.get_last_error() == 2:
            return False
        raise ctypes.WinError(ctypes.get_last_error())
    kernel.CloseHandle(ctypes.c_void_p(handle))
    return True


def needs_coding_gpu(residency):
    # AWAC retains the requested context only while it plans to restore after VRAM pressure.
    return (residency.get('pressure_hold') is True and residency.get('context') in (65536, 131072)
            or residency['profile'] == 'large' and residency['state'] == 'loaded'
            or residency.get('target') == 'large' and residency['state'] in ('loading', 'recovering'))


def decide(previous, now, playing, ram, gpu, residency, receipt, preload=False):
    if preload or needs_coding_gpu(residency):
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


def owned_running(adapter, owner):
    current = adapter.worker()
    if current['Id'] != owner:
        raise RuntimeError('WhisperSubs pause owner changed')
    state = current['State']
    if state['OOMKilled'] or (not state['Running'] and (state['Status'] != 'exited' or state['ExitCode'] != 0)):
        raise RuntimeError('WhisperSubs did not exit cleanly')
    if state['Running'] and (state['Status'] != 'running' or state['Paused'] or state['Restarting']):
        raise RuntimeError('WhisperSubs is not available for a transition')
    return state['Running']


def stop_worker(adapter, owner):
    if not owned_running(adapter, owner):
        return
    try:
        adapter.docker('stop', '--timeout', '25', owner)
    except (OSError, subprocess.SubprocessError):
        # A lost reply is ambiguous. Only accept a verified clean exit of this same worker.
        if owned_running(adapter, owner):
            raise
        return
    if owned_running(adapter, owner):
        raise RuntimeError('WhisperSubs is still running')


def manage_reservation(adapter, owner, boundary, sample, resume):
    try:
        was_running = owned_running(adapter, owner)
        if not resume:
            # Controller recovery can reopen admission during a reservation.
            boundary.pause()
        if boundary.active():
            adapter.publish(sample, 'Draining whisper')
            return
        if not resume and was_running:
            adapter.kuma(True)
            latest = adapter.controller('AWAC-Production', 'native-storage-status')
            telemetry = adapter.controller('AWAC-Telemetry', 'telemetry')
            if latest['fenced'] or not latest['gateway']['admitting'] or telemetry.get('Training lease') != 'None recorded':
                raise RuntimeError('Maintenance or training began during reservation')
            large = needs_coding_gpu(telemetry['Native residency'])
            resume = not large and not coding_request() and (not adapter.gaming() or latest['gateway']['active'])
            if not resume:
                if not boundary.paused():
                    adapter.publish(sample, 'Draining whisper')
                    return
                stop_worker(adapter, owner)
        if resume:
            if not owned_running(adapter, owner):
                adapter.docker('start', owner)
            adapter.healthy(owner)
            boundary.restore(False)
    except Exception:
        # Keep the receipt for recovery. Never restart an abnormal exit.
        adapter.kuma(False)
        raise
    if resume:
        adapter.kuma(False)
        RECEIPT.unlink()
    elif was_running:
        record = json.loads(RECEIPT.read_bytes())
        record.update(gpu_free_before_mib=sample['gpuMiB'], gpu_free_after_mib=adapter.gpu_free())
        adapter.save_receipt(record)
    adapter.publish(sample, 'Normal' if resume else 'Whisper paused')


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
        requested = time.time()
        preload = coding_request()
        large = needs_coding_gpu(telemetry) or preload
        if not large and record is None and (current['gateway']['active'] or
                (not playing and previous.get('stage', 'Normal') == 'Normal')):
            return
        now = int(time.time())
        available = adapter.gpu_free()
        ram = adapter.free_ram()
        sample = dict(at=now, ramMiB=ram, gpuMiB=available, gaming=playing, large=large)
        if preload:
            sample['preload'] = requested
        stage = decide(previous, now, playing, ram, available, telemetry, record, preload)
        if record is not None:
            boundary = adapter.Boundary(STATE / 'whisper.db')
            manage_reservation(adapter, record['worker'], boundary, sample, stage == 'Resume whisper')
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
        if preload and not owned_running(adapter, current_worker['Id']):
            adapter.publish(sample, 'Whisper already stopped')
            return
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
        manage_reservation(adapter, owner, boundary, sample, False)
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
