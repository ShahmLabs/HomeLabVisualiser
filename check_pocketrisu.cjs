// Runs in the pinned PocketRisu image with a read-only source and a private tmpfs.
const fs = require('node:fs');
const {createHash} = require('node:crypto');
const {execFileSync, spawn} = require('node:child_process');
const {setTimeout: wait} = require('node:timers/promises');
const sha = data => createHash('sha256').update(data).digest();
const entries = [];
let bytes = 0;

function copySave(dir, depth) {
    if (depth > 16) throw Error();
    fs.mkdirSync(dir);
    for (const name of fs.readdirSync('/app/' + dir)) {
        const path = dir + '/' + name;
        const source = '/app/' + path;
        const stat = fs.lstatSync(source);
        if (entries.length >= 4096) throw Error();
        const key = Buffer.from(path.slice('save/'.length) + '\0');
        if (stat.isDirectory()) {
            entries.push([key, Buffer.alloc(0)]);
            copySave(path, depth + 1);
        } else {
            if (!stat.isFile() || stat.nlink !== 1 || (bytes += stat.size) > 192*1024**2) throw Error();
            fs.copyFileSync(source, path, fs.constants.COPYFILE_EXCL);
            entries.push([key, sha(fs.readFileSync(path))]);
        }
    }
}

async function check() {
    const mounts = fs.readFileSync('/proc/mounts', 'utf8').split('\n').map(line => line.split(' '));
    if (!mounts.some(([,path,type]) => path === '/work' && type === 'tmpfs') ||
        !mounts.some(([,path,,flags]) => path === '/app/save' && flags.split(',').includes('ro'))) return;
    process.chdir('/work');
    copySave('save', 0);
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
        ['webview-scroll.cjs','fddcf8630f3dc1d7ae01b04e96192cb1a88d0ebd40b4e529c53639f95af5a25f'],
        ['scene-memory.cjs','0065bafa541406fa4ed8c6cd9c1428c8a76cb846007bacaa64ce6ace8cf52cec']
    ]) {
        fs.copyFileSync('/app/' + name, name);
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
                        process.stdout.write('Verified');
                        return;
                    }
                }
            } catch { /* Startup or file handles may still be in transition. */ }
        }
    } finally { app.kill('SIGKILL'); }
}

check().catch(() => { process.exitCode = 1; });
