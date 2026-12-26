"""Summary: Manual-only registry services called under the V19 locks and signed request gate.
Description: Check the running services against the manual update policy or apply a signed request through the dispatcher.
Parameters: --audit checks the policy. Deployment requires name, identity, source, digest and request in that order.
Example: python -I -B Manual.py --audit

Name: Manual.py
Component: HomeLabVisualiser
Maintainer: HomeLab
Execution: Called by the V19 runner
Trigger: V19 dispatcher
Dependencies: Python 3 and the local dispatcher
Permissions: Deployment account with access to the protected service files
Inputs: Dashboard request, service name, identity, source and digest
Outputs: Audit findings or deployment status
Logging: V19 report and worker output
ExitCodes: Zero on success. Failures raise an exception or return a nonzero status.
SideEffects: May replace a service under a verified request.
Recovery: Inspect the deployment receipt and follow the service rollback procedure.
"""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent
ROOT = Path(r'D:\Docker\Maintenance\WUD-Custom-Updates')
MAP = ROOT.parent / 'Canonical-Docker-Deploy/deployment-map.json'
BLOCK = ROOT / 'deployment-blocked.json'
POLICY = json.loads((HERE / 'Manual.json').read_bytes())
ALPINE = 'sha256:49340b346798875b5592e5d420241f2f9cfba5f47e62ebb1446a1b34734e898f'
EXTERNAL = {
    'artex': Path(r'C:\Users\LabUser\Documents\ARTEX\docker-compose.yml'),
    'pocketrisu': Path(r'D:\Docker\Compose\pocketrisu\compose.yaml'),
    'dashboarr': Path(r'D:\Docker\Compose\dashboarr\compose.yaml'),
}


def require(ok, reason):
    if not ok:
        raise RuntimeError(reason)


def docker(*args, timeout=90):
    proc = subprocess.run(['docker.exe', '--context', 'desktop-linux', *args],
                          capture_output=True, timeout=timeout)
    require(not proc.returncode, 'Docker failed: ' + args[0])
    return proc.stdout.decode('utf-8').strip()


def inspect(name):
    row, = json.loads(docker('container', 'inspect', name))
    require(row['Name'] == '/' + name, 'Name mismatch')
    return row


def healthy(row):
    state = row['State']
    return state['Running'] and not state['Restarting'] and state.get('Health', {}).get('Status') == 'healthy'


def mounts(row):
    def source(m):
        if m['Type'] == 'volume':
            return m['Name']
        path = m['Source'].replace('\\', '/')
        return re.sub(r'^/run/desktop/mnt/host/d/', 'D:/', path)

    return {m['Destination']: source(m)
            for m in row['Mounts'] if m['RW']}


def check_live(name, row):
    rule = POLICY[name]
    labels = row['Config']['Labels']
    require(healthy(row) and labels['com.docker.compose.project'] == rule['project']
            and labels['com.docker.compose.service'] == rule['service'], 'Service identity or health drift')
    require(mounts(row) == rule['mounts'], 'Writable data mapping drift')
    require(not row['HostConfig']['Privileged'], 'Unexpected privileged service')
    image, = json.loads(docker('image', 'inspect', row['Image']))
    require(any(d.startswith(rule['repo'] + '@sha256:') for d in image['RepoDigests']), 'Repository drift')
    return image


def write(path, value):
    temp = path.with_suffix('.tmp-' + str(os.getpid()))
    with temp.open('x', encoding='utf-8') as f:
        json.dump(value, f, indent=2)
        f.flush()
        os.fsync(f.fileno())
    os.replace(temp, path)


def canonical(name):
    rule = POLICY[name]
    project = rule['project']
    original = MAP.read_bytes()
    mapping = json.loads(original)
    if project in EXTERNAL:
        path = EXTERNAL[project]
        entry = dict(Directory=str(path.parent), Files=[str(path)])
    else:
        entry, = [e for e in mapping if e['Project'] == project and rule['service'] in e['Services']]
    command = ['compose', '-p', project, '--project-directory', entry['Directory']]
    for file in entry['Files']:
        command.extend(['-f', file])
    return command, original, mapping, entry


def resolve(cmd, name):
    cfg = json.loads(docker(*cmd, 'config', '--format', 'json'))
    rule = POLICY[name]
    service = cfg['services'][rule['service']]
    actual = {}
    for m in service.get('volumes', []):
        if m.get('read_only'):
            continue
        src = m['source']
        if m['type'] == 'volume':
            src = cfg['volumes'][src]['name']
        actual[m['target']] = src.replace('\\', '/')
    require(actual == rule['mounts'], 'Compose data path drift')
    networks = sorted(cfg['networks'][n]['name'] for n in service['networks'])
    require(not service.get('privileged') and not service.get('post_start')
            and not service.get('pre_stop'), 'Unsafe service configuration')
    return service, networks


