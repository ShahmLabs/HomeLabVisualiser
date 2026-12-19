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
exports.groups = [...new Set(Object.values(services).map(row => row[0]))];
exports.route = c => {
    const row = services[c?.name];
    if (Array.isArray(row) && c.watcher === 'local' && c.image?.registry?.name === row[1] &&
        c.image.name === row[2]) return row[0];
};
