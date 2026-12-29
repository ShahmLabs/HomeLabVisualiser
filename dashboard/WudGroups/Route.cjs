/**
 * Name: Route.cjs
 * Component: HomeLabVisualiser
 * Summary: Select a WUD dashboard group for a local container.
 * Description: Match the watcher, registry and image name against built-in routes and Manual.json.
 * Maintainer: HomeLab
 * Execution: CommonJS module loaded by WUD
 * Trigger: Dashboard action discovery
 * Parameters: route accepts a container record. fixedChannel accepts a service name.
 * Dependencies: Node.js and Manual.json
 * Permissions: Read access to the adjacent policy file
 * Inputs: Service names, watcher and registry metadata
 * Outputs: Group names, a fixed-channel flag and the matching route or undefined
 * Logging: None
 * ExitCodes: Module load errors propagate to the caller.
 * SideEffects: Reads Manual.json at load time.
 * Recovery: Restore the matching module and policy together and rerun TestRoutes.ps1.
 * Example: node -p "require('./Route.cjs').groups"
 */
'use strict';
const services = {
    'local-prowlarr': ['indexers', 'lscr.public', 'linuxserver/prowlarr'],
    'local-sonarr': ['media', 'lscr.public', 'linuxserver/sonarr'],
    'local-radarr': ['media', 'lscr.public', 'linuxserver/radarr'],
    'local-lidarr': ['media', 'lscr.public', 'linuxserver/lidarr'],
    'local-audiobookshelf': ['libraries', 'ghcr.public', 'advplyr/audiobookshelf'],
    kavita: ['libraries', 'ghcr.public', 'kareadita/kavita'],
    qbittorrent: ['downloads', 'lscr.public', 'linuxserver/qbittorrent'],
    'open-webui': ['webui', 'ghcr.public', 'open-webui/open-webui']
};
const manual = require('./Manual.json');
for (const [name, {group,repo,local}] of Object.entries(manual)) {
    const ghcr = repo.startsWith('ghcr.io/');
    services[name] = [group, ghcr ? 'ghcr.public' : 'hub.public',
        local || (ghcr ? repo.slice(8) : repo.includes('/') ? repo : 'library/' + repo)];
}
exports.groups = [...new Set(Object.values(services).map(row => row[0]))];
exports.fixedChannel = name => Boolean(manual[name]?.local) || name === 'dockge' || manual[name]?.repo === 'mongo' ||
    ['postgres','redis','mariadb','aio'].includes(manual[name]?.group);
exports.route = c => {
    const row = services[c?.name];
    if (Array.isArray(row) && c.watcher === 'local' && c.image?.registry?.name === row[1] &&
        c.image.name === row[2]) return row[0];
};

// Compare the upstream index with the base used for the local build, never with the wrapper image.
exports.localBuild = c => exports.route(c) && manual[c.name]?.local;
exports.localVersion = async (c, registry) => {
    const rule = manual[c.name];
    const image = c.image;
    const tag = image.tag.value;
    const current = image.digest.repo === rule.initial ? rule.base :
        /^wud-[a-f0-9]{64}$/.test(tag) ? 'sha256:' + tag.slice(4) : undefined;
    if (!current) throw Error('Unknown local image baseline');
    const upstream = {...image, name:rule.repo, tag:{value:rule.tag}};
    const remote = await registry.getImageManifestDigest(upstream);
    // Some registries only return platform digests. Compare like for like.
    const digest = remote?.indexDigest || remote?.digest;
    const installed = remote?.indexDigest ? current : (await registry.getImageManifestDigest(upstream, current))?.digest;
    if (![digest, installed].every(d => /^sha256:[a-f0-9]{64}$/.test(d))) throw Error('Missing upstream digest');
    image.digest.watch = true;
    image.digest.value = installed;
    return {tag, digest};
};