def projection(name, row):
    command, *_ = canonical(name)
    service, networks = resolve(command, name)
    require(networks == sorted(row['NetworkSettings']['Networks']), 'Network drift')
    require(all(k + '=' + str(v).replace('$$', '$') in row['Config']['Env']
                for k, v in service.get('environment', {}).items() if v is not None), 'Environment drift')
    # Image and explicit channel are checked separately for each click.
    service.pop('image')
    return hashlib.sha256(json.dumps(service, sort_keys=True).encode()).hexdigest()


def monitors(ids):
    if not ids:
        return {}
    query = ("select m.id,m.active,m.interval,h.id as beat,h.status,"
             "round((julianday('now')-julianday(h.time))*86400) as age "
             "from monitor m join heartbeat h on h.id=(select max(id) from heartbeat where monitor_id=m.id) "
             "where m.id in (" + ','.join(str(int(i)) for i in ids) + ')')
    rows = json.loads(docker('exec', 'local-uptime-kuma', 'sqlite3', '-readonly', '-json', '/app/data/kuma.db', query))
    require(sorted(ids) == sorted(r['id'] for r in rows), 'Kuma scope missing')
    require(all(r['active'] and r['status'] == 1 and -5 <= r['age'] <= max(180, r['interval'] + 60)
                for r in rows), 'Kuma baseline failed')
    return {r['id']: r['beat'] for r in rows}


def check_idle(name):
    if name.startswith('ollama'):
        require(len(docker('exec', name, 'ollama', 'ps').splitlines()) == 1, 'Models in use')
    if POLICY[name]['group'] == 'postgres':
        count = docker('exec', name, 'sh', '-ec',
                       'psql -U "$POSTGRES_USER" -d postgres -Atc "select count(*) from pg_stat_activity where client_addr is not null"')
        require(count == '0', 'Active PostgreSQL clients')
    if name == 'databases-redis-1':
        clients = docker('exec', name, 'redis-cli', 'client', 'list')
        require(len(clients.splitlines()) == 1 and 'cmd=client' in clients, 'Active Redis clients')


def awac(action, **params):
    from win_pipe import client
    reply = client('AWAC-Production', dict(action=action, **params), timeout=180)
    require(reply.get('ok') is True, 'AWAC rejected ' + action)
    return reply['result']


def mode(expected):
    require(awac('status') == dict(mode=expected, target=None, ready=True, fault=False), 'AWAC mode drift')


def wait_service(name, image, networks):
    end = time.monotonic() + 180
    while time.monotonic() < end:
        row = inspect(name)
        require(row['Image'] == image and row['State']['Running'] and not row['RestartCount'], 'Image or restart drift')
        if healthy(row):
            check_live(name, row)
            require(sorted(row['NetworkSettings']['Networks']) == networks, 'Network verification failed')
            return row
        time.sleep(3)
    raise RuntimeError('Docker health timeout')


def window(directory, name, mid=0):
    result = subprocess.run([sys.executable, '-I', '-B', str(HERE / 'Window.py'), name, str(mid),
                             str(directory / 'media-kuma.json')], capture_output=True, timeout=180, check=True)
    return int(result.stdout) if not mid else 0


def archive(volume, name, restore=False):
    for number, source in enumerate(POLICY[name]['mounts'].values()):
        kind = 'bind' if ':/' in source else 'volume'
        mount = f'type={kind},src={source},dst=/data'
        backup = f'type=volume,src={volume},dst=/snapshot'
        part = f'{name}-{number}.tar'
        if restore:
            script = '''cd /snapshot
sha256sum -c "$1.sha256"
tar -tf "$1" >/dev/null
umask 077
tar -cpf "failed-$1" -C /data .
tar -tf "failed-$1" >/dev/null
find /data -mindepth 1 -maxdepth 1 -exec rm -rf -- {} +
tar -xpf "$1" -C /data'''
        else:
            mount += ',readonly'
            script = '''cd /snapshot
umask 077
test ! -e "$1"
tar -cpf "$1" -C /data .
tar -tf "$1" >/dev/null
sha256sum "$1" > "$1.sha256"
sha256sum -c "$1.sha256"'''
        docker('run', '--rm', '--network', 'none', '--pull', 'never', '--mount', mount,
               '--mount', backup, ALPINE, 'sh', '-ec', script, 'archive', part, timeout=600)


def audit():
    result = {}
    for name, rule in POLICY.items():
        row = inspect(name)
        check_live(name, row)
        result[name] = projection(name, row)
        monitors(rule['monitors'])
    return result


