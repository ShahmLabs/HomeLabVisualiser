/**
 * Summary: Check saved data inside the pinned PocketRisu image.
 * Description: Check saved data inside the pinned PocketRisu image. Run a private application probe when requested.
 * Name: check_pocketrisu.cjs
 * Component: HomeLabVisualiser
 * Maintainer: HomeLab
 * Execution: Application
 * Trigger: Compose recovery checker
 * Parameters: Caller supplies mode, expected manifest and script hashes, plus an optional probe flag.
 * Dependencies: Node.js and the pinned PocketRisu image
 * Permissions: Disposable checker account
 * Inputs: Read-only game data and expected digests
 * Outputs: Verification output for the Compose caller
 * Logging: Checker process output
 * ExitCodes: 1 for rejected checks that throw. Caller must also validate output.
 * SideEffects: Uses private temporary storage and a child application process
 * Recovery: Discard the checker and retry with the verified backup
 * Example: Invoke from the Compose PocketRisu recovery check
 */
// Runs in the pinned PocketRisu image with a read-only source and a private tmpfs.
const fs = require('node:fs');
const {createHash} = require('node:crypto');
const {execFileSync, spawn} = require('node:child_process');
const {setTimeout: wait} = require('node:timers/promises');
const sha = data => createHash('sha256').update(data).digest();
const entries = [];
let bytes = 0;

const restoring = process.argv[1] === 'recovery';
function checkSave(dir, depth) {
    if (depth > 16) throw Error();
    if (!restoring) fs.mkdirSync(dir);
    const base = restoring ? '' : '/app/';
    for (const name of fs.readdirSync(base + dir)) {
        const path = dir + '/' + name;
        const source = base + path;
        const stat = fs.lstatSync(source);
        if (entries.length >= 4096) throw Error();
        const key = Buffer.from(path.slice('save/'.length) + '\0');
        if (stat.isDirectory()) {
            entries.push([key, Buffer.alloc(0)]);
            checkSave(path, depth + 1);
        } else {
            if (!stat.isFile() || stat.nlink !== 1 || (bytes += stat.size) > 192*1024**2) throw Error();
            if (!restoring) fs.copyFileSync(source, path, fs.constants.COPYFILE_EXCL);
            entries.push([key, sha(fs.readFileSync(path))]);
        }
    }
}

async function check() {
    const mounts = fs.readFileSync('/proc/mounts', 'utf8').split('\n').map(line => line.split(' '));
    if (!mounts.some(([,path,type]) => path === '/work' && type === 'tmpfs') ||
        (!restoring && !mounts.some(([,path,,flags]) => path === '/app/save' && flags.split(',').includes('ro')))) return;
    process.chdir('/work');
    if (restoring) {
        execFileSync('/usr/bin/tar', ['-xzf','-','--no-same-owner','--no-same-permissions'],
            {stdio:['inherit','ignore','ignore'],timeout:12000});
        if (!fs.lstatSync('save').isDirectory()) return;
    }
    checkSave('save', 0);
    const manifest = createHash('sha256');
    for (const [name, digest] of entries.sort((a,b) => Buffer.compare(a[0],b[0]))) {
        manifest.update(name).update(digest);
    }
    if (manifest.digest('hex') !== process.argv[2]) return;
    fs.mkdirSync('dist/assets', {recursive:true});
    fs.copyFileSync('/app/dist/index.html', 'dist/index.html');
    for (const name of fs.readdirSync('/app/dist/assets')) {
        fs.symlinkSync('/app/dist/assets/' + name, 'dist/assets/' + name);
    }
    for (const [name, hash] of [
        ['webview-scroll.cjs',process.argv[3]],
        ['scene-memory.cjs',process.argv[4]]
    ]) {
        if (!restoring) fs.copyFileSync('/app/' + name, name);
        if (sha(fs.readFileSync(name)).toString('hex') !== hash) return;
        execFileSync(process.execPath, [name], {stdio:'ignore',timeout:5000});
    }
    const app = spawn(process.execPath, ['/app/server/node/server.cjs'], {stdio:'ignore'});
    try {
        for (let i=0; i<50 && app.exitCode === null; i++) {
            await wait(250);
            try {
                const res = await fetch('http://127.0.0.1:6001/', {redirect:'error',signal:AbortSignal.timeout(1200)});
                if (res.status !== 200) continue;
                const html = await res.text();
                if (!html.includes('id="scene-map"') || !html.includes('/assets/reading-')) return;
                const dir = '/proc/' + app.pid + '/fd/';
                for (const fd of fs.readdirSync(dir)) {
                    const path = fs.readlinkSync(dir + fd);
                    if (!path.startsWith('/work/save/')) continue;
                    const header = Buffer.alloc(16);
                    const file = fs.openSync(path, 'r');
                    try { fs.readSync(file, header); } finally { fs.closeSync(file); }
                    if (header.toString() === 'SQLite format 3\0') {
                        // Allow the first Docker startup probe (5 s) and its HTTP timeout (3 s).
                        if (process.argv[5] === 'probe') await wait(9000);
                        process.stdout.write('Verified');
                        return;
                    }
                }
            } catch { /* Startup or file handles may still be in transition. */ }
        }
    } finally { app.kill('SIGKILL'); }
}

check().catch(() => { process.exitCode = 1; });