def run_ollama(image, previous, networks):
    # The controller owns Docker replacement, topology verification, admission and recovery.
    from wud_baseline import accepted
    state = Path(r'C:\Program Files\HomeLab\AWAC\Controller\state')
    require(not accepted(state), 'AWAC reservation baseline requires coordinated migration')
    mode('normal')
    check_idle('ollama')
    awac('maintenance')
    try:
        mode('maintenance')
        require(inspect('ollama')['Image'] == previous, 'Ollama changed')
        require(awac('update', image=image)['image'] == image, 'AWAC image mismatch')
        wait_service('ollama', image, networks)
    except (TimeoutError, subprocess.TimeoutExpired):
        raise
    except Exception:
        # Roll back only our own transaction, never another operator's pending update.
        import sqlite3
        from contextlib import closing
        pending = None
        if (state / 'update.db').exists():
            with closing(sqlite3.connect((state / 'update.db').as_uri() + '?mode=ro', uri=True)) as db:
                pending = db.execute('select old,new from update_intent').fetchone()
        if pending:
            require(pending == (previous, image), 'AWAC transaction changed')
            awac('update-rollback')
        elif inspect('ollama')['Image'] == image:
            awac('update', image=previous)
        wait_service('ollama', previous, networks)
        awac('normal')
        mode('normal')
        return False
    awac('normal')
    mode('normal')
    return True


def restart(rows):
    for name, row in reversed(list(rows.items())):
        current = inspect(name)
        require(current['Id'] == row['Id'], 'Dependency changed')
        if not current['State']['Running']:
            docker('start', current['Id'])
        deadline = time.monotonic() + 180
        while True:
            current = inspect(name)
            if current['State']['Running'] and ('Health' not in row['State'] or healthy(current)):
                break
            require(time.monotonic() < deadline, 'Dependency readiness timeout')
            time.sleep(3)


def stop(name, row):
    require(inspect(name)['Id'] == row['Id'], 'Replaced before stop')
    docker('stop', '--time', '90', row['Id'], timeout=120)
    require(not inspect(name)['State']['Running'], 'Stop failed')


def deploy(name, old, new, ref, directory, volume, networks):
    rule = POLICY[name]
    project, service = rule['project'], rule['service']
    cmd, before, mapping, entry = canonical(name)
    original, _ = resolve(cmd, name)
    previous = old['Image']
    prior, = json.loads(docker('image', 'inspect', previous))
    rollback = next(d for d in prior['RepoDigests'] if d.startswith(rule['repo'] + '@sha256:'))
    old_ref = old['Config']['Image'].split('@')[0]
    if old_ref.startswith(rule['repo'] + ':'):
        rollback = old_ref + '@' + rollback.split('@')[1]
    overlays = {}
    for file, image in [('candidate', ref), ('rollback', rollback)]:
        path = directory / (file + '.json')
        write(path, {'services': {service: {'image': image}}})
        command = cmd + ['-f', str(path)]
        resolved, links = resolve(command, name)
        require(resolved == dict(original, image=image) and links == networks, 'Overlay changes more than image')
        overlays[file] = command
    (directory / 'deployment-map.before.json').write_bytes(before)
    peers = {n: inspect(n) for n in rule['stop']}
    for row in peers.values():
        require(row['State']['Running'] and row['Config']['Labels']['com.docker.compose.project'] == project,
                'Dependency ownership changed')
    # Storage migrations by PhotoPrism can touch MariaDB as well as the application directory.
    database = 'photoprism-mariadb'
    data = [name]
    if name == 'photoprism':
        db = inspect(database)
        check_live(database, db)
        data.append(database)
    require(not docker('volume', 'ls', '--filter', 'name=^' + volume + '$', '-q'), 'Backup name in use')
    require(docker('volume', 'create', '--label', 'wud.manual.backup=true', volume) == volume, 'Volume creation failed')
    attempted = False
    up = ['up', '-d', '--no-deps', '--no-build', '--pull', 'never', '--force-recreate', service]
    try:
        for n, row in peers.items():
            stop(n, row)
        check_idle(name)
        stop(name, old)
        if name == 'photoprism':
            stop(database, db)
        for target in data:
            archive(volume, target)
        if name == 'photoprism':
            restart({database: db})
        require(MAP.read_bytes() == before, 'Deployment map changed')
        require(resolve(overlays['candidate'], name) == (dict(original, image=ref), networks), 'Compose changed')
        attempted = True
        docker(*overlays['candidate'], *up, timeout=180)
        wait_service(name, new, networks)
        restart(peers)
        if project not in EXTERNAL:
            require(MAP.read_bytes() == before, 'Deployment map changed')
            entry['Files'].append(str(directory / 'candidate.json'))
            write(MAP, mapping)
    except subprocess.TimeoutExpired:
        # Docker may still be writing. Retain the breaker and receipt for reconciliation.
        raise
    except Exception:
        if attempted:
            present = docker('container', 'ls', '-aq', '--filter', 'name=^/' + name + '$')
            current = inspect(name) if present else None
            if current:
                require(current['Image'] in (new, previous) and mounts(current) == rule['mounts']
                        and current['Config']['Labels']['com.docker.compose.project'] == project, 'Unrelated container')
            for n, row in peers.items():
                if inspect(n)['State']['Running']:
                    stop(n, row)
            if current and current['State']['Running']:
                stop(name, current)
            if name == 'photoprism' and inspect(database)['State']['Running']:
                stop(database, db)
            for target in data:
                archive(volume, target, restore=True)
            if name == 'photoprism':
                restart({database: db})
            require(resolve(overlays['rollback'], name) == (dict(original, image=rollback), networks), 'Rollback drift')
            docker(*overlays['rollback'], *up, timeout=180)
            wait_service(name, previous, networks)
            if project not in EXTERNAL and MAP.read_bytes() == before:
                entry['Files'] = json.loads(before.decode('utf-8-sig'))[mapping.index(entry)]['Files']
                entry['Files'].append(str(directory / 'rollback.json'))
                write(MAP, mapping)
        else:
            if name == 'photoprism':
                restart({database: db})
            restart({name: old})
        restart(peers)
        return False
    return True


def main(name, identity, source, digest, request):
    rule = POLICY[name]
    require(re.fullmatch('[a-f0-9]{32}', request) and re.fullmatch('sha256:[a-f0-9]{64}', digest), 'Request format')
    repo, tag = source.rsplit(':', 1)
    require(repo == rule['repo'] and (tag == rule['tag'] or
            (rule['group'] == 'proxy' and re.fullmatch(r'2\.\d+\.\d+', tag))), 'Channel mismatch')
    old = inspect(name)
    check_live(name, old)
    require(identity == old['Id'] and not BLOCK.exists(), 'Stale request or deployment breaker')
    if name != 'ollama':
        docker('image', 'inspect', ALPINE)  # Backup runs with --pull never after stopping the service.
    pins = json.loads((HERE / 'Services.json').read_bytes())
    require(pins[name] == projection(name, old), 'Unreviewed Compose changes')
    networks = sorted(old['NetworkSettings']['Networks'])
    target, = json.loads(docker('image', 'inspect', repo + '@' + digest))
    previous, new = old['Image'], target['Id']
    require(new != previous and target['Os'] == 'linux' and target['Architecture'] == 'amd64', 'Invalid candidate')
    if not resolve(canonical(name)[0], name)[0].get('healthcheck'):
        require(target['Config'].get('Healthcheck', {}).get('Test', ['NONE'])[0] != 'NONE', 'Healthcheck missing')
    # The database must be idle after its declared clients have stopped.
    if not (rule['group'] == 'postgres' and rule['stop']):
        check_idle(name)
    ids = rule['monitors']
    monitors(ids)
    directory = ROOT / 'managed-receipts' / ('manual-' + request)
    directory.mkdir()
    volume = 'wud-backup-' + request
    tag = 'local/update-recovery:' + name + '-' + request
    docker('image', 'tag', previous, tag)
    require(docker('image', 'inspect', tag, '--format', '{{.Id}}') == previous, 'Recovery tag mismatch')
    record = dict(Container=name, Previous=previous, Candidate=new, RecoveryTag=tag,
                  Backup=volume if name != 'ollama' else 'AWAC', Status='TransactionInProgress')
    receipt = directory / 'receipt.json'
    write(receipt, record)
    write(directory / 'media-kuma.json', {name: {'Monitors': ids}})
    mid = window(directory, name) if ids else 0
    try:
        require(healthy(inspect(name)) and inspect(name)['Id'] == identity, 'Service changed')
        with BLOCK.open('x') as f:
            json.dump(dict(Container=name, Receipt=str(directory), Status=record['Status']), f)
        if name == 'ollama':
            ok = run_ollama(new, previous, networks)
        else:
            ok = deploy(name, old, new, source + '@' + digest, directory, volume, networks)
        wait_service(name, new if ok else previous, networks)
        record['Status'] = 'Healthy' if ok else 'RollbackHealthy'
        write(receipt, record)
    finally:
        if mid:
            window(directory, name, mid)
    require(json.loads(BLOCK.read_bytes())['Receipt'] == str(directory), 'Breaker ownership drift')
    BLOCK.unlink()
    require(ok, 'Candidate failed and was rolled back')


if __name__ == '__main__':
    sys.path.insert(0, r'C:\Program Files\HomeLab\AWAC\Controller')
    if sys.argv[1:] == ['--audit']:
        print(json.dumps(audit(), indent=2))
    else:
        main(*sys.argv[1:])
