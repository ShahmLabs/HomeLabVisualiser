/**
 * Summary: Render the HomeLab dashboard.
 * Description: Render the HomeLab dashboard. Handle navigation, inspection and operator actions.
 * Name: app.js
 * Component: HomeLabVisualiser
 * Maintainer: HomeLab
 * Execution: Application
 * Trigger: Browser module load
 * Parameters: No CLI options. Uses document state and UI events.
 * Dependencies: Browser DOM, topology.mjs and collector API
 * Permissions: Local dashboard session
 * Inputs: Inventory, settings and user actions
 * Outputs: Dashboard views and API requests
 * Logging: Browser console and application feedback
 * ExitCodes: Browser module, no process exit status
 * SideEffects: Submits selected actions to the collector
 * Recovery: Reload and check current operation state before retrying
 * Example: Open the desktop dashboard
 */
import {evidence, simulate, project, exportGraph, environmentDraft} from './topology.mjs'

const $ = id => document.getElementById(id)
let startView, startNode
if (location.hash) {
  const [token,view,encoded] = location.hash.slice(1).split('|')
  if (token) sessionStorage.token = token
  history.replaceState(null, '', '/')
  startView = view
  const exit = {map:'leave',brief:'closeBrief',operations:'closeOps',environment:'closeRegistry',compose:'close'}[view]
  if (!token && exit) {
    const button = $(exit)
    const dialog = button.closest('dialog')
    function returnToDashboard(event) {
      event.preventDefault()
      event.stopImmediatePropagation()
      location.replace('/return')
    }
    button.addEventListener('click',returnToDashboard,true)
    dialog.addEventListener('cancel',returnToDashboard)
  }
  if (encoded) {
    try { startNode = new TextDecoder().decode(Uint8Array.from(atob(encoded),c => c.charCodeAt(0))) }
    catch { startNode = null }
  }
}
let snapshot, selected, nodes = {}, edges = [], tracing = false, overview = true
const clock = seconds => new Date(seconds * 1000).toLocaleString()
const stale = source => source.pending || source.error || snapshot.collectorError ||
  (source.reported != null && Date.now()/1000 - source.reported > 14*3600) ||
  Date.now()/1000 - source.observed > 2 * (snapshot.effective?.pollSeconds || 60) + 30
function add(parent, tag, text) {
  const el = document.createElement(tag)
  el.textContent = text
  parent.append(el)
  return el
}
function displayName(name) {
  if (!name) return name
  const path = /^(\/|[A-Za-z]:[\\/])/.test(name)
  if (!path && !name.includes('\\')) return name
  const parts = name.split(/[\\/]/).filter(Boolean)
  return path && parts.length > 1 ? parts.at(-1) + ' · ' + parts.at(-2) : parts.join(' › ') || name
}
function shortName(id) {
  const node = nodes[id]
  return ['program','script','bind'].includes(node.kind) ? node.name.split(/[\\/]/).pop() || node.name : displayName(node.name)
}
function link(parent, id, caption) {
  const n = nodes[id]
  const button = add(parent, 'button', displayName(n.name))
  const info = add(button, 'small', [caption, n.kind, stale(n.source) ? 'stale' : n.health || n.state].filter(Boolean).join(' · '))
  if (stale(n.source) || n.health === 'unhealthy' || ['down','stale'].includes(n.state)) info.className = 'warn'
  if (selected === id) button.className = 'active'
  button.onclick = () => choose(id)
  return button
}
function state(node) {
  return stale(node.source) ? 'stale' : node.health || node.state || 'unknown'
}
function matchingIds() {
  const term = $('query').value.trim().toLowerCase()
  return Object.keys(nodes).filter(id => {
    const {source, ...item} = nodes[id]
    return (!$('kind').value || item.kind === $('kind').value) &&
      (!$('health').value || state(nodes[id]) === $('health').value) &&
      (!$('provider').value || source.key === $('provider').value) &&
      (id + JSON.stringify(item)).toLowerCase().includes(term)
  }).sort((a,b) => nodes[a].name.localeCompare(nodes[b].name))
}
function inventory() {
  $('inventory').replaceChildren()
  const ids = matchingIds()
  $('total').textContent = ids.length + ' of ' + Object.keys(nodes).length + ' components'
  let offset = 0
  function more() {
    for (const id of ids.slice(offset,offset+120)) link($('inventory'), id)
    offset += 120
    if (offset < ids.length) {
      const next = add($('inventory'),'button','Show more')
      next.onclick = () => { next.remove(); more() }
    }
  }
  more()
}
function trace() {
  const box = $('impact')
  box.replaceChildren()
  if (!tracing) return
  if (!nodes[selected] || stale(nodes[selected].source)) {
    add(box,'p','Current evidence unavailable. Wait for a successful scan.')
    return
  }
  const result = simulate(nodes, edges, selected, $('scenario').value, stale)
  const {paths, direct, layers, blocked, unknown, incompleteServices, relatedCounts} = result
  const {tcpPeers,networkPeers,monitors} = relatedCounts
  if (tcpPeers || networkPeers || monitors)
    add(box,'small','Outside impact count · ' + tcpPeers + ' TCP peers · ' + networkPeers + ' network peers · ' + monitors + ' monitors')
  add(box, 'p', direct + ' direct / ' + (paths.size-direct) + ' indirect candidates')
  if (direct > 1) add(box, 'small', 'Shared dependency. Failover has not been verified.')
  if (unknown.length) add(box, 'small', unknown.length + ' stale or missing links excluded.').className = 'warn'
  if (!paths.size) add(box, 'small', 'No current dependency paths found. Unobserved dependencies may exist.')
  if (blocked.length) {
    const warning = add(box, 'details', '')
    add(warning,'summary','Cycle or blocked path (' + blocked.length + ')').className = 'warn'
    for (const id of blocked) link(warning,id,'Review before maintenance')
  } else if (unknown.length || incompleteServices) {
    add(box,'small','Restore order withheld because dependency evidence is incomplete.').className = 'warn'
  } else if (paths.size) {
    const order = add(box,'details','')
    add(order,'summary','Maintenance order')
    add(order,'small','Drain in reverse order. Restore and verify in the order below. Check owners and interlocks first.')
    layers.forEach((layer,i) => {
      const group = add(order,'details','')
      add(group,'summary','Step ' + (i+1) + ' / ' + layer.length + ' components')
      group.ontoggle = () => {
        if (group.open && group.childElementCount === 1)
          for (const id of layer) link(group,id,'Verify readiness')
      }
    })
  }
  const rows = [...paths]
  let offset = 0
  function more() {
    for (const [id, path] of rows.slice(offset, offset + 20)) {
      const detail = add(box,'details','')
      add(detail,'summary',shortName(id)).title = displayName(nodes[id].name)
      const scope = path.depth === 1 ? 'Direct' : 'Indirect'
      add(detail.querySelector('summary'),'small',scope + (path.conditional ? ' / conditional' : ' / dependent'))
      detail.ontoggle = () => {
        if (!detail.open || detail.childElementCount > 1) return
        for (let step = path; step; step = paths.get(step.via.b)) {
          const {a,b,relation,condition,source} = step.via
          add(detail,'div',displayName(nodes[a].name) + ' ' + relation + ' ' + displayName(nodes[b].name))
          add(detail,'small',[source.method,evidence(step.via),clock(source.observed),condition,step.reason].filter(Boolean).join(' / '))
          for (const alt of step.alternatives) link(detail,alt,'Candidate alternative')
        }
        link(detail,id,'Inspect component')
      }
    }
    offset += 20
    if (offset < rows.length) {
      const next = add(box,'button','Show more results')
      next.onclick = () => { next.remove(); more() }
    }
  }
  more()
}
const mediaApp = name => /^(local-(sonarr|radarr|lidarr|prowlarr)|seerr|qbittorrent)$/.test(name)
function updateSummary() {
  const source = snapshot.sources.WUD
  if (!source?.reported) return 'WUD report unavailable'
  const rows = Object.values(source.nodes).filter(row => row.kind === 'update' && row.modified != null)
  const changes = rows.filter(r => ['Digest changed','Source changed'].includes(r.state)).length
  return 'WUD · ' + (stale(source) ? 'Stale · ' : '') + clock(source.reported) +
    ' · ' + changes + ' changes / ' + rows.length + ' entries'
}
function openBoard(board) {
  $('board').value = board
  $('findTile').value = ''
  $('ops').click()
}
$('updates').onclick = () => openBoard('update')
$('resources').onclick = () => {
  $('findTile').value = $('findService').value
  $('board').value = 'resources'
  $('ops').click()
}
function openMedia(id) {
  $('editor').showModal()
  settingsPage('media',id)
}
function monitorTargets() {
  const result = new Map()
  const routes = new Map(edges.filter(e => e.relation === 'proxies to' && !stale(e.source)).map(e => [e.a,e.b]))
  for (const e of edges) {
    if (e.relation !== 'possible monitor target' || stale(e.source) || !nodes[e.b] || stale(nodes[e.b].source)) continue
    const target = routes.get(e.b) || e.b
    if (!nodes[target] || stale(nodes[target].source)) continue
    if (!result.has(target)) result.set(target,[])
    result.get(target).push(e.a)
  }
  return result
}
function showMonitors(parent, ids, inspect) {
  if (!ids?.length) return
  for (const id of ids) {
    const n = nodes[id]
    const row = add(parent,'div','')
    add(row,'button',displayName(n.name)).onclick = () => inspect(id)
    add(row,'small',[state(n),n.mapping,n.protocol.toUpperCase()+' '+n.port,
      n.heartbeat ? clock(n.heartbeat) : 'No heartbeat'].join(' · '))
  }
}
function serviceTable() {
  const {Docker,Stats,DNS,Proxy} = snapshot.sources
  const current = Docker && !stale(Docker)
  const samples = current && Stats && !stale(Stats) ? Stats.samples : null
  const routes = new Map()
  if (current && Proxy && !stale(Proxy) && DNS && !stale(DNS)) {
    for (const {a,b,relation} of Proxy.edges) {
      const route = nodes[a]
      if (relation === 'proxies to' && route?.tls && route.listeners.includes(443) && route.address &&
          /^[a-z0-9-]+\.lab\.home\.arpa$/.test(route.name)) routes.set(b,route.name)
    }
  }
  const term = $('findService').value.trim().toLowerCase()
  const order = $('serviceOrder').value
  const issue = id => nodes[id].state !== 'running' || ['unhealthy','starting'].includes(nodes[id].health)
  const rank = id => order === 'state' ? Number(issue(id)) : order === 'name' ? 0 : samples?.[id]?.[order] ?? -1
  const containers = Object.keys(nodes).filter(id => nodes[id].kind === 'container')
  const ids = containers.filter(id => [nodes[id].name,routes.get(id)].join(' ').toLowerCase().includes(term))
    .sort((a,b) => rank(b)-rank(a) || nodes[a].name.localeCompare(nodes[b].name))
  $('serviceCount').textContent = 'Docker · ' + (current ? containers.filter(id => nodes[id].state === 'running').length + '/' + containers.length + ' running' : 'Unavailable or stale')
  $('serviceSample').textContent = (samples ? 'Stats · ' + clock(Stats.observed) : 'Stats unavailable') +
    (routes.size ? ' · Links use configured HTTPS routes' : '')
  const rows = $('services')
  rows.replaceChildren()
  for (const id of ids) {
    const {name,health,state} = nodes[id]
    const row = add(rows,'tr','')
    const first = add(row,'td','')
    add(first,'button',name).onclick = () => choose(id)
    const status = add(row,'td',current ? state : 'Stale')
    if (current) add(status,'small',health || 'No probe')
    if (!current || issue(id)) status.className = 'warn'
    else if (health === 'healthy') status.className = 'good'
    for (const key of ['cpu','memory']) {
      const value = samples?.[id]?.[key]
      const cell = add(row,'td',Number.isFinite(value) ? value + '%' : '—')
      if (key === 'memory' && samples?.[id]?.usage) cell.title = samples[id].usage
    }
    const actions = add(row,'td','')
    add(actions,'button','Env').onclick = () => environment(id)
    if (mediaApp(name)) add(actions,'button','Settings').onclick = () => openMedia(id)
    if (routes.has(id)) {
      const copy = add(actions,'button','Copy URL')
      copy.title = 'https://' + routes.get(id) + '/'
      copy.onclick = async () => {
        try { await navigator.clipboard.writeText(copy.title); copy.textContent = 'Copied' }
        catch { copy.textContent = copy.title }
      }
    }
  }
  if (!ids.length) add(add(rows,'tr',''),'td',term ? 'No matching services' : 'No containers observed').colSpan = 5
}
$('findService').oninput = $('serviceOrder').onchange = serviceTable
$('home').onclick = () => choose(null)
$('browse').onclick = () => {
  const expanded = $('browse').ariaExpanded !== 'true'
  $('browse').ariaExpanded = String(expanded)
  $('browse').textContent = expanded ? 'Close inventory' : 'Search inventory'
  if (expanded) $('query').focus()
}
function render() {
  if (!overview && !nodes[selected]) {
    overview = true
    tracing = false
  }
  if (overview) selected = Object.keys(nodes).find(id => nodes[id].kind === 'host')
  inventory()
  $('home').disabled = false
  $('home').classList.toggle('active',overview)
  $('overview').hidden = !overview
  $('component').hidden = overview
  for (const id of ['map','facts','impact','title','status']) $(id).replaceChildren()
  document.getElementById("diagram").replaceChildren()
  $('openBrief').disabled = $('explore').disabled = !selected
  if ($('explorer').open) {
    if (!nodes[focusId]) focusId = selected
    if (focusId) drawScene()
    else $('explorer').close()
  }
  showMetrics(selected)
  if (overview) {
    $('updates').textContent = updateSummary() + ' · Review'
    $('title').textContent = displayName(nodes[selected]?.name) || 'Overview'
    $('status').textContent = selected && !stale(nodes[selected].source) ? 'Windows host' : 'Host unavailable or stale'
    if (selected) add($('status'),'button','Inspect host').onclick = () => choose(selected)
    $('space').replaceChildren()
    for (const [id,disk] of Object.entries(nodes)) {
      if (disk.kind !== 'disk' || stale(disk.source) || disk.FreeSpace == null || !disk.Size) continue
      const button = add($('space'),'button',disk.name + ' ' + (disk.FreeSpace/2**30).toFixed(1) + ' GiB free')
      if (100*disk.FreeSpace/disk.Size < snapshot.effective?.diskFreePercent) button.className = 'warn'
      button.onclick = () => choose(id)
    }
    serviceTable()
    trace()
    return
  }
  showRuns(selected)
  if (!selected) return
  diagram()
  const {source, name, kind, ...details} = nodes[selected]
  $('title').textContent = displayName(name)
  $('status').textContent = [kind, details.state, details.health, stale(source) ? 'Stale' : clock(source.observed)].filter(Boolean).join(' · ')
  const summary = snapshot.summaries?.[selected]
  if (summary?.checks) add($('status'),'small',
    'Health checks · ' + (100*summary.passing/summary.checks).toFixed(1) + '% passing · ' +
    summary.passing + '/' + summary.checks + ' equally weighted observations since the hour of ' +
    clock(summary.since) + ' · Gaps excluded')
  const forecast = summary?.used || summary?.memory
  if (forecast && !stale(source) && (kind !== 'container' || !stale(snapshot.sources.Stats))) {
    add($('status'),'small','6-hour ' + (summary.used ? 'disk usage' : 'memory') + ' estimate · ' +
      forecast.estimate + '% ± ' + forecast.spread + ' pp · Linear fit, twice the residual standard deviation · ' +
      forecast.hours + ' hourly averages from ' + clock(forecast.start) + ' to ' + clock(forecast.end))
  }
  for (const [key,value] of Object.entries({identity:selected, method:source.method, ...details})) {
    add($('facts'),'dt',key)
    if (['heartbeat','expires','validFrom','modified','lastEvent','finished'].includes(key) ||
        key === 'started' && kind === 'coordinator') {
      add($('facts'),'dd',value ? clock(value) : 'None observed')
    } else if (Array.isArray(value) && key !== 'environment') {
      const cell = add($('facts'),'dd',value.length ? '' : 'None observed')
      for (const entry of value) add(cell,'div',entry)
    } else if (key === 'received' || key === 'sent') {
      add($('facts'),'dd',value == null ? 'Unavailable' : (value / 2**20).toFixed(2) + ' MiB')
    } else if (key === 'allocatedVRAM' && value != null) {
      add($('facts'),'dd',(value / 2**20).toFixed(0) + ' MiB allocated')
    } else if (key === 'workingSet') {
      add($('facts'),'dd',(value / 2**20).toFixed(1) + ' MiB')
    } else if (key === 'limits') {
      const cell = add($('facts'),'dd','')
      for (const line of resourceLimits(value)) add(cell,'div',line)
      add(cell,'button','Compare resources').onclick = () => openBoard('resources')
    } else if (key === 'environment') {
      const cell = add($('facts'),'dd',value.length ? '' : 'No keys observed')
      for (const variable of value) {
        const button = add(cell,'button',variable)
        button.title = 'Find containers using this key'
        button.onclick = () => {
          $('health').value = $('provider').value = ''
          $('kind').value = 'container'
          $('query').value = JSON.stringify(variable)
          inventory()
        }
      }
    } else if (['Size','FreeSpace'].includes(key) && value != null) {
      add($('facts'),'dd',(value / 2**30).toFixed(1) + ' GiB')
    } else add($('facts'),'dd',value ?? 'Not monitored')
  }
  if (kind === 'device' || kind === 'model')
    add($('status'),'small','Placement and allocation are gateway reports. Active GPU use is unverified.')
  if (kind === 'proxy') {
    add($('status'),'div',details.scheme + '://' + details.upstream + ':' + details.port)
    add($('status'),'small',details.mapping || 'Docker mapping unavailable')
    add($('status'),'small','Configuration only. Traffic and external reachability are unverified.')
  }
  if (kind === 'backup') {
    add($('status'),'small','Directory metadata only. Source inferred from the backup root. Integrity and restore unverified.')
    if (details.sharedDrive) add($('status'),'small',details.sharedDrive).className = 'warn'
  }
  if (kind === 'update') {
    add($('status'),'small',details.modified == null ? 'Not in registry report' :
      'WUD coordinator · File modified ' + clock(details.modified) + ' · ' + details.policy)
    add($('status'),'small','WUD API · ' + (details.apiUpdate || 'Unavailable'))
    add($('status'),'small','Container links match by name only. Check current image identity and policy with the coordinator before maintenance.')
  }
  if (kind === 'script') add($('status'),'small','Static references only. Commands, paths and branches may never execute.')
  if (kind === 'task' && startupTask(name)) add($('status'),'button','Startup settings').onclick = openStartup
  if (kind === 'container' && details.privileged)
    add($('status'),'small','Privileged container. Verify that this workload requires elevated access.').className = 'warn'
  if (kind === 'container') {
    if (mediaApp(name)) add($('status'),'button','Application settings').onclick = () => openMedia(selected)
    add($('status'),'button','Environment').onclick = () => environment(selected)
    const matches = monitorTargets().get(selected)
    if (matches?.length) {
      const panel = add($('status'),'details','')
      add(panel,'summary',matches.length + ' possible Kuma ' + (matches.length === 1 ? 'check' : 'checks') + ' · Endpoint matches')
      showMonitors(panel,matches,choose)
    }
  }
  if (kind === 'certificate')
    add($('status'),'small', 'Configured leaf certificate only. Hostname, trust chain and served certificate are unverified.')
  if (kind === 'listener') add($('status'),'small',details.scope + '. Firewall reachability is unverified.')
  if (kind === 'monitor' && details.state === 'down' && !stale(source))
    add($('status'),'span',' · Review the failing check in Uptime Kuma before diagnosing the target.').className = 'warn'
  if (kind === 'monitor' && details.mapping)
    add($('status'),'small',details.mapping + ' · Configured endpoint only. The destination of past checks is unverified.')
  if (kind === 'disk' && snapshot.effective && details.Size && details.FreeSpace != null && details.FreeSpace / details.Size < snapshot.effective.diskFreePercent / 100 && !stale(source))
    add($('status'),'span',' · Under ' + snapshot.effective.diskFreePercent + '% free. Check disk usage before large writes.').className = 'warn'
  if (details.health === 'unhealthy' && !stale(source))
    add($('status'),'span',' · Check the failing Docker health probe and application logs.').className = 'warn'
  for (const incoming of [true,false]) {
    const column = add($('map'),'div','')
    const matches = edges.filter(e => (incoming ? e.b : e.a) === selected)
    add(column,'b',(incoming ? 'Incoming → ' : '→ Outgoing ') + matches.length)
    let count = 0
    function more() {
      for (const {a,b,relation,source,...info} of matches.slice(count,count+20)) {
        const caption = [relation, info.action && 'Action ' + info.action, info.address, ...new Set(info.aliases || []), info.internal, info.condition,
          info.destination, info.destination && (info.writable ? 'read/write' : 'read only')].filter(Boolean).join(' · ')
        link(column, incoming ? a : b, caption)
      }
      count += 20
      if (count < matches.length) {
        const next = add(column,'button','Show more')
        next.onclick = () => { next.remove(); more() }
      }
    }
    more()
  }
  trace()
}
async function refresh() {
  if (refresh.busy) return
  refresh.busy = true
  try {
    const headers = {Authorization:'Bearer ' + sessionStorage.token}
    if (refresh.tag) headers['If-None-Match'] = refresh.tag
    const response = await fetch('/api/topology', {headers, signal:AbortSignal.timeout(5000)})
    if (response.status === 304) {
      const overdue = Object.values(snapshot.sources).filter(s => !s.pending && !s.error && stale(s)).length
      if (overdue === refresh.overdue) return
      refresh.overdue = overdue
    } else {
      if (!response.ok) throw Error()
      snapshot = await response.json()
      refresh.tag = response.headers.get('ETag')
      refresh.overdue = 0
    }
    if ($('editor').open && registry) showRevision()
    nodes = {}
    edges = []
    for (const [key,source] of Object.entries(snapshot.sources)) {
      source.key = key
      source.method = ({WUD:'WUD registry and automatic reports', Backups:'PhotoPrism backup directory metadata', Tailscale:'Tailscale status', Ollama:'AWAC gateway /api/tags and /api/ps', Proxy:'Nginx Proxy Manager generated configuration', DNS:'CoreDNS A template', Network:'Windows NetTCPIP / NetAdapter', Docker:'Docker inspect', Windows:'PowerShell / CIM / Task Scheduler', WSL:'Lxss registry and WSL running list', AWAC:'AWAC-Telemetry', Kuma:'Uptime Kuma · latest stored heartbeat'})[key]
      for (const [id,n] of Object.entries(source.nodes)) if (n.kind !== 'host' || !nodes[id] || key === 'Windows') nodes[id] = {...n,source}
      edges.push(...source.edges.map(e => ({...e,source})))
    }
    showSources()
    for (const [id,label,values] of [
      ['kind','All types',Object.values(nodes).map(n => n.kind)],
      ['health','All states',Object.values(nodes).map(state)],
      ['provider','All sources',Object.values(nodes).map(n => n.source.key)]
    ]) {
      const filter = $(id).value
      $(id).replaceChildren(new Option(label,''))
      for (const value of [...new Set(values)].sort()) $(id).add(new Option(value,value))
      $(id).value = filter
      if ($(id).selectedIndex < 0) $(id).selectedIndex = 0
    }
    const host = Object.keys(nodes).find(id => nodes[id].kind === 'host')
    $('host').disabled = !host
    $('host').onclick = () => choose(host)
    const monitors = Object.values(nodes).filter(n => n.kind === 'monitor')
    const current = monitors.filter(n => n.state === 'up' && !stale(n.source)).length
    $('monitors').disabled = !monitors.length
    $('monitors').textContent = 'Kuma · ' + current + '/' + monitors.length + ' up'
    $('routes').disabled = !Object.keys(snapshot.sources.Proxy?.nodes || {}).length
    for (const [button,kind] of [['monitors','monitor'],['routes','proxy']]) $(button).onclick = () => {
      $('query').value = ''
      $('health').value = $('provider').value = ''
      $('kind').value = kind
      inventory()
      $('inventory').querySelector('button')?.click()
      document.querySelector('aside').scrollTop = 0
    }
    showIncidents()
    if ($('operations').open) dashboard()
    showActivity.last = null
    $('changes').replaceChildren()
    for (const [index,[at,name,event]] of snapshot.changes.entries()) {
      const item = snapshot.events?.[index]
      const entry = add($('changes'),'p','')
      if (item && item.observed === at && item.name === name && nodes[item.uid])
        add(entry,'button',displayName(name)).onclick = () => choose(item.uid)
      else entry.textContent = displayName(name)
      add(entry,'small',event + ' · ' + clock(at))
    }
    if (!snapshot.changes.length) add($('changes'),'p','No recorded changes')
    render()
    if (startView && selected) {
      const view = startView
      startView = null
      if (nodes[startNode]) choose(startNode)
      if (view === 'map') $('explore').click()
      if (view === 'operations') $('ops').click()
      if (view === 'brief' && nodes[startNode]) $('openBrief').click()
      if (view === 'environment') environment(startNode,null,'compare')
      if (view === 'media') openMedia(startNode)
      if (view === 'jobs' && nodes[startNode]) openMedia({jobs:startNode})
      if (view === 'compose') { $('editor').showModal(); settingsPage('compose','bulk') }
    }
  } catch {
    refresh.tag = null
    $('coverage').textContent = 'Disconnected · displayed data may be stale'
    if (snapshot) {
      snapshot.collectorError = 'Disconnected'
      $('monitors').textContent = 'Kuma · stale'
      render()
      if ($('operations').open) dashboard()
    }
  } finally { refresh.busy = false }
}
$('query').oninput = $('kind').onchange = $('health').onchange = $('provider').onchange = inventory
$('simulate').onclick = () => { tracing = true; trace() }
$('scenario').onchange = trace
let download
function exportSelection() {
  const {nodes, edges, selected, filtered} = download
  const scope = $('scope').value
  const full = scope === 'full'
  const ids = new Set(scope === 'local' ? [selected] : scope === 'filtered' ? filtered : Object.keys(nodes))
  if (scope === 'local') {
    for (const {a,b} of edges) {
      if (a === selected) ids.add(b)
      if (b === selected) ids.add(a)
    }
  }
  const links = edges.filter(e => ids.has(e.a) && ids.has(e.b))
  $('format').disabled = $('anonymous').disabled = full
  $('saveGraph').disabled = !ids.size
  if (full) {
    $('format').value = 'json'
    $('anonymous').checked = false
  }
  const notice = full ? 'Includes internal names, paths, settings, activity and metrics.' :
    $('anonymous').checked ? 'Names omitted. Structure and status remain visible.' : 'Names may include private addresses and paths.'
  $('exportSummary').textContent = ids.size + ' components / ' + links.length + ' links. ' + notice
  return {ids,links,full}
}
$('export').onclick = () => {
  if (!nodes[selected]) return
  download = {snapshot, selected, edges, filtered:matchingIds(), nodes:Object.fromEntries(
    Object.entries(nodes).map(([id,n]) => [id,{name:n.name,kind:n.kind,state:state(n)}]))}
  $('anonymous').checked = true
  $('scope').value = 'local'
  exportSelection()
  $('download').showModal()
}
$('scope').onchange = () => { $('anonymous').checked = true; exportSelection() }
$('anonymous').onchange = exportSelection
$('download').onclose = () => { download = null }
$('cancelDownload').onclick = () => $('download').close()
$('saveGraph').onclick = () => {
  const {ids,links,full} = exportSelection()
  const format = $('format').value
  const data = full ? JSON.stringify(download.snapshot) :
    exportGraph(download.nodes,ids,links,format,$('anonymous').checked)
  const a = document.createElement('a')
  a.href = URL.createObjectURL(new Blob([data],{type:'application/octet-stream'}))
  a.download = 'topology.' + format
  a.click()
  setTimeout(() => URL.revokeObjectURL(a.href),1000)
  $('download').close()
}
refresh()
setInterval(() => { if (!document.hidden || $('notify').value) refresh() }, 2000)
document.addEventListener('visibilitychange', () => { if (!document.hidden) refresh() })
function diagram() {
  const svg = $('diagram')
  svg.replaceChildren()
  function shape(tag, attrs, parent = svg) {
    const el = document.createElementNS('http://www.w3.org/2000/svg', tag)
    for (const [key,value] of Object.entries(attrs)) el.setAttribute(key,value)
    parent.append(el)
    return el
  }
  const marker = shape('marker',{id:'arrow',markerWidth:6,markerHeight:6,refX:6,refY:3,orient:'auto'})
  shape('path',{d:'M0 0 L6 3 L0 6Z',fill:'#709698'},marker)
  const groups = [[],[]]
  for (const e of edges) {
    if (e.a === selected) groups[1].push(e.b)
    if (e.b === selected) groups[0].push(e.a)
  }
  const height = Math.max(2, Math.min(6,Math.max(...groups.map(g => g.length)))) * 50
  svg.setAttribute('viewBox','0 0 720 ' + height)
  function box(x,y,id) {
    const group = shape('g',{transform:'translate('+x+' '+y+')'})
    const name = shortName(id)
    shape('title',{},group).textContent = displayName(nodes[id].name)
    shape('rect',{width:196,height:36,y:-18,rx:4,fill:id===selected?'#236257':'#243541'},group)
    shape('text',{x:98,y:5,'text-anchor':'middle',fill:'#e0ebef'},group).textContent =
      name.length > 24 ? name.slice(0,21)+'…' : name
    if (id !== selected) group.onclick = () => choose(id)
  }
  box(262,height/2,selected)
  groups.forEach((ids,side) => {
    const visible = [...new Set(ids)].slice(0,6)
    visible.forEach((id,i) => {
      const y = height/2 + (i-(visible.length-1)/2)*50
      const [x1,y1,x2,y2] = side ? [458,height/2,524,y] : [196,y,262,height/2]
      shape('path',{d:'M'+x1+' '+y1+' C'+(x1+32)+' '+y1+' '+(x2-32)+' '+y2+' '+x2+' '+y2,
        fill:'none',stroke:'#709698','stroke-width':1.6,'marker-end':'url(#arrow)'})
      box(side ? 524 : 0,y,id)
    })
  })
  svg.setAttribute('aria-label','First six neighbors in each direction. All links listed below.')
}
function choose(id) {
  if ($('browse').ariaExpanded === 'true') $('browse').click()
  overview = !id
  selected = id
  tracing = false
  render()
  document.querySelector('section').scrollTop = 0
}
function showMetrics(id) {
  const box = $('metrics')
  box.replaceChildren()
  const host = nodes[id]?.kind === 'host'
  if (!host && nodes[id]?.kind !== 'container') return
  const source = host ? snapshot.sources.Windows : snapshot.sources.Stats
  const sample = source?.samples?.[id]
  if (!sample) {
    add(box, 'small', 'No resource sample available')
    return
  }
  const rows = snapshot.trends[id] || []
  const label = (stale(source) ? 'Stale · ' : '') + (host ? 'Windows CIM · ' : 'Docker stats · ') + clock(source.observed)
  add(box, 'small', label).className = stale(source) ? 'warn' : ''
  for (const [index, title, value] of [[1, 'CPU', sample.cpu], [2, 'Memory', sample.memory]]) {
    const line = add(box, 'div', '')
    add(line, 'b', title + ' ' + value + '%')
    if (rows.length < 2) continue
    const canvas = add(line, 'canvas', '')
    canvas.width = 600
    canvas.height = 60
    const ctx = canvas.getContext('2d')
    const peak = Math.max(...rows.map(row => row[index]))
    const scale = Math.max(peak, 1)
    canvas.setAttribute('aria-label', title + ' over the last hour, peak ' + peak + '%')
    ctx.strokeStyle = ctx.fillStyle = index === 1 ? '#67dbc4' : '#8baedd'
    ctx.lineWidth = 3
    ctx.lineJoin = 'round'
    ctx.beginPath()
    let previous
    for (const row of rows) {
      const x = 590 - (source.observed - row[0]) / 3600 * 590
      const y = 56 - row[index] / scale * 52
      if (!previous || row[0]-previous > (snapshot.effective?.pollSeconds || 60)*2+30) {
        ctx.moveTo(x,y)
        ctx.fillRect(x-2,y-2,4,4)
      } else ctx.lineTo(x,y)
      previous = row[0]
    }
    ctx.stroke()
    add(line, 'small', 'Peak ' + peak + '%')
  }
  add(box, 'small', 'RAM ' + sample.usage + (host ? '' : ' · Network RX/TX ' + sample.network + ' · Block read/write ' + sample.io))
  add(box, 'small', rows.length + (rows.length === 1 ? ' sample' : ' samples') + ' in the past hour' +
    (host ? '' : ' · CPU can exceed 100% across cores'))
  if (host && !stale(source)) for (const [metric,policy] of Object.entries(source.pressure || {})) {
    const state = policy.alert ? 'Alert · clears below ' + policy.clear + '%' :
      policy.count + '/' + policy.required + ' high samples'
    add(box,'small',(metric === 'cpu' ? 'CPU' : 'Memory') + ' ≥ ' + policy.threshold + '% · ' + state)
      .className = policy.alert ? 'warn' : ''
  }
}

function showIncidents() {
  const box = $('incidents')
  box.replaceChildren()
  const items = snapshot.incidents || []
  notifyChanges(items)
  const open = items.filter(item => !item.ended)
  $('incidentCount').textContent = 'Incidents · ' + open.length + ' open'
  if (!items.length) add(box, 'small', 'No incidents recorded')
  for (const item of items.slice(0, open.length + 5)) {
    const target = nodes[item.uid]
    const row = add(box, target ? 'button' : 'div', displayName(item.name))
    if (target) row.onclick = () => choose(item.uid)
    if (!item.ended) row.className = 'warn'
    add(row, 'small', item.symptom + ' · ' + item.source)
    add(row, 'small', 'Opened ' + clock(item.opened))
    add(row, 'small', (item.outcome || 'Last observed') + ' ' + clock(item.ended || item.last_seen))
    if (item.acknowledged) add(row,'small','Acknowledged ' + clock(item.acknowledged))
    else if (!item.ended) {
      const ack = add(box,'button','Acknowledge')
      ack.className = 'ack'
      ack.setAttribute('aria-label','Acknowledge ' + item.name)
      ack.onclick = async () => {
        ack.disabled = true
        try {
          const result = await api('acknowledge',{id:item.id,opened:item.opened})
          item.acknowledged = result.acknowledged
          showIncidents()
        } catch (e) { ack.textContent = e.message }
      }
    }
    if (!item.ended && target && !stale(target.source)) {
      const related = open.filter(other => other !== item && Math.abs(other.opened-item.opened) <= 600 &&
        nodes[other.uid] && !stale(nodes[other.uid].source) && edges.some(e => !stale(e.source) &&
          e.a === item.uid && e.b === other.uid && ['depends on','mounts','proxies to','located on','runs on'].includes(e.relation)))
      for (const other of related) link(box,other.uid,'Nearby dependency incident · causality unknown')
    }
  }
}

async function showActivity() {
  if (document.hidden || showActivity.busy) return
  showActivity.busy = true
  const box = $('activity')
  try {
    const {status,events,ai,busy} = await api('activity')
    $('aiUsage').textContent = [(busy ? 'Running' : 'Idle'), (ai.verified || 0) + ' verified',
      (ai.cacheHits || 0) + ' cached', (ai.deferred || 0) + ' deferred', (ai.failed || 0) + ' failed'].join(' · ')
    const tag = status + (events[0]?.sequence || 0)
    if (tag === showActivity.last) return
    showActivity.last = tag
    box.replaceChildren()
    add(box,'small',status + (events.length ? '' : ' · No retained lifecycle events'))
    for (const item of events.slice(0,6)) {
      const row = add(box,'p',nodes[item.uid]?.name || item.uid.slice(10,22))
      add(row,'small',item.action + ' · ' + clock(item.observed))
      if (item.observed > item.received + 5) add(row,'small','Check source clock').className = 'warn'
    }
  } catch {
    showActivity.last = null
    box.textContent = 'Stream unavailable'
  } finally { showActivity.busy = false }
}
showActivity()
setInterval(showActivity, 1000)

let registry
async function api(path, data) {
  const response = await fetch('/api/' + path, {
    signal:AbortSignal.timeout(['windows/apply','media/apply','verification','backups','maintenance','compose/preview','compose/apply'].includes(path) ? 110000 : 45000),
    method: data ? 'POST' : 'GET',
    headers: {Authorization:'Bearer ' + sessionStorage.token, 'Content-Type':'application/json'},
    body: data ? JSON.stringify(data) : undefined,
  })
  if (!response.headers.get('Content-Type')?.includes('application/json')) throw Error('Local API unavailable')
  const result = await response.json()
  if (!response.ok) throw Error(result.error)
  return result
}

function showRevision() {
  for (const el of document.querySelectorAll('#fields [data-key]')) {
    el.textContent = snapshot?.effective?.[el.dataset.key] ?? 'pending'
  }
  const live = snapshot?.revision
  $('revision').textContent = 'Saved revision ' + registry.revision + ' / Last scan ' +
    (live ?? 'pending') + (registry.approved ? ' / Approved ' + clock(registry.approved) : '')
}

function fields(values) {
  $('fields').replaceChildren()
  $('review').replaceChildren()
  $('message').textContent = ''
  for (const [key, rule] of Object.entries(registry.schema)) {
    if (key === 'cpuPercent') {
      add($('fields'),'h2','Host alerts')
      add($('fields'),'small','Use 0 to disable a threshold. Alerts clear below the threshold minus 5 points, with a minimum of 1%.')
    }
    const label = add($('fields'), 'label', rule.label)
    const input = add(label, 'input', '')
    Object.assign(input, {name:key, type:'number', min:rule.min, max:rule.max, value:values[key], required:true})
    const hint = add(label, 'small', 'Range ' + rule.min + '–' + rule.max + ' · Default ' + rule.default +
      ' · Saved ' + registry.values[key] + ' · Last scan ')
    add(hint, 'span', '').dataset.key = key
  }
  $('restore').disabled = !registry.previous
  showRevision()
}

$('settings').onclick = () => editSettings()
async function editSettings(proposal, revision) {
  $('editor').showModal()
  settingsPage('monitoring')
  $('draft').hidden = true
  $('message').textContent = 'Loading…'
  $('review').replaceChildren()
  $('revision').textContent = ''
  try {
    registry = await api('settings')
    if (proposal && registry.revision !== revision) throw Error('Settings changed. Reopen the brief for a new proposal.')
    fields(proposal ? {...registry.values,pollSeconds:proposal} : registry.values)
    $('draft').hidden = false
    if (proposal) $('draft').requestSubmit()
  } catch (e) { $('message').textContent = e.message }
}
$('close').onclick = () => $('editor').close()
$('editor').onclose = () => {
  settingsGeneration++
  $('connectSeerr').reset()
  $('connectionReview').replaceChildren()
}
$('restore').onclick = () => fields(registry.previous)
$('draft').oninput = () => {
  $('review').replaceChildren()
  $('message').textContent = ''
}
$('draft').onsubmit = async event => {
  event.preventDefault()
  const values = Object.fromEntries([...new FormData(event.target)].map(([k,v]) => [k,Number(v)]))
  const box = $('review')
  box.replaceChildren()
  $('message').textContent = ''
  try {
    const draft = await api('settings/preview', {revision:registry.revision, values})
    if (Object.keys(values).some(k => Number($('draft').elements[k].value) !== values[k])) return
    reviewMonitoring(draft)
  } catch (e) { $('message').textContent = e.message }
}

function reviewMonitoring({plan, fingerprint, rollback}) {
  const box = $('review')
  box.replaceChildren()
  for (const [key,value] of Object.entries(plan.values)) {
    if (value !== plan.before[key]) add(box,'p',registry.schema[key].label + ' · ' + plan.before[key] + ' → ' + value)
  }
  add(box,'p',plan.target + ' · Applies on the next scan.')
  add(box,'small','Expires ' + clock(plan.expires) + ' · ' + fingerprint)
  if (rollback) {
    const detail = add(box,'details','')
    add(detail,'summary','Rollback plan')
    add(detail,'small','Restore the current values before the same expiry. Requires separate approval.')
    add(detail,'small',rollback.fingerprint)
  }
  const approve = add(box,'button',rollback ? 'Approve this plan' : 'Approve rollback')
  approve.onclick = async () => {
    approve.disabled = true
    try {
      const result = await api('settings/apply', {plan,fingerprint})
      registry = {...result, schema:registry.schema}
      fields(result.values)
      $('message').textContent = 'Saved revision ' + result.revision + ' · ' + result.fingerprint
      if (rollback) reviewMonitoring(rollback)
    } catch (e) { $('message').textContent = e.message }
  }
}

function showRuns(id) {
  const box = $('runs')
  box.replaceChildren()
  const node = nodes[id]
  if (node?.kind === 'coordinator') {
    add(box,'h2','Automatic coordinator reports')
    add(box,'p',node.waitTimeouts + ' maintenance timeouts in the last ' + node.reportsChecked + ' reports. ' +
      'Reported waits describe earlier runs. Current lock ownership is unverified.')
    if (node.waitingFor.length) add(box,'p','Last wait · ' + node.waitingFor.join(' / ')).className = 'warn'
    if (Date.now()/1000 - node.finished > 14*3600) add(box,'small','Latest report is overdue.').className = 'warn'
    for (const result of node.source.automatic) {
      const item = add(box,'details','')
      add(item,'summary',clock(result.finished) + ' · ' + result.state)
      add(item,'small',result.file + ' · ' + Math.round(result.finished-result.started) + ' seconds')
      if (result.timeout) add(item,'small',['Maintenance wait expired',...result.waitingFor].join(' · '))
      add(item,'small',result.sha256)
    }
    return
  }
  if (!['task','execution'].includes(node?.kind)) return
  const source = snapshot.sources.Events
  const runs = source?.runs?.[node.name] || []
  add(box,'h2','Task Scheduler runs')
  const execution = node.kind === 'execution' ? node : source?.nodes?.['execution:' + node.name.toLowerCase()]
  if (execution) {
    add(box,'small',execution.failedRuns + ' results to review / ' + execution.retainedRuns + ' retained runs · ' +
      execution.binding).className = execution.review ? 'warn' : ''
    if (execution.binding === 'Unavailable') add(box,'small','Task definition unavailable. Evidence comes from the event log.')
    if (execution.binding === 'Changed since observation')
      add(box,'small','Task configuration changed. Verify a new run before relying on previous results.').className = 'warn'
  }
  if (!source || stale(source)) add(box,'small','Event log unavailable or stale').className = 'warn'
  if (source?.syncLog?.task === node.name) {
    const log = source.syncLog
    add(box,'p','Kuma sync log · ' + log.entries + ' holds in the last 180 lines · ' + log.timeouts + ' pipe read timeouts')
    if (log.latest) add(box,'small','Latest hold ' + clock(log.latest/1000) +
      ' · Matches use run times only. The affected pipe and cause are unverified.')
  } else if (node.name === '\\HomeLab\\Applications\\AWAC\\MaintainWhisperSubsMonitoring') {
    add(box,'small','Kuma sync log unavailable.')
  }
  if (source?.gap) add(box,'small','Possible gap detected ' + clock(source.gap)).className = 'warn'
  if (!runs.length) {
    add(box,'small','No matching runs in the retained event window.')
    return
  }
  add(box,'small','Application results are unverified. Times and result codes come from the scheduler log.')
  for (const run of runs.slice(0,6)) {
    const row = add(box,'details','')
    const duration = run.durationMs == null ? '' : ' · ' + (run.durationMs / 1000).toFixed(2) + ' s'
    const heading = add(row,'summary',clock(run.events[0].at / 1000) + ' · ' + (run.trigger || 'Trigger unknown') +
      ' · ' + run.outcome + duration)
    if (run.holds?.length) heading.append(' · ' + run.holds[0].category)
    if (run.outcome !== 'Scheduler completed' || run.holds?.length) heading.className = 'warn'
    for (const hold of run.holds || []) {
      add(row,'small',clock(hold.at/1000) + ' · Concurrent sync hold · ' + hold.category).className = 'warn'
    }
    add(row,'small',run.correlation)
    for (const event of run.events) {
      const result = event.result == null ? '' : ' · Code ' + event.result +
        (/^\d+$/.test(event.result) && Number(event.result) > 255 ? ' (0x' + Number(event.result).toString(16).toUpperCase() + ')' : '')
      add(row,'div',clock(event.at / 1000) + ' · ' + event.label + result + ' · #' + event.record)
    }
  }
}

$('coverage').onclick = () => $('sources').showModal()
$('dismiss').onclick = () => $('sources').close()
function showSources() {
  const entries = Object.entries(snapshot.sources)
  const fresh = entries.filter(([,s]) => !stale(s)).length
  $('coverage').textContent = entries.length ? fresh + '/' + entries.length + ' collectors current' : 'Discovering infrastructure…'
  $('coverage').className = fresh === entries.length ? '' : 'warn'
  if (snapshot.collectorError) {
    $('coverage').textContent = 'Collection paused: ' + snapshot.collectorError
    $('coverage').className = 'warn'
  } else if (entries.some(([,s]) => s.pending)) {
    $('coverage').textContent = 'Cached inventory / refreshing'
  }
  $('samples').replaceChildren()
  if (snapshot.scanMs != null) {
    add($('samples'),'dt','Last scan')
    add($('samples'),'dd',snapshot.scanMs + ' ms')
  }
  for (const [name,s] of entries) {
    add($('samples'),'dt',name)
    const time = s.reported ? 'Report modified ' + clock(s.reported) : s.observed ? clock(s.observed) : 'No successful scan'
    const status = s.pending ? 'Cached' : s.error || (stale(s) ? 'Overdue' : s.skipped ? s.skipped + ' skipped source references' : '')
    add($('samples'),'dd',[status,time,s.durationMs != null ? s.durationMs + ' ms' : ''].filter(Boolean).join(' · ')).className = status ? 'warn' : ''
  }
  const tcp = snapshot.sources.Network?.tcp
  $('states').textContent = tcp ? Object.entries(tcp).map(([key,value]) => key + ' ' + value).join(' · ') : 'Unavailable'
}

const scene = $('scene'), mini = $('mini')
let focusId, layout, drag, camera = {x:0,y:0,zoom:1}
const expanded = new Set(), positions = new Map(), trail = []
const colors = {observed:'#72bfae', configured:'#95b5e0', correlated:'#e2b679'}

function svgElement(parent, tag, attrs, text) {
  const el = document.createElementNS('http://www.w3.org/2000/svg',tag)
  for (const [key,value] of Object.entries(attrs)) el.setAttribute(key,value)
  if (text != null) el.textContent = text
  parent.append(el)
  return el
}
function cameraView() {
  const width = scene.clientWidth / camera.zoom, height = scene.clientHeight / camera.zoom
  const x = camera.x - width/2, y = camera.y - height/2
  scene.setAttribute('viewBox',[x,y,width,height].join(' '))
  mini.querySelector('.window')?.remove()
  svgElement(mini,'rect',{x,y,width,height,class:'window',fill:'none',stroke:'#f8cf93','stroke-width':6})
}
function drawScene(fit = false) {
  const mode = $('mode').value
  const vertical = scene.clientWidth < 650
  layout = project(nodes,edges,focusId,mode,expanded,$('findNode').value.trim().toLowerCase(),vertical)
  const {items,links,hidden} = layout
  const byId = new Map(items.map(item => [item.id,Object.assign(item, positions.get(mode+item.id))]))
  $('back').disabled = !trail.length
  $('mapStats').textContent = items.length + ' nodes / ' + links.length + ' links' +
    (hidden ? ' / ' + hidden + ' grouped, filter to narrow' : '')
  $('inspect').textContent = 'Inspect ' + shortName(focusId)
  scene.replaceChildren()
  mini.replaceChildren()
  const marker = svgElement(scene,'marker',{id:'tip',markerWidth:7,markerHeight:7,refX:7,refY:3.5,orient:'auto'})
  svgElement(marker,'path',{d:'M0 0 L7 3.5 L0 7Z',fill:'#94adb9'})
  const paths = []
  for (const edge of links) {
    const a = byId.get(edge.a), b = byId.get(edge.b)
    const [axis,cross,size] = vertical ? ['y','x',27] : ['x','y',112]
    const point = (x,y) => vertical ? y+' '+x : x+' '+y
    const sign = b[axis] >= a[axis] ? 1 : -1
    const start = a[axis] + size*sign, end = b[axis] - size*sign
    const bend = Math.max(56,Math.abs(start-end)/2)
    const d = 'M'+point(start,a[cross])+' C'+point(start+sign*bend,a[cross])+' '+
      point(end-sign*bend,b[cross])+' '+point(end,b[cross])
    const path = svgElement(scene,'path',{d,stroke:colors[edge.type],fill:'none','stroke-width':1.6,
      'stroke-dasharray':{observed:'none',configured:'8 5',correlated:'2 4'}[edge.type],
      'marker-end':'url(#tip)'})
    svgElement(path,'title',{},edge.relation + ' / ' + edge.type + ' / ' + edge.count + ' links')
    paths.push({path,edge})
  }
  for (const item of items) {
    const {id,x,y,members} = item
    const n = nodes[id]
    const name = members ? (item.open ? '− ' : '+ ') + item.label : shortName(id)
    const subtitle = members ? members.length + ' components' : [n.kind,stale(n.source) ? 'stale' : n.health || n.state].filter(Boolean).join(' / ')
    const group = svgElement(scene,'g',{transform:'translate('+x+' '+y+')',role:'button',tabindex:0,
      'aria-label':name + ' ' + subtitle,'data-id':id})
    svgElement(group,'title',{},displayName(item.label) + ' / ' + subtitle)
    const fill = id === focusId ? '#1f594e' : members ? '#263e56' : '#1b2b37'
    svgElement(group,'rect',{x:-112,y:-27,width:224,height:54,rx:4,fill,stroke:id === focusId ? '#67dbc4' : '#3e5667'})
    svgElement(group,'text',{x:-99,y:-4,fill:'#e0ebef','font-size':15},name.length > 25 ? name.slice(0,23)+'…' : name)
    const warning = n && (stale(n.source) || n.health === 'unhealthy' || ['down','expired'].includes(n.state))
    svgElement(group,'text',{x:-99,y:16,fill:warning ? '#ffbb75' : '#b1c5d3','font-size':13},subtitle)
    svgElement(mini,'rect',{x:x-112,y:y-27,width:224,height:54,fill:id === focusId ? '#67dbc4' : '#688294'})
    group.onkeydown = e => {
      if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); activate(item) }
    }
    group.onpointerenter = group.onfocus = () => {
      for (const {path,edge} of paths) path.setAttribute('opacity',edge.a === id || edge.b === id ? 1 : .12)
    }
    group.onpointerleave = group.onblur = () => {
      for (const {path} of paths) path.removeAttribute('opacity')
    }
  }
  const xs = items.map(n => n.x), ys = items.map(n => n.y)
  const left = Math.min(0,...xs)-140, top = Math.min(0,...ys)-50
  const width = Math.max(0,...xs)+140-left, height = Math.max(0,...ys)+50-top
  mini.setAttribute('viewBox',[left,top,width,height].join(' '))
  if (fit) {
    camera = {x:left+width/2, y:top+height/2, zoom:Math.min(1.25,scene.clientWidth/width,scene.clientHeight/height)}
    if (fit === 'open') camera.zoom = Math.max(vertical ? Math.min(.76,scene.clientWidth/480) : .76,camera.zoom)
  }
  cameraView()
}

function activate(item) {
  if (item.members) {
    if (item.open) expanded.delete(item.id)
    else expanded.add(item.id)
    drawScene('open')
    return
  }
  if (item.id === focusId) return $('inspect').click()
  trail.push({id:focusId,mode:$('mode').value})
  focusId = item.id
  $('mode').value = 'both'
  resetView()
}
function resetView() {
  expanded.clear()
  $('findNode').value = ''
  drawScene('open')
}
$('explore').onclick = () => {
  focusId = selected
  trail.length = 0
  $('mode').value = 'both'
  $('explorer').showModal()
  $('findNode').focus()
  resetView()
}
$('leave').onclick = () => $('explorer').close()
$('inspect').onclick = () => { $('explorer').close(); choose(focusId) }
$('mode').onchange = resetView
$('findNode').oninput = () => drawScene('open')
$('back').onclick = () => {
  const previous = trail.pop()
  if (nodes[previous.id]) focusId = previous.id
  $('mode').value = previous.mode
  resetView()
}
$('reset').onclick = () => { positions.clear(); resetView() }
$('fit').onclick = () => drawScene(true)
function zoom(factor, dx=0, dy=0) {
  const old = camera.zoom
  camera.zoom = Math.max(.12,Math.min(3,old*factor))
  camera.x += dx*(1/old-1/camera.zoom)
  camera.y += dy*(1/old-1/camera.zoom)
  cameraView()
}
$('minus').onclick = () => zoom(.8)
$('plus').onclick = () => zoom(1.25)
scene.onwheel = e => {
  e.preventDefault()
  const rect = scene.getBoundingClientRect()
  zoom(e.deltaY < 0 ? 1.15 : 1/1.15, e.clientX-rect.left-rect.width/2, e.clientY-rect.top-rect.height/2)
}
scene.onpointerdown = e => {
  if (e.button !== 0) return
  const id = e.target.closest('g')?.dataset.id
  const item = layout.items.find(n => n.id === id)
  drag = {item,x:e.clientX,y:e.clientY,origin:{...(item || camera)}}
  scene.setPointerCapture(e.pointerId)
}
scene.onpointermove = e => {
  if (!drag || !scene.hasPointerCapture(e.pointerId)) return
  const dx = e.clientX-drag.x, dy = e.clientY-drag.y
  if (Math.abs(dx)+Math.abs(dy)<4 && !drag.moved) return
  drag.moved = true
  if (drag.item) {
    positions.set($('mode').value+drag.item.id,{x:drag.origin.x+dx/camera.zoom,y:drag.origin.y+dy/camera.zoom})
    drawScene()
  } else {
    camera.x = drag.origin.x-dx/camera.zoom
    camera.y = drag.origin.y-dy/camera.zoom
    cameraView()
  }
}
scene.onpointerup = () => {
  if (drag?.item && !drag.moved) activate(drag.item)
  drag = null
}
scene.onpointercancel = () => { drag = null }
scene.onkeydown = e => {
  const direction = {ArrowRight:[1,0],ArrowLeft:[-1,0],ArrowUp:[0,-1],ArrowDown:[0,1]}[e.key]
  if (!direction) return
  e.preventDefault()
  camera.x += direction[0]*80/camera.zoom
  camera.y += direction[1]*80/camera.zoom
  cameraView()
}
mini.onclick = e => {
  const point = new DOMPoint(e.clientX,e.clientY).matrixTransform(mini.getScreenCTM().inverse())
  camera.x = point.x
  camera.y = point.y
  cameraView()
}
new ResizeObserver(() => { if ($('explorer').open) drawScene('open') }).observe(scene)

let brief
function briefCheck(box,view,ref) {
  add(box,'small',view.checks[ref])
  const mode = view.environment?.[ref]
  if (mode) {
    const link = add(box,'button',mode === 'compare' ? 'Compare settings' : 'Review coverage gaps')
    link.onclick = () => {
      if (!nodes[view.id]) {
        link.textContent = 'Container no longer in inventory'
        link.disabled = true
        return
      }
      $('brief').close()
      environment(view.id,null,mode)
    }
  }
}
$('openBrief').onclick = async () => {
  const view = {id:selected,revision:snapshot.revision}
  brief = view
  $('briefTitle').textContent = shortName(selected)
  $('briefSource').textContent = 'Reading evidence…'
  $('briefFacts').replaceChildren()
  $('briefResult').replaceChildren()
  $('rankFacts').hidden = true
  for (const control of $('rankFacts').elements) control.disabled = false
  $('rank').disabled = true
  $('topic').value = 'health'
  $('rank').textContent = 'Prioritize checks'
  $('brief').showModal()
  try {
    const data = await api('brief',{id:view.id})
    if (brief !== view) return
    Object.assign(view,data)
    $('topic').querySelector('[value="configuration"]').hidden = !Object.keys(data.environment || {}).length
    $('briefSource').textContent = [data.source,clock(data.observed),data.current ? 'Snapshot' : 'Stale'].join(' / ')
    for (const [ref,text] of Object.entries(data.facts)) {
      const item = add($('briefFacts'),'details','')
      add(item,'summary','[' + ref + '] ' + text)
      briefCheck(item,view,ref)
      const origin = data.provenance[ref]
      add(item,'small',origin.source + ' · ' + clock(origin.observed))
    }
    $('model').replaceChildren(new Option('Off — select a model',''))
    for (const n of Object.values(nodes)) {
      if (n.kind !== 'model' || !n.eligible || stale(n.source)) continue
      const option = new Option(n.name + ' / ' + n.device,n.name)
      option.dataset.digest = n.digest
      $('model').add(option)
    }
    if (!data.current || $('model').options.length === 1) {
      $('briefResult').textContent = 'Review unavailable. Current evidence and a resident 4B model are required.'
    } else {
      $('rankFacts').hidden = false
    }
  } catch (e) {
    if (brief === view) $('briefSource').textContent = e.message
  }
}
$('closeBrief').onclick = () => $('brief').close()
$('brief').onclose = () => { brief = null }
$('rankFacts').onchange = () => {
  $('rank').disabled = !$('model').value
  $('rank').textContent = ['faster','lighter'].includes($('topic').value) ? 'Suggest interval' : 'Prioritize checks'
  $('briefResult').replaceChildren()
  brief.ranked = false
}
$('rankFacts').onsubmit = async event => {
  event.preventDefault()
  const view = brief
  const result = $('briefResult')
  const model = $('model').selectedOptions[0]
  if (!view || !model?.value) return
  const request = {id:view.id, fingerprint:view.fingerprint, model:model.value, digest:model.dataset.digest,
    endpoint:$('endpoint').value, topic:$('topic').value, refresh:Boolean(view.ranked)}
  for (const control of event.target.elements) control.disabled = true
  result.textContent = 'Checking AWAC admission and model placement…'
  try {
    const data = await api('explain',request)
    if (view !== brief) return
    view.ranked = true
    result.replaceChildren()
    add(result,'h2','AI-ranked checks')
    add(result,'small',clock(data.created) + (data.cached ? ' / cached' : '') + ' / Ranking is advisory')
    for (const ref of data.answer) {
      add(result,'p','[' + ref + '] ' + view.facts[ref])
      briefCheck(result,view,ref)
    }
    if (data.proposal) {
      add(result,'button','Preview proposed delay · ' + data.proposal + ' s').onclick = () => {
        $('brief').close()
        editSettings(data.proposal,view.revision)
      }
    }
    $('rank').textContent = data.proposal ? 'Suggest again' : 'Rank again'
  } catch (e) {
    if (brief === view) result.textContent = e.message
  } finally {
    if (view === brief) for (const control of event.target.elements) control.disabled = false
    if (view === brief) result.scrollIntoView({block:'nearest'})
  }
}

$('closeRegistry').onclick = () => $('registry').close()
$('environment').onclick = () => environment()
function downloadEnv(filename,lines) {
  const a = document.createElement('a')
  a.download = filename
  a.href = URL.createObjectURL(new Blob([lines.join("\n") + "\n"],{type:'text/plain'}))
  a.click()
  setTimeout(() => URL.revokeObjectURL(a.href),1000)
}
function composeDiff(parent,before,after) {
  for (const key of new Set([...Object.keys(before),...Object.keys(after)])) {
    if (before[key] !== after[key]) add(parent,'div',key + ' · ' + (before[key] ?? 'Inherit') + ' → ' + (after[key] ?? 'Inherit'))
  }
}
async function draftProfiles(project,active,choices,preview) {
  const base = $('baseProfile')
  const scope = $('profileScope')
  const name = $('profileName')
  const message = $('profileMessage')
  const controls = [...$('profiles').querySelectorAll('input,select,button')]
  const inputs = [...choices.querySelectorAll('select')]
  scope.replaceChildren()
  if (project) scope.add(new Option(project,project))
  scope.add(new Option('All projects',''))
  name.value = ''
  base.replaceChildren()
  $('profileValues').textContent = ''
  let rows = []
  const selectedProfile = () => rows.find(r => r.id === Number(base.value))
  function describe() {
    const row = selectedProfile()
    $('loadProfile').disabled = $('removeProfile').disabled = !row
    const parent = rows.find(r => r.id === row?.parent)
    $('profileValues').textContent = row ?
      (parent ? 'Based on ' + parent.name + ' · ' : '') + Object.entries(row.effective).map(([k,v]) => k+'='+v).join(', ') :
      'Choose a base to inherit values. Explicit draft selections override the base.'
  }
  async function update(payload) {
    controls.forEach(el => el.disabled = true)
    message.textContent = 'Loading…'
    try {
      const data = await api('profiles',payload)
      if (!active()) return
      rows = data.profiles.filter(r => !r.project || r.project === project)
      base.replaceChildren(new Option('No base profile',''))
      for (const row of rows) base.add(new Option(row.name + ' · ' + (row.project || 'All projects'),row.id))
      if (payload?.name) base.value = rows.find(r => r.name === payload.name)?.id ?? ''
      name.value = ''
      message.textContent = payload ? (payload.remove ? 'Profile removed.' : 'Profile saved. Staged overrides are unchanged.') : ''
    } catch (e) { if (active()) message.textContent = e.message }
    finally {
      if (active()) {
        controls.forEach(el => el.disabled = false)
        describe()
      }
    }
  }
  base.onchange = () => { describe(); message.textContent = '' }
  $('removeProfile').onclick = () => update({remove:Number(base.value)})
  $('loadProfile').onclick = () => {
    const settings = selectedProfile().effective
    const skipped = Object.keys(settings).filter(key => !inputs.some(input => input.name === key))
    if (skipped.length === Object.keys(settings).length) {
      message.textContent = 'No matching preferences on this service.'
      return
    }
    for (const input of inputs) input.value = settings[input.name] ?? ''
    preview()
    message.textContent = 'Loaded into this draft.' + (skipped.length ? ' Unsupported here · ' + skipped.join(', ') : '')
  }
  $('saveProfile').onclick = () => {
    const values = Object.fromEntries(inputs.filter(el => el.value).map(el => [el.name,el.value]))
    update({name:name.value.trim(),project:scope.value,parent:base.value ? Number(base.value) : null,values})
  }
  name.onkeydown = e => {
    if (e.key === 'Enter') { e.preventDefault(); $('saveProfile').click() }
  }
  await update()
}
function showRecreation(box,report,item,refresh) {
  const {model,maintenance:check,uid,observed,values} = report
  const {paths,unknown,blocked} = simulate(nodes,edges,uid,'loss',stale)
  const impact = {dependents:paths.size,conditional:[...paths.values()].filter(p => p.conditional).length,
    unresolved:unknown.length,cycleBlocked:blocked.length}
  box.replaceChildren()
  add(box,'b','Recreation review · ' + report.target.slice(8))
  add(box,'small',clock(report.checked) + ' · ' + report.health + ' · No changes made')
  const facts = add(box,'dl','')
  facts.className = 'deployFacts'
  function fact(label,value,warn = false) {
    add(facts,'dt',label)
    const cell = add(facts,'dd',value)
    if (warn) cell.className = 'warn'
    return cell
  }
  fact('Deployment map',report.fileChain + ' · ' + report.runtimeLayers + ' at creation / ' +
    report.layers + ' mapped',report.fileChain !== 'Same files')
  if (model.reason) fact('Compose check',model.reason,true)
  if (model.mapped) {
    for (const [key,base] of Object.entries(model.mapped)) {
      fact(key,'Docker ' + observed[key] + ' · Mapped ' + base + ' · Proposed ' + (values[key] ?? base),base !== observed[key])
    }
    const unchanged = model.siblings + ' other services unchanged in the merged model'
    fact('Merged project',!Object.keys(values).length ? 'Current map only · No override selected' :
      model.changed.length ? 'Only ' + model.changed.join(', ') + ' would change · ' + unchanged : 'No model changes')
  }
  if (model.checks) {
    const checks = Object.entries(model.checks)
    const differences = checks.filter(([,match]) => match !== true)
    const detail = fact('Docker comparison',differences.map(([key,match]) => key + (match === false ? ' differs' : ' unknown')).join(' · ') ||
      'Compared fields match',differences.length)
    add(detail,'small','Matched · ' + checks.filter(([,ok]) => ok).map(([key]) => key).join(', '))
    add(detail,'small','Masked values and application behavior are unverified.')
    if (model.historical) {
      const names = {mem_limit:'RAM limit',memswap_limit:'RAM + swap limit',container_name:'container name',networks:'network aliases'}
      const history = fact('Creation hash','Reproduced using earlier ' + model.historical.fields.map(k => names[k]).join(', '))
      add(history,'small',model.historical.snapshot + ' · This match cannot establish the original deployment sequence.')
    } else if (model.checks['Compose hash'] === false) {
      fact('Creation hash','No matching historical inputs verified.',true)
    }
  }
  const risk = fact('Possible impact',impact.dependents + ' dependent components · ' + impact.conditional +
    ' conditional · ' + impact.unresolved + ' uncertain links excluded')
  if (paths.size) {
    const detail = add(risk,'details','')
    add(detail,'summary','Affected components')
    for (const [id,path] of paths) add(detail,'small',displayName(nodes[id].name) + ' · ' + path.via.relation + (path.conditional ? ' · Conditional' : ''))
  }
  if (blocked.length) add(risk,'small','A cycle prevents reliable recovery ordering.').className = 'warn'
  if (check) {
    fact('Maintenance',clock(check.checked) + ' · Wait matches ' + check.busy + ' · ' +
      (check.markers.join(', ') || 'No markers observed'),check.busy || check.markers.length)
    fact('WUD recovery',[check.recovery,check.archive].filter(Boolean).join(' · ') || 'No matching artifacts verified')
  } else fact('Maintenance','No recent review at comparison time',true)
  fact('Deployment blocked',report.restrictions.join(' '),true)
  if (report.steps) {
    const plan = add(box,'details','')
    add(plan,'summary','Owner review and recovery steps')
    add(plan,'small','Original image · ' + report.image)
    const steps = add(plan,'ol','')
    for (const step of report.steps) add(steps,'li',step)
  }
  const files = add(box,'details','')
  add(files,'summary','Compare source order')
  for (const [label,paths] of [['Docker labels',item.files],['Deployment map',item.owner.files || []]]) {
    add(files,'b',label)
    paths.forEach((path,i) => add(files,'small',(i+1) + ' · ' + path))
  }
  const tools = add(box,'div','')
  tools.className = 'bar'
  const run = add(tools,'button','Check maintenance · up to 512 MiB')
  run.type = 'button'
  run.onclick = () => refresh(true)
  const download = add(tools,'button','Download review')
  download.type = 'button'
  download.onclick = () => downloadEnv(report.target.slice(8).replace('/','.') + '.review.json',
    [JSON.stringify({...report,impact},null,2)])
}
let draftGeneration = 0
async function draftEnvironment(id,source,receipt,imported = {}) {
  const generation = ++draftGeneration
  const owner = source.nodes[id]
  const values = source.preferences[id]
  const form = $('envDraft')
  const choices = $('envChoices')
  const impact = $('envImpact')
  $('comparison').replaceChildren()
  form.hidden = false
  choices.replaceChildren()
  impact.replaceChildren()
  const review = $('composeReview')
  const status = $('composeStatus')
  const stage = $('stageEnv')
  const assess = $('reviewEnv')
  const prior = $('priorEnv')
  const active = () => generation === draftGeneration && !form.hidden && $('registry').open && $('consumer').value === id
  assess.hidden = stage.hidden = prior.hidden = true
  $('profiles').hidden = true
  $('profiles').open = false
  $('saveEnv').disabled = true
  review.replaceChildren()
  status.textContent = 'Checking Compose sources…'
  let target, item
  try {
    const configs = await api('compose')
    if (!active()) return
    const match = Object.entries(configs).find(([,row]) => row.uid === id)
    if (match) [target,item] = match
    status.textContent = item ? target + ' · ' + (item.version ? 'Revision ' + item.version : 'No staged override') :
      'Download only · No unique supported Compose binding.'
  } catch {
    if (!active()) return
    status.textContent = 'Download only · Compose registry unavailable.'
  }
  if (receipt) add(status,'small',receipt.outcome + ' · Receipt ' + receipt.id)
  if (item) {
    add(status,'small','WUD · ' + item.policy + ' · ' + item.baseline)
    if (item.sourceChanged) add(status,'small','Source changed. Review staged values again before export.').className = 'warn'
    if (item.desired && Object.keys(item.desired).length) {
      add(status,'small','Staged · ' + Object.entries(item.desired).map(([k,v]) => k + '=' + v).join(', ') +
        (item.differences.length ? ' · Differs from runtime' : ' · Matches runtime'))
    }
    if (item.override) {
      const download = add(status,'button','Download staged JSON')
      download.type = 'button'
      download.onclick = async () => {
        download.disabled = true
        try {
          const live = (await api('compose'))[target]
          if (!active()) return
          if (!live?.override || live.version !== item.version) throw Error('Source or staging changed. Reopen Environment.')
          downloadEnv(target.split('/').slice(1).join('.') + '.override.json',[JSON.stringify(live.override,null,2)])
        } catch (e) { if (active()) review.textContent = e.message }
        finally { download.disabled = false }
      }
    }
    assess.hidden = stage.hidden = false
    prior.hidden = !item.previous
  }
  for (const [key,before] of Object.entries(values)) {
    const label = add(choices,'label',key + ' · Docker ' + before)
    const input = add(label,'select','')
    input.name = key
    input.add(new Option('Inherit',''))
    for (const value of source.choices[key]) input.add(new Option(value,value))
    input.value = imported[key] ?? item?.desired?.[key] ?? ''
  }
  function preview() {
    const current = snapshot.sources.Docker
    const entries = []
    impact.replaceChildren()
    review.replaceChildren()
    $('saveEnv').disabled = true
    assess.disabled = stage.disabled = true
    if ($('consumer').value !== id || !current || stale(current) || !current.nodes[id] ||
        JSON.stringify(values) !== JSON.stringify(current.preferences?.[id])) {
      add(impact,'div','Source changed or stale. Reopen Environment before drafting.').className = 'warn'
      return entries
    }
    for (const [key,value] of new FormData(form)) {
      if (!source.choices[key]?.includes(value)) continue
      entries.push(key + '=' + value)
      add(impact,'div',key + ' · ' + values[key] + ' → ' + value)
      const declarations = current.environment.filter(r => r.uid === id && Object.hasOwn(r.keys,key))
      for (const item of declarations) add(impact,'small',item.scope + ' · ' + item.path)
      if (declarations.some(item => item.scope === 'environment'))
        add(impact,'small','Explicit Compose entries take priority over an env_file.').className = 'warn'
      if (!declarations.length) add(impact,'small','No declaration observed. Check the image and stack owner.')
    }
    if (item) {
      assess.disabled = false
      const previous = item.desired || {}
      const changed = entries.length !== Object.keys(previous).length ||
        Object.entries(previous).some(([k,v]) => !entries.includes(k + '=' + v))
      stage.disabled = !changed && !(entries.length && item.sourceChanged)
      stage.textContent = entries.length || !Object.keys(previous).length ? 'Preview staging' : 'Preview removal'
    }
    if (!entries.length) add(impact,'div','Inherit leaves each value under the current service owner’s control.')
    else {
      const {paths,unknown} = simulate(nodes,edges,id,'loss',stale)
      add(impact,'small','Recreating ' + owner.name + ' may interrupt ' + paths.size + ' dependent components. ' +
        unknown.length + ' uncertain links excluded. Review ownership and readiness first.')
      add(impact,'small','Draft contains selected keys only. No deployment or restart.').className = 'warn'
      $('saveEnv').disabled = false
    }
    return entries
  }
  choices.onchange = preview
  $('profiles').hidden = false
  draftProfiles(target?.split('/')[1],active,choices,preview)
  prior.onclick = () => {
    for (const input of choices.querySelectorAll('select')) input.value = item.previous[input.name] ?? ''
    preview()
  }
  async function assessRecreation(refresh) {
    const entries = preview()
    if (!active() || assess.disabled) return
    assess.disabled = true
    review.textContent = refresh ? 'Checking maintenance evidence…' : 'Comparing deployment map with Docker…'
    const check = review.firstChild
    try {
      if (refresh) {
        maintenanceReport = await api('maintenance',{run:true})
        if (!active() || check !== review.firstChild) return
      }
      const request = {target,values:Object.fromEntries(entries.map(line => line.split('='))),
        source:item.source,version:item.version ?? 0}
      const report = await api('compose/review',request)
      if (!active() || check !== review.firstChild) return
      if (!nodes[id] || stale(nodes[id].source)) throw Error('Inventory changed. Reopen Environment.')
      showRecreation(review,report,item,assessRecreation)
    } catch (e) { if (active() && check === review.firstChild) review.textContent = e.message }
    finally { if (active()) assess.disabled = false }
  }
  assess.onclick = () => assessRecreation(false)
  stage.onclick = async () => {
    const entries = preview()
    if (!active() || stage.disabled) return
    stage.disabled = true
    review.textContent = 'Verifying source files and Compose syntax…'
    const check = review.firstChild
    try {
      const draft = await api('compose/preview',{target,values:Object.fromEntries(entries.map(line => line.split('='))),
        source:item.source,version:item.version ?? 0})
      if (!active() || check !== review.firstChild) return
      review.replaceChildren()
      add(review,'b',target + ' · Local registry only')
      add(review,'small','WUD · ' + draft.plan.policy + ' · ' + draft.plan.baseline)
      add(review,'small','Deployment map · ' + draft.plan.fileChain)
      composeDiff(review,draft.plan.before,draft.plan.after)
      const files = add(review,'details','')
      add(files,'summary',item.files.length + ' sources at creation · ' + (item.owner.files?.length ?? 0) + ' mapped')
      for (const path of item.files) add(files,'small',path)
      if (item.owner.files && item.owner.state !== 'Same files') {
        add(files,'b','Deployment map')
        for (const path of item.owner.files) add(files,'small',path)
      }
      add(review,'small','No source files will change. No container will restart.')
      add(review,'small','Expires ' + clock(draft.plan.expires) + ' · ' + draft.fingerprint)
      const approve = add(review,'button',entries.length ? 'Approve staging' : 'Approve removal')
      approve.type = 'button'
      approve.onclick = async () => {
        approve.disabled = true
        try {
          const result = await api('compose/apply',draft)
          if (active()) draftEnvironment(id,source,result)
        } catch (e) { if (active()) review.textContent = e.message }
      }
    } catch (e) { if (active() && check === review.firstChild) review.textContent = e.message }
    finally { if (active() && review.firstChild) stage.disabled = false }
  }
  form.onsubmit = event => {
    event.preventDefault()
    const entries = preview()
    if (entries.length) downloadEnv(owner.name + '.draft.env',
      ['# Changes only for ' + owner.name + ' · ' + id.slice(10,22),...entries])
  }
  preview()
}
$('discardEnv').onclick = () => { $('envDraft').hidden = true }
function environment(uid, key, view = 'all') {
  if (!snapshot) return
  const {Docker,Windows} = snapshot.sources
  const rows = []
  const scope = $('consumer')
  const search = $('findKey')
  const comparison = $('comparison')
  const mode = $('envView')
  mode.value = view
  const compared = []
  const gaps = Object.entries(Docker?.gaps || {}).flatMap(([id,reasons]) =>
    Object.entries(reasons).map(([reason,count]) => ({id,owner:Docker.nodes[id]?.name || id,state:reason,count})))
  comparison.replaceChildren()
  scope.replaceChildren(new Option('All scopes',''))
  search.value = key || ''
  function entry(id,key,state,source,collector,template = true) {
    const owner = nodes[id]?.name || id
    rows.push({id,key,owner,state:stale(collector) ? 'Stale · ' + state : state,source,template})
  }
  for (const [name,keys] of Object.entries(Windows?.environment || {})) {
    const label = 'Windows ' + name
    scope.add(new Option(label,label))
    for (const key of keys) entry(label,key,'Present · masked',name === 'process' ? 'Collector process' : 'Registry',Windows)
  }
  for (const [id,node] of Object.entries(Docker?.nodes || {})) {
    if (node.kind !== 'container') continue
    scope.add(new Option(node.name,id))
    for (const key of node.environment) {
      const prefs = Docker.preferences?.[id]
      const value = prefs && Object.hasOwn(prefs,key) ? prefs[key] : node.emptyKeys?.includes(key) ? 'Empty' : 'Present · masked'
      entry(id,key,value,'Docker inspect',Docker)
    }
  }
  const priority = {environment:0, env_file:1, 'interpolation candidate':2}
  const declarations = [...(Docker?.environment || [])].reverse().sort((a,b) => priority[a.scope]-priority[b.scope])
  for (const item of declarations) {
    const candidate = item.scope === 'interpolation candidate'
    for (const [key,value] of Object.entries(item.keys)) {
      const rank = item.shadowed?.includes(key) ? 'Overridden' :
        !item.shadowed || candidate ? '' : item.partial ? 'Partial coverage' : 'Highest observed'
      const missing = !candidate && !nodes[item.uid]?.environment.includes(key) ? 'Absent from container' : ''
      entry(item.uid,key,[item.scope,value,rank,missing].filter(Boolean).join(' · '),item.path,Docker,!candidate)
      if (item.comparison && Object.hasOwn(item.comparison,key)) {
        const {current,result} = item.comparison[key]
        compared.push({id:item.uid,key,owner:Docker.nodes[item.uid].name,source:item.path,
          declared:value,current,result:stale(Docker) ? 'Stale' : result})
      }
    }
  }
  compared.sort((a,b) => Number(b.result === 'Differs') - Number(a.result === 'Differs') || a.owner.localeCompare(b.owner))
  rows.sort((a,b) => a.key.localeCompare(b.key) || a.owner.localeCompare(b.owner))
  let exactKey = key
  $('registryStatus').textContent = [Windows,Docker].map((s,i) =>
    ['Windows','Docker'][i] + ' · ' + (!s || stale(s) ? 'Unavailable or stale' : clock(s.observed))).join(' / ') +
    (Docker?.skipped ? ' / ' + Docker.skipped + ' Compose references skipped' : '')
  function filter() {
    const term = search.value.toLowerCase().trim()
    const audit = mode.value === 'compare', missing = mode.value === 'gaps'
    const visible = (audit ? compared : missing ? gaps : rows).filter(r =>
      (!scope.value || r.id === scope.value) && (exactKey ? r.key === exactKey :
        [r.key,r.owner,r.source,r.state,r.result,r.current,r.declared].some(s => s?.toLowerCase().includes(term))))
    const count = (n,label) => n + ' ' + label + (n === 1 ? '' : 's')
    const scopes = count(new Set(visible.map(r => r.id)).size,'scope')
    const header = $('envHead')
    header.classList.toggle('audit',audit)
    header.replaceChildren()
    const labels = missing ? ['Consumer','Skipped','Reason'] : audit ?
      ['Key','Consumer','Compose','Docker','Result','Source'] : ['Key','Consumer','Observed state','Source']
    for (const label of labels) add(header,'th',label)
    $('envHelp').textContent = missing ? 'Skipped sources can change precedence. Inspect them with the stack owner.' :
      audit ? 'Highest observed declaration vs Docker at creation. Select a consumer to review its environment or a key to find every consumer.' :
      'Select a key to see all scopes. Explicit Compose entries outrank env_file. Project .env files are possible interpolation inputs. Masked values are never compared.'
    $('keyCount').textContent = missing ? count(visible.reduce((n,r) => n+r.count,0),'skipped reference') + ' / ' + scopes :
      audit ? [count(visible.length,'setting'),count(visible.filter(r => r.result === 'Differs').length,'difference'),
        visible.filter(r => !['Matches','Differs'].includes(r.result)).length + ' uncertain'].join(' / ') :
      [count(new Set(visible.map(r => r.key)).size,'key'),scopes,count(visible.length,'observation')].join(' / ')
    const scoped = scope.value.startsWith('container:')
    $('template').hidden = audit || missing || !scoped
    for (const option of scope.options) option.hidden = mode.value !== 'all' && option.value.startsWith('Windows ')
    $('compare').hidden = $('makeDraft').hidden = missing || !scoped
    const keys = [...new Set(visible.filter(r => r.template).map(r => r.key).filter(k => /^[A-Za-z_][A-Za-z0-9_]*$/.test(k)))]
    $('template').disabled = !scope.value.startsWith('container:') || !keys.length
    $('template').onclick = () => downloadEnv('service.env.example',keys.map(k => k + '='))
    const body = $('keys')
    body.replaceChildren()
    $('registryRows').scrollTop = 0
    if (!visible.length) {
      const empty = add(add(body,'tr',''),'td',missing && Docker && !stale(Docker) && Docker.gaps ?
        'No skipped Compose references in this selection.' : 'No matching observations.')
      empty.colSpan = labels.length
    }
    function page(start) {
      for (const r of visible.slice(start,start+100)) {
        const tr = add(body,'tr','')
        if (!missing) {
          const key = add(add(tr,'td',''),'button',r.key)
          key.title = 'Find this key across all scopes'
          key.onclick = () => {
            mode.value = 'all'
            scope.value = ''
            exactKey = search.value = r.key
            scope.onchange()
          }
        }
        const owner = add(tr,'td','')
        if (audit) add(owner,'button',r.owner).onclick = () => {
          scope.value = r.id
          mode.value = 'all'
          search.value = ''
          scope.onchange()
        }
        else if (nodes[r.id]) add(owner,'button',r.owner).onclick = () => {
          $('registry').close()
          if (nodes[r.id]) choose(r.id)
        }
        else owner.textContent = r.owner
        if (missing) {
          add(tr,'td',r.count).dataset.label = 'Skipped'
          add(tr,'td',r.state)
          continue
        }
        if (audit) {
          add(tr,'td',r.declared).dataset.label = 'Compose'
          add(tr,'td',r.current).dataset.label = 'Docker'
          const status = add(tr,'td',r.result)
          status.className = status.textContent === 'Matches' ? 'good' : 'warn'
        } else add(tr,'td',r.state)
        const source = add(tr,'td','')
        if (r.source.length > 32) {
          const detail = add(source,'details','')
          add(detail,'summary',r.source.split(/[\\/]/).pop()).title = r.source
          add(detail,'small',r.source)
        } else source.textContent = r.source
      }
      if (visible.length > start + 100) {
        const more = add(body,'tr','')
        const cell = add(more,'td','')
        cell.colSpan = labels.length
        add(cell,'button','Show more').onclick = () => { more.remove(); page(start+100) }
      }
    }
    page(0)
  }
  scope.onchange = () => {
    draftGeneration++
    comparison.replaceChildren()
    $('envDraft').hidden = true
    $('compare').disabled = !scope.value.startsWith('container:') || stale(Docker)
    $('makeDraft').disabled = $('compare').disabled || !Object.keys(Docker.preferences?.[scope.value] || {}).length
    $('makeDraft').title = $('makeDraft').disabled ? 'Select a container with recognized non-secret preferences' : ''
    filter()
  }
  $('makeDraft').onclick = () => draftEnvironment(scope.value,Docker)
  $('compare').disabled = true
  $('compare').onclick = () => $('envFile').click()
  $('envFile').onchange = async () => {
    const file = $('envFile').files[0]
    $('envFile').value = ''
    if (!file) return
    const id = scope.value
    const owner = Docker.nodes[id]
    const generation = ++draftGeneration
    $('envDraft').hidden = true
    comparison.replaceChildren()
    try {
      if (file.size > 262144) throw Error('File exceeds 256 KiB')
      const content = new TextDecoder('utf-8',{fatal:true}).decode(await file.arrayBuffer())
      if (generation !== draftGeneration || scope.value !== id || !$('registry').open) return
      const observed = Docker.preferences?.[id] || {}
      const draft = environmentDraft(content,owner.environment,owner.emptyKeys,observed,Docker.choices)
      const supported = draft.filter(row => row.choice)
      add(comparison,'p',draft.length + ' keys for ' + owner.name + ' · ' + supported.length +
        ' supported for import · File stays in this browser')
      if (supported.length) {
        const controls = add(comparison,'section','')
        const selected = new Map()
        const load = add(controls,'button','Import selected into draft')
        load.disabled = true
        for (const {key,choice} of supported) {
          const label = add(controls,'label','')
          const input = add(label,'input','')
          input.type = 'checkbox'
          label.append(key + ' · Docker ' + observed[key] + ' → ' + choice)
          input.onchange = () => {
            if (input.checked) selected.set(key,choice)
            else selected.delete(key)
            load.disabled = !selected.size
          }
        }
        controls.append(load)
        load.onclick = () => draftEnvironment(id,Docker,null,Object.fromEntries(selected))
      }
      for (const item of draft) if (!item.choice) add(comparison,'div',item.key + ' · ' + item.current + ' → ' +
        item.state + (item.refs.length ? ' · References ' + item.refs.join(', ') : '') + ' · Compare only')
    } catch (e) {
      if (generation === draftGeneration && scope.value === id) add(comparison,'p',e.message).className = 'warn'
    }
  }
  search.oninput = () => { exactKey = null; filter() }
  mode.onchange = () => {
    exactKey = null
    search.value = ''
    if (mode.value !== 'all' && scope.value.startsWith('Windows ')) scope.value = ''
    scope.onchange()
  }
  if (uid) scope.value = uid
  scope.onchange()
  $('registry').showModal()
}

const viewFields = ['query','kind','health','provider']
let savedViews = []
function commands() {
  const box = $('commands')
  const term = $('command').value.trim().toLowerCase()
  const words = term.split(/\s+/)
  const matches = text => words.every(word => text.toLowerCase().includes(word))
  box.replaceChildren()
  box.scrollTop = 0
  function action(label, run, keywords = '') {
    if (!matches(label + ' ' + keywords)) return
    add(box,'button',label).onclick = () => { $('viewPicker').close(); run() }
  }
  for (const id of ['home','explore','ops','environment','settings','routes','openBrief','export','coverage']) {
    const button = $(id)
    if (!button.disabled) action(button.textContent,() => button.click())
  }
  if (term) {
    action('Environment · Compose vs Docker',() => environment(null,null,'compare'),'compare drift')
    action('Environment · Coverage gaps',() => environment(null,null,'gaps'),'skipped compose')
    for (const button of $('settingsNav').children) {
      const page = button.dataset.page
      action('Settings · ' + button.textContent,() => {
        if (page === 'monitoring') return editSettings()
        $('editor').showModal()
        settingsPage(page)
      },page === 'startup' ? 'startup steam jetbrains toolbox logon sign-in tasks' : page)
    }
    for (const board of $('board').options) {
      action('Operations · ' + board.text,() => openBoard(board.value),board.value === 'verification' ? 'verify checks' : board.value)
    }
  }
  for (const view of savedViews) {
    if (!matches(view.name + ' ' + view.note)) continue
    const row = add(box,'div','')
    row.className = 'bar'
    const run = add(row,'button',view.name)
    add(run,'small',[displayName(nodes[view.uid]?.name) || 'Selection unavailable',view.note].filter(Boolean).join(' · '))
    run.onclick = () => {
      for (const key of viewFields) {
        $(key).value = view[key]
        if ($(key).selectedIndex === -1) $(key).selectedIndex = 0
      }
      $('viewPicker').close()
      if (nodes[view.uid]) choose(view.uid)
      else inventory()
    }
    const remove = add(row,'button','Remove')
    remove.className = 'remove'
    remove.onclick = async () => {
      try {
        await api('views',{name:view.name,remove:true})
        savedViews = savedViews.filter(v => v !== view)
        commands()
      } catch (e) { $('viewStatus').textContent = e.message }
    }
  }
  if (!term) return
  for (const id of Object.keys(nodes).filter(id => matches(nodes[id].name)).slice(0,20)) {
    const hit = add(box,'button',displayName(nodes[id].name))
    add(hit,'small',nodes[id].kind + ' · ' + state(nodes[id]))
    hit.onclick = () => { $('viewPicker').close(); if (nodes[id]) choose(id) }
  }
  const keys = new Set()
  for (const list of Object.values(snapshot?.sources.Windows?.environment || {})) {
    for (const key of list) keys.add(key)
  }
  for (const [id,node] of Object.entries(snapshot?.sources.Docker?.nodes || {})) {
    if (node.kind !== 'container') continue
    if (mediaApp(node.name)) action(node.name + ' · Settings',() => openMedia(id),'media')
    action(node.name + ' · Environment',() => environment(id))
    for (const key of node.environment) keys.add(key)
  }
  for (const declaration of snapshot?.sources.Docker?.environment || []) {
    for (const key of Object.keys(declaration.keys)) keys.add(key)
  }
  const matchingKeys = [...keys].filter(key => matches('Key ' + key)).sort((a,b) => a.length - b.length)
  for (const key of matchingKeys.slice(0,10)) {
    action('Key · ' + key,() => environment(null,key))
  }
  if (!box.childElementCount) add(box,'p','No matching commands or components')
}
$('command').oninput = commands
$('viewPicker').onkeydown = e => {
  if (e.isComposing || (e.target !== $('command') && !$('commands').contains(e.target))) return
  const buttons = [...$('commands').querySelectorAll('button:not(.remove)')]
  if (e.key === 'Enter' && e.target === $('command')) {
    e.preventDefault()
    if (!e.repeat) buttons[0]?.click()
  } else if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
    e.preventDefault()
    const choices = [$('command'),...buttons]
    const next = choices.indexOf(e.target) + (e.key === 'ArrowDown' ? 1 : -1)
    choices[(next + choices.length) % choices.length].focus()
  }
}
$('views').onclick = async () => {
  $('command').value = $('viewStatus').textContent = ''
  $('viewPicker').showModal()
  commands()
  try {
    savedViews = await api('views')
    if (document.activeElement === $('command')) commands()
  }
  catch (e) { $('viewStatus').textContent = e.message }
}
$('closeViews').onclick = () => $('viewPicker').close()
$('saveView').onsubmit = async e => {
  e.preventDefault()
  if (!selected) return
  const view = Object.fromEntries(viewFields.map(key => [key,$(key).value]))
  try {
    await api('views',{...view,name:$('viewName').value,uid:selected,note:$('note').value})
    savedViews = await api('views')
    $('saveView').reset()
    $('command').value = ''
    $('viewStatus').textContent = 'Saved on this host.'
    commands()
  } catch (error) { $('viewStatus').textContent = error.message }
}
document.addEventListener('keydown',e => {
  if (e.ctrlKey && e.key.toLowerCase() === 'k' && !document.querySelector('dialog[open]')) {
    e.preventDefault()
    $('views').click()
  }
})

$('ops').onclick = () => { $('operations').showModal(); dashboard() }
$('closeOps').onclick = () => $('operations').close()
$('operations').onclose = () => { if (document.fullscreenElement) document.exitFullscreen() }
$('fullscreen').onclick = () => document.fullscreenElement ? document.exitFullscreen() : $('operations').requestFullscreen()
document.onfullscreenchange = () => { $('fullscreen').textContent = document.fullscreenElement ? 'Exit full screen' : 'Full screen' }
$('board').onchange = () => { $('findTile').value = ''; dashboard() }
$('taskScope').onchange = $('resourceOrder').onchange = dashboard
$('findTile').oninput = () => $('board').value === 'verification' ? checkResults() : dashboard()
let verification, checkGeneration = 0
$('runChecks').onclick = () => loadChecks(true)
async function loadChecks(run = false) {
  if (!run && $('runChecks').disabled) return
  const generation = ++checkGeneration
  if (run) $('runChecks').disabled = true
  $('opsStatus').textContent = run ? 'Checking installed files, database, settings, media backups, Docker and Kuma…' : 'Reading latest checks…'
  try {
    const data = await api('verification',run ? {run:true} : undefined)
    if (generation !== checkGeneration) return
    verification = data
    if ($('board').value === 'verification') checkResults()
  } catch (e) {
    if (generation !== checkGeneration || $('board').value !== 'verification') return
    verification = null
    $('tiles').replaceChildren()
    $('opsStatus').textContent = e.message
  } finally { if (run) $('runChecks').disabled = false }
}
function checkResults() {
  const grid = $('tiles')
  const status = $('opsStatus')
  grid.replaceChildren()
  if (!verification?.checked) {
    status.textContent = 'Run checks to verify the installation, SQLite database, active settings, media backups, Docker probes and stored Kuma heartbeats.'
    return
  }
  const term = $('findTile').value.trim().toLowerCase()
  const ranks = ['Failed','Review','Outdated','Unknown','Passed']
  const counts = Object.fromEntries(ranks.map(label => [label,0]))
  const checks = Object.entries(verification.checks).map(([id,result]) => {
    const label = result.invalid ? 'Outdated' : result.status
    counts[label]++
    return {...result,id,label}
  })
  status.textContent = 'Run ' + verification.id + ' · Check v' + verification.version + ' · ' + clock(verification.checked) + ' · ' +
    ranks.filter(label => counts[label]).map(label => counts[label] + ' ' + label.toLowerCase()).join(' / ') +
    ' · Evidence expires after 15 minutes.'
  const table = add(grid,'table','')
  const head = add(add(table,'thead',''),'tr','')
  for (const title of ['Component','Result','Evidence','Observed']) add(head,'th',title)
  const body = add(table,'tbody','')
  for (const row of checks.sort((a,b) => ranks.indexOf(a.label)-ranks.indexOf(b.label) || a.name.localeCompare(b.name))) {
    if (![row.name,row.source,row.label,row.detail,row.invalid].join(' ').toLowerCase().includes(term)) continue
    const tr = add(body,'tr','')
    const name = add(tr,'td','')
    if (nodes[row.id]) add(name,'button',displayName(row.name)).onclick = () => { $('operations').close(); choose(row.id) }
    else if (nodes[row.container]) add(name,'button',displayName(row.name)).onclick = () => { $('operations').close(); openMedia({jobs:row.container}) }
    else name.textContent = displayName(row.name)
    add(name,'small',row.source)
    add(tr,'td',row.label).className = row.label === 'Passed' ? 'good' : row.label === 'Unknown' ? '' : 'warn'
    const detail = add(tr,'td',row.invalid || row.detail)
    if (row.invalid) add(detail,'small','At check · ' + row.detail)
    if (row.created) add(detail,'small','Scheduled backup · ' + clock(row.created))
    add(tr,'td',row.observed ? clock(row.observed) : '—')
  }
  if (!body.rows.length) add(add(body,'tr',''),'td','No matching checks').colSpan = 4
}
function resourceLimits(limits) {
  if (!limits) return ['Limits unknown']
  const size = bytes => +(bytes / 2**20).toFixed(2) + ' MiB'
  const {memory,swapTotal,reservation,nanoCpus,quota,period,cpus,pids} = limits
  const lines = [memory ? 'RAM cap ' + size(memory) : 'No RAM cap']
  if (swapTotal) lines.push('RAM + swap ' + (swapTotal === -1 ? 'unlimited' : size(swapTotal)))
  else if (memory) lines.push('Swap default')
  if (reservation) lines.push('Reserved ' + size(reservation))
  if (nanoCpus > 0) lines.push('CPU cap ' + nanoCpus / 1e9 + ' cores')
  if (quota > 0) lines.push('CPU quota ' + quota + ' µs / ' + (period ? period + ' µs' : 'default period'))
  if (cpus) lines.push('CPU set ' + cpus)
  if (pids > 0) lines.push('PID cap ' + pids)
  return lines
}
function ramDescription(rule) {
  return rule ? rule.threshold + '% for ' + rule.required + (rule.required === 1 ? ' sample' : ' samples') +
    ' · ' + resourceLimits({memory:rule.limit})[0] : 'Off'
}
function editRam(uid,node,policy) {
  const dialog = $('ramEditor'), form = $('ramDraft'), box = $('ramReview')
  const limit = node.limits.memory
  const {percent,required} = form.elements
  function load(rule) {
    percent.value = rule?.threshold ?? 0
    required.value = rule?.required ?? 3
    box.replaceChildren()
  }
  function show() {
    const stats = snapshot.sources.Stats
    const usage = stats && !stale(stats) && stats.samples?.[uid]?.usage
    $('ramScope').textContent = node.name + ' · ' + uid.slice(10,22) + ' · ' + resourceLimits(node.limits)[0]
    add($('ramScope'),'small','Docker used / limit · ' + (usage || 'Unavailable'))
    add($('ramScope'),'small','Saved alert · ' + ramDescription(policy?.after))
    $('restoreRam').disabled = !policy?.version || Boolean(policy.before && policy.before.limit !== limit)
    load(policy?.after)
  }
  show()
  dialog.showModal()
  $('closeRam').onclick = () => dialog.close()
  $('restoreRam').onclick = () => load(policy.before)
  form.oninput = () => box.replaceChildren()
  form.onsubmit = async event => {
    event.preventDefault()
    box.replaceChildren()
    const status = add(box,'small','Checking Docker…')
    try {
      const approval = await api('ram/preview',{uid,limit,version:policy?.version || 0,
        percent:percent.valueAsNumber,required:required.valueAsNumber})
      if (!status.isConnected || !dialog.open) return
      const {plan,fingerprint} = approval
      status.textContent = 'Visualizer only · ' + plan.name + ' · ' + plan.uid.slice(10,22)
      add(box,'p',ramDescription(plan.before) + ' → ' + ramDescription(plan.after))
      if (plan.after) add(box,'small','Clears below ' + Math.max(1,plan.after.threshold-5) +
        '%. Replacing this container or changing its cap suspends the alert.')
      add(box,'small','Expires ' + clock(plan.expires) + ' · ' + fingerprint)
      const approve = add(box,'button','Approve this alert change')
      approve.onclick = async () => {
        approve.disabled = true
        try {
          policy = await api('ram/apply',approval)
          if (!approve.isConnected) return
          show()
          add(box,'small','Saved · Receipt ' + policy.version + ' · Applies on the next scan.')
        } catch (e) { if (approve.isConnected) box.textContent = e.message }
      }
    } catch (e) { status.textContent = e.message }
  }
}
function containerResources(grid,term,inspect) {
  grid.className = 'verification resources'
  const {Docker,Stats} = snapshot.sources
  const current = Docker && !stale(Docker)
  const samples = current && Stats && !stale(Stats) ? Stats.samples : null
  const order = $('resourceOrder').value
  const list = []
  for (const [id,node] of Object.entries(nodes)) {
    if (node.kind !== 'container' || ![node.name,node.tag,node.state,node.restartPolicy].join(' ').toLowerCase().includes(term)) continue
    const limits = current ? node.limits : null
    if (order === 'uncapped' && limits?.memory !== 0) continue
    const sample = samples?.[id]
    const rows = snapshot.trends[id] || []
    const peak = rows.length ? Math.max(...rows.map(row => row[2])) : null
    const used = sample?.usage?.match(/^([\d.]+)(B|KiB|MiB|GiB|TiB)\s*\//)
    const usage = used ? Number(used[1]) * {B:1,KiB:1024,MiB:2**20,GiB:2**30,TiB:2**40}[used[2]] : null
    const rank = {usage,peak,memoryLimit:limits?.memory,cpu:sample?.cpu,pids:sample?.pids,memory:sample?.memory}[order]
    list.push({id,node,limits,sample,rows,peak,rank:rank ?? -1})
  }
  list.sort((a,b) => b.rank-a.rank || a.node.name.localeCompare(b.node.name))
  $('opsStatus').textContent = (samples ? 'Docker stats · ' + clock(Stats.observed) : 'Stats unavailable or stale') +
    ' · ' + list.length + ' shown' + (current ? ' · ' + list.filter(x => x.limits?.memory === 0).length + ' without a RAM cap' : ' · Docker stale') +
    ' · CPU spans cores. Peaks use sampled percentages over the past hour.'
  const table = add(grid,'table','')
  const head = add(add(table,'thead',''),'tr','')
  const labels = ['Container','RAM used / limit','CPU · PIDs','Peak RAM · CPU','Configured limits','Network RX / TX · Block read / write']
  for (const label of labels) add(head,'th',label)
  const body = add(table,'tbody','')
  for (const {id,node,limits,sample,rows,peak} of list) {
    const row = add(body,'tr','')
    const cell = (value,detail) => {
      const td = add(row,'td',value)
      td.dataset.label = labels[row.cells.length-1]
      if (detail) add(td,'small',detail)
      return td
    }
    const name = cell('')
    add(name,'button',node.name).onclick = () => inspect(id)
    add(name,'small',current ? node.state + ' · ' + node.restarts + ' restarts' : 'Stale')
    if (current && node.oomKilled) add(name,'small','Out of memory kill').className = 'warn'
    const usage = cell(sample?.usage || '—',sample ? sample.memory + '%' : '')
    const policy = Stats?.pressure?.[id]
    if (limits && (node.state === 'running' || policy?.after)) {
      const rule = policy?.after, state = policy?.state
      const label = !rule ? 'Set alert' : rule.limit !== limits.memory ? 'Alert paused' :
        !sample || state?.threshold == null ? 'Alert · pending' : state.alert ? 'Alert active' :
        '≥ ' + rule.threshold + '% · ' + state.count + '/' + rule.required
      const edit = add(usage,'button',label)
      edit.title = 'Edit RAM alert · ' + node.name
      edit.onclick = () => editRam(id,node,policy)
    }
    cell(sample ? sample.cpu + '%' : '—',sample?.pids == null ? '' : sample.pids + ' PIDs')
    const history = cell(peak == null ? '—' : peak + '% · ' + Math.max(...rows.map(row => row[1])) + '%',
      rows.length + (rows.length === 1 ? ' sample' : ' samples'))
    if (rows.length) history.title = clock(rows[0][0]) + ' – ' + clock(rows.at(-1)[0])
    const [ram,...rest] = resourceLimits(limits)
    cell(ram,rest.join(' · '))
    cell(sample?.network || '—',sample?.io)
  }
  if (!list.length) add(add(body,'tr',''),'td',!current ? 'Docker unavailable or stale' : 'No matching containers').colSpan = labels.length
}
function reliability(grid,term,inspect) {
  grid.className = 'verification reliability'
  const matches = monitorTargets()
  const labels = {running:'Running',probe:'Healthy probes',stable:'No restart observed',dependencies:'Dependencies healthy'}
  const services = Object.keys(nodes).filter(id => nodes[id].kind === 'container').map(id => {
    const node = nodes[id], summary = snapshot.summaries?.[id]
    return {id,node,measures:summary?.reliability || {},score:summary?.score,monitors:matches.get(id) || []}
  }).filter(({node,monitors}) => [node.name,node.tag,...monitors.map(id => nodes[id].name)]
    .join(' ').toLowerCase().includes(term))
  services.sort((a,b) => (a.score ?? -1)-(b.score ?? -1) || a.node.name.localeCompare(b.node.name))
  $('opsStatus').textContent = services.length + (services.length === 1 ? ' service' : ' services') +
    ' · Equal weight per measured ratio over up to 7 days. Scores need 3 samples and 2 ratios. ' +
    'Kuma, recovery and configuration integrity are outside this score.'
  const table = add(grid,'table','')
  const head = add(add(table,'thead',''),'tr','')
  for (const name of ['Container','Score','Docker observations','Possible Kuma checks']) add(head,'th',name)
  const body = add(table,'tbody','')
  for (const {id,node,score,measures,monitors} of services) {
    const row = add(body,'tr','')
    const name = add(row,'td','')
    add(name,'button',node.name).onclick = () => inspect(id)
    add(name,'small',stale(node.source) ? 'Stale' : node.state + ' · ' + (node.health || 'No probe'))
    const value = add(row,'td',stale(node.source) ? 'Stale' : score == null ? 'Pending' : score + '%')
    if (score < 100) value.className = 'warn'
    add(value,'small',Object.keys(measures).length + '/4 ratios' + (!measures.probe ? ' · No probe data' : ''))
    const observations = add(row,'td','')
    for (const [key,label] of Object.entries(labels)) {
      const m = measures[key]
      const line = add(observations,'div',label + ' · ' + (m ? m.passed + '/' + m.total : '—'))
      if (m) {
        line.title = 'Hourly buckets · ' + clock(m.since) + ' – ' + clock(m.lastHour)
        if (m.passed < m.total) line.className = 'warn'
      }
    }
    if (measures.running) add(observations,'small','Since hour of ' + clock(measures.running.since))
    const checks = add(row,'td','')
    if (monitors.length) showMonitors(checks,monitors,inspect)
    else add(checks,'small',!snapshot.sources.Kuma || stale(snapshot.sources.Kuma) ? 'Kuma unavailable' : 'No endpoint match')
  }
  if (!services.length) add(add(body,'tr',''),'td','No matching services').colSpan = 4
}
const startupTask = name => ['\\Custom - Startup - Steam','\\HomeLab\\System\\Startup\\StartJetBrainsToolbox'].includes(name)
function openStartup() {
  if ($('operations').open) $('operations').close()
  $('editor').showModal()
  settingsPage('startup')
}
let schedules, scheduleExpiry, scheduleError
$('readSchedules').onclick = async () => {
  const button = $('readSchedules')
  button.disabled = true
  button.textContent = 'Reading schedules…'
  clearTimeout(scheduleExpiry)
  schedules = scheduleError = null
  try {
    schedules = await api('schedules')
    scheduleExpiry = setTimeout(() => {
      schedules = null
      scheduleError = 'Broker observations expired. Read again for current schedules.'
      if ($('operations').open && $('board').value === 'task') dashboard()
    },90000)
    if ($('board').value === 'task') {
      $('taskScope').value = 'broker'
      $('findTile').value = ''
    }
  } catch (e) { scheduleError = e.message }
  button.disabled = false
  button.textContent = 'Read broker schedules'
  if ($('board').value === 'task') dashboard()
}
function scheduledTasks(grid,term,inspect) {
  grid.className = 'verification schedules'
  const scope = $('taskScope').value
  const windows = snapshot?.sources.Windows, events = snapshot?.sources.Events
  const tasks = new Map()
  for (const [id,node] of Object.entries(nodes)) {
    if (!['task','execution'].includes(node.kind)) continue
    const key = node.name.toLowerCase()
    if (!tasks.has(key)) tasks.set(key,{name:node.name})
    const row = tasks.get(key)
    if (node.kind === 'task') Object.assign(row,{task:node,id})
    else Object.assign(row,{run:node,runId:id})
  }
  for (const task of schedules?.rows || []) {
    const key = task.name.toLowerCase()
    if (!tasks.has(key)) tasks.set(key,{name:task.name})
    const row = tasks.get(key)
    if (!row.task || scope === 'broker') {
      row.task = task
      row.broker = true
    }
  }
  const date = value => value ? new Date(value).toLocaleString(undefined,{dateStyle:'medium',timeStyle:'medium'}) : '—'
  const now = Date.now()
  const visible = [...tasks.values()].filter(({name,task,run,broker}) => {
    if (![name,task?.principal,task?.state,task?.runLevel,task?.lastResult,run?.state,...(task?.triggers || [])]
      .join(' ').toLowerCase().includes(term.trim())) return false
    if (scope === 'broker') return broker
    if (scope === 'upcoming') return task && (broker || !stale(task.source)) && task.state !== 'Disabled' && Date.parse(task.nextRun) > now
    if (scope === 'logon') return task?.triggers.some(t => t.startsWith('Logon '))
    if (scope === 'missed') return task?.missed > 0
    if (scope === 'review') return run?.review
    if (scope === 'unavailable') return !task
    return scope === 'all' || task?.state.toLowerCase() === scope
  })
  visible.sort((a,b) => scope === 'upcoming' ? Date.parse(a.task.nextRun)-Date.parse(b.task.nextRun) :
    Number(!!b.run?.review)-Number(!!a.run?.review) || a.name.localeCompare(b.name))
  $('opsStatus').textContent = visible.length + ' of ' + tasks.size + ' tasks · Windows ' +
    (!windows || stale(windows) ? 'stale or unavailable' : clock(windows.observed)) + ' · Event log ' +
    (!events || stale(events) ? 'stale or unavailable' : clock(events.observed))
  if (schedules) $('opsStatus').append(' · Broker ' + schedules.rows.length + '/' + schedules.expected + ' · ' + clock(schedules.observed))
  else if (scheduleError || scope === 'broker') add($('opsStatus'),'small',scheduleError || 'Read broker schedules to inspect restricted tasks.').className = 'warn'
  const table = add(grid,'table','')
  const head = add(add(table,'thead',''),'tr','')
  for (const label of ['Task','State','Triggers','Next run','Last run','Event evidence']) add(head,'th',label)
  const body = add(table,'tbody','')
  for (const {id,name,task,run,runId,broker} of visible) {
    const row = add(body,'tr','')
    const title = add(row,'td','')
    if (id || runId) add(title,'button',displayName(name)).onclick = () => inspect(id || runId)
    else title.textContent = displayName(name)
    if (broker) add(title,'small','Broker · Schedule only')
    else if (task) add(title,'small',[task.principal,task.runLevel].filter(Boolean).join(' · '))
    const state = add(row,'td',task?.state || 'Event log only')
    if (task?.missed) add(state,'small',task.missed + ' missed').className = 'warn'
    if (task && startupTask(name)) add(state,'button','Startup settings').onclick = openStartup
    const triggers = task?.triggers.map(t => {
      const interval = t.match(/repeat=PT(\d+)([HMS])\b/)
      const unit = {H:'h',M:'min',S:'s'}
      return t.split(' ')[0] + (interval ? ' / ' + interval[1] + ' ' + unit[interval[2]] : '') +
        (t.includes('enabled=False') ? ' (off)' : '')
    })
    add(row,'td',triggers?.length ? [...new Set(triggers)].join(', ') : '—')
    add(row,'td',date(task?.nextRun)).dataset.label = 'Next'
    const last = add(row,'td',date(task?.lastRun))
    last.dataset.label = 'Last'
    if (task?.lastResult) add(last,'small',task.lastResult)
    const evidence = add(row,'td',run ? '' : 'No retained run')
    if (run) {
      add(evidence,'button',run.state).onclick = () => inspect(runId)
      add(evidence,'small',run.binding === 'Unavailable' ? 'Definition unavailable' : run.binding).className = run.review ? 'warn' : ''
    }
  }
  if (!visible.length) add(add(body,'tr',''),'td','No matching tasks').colSpan = 6
}
let maintenanceReport, maintenanceError, reviewExpiry, readingMaintenance = false
async function loadMaintenance(run = false) {
  if (readingMaintenance) return
  readingMaintenance = true
  maintenanceError = ''
  $('checkMaintenance').disabled = true
  $('opsStatus').textContent = run ? 'Checking coordinator evidence and local archive checksums…' : 'Reading the last maintenance review…'
  try {
    maintenanceReport = await api('maintenance',run ? {run:true} : undefined)
    clearTimeout(reviewExpiry)
    const remaining = maintenanceReport.checked*1000 + 90000 - Date.now()
    if (remaining > 0) reviewExpiry = setTimeout(() => {
      if ($('operations').open && $('board').value === 'readiness') dashboard()
    },remaining+100)
  } catch (e) { maintenanceError = e.message }
  finally {
    readingMaintenance = false
    $('checkMaintenance').disabled = false
    if ($('board').value === 'readiness') dashboard()
  }
}
$('checkMaintenance').onclick = () => loadMaintenance(true)
function showMaintenance(grid,term,inspect) {
  grid.className = 'verification readiness'
  const status = $('opsStatus'), report = maintenanceReport
  if (readingMaintenance) return
  if (!report && !maintenanceError) return loadMaintenance()
  if (!report?.finished) {
    status.textContent = maintenanceError || 'Check WUD policy, task waits, AWAC gates and recovery artifacts. Reads up to 512 MiB of local backups.'
    return
  }
  const {markers,locks,tasks,gates,rows} = report
  const expired = Date.now()/1000 - report.checked > 90 || report.checked > Date.now()/1000 + 5
  const present = Object.entries(markers).filter(([,item]) => item.state === 'Present')
  const blocked = present.length || report.unresolved || (report.runnerMatches && tasks.busy.length) ||
    Object.values(gates).some(gate => gate.active || gate.closed)
  const label = expired ? 'Historical review · Check again' : blocked ? 'Review required' : 'Clearance unverified'
  status.replaceChildren()
  add(status,'b',label).className = 'warn'
  status.append(' · ' + clock(report.checked) + ' · ' + report.baseline + ' · No deployment or restore performed')
  if (maintenanceError) add(status,'small',maintenanceError).className = 'warn'
  const lines = add(grid,'div','')
  lines.className = 'readinessFacts'
  function fact(label,text,warn) {
    add(lines,'b',label)
    const value = add(lines,'div',text ?? 'Unknown')
    if (warn) value.className = 'warn'
    return value
  }
  const unknown = Object.values(markers).filter(item => item.state === 'Unknown').length
  fact('Markers',present.map(([name,item]) => name + (item.label ? ' (' + item.label + ')' : '')).join(' · ') ||
    (unknown ? 'Incomplete coverage' : 'None of the checked markers present'),present.length || unknown)
  const waiting = fact(report.runnerMatches ? 'V19 wait matches' : 'Possible waits',
    tasks.busy.length ? '' : 'None in available observations',tasks.busy.length)
  for (const {name,state} of tasks.busy) {
    const id = ['task:' + name,'execution:' + name.toLowerCase()].find(uid => nodes[uid])
    const row = add(waiting,'div','')
    if (id) add(row,'button',displayName(name)).onclick = () => inspect(id)
    else row.textContent = displayName(name)
    row.append(' · ' + state)
  }
  add(waiting,'small','Coordinator · ' + tasks.runner + ' / Windows · ' + (tasks.windows ? clock(tasks.windows) : 'Unavailable') +
    ' / Broker · ' + (tasks.broker ? clock(tasks.broker) : 'Unavailable'))
  const gateNames = {hevc:'HEVC',whisper:'WhisperSubs',photoprism:'PhotoPrism',gateway:'Gateway'}
  fact('AWAC gates',Object.entries(gateNames).map(([key,name]) => {
    const gate = gates[key]
    return name + ' · ' + (gate ? (gate.closed ? 'closed' : 'open') + ' / ' + gate.active + ' active' : 'unknown')
  }).join('   |   '))
  fact('WUD journals',report.attempts == null ? 'Unavailable or inconsistent' :
    report.attempts + ' attempts · ' + report.unresolved + ' unresolved · ' +
    rows.filter(item => item.receipt).length + ' latest receipts · ' + report.policyCount + ' policy entries',
    report.attempts == null || report.unresolved)
  const detail = add(grid,'details','')
  add(detail,'summary','Marker and lock files · Lock ownership unverified')
  for (const [name,item] of Object.entries(markers)) {
    add(detail,'div',name + ' · ' + item.state + (item.modified ? ' · Modified ' + clock(item.modified) : ''))
  }
  for (const [name,state] of Object.entries(locks)) add(detail,'div',name + ' lock file · ' + state)
  add(detail,'small','Only file metadata indicates presence. Keep requests in place until the owner verifies release.')
  const table = add(grid,'table','')
  const head = add(add(table,'thead',''),'tr','')
  for (const label of ['Container','Update policy','Last WUD receipt','Recovery image','Data archive']) add(head,'th',label)
  const body = add(table,'tbody','')
  const visible = rows.filter(item => [item.name,item.policy,item.receipt,item.archive,item.recovery,item.health,item.runtime]
    .join(' ').toLowerCase().includes(term.trim())).sort((a,b) => Number(!!b.receipt)-Number(!!a.receipt))
  for (const item of visible) {
    const tr = add(body,'tr','')
    const title = add(tr,'td','')
    if (nodes[item.uid]) add(title,'button',displayName(item.name)).onclick = () => inspect(item.uid)
    else title.textContent = displayName(item.name)
    add(title,'small',[item.state,item.health].filter(Boolean).join(' · '))
    add(tr,'td',item.policy)
    const receipt = add(tr,'td',item.receipt || (report.attempts == null ? 'Journal unavailable' : 'No journal entry'))
    if (item.receipt) {
      add(receipt,'small',clock(item.started))
      if (item.runtime) add(receipt,'small',item.runtime)
      if (item.runtime !== 'Matches receipt') receipt.className = 'warn'
    }
    const image = add(tr,'td',item.recovery || '—')
    const archive = add(tr,'td',item.archive || '—')
    if (item.receipt) {
      image.className = item.recovery === 'Previous image matched' ? 'good' : 'warn'
      archive.className = item.archive === 'Checksum matched' ? 'good' : 'warn'
      if (item.bytes) add(archive,'small',(item.bytes/1048576).toFixed(1) + ' MiB')
    }
  }
  if (!visible.length) add(add(body,'tr',''),'td','No matching containers').colSpan = 5
}
function dashboard() {
  const mode = $('board').value
  const grid = $('tiles')
  $('runChecks').hidden = mode !== 'verification'
  $('taskScope').hidden = mode !== 'task'
  $('resourceOrder').hidden = mode !== 'resources'
  $('readSchedules').hidden = mode !== 'task'
  $('checkMaintenance').hidden = mode !== 'readiness'
  if (mode === 'verification') {
    grid.className = 'verification'
    checkResults()
    loadChecks()
    return
  }
  grid.replaceChildren()
  grid.className = mode === 'matrix' ? 'matrix' : ''
  const term = $('findTile').value.toLowerCase()
  const inspect = id => { $('operations').close(); choose(id) }
  if (mode === 'readiness') return showMaintenance(grid,term,inspect)
  if (mode === 'task') return scheduledTasks(grid,term,inspect)
  if (mode === 'resources') return containerResources(grid,term,inspect)
  if (mode === 'reliability') return reliability(grid,term,inspect)
  const kinds = {storage:['disk','drive','backup'],maintenance:['controller','device','model','coordinator'],
    update:['update','coordinator'],matrix:['container']}
  const list = (mode === 'filtered' ? matchingIds() : Object.keys(nodes).filter(id =>
    (kinds[mode] || [mode]).includes(nodes[id].kind) ||
    (mode === 'maintenance' && nodes[id].kind === 'monitor' && /^(WUD\b|.*\| .*?(Backup|Maintenance) Task)/i.test(nodes[id].name))
  )).filter(id => nodes[id].name.toLowerCase().includes(term))
  const status = $('opsStatus')
  const warnings = id => nodes[id].review || ['unhealthy','down','stale','expired','dead','restarting','exited'].includes(state(nodes[id])) ||
    nodes[id].sharedDrive || (nodes[id].kind === 'disk' && nodes[id].Size && nodes[id].FreeSpace != null &&
      nodes[id].FreeSpace/nodes[id].Size < snapshot.effective?.diskFreePercent/100)
  list.sort((a,b) => Number(!!warnings(b))-Number(!!warnings(a)) || nodes[a].name.localeCompare(nodes[b].name))
  status.textContent = list.length + (list.length === 1 ? ' component · ' : ' components · ') + list.filter(warnings).length + ' to review · ' + $('coverage').textContent
  if (mode === 'maintenance') status.textContent += ' · ' + updateSummary() + ' · Safe drain status unknown.'
  if (mode === 'execution') status.textContent += ' · Scheduler evidence only. Zero exit codes do not establish application success.'
  if (mode === 'update') status.textContent += ' · ' + updateSummary() + '. Changes require review. Update availability is unverified.'
  if (['update','maintenance'].includes(mode) && !snapshot.sources.WUD?.automatic?.length)
    status.textContent += ' Automatic coordinator reports unavailable.'
  if (mode === 'matrix') {
    const visible = list.slice(0,60)
    const links = edges.filter(e => visible.includes(e.a) && !stale(e.source) && nodes[e.b] &&
      ['mounts','joins','uses image'].includes(e.relation))
    const columns = [...new Set(links.map(e => e.b))].sort((a,b) => nodes[a].name.localeCompare(nodes[b].name))
    status.textContent = visible.length + ' of ' + list.length + ' containers · ' + columns.length +
      ' current resources · M mount / N network / I image'
    const table = add(grid,'table','')
    const head = add(table,'tr','')
    add(head,'th','Container')
    for (const id of columns) add(head,'th',shortName(id)).title = displayName(nodes[id].name)
    for (const id of visible) {
      const row = add(table,'tr','')
      add(add(row,'td',''),'button',displayName(nodes[id].name)).onclick = () => inspect(id)
      const matches = new Map(links.filter(e => e.a === id).map(e => [e.b,e.relation]))
      for (const col of columns) {
        const label = matches.get(col)
        const cell = add(row,'td',({mounts:'M',joins:'N','uses image':'I'})[label] || '')
        if (label) { cell.className = 'linked'; cell.title = displayName(nodes[id].name) + ' · ' + label + ' · ' + displayName(nodes[col].name) }
      }
    }
    return
  }
  if (list.length > 240) status.textContent += ' · First 240 shown'
  for (const id of list.slice(0,240)) {
    const n = nodes[id]
    const button = add(grid,'button',shortName(id))
    button.onclick = () => inspect(id)
    const current = n.kind === 'device' && !stale(n.source) ? 'Reported placement' : state(n)
    button.className = warnings(id) ? 'warn' : ['healthy','up'].includes(current) ? 'good' : ''
    const detail = n.kind === 'disk' && n.Size && n.FreeSpace != null ? (100*n.FreeSpace/n.Size).toFixed(1) + '% free' :
      n.sharedDrive ? 'Shared drive' : n.kind === 'container' && !n.health ? 'No health result' :
      n.kind === 'controller' ? n.transition : n.device || (n.pingMs != null ? n.pingMs + ' ms' : '')
    add(button,'small',[current,detail].filter(Boolean).join(' · '))
    if (n.kind === 'update') add(button,'small',n.policy || 'Not in registry report')
    if (n.kind === 'coordinator') add(button,'small',clock(n.finished) + ' · ' + n.waitTimeouts + '/' + n.reportsChecked + ' waits expired')
    if (n.kind === 'execution') {
      add(button,'small',n.trigger + ' · ' + clock(n.lastEvent))
      add(button,'small',n.failedRuns + '/' + n.retainedRuns + ' to review')
      if (n.binding !== 'Matched at observation') add(button,'small','Definition · ' + n.binding)
    }
    for (const item of n.workloads || []) add(button,'small',item)
    if (n.kind === 'controller') add(button,'small',[n.maintenance,n.training && 'Training · ' + n.training].filter(Boolean).join(' / '))
  }
}

let previousIncidents, muteUntil = 0
const cooldowns = new Map()
$('notify').onchange = async () => {
  previousIncidents = undefined
  if (!$('notify').value) {
    $('alertStatus').textContent = 'Alerts off.'
    return
  }
  if (!('Notification' in window) || await Notification.requestPermission() !== 'granted') {
    $('notify').value = ''
    $('alertStatus').textContent = 'Desktop notifications unavailable.'
    return
  }
  $('alertStatus').textContent = 'Enabled for new incidents and recovery in this tab.'
  notifyChanges(snapshot?.incidents || [])
}
$('snooze').onclick = () => {
  muteUntil = Date.now() < muteUntil ? 0 : Date.now()+3600000
  $('snooze').textContent = muteUntil ? 'Unmute now' : 'Mute for 1 hour'
  $('alertStatus').textContent = muteUntil ? 'Muted until ' + clock(muteUntil/1000) : 'Mute cleared.'
}
function notifyChanges(items) {
  const scope = $('notify').value
  if (!scope || !('Notification' in window) || Notification.permission !== 'granted') return
  const before = previousIncidents
  previousIncidents = new Map(items.map(i => [i.id,i.ended]))
  const now = Date.now()
  if (!before || now < muteUntil || !snapshot.effective) return
  if (muteUntil) {
    muteUntil = 0
    $('snooze').textContent = 'Mute for 1 hour'
    $('alertStatus').textContent = 'Mute ended.'
  }
  const groups = new Map()
  for (const [key,until] of cooldowns) if (until <= now) cooldowns.delete(key)
  for (const item of items) {
    if (scope !== 'all' && scope !== item.source) continue
    const recovered = item.outcome === 'Recovered' && before.get(item.id) === null
    if (!recovered && (item.ended || item.acknowledged || before.has(item.id))) continue
    const key = item.uid + '/' + recovered
    if (cooldowns.has(key)) continue
    cooldowns.set(key,now + Number($('quiet').value)*1000)
    const group = item.source + (recovered ? ' recovered' : ' opened')
    groups.set(group,(groups.get(group) || 0)+1)
  }
  if (groups.size) {
    const body = [...groups].map(([group,n]) => group + ' · ' + n).join(' / ')
    try { new Notification('Homelab incidents',{body}) }
    catch { $('notify').value = ''; $('alertStatus').textContent = 'Alerts unavailable on this browser.' }
  }
}

let preference, settingsGeneration = 0
const preferenceText = value => value === null ? 'Unset' : value
$('windowsSettings').onclick = () => {
  $('registry').close()
  $('editor').showModal()
  settingsPage('windows')
}
$('settingsNav').onclick = e => {
  const page = e.target.dataset.page
  if (page === 'monitoring') editSettings()
  else if (page) settingsPage(page)
}
$('returnPreferences').onclick = () => settingsPage('windows')
const startupState = value => value ? 'Enabled' : 'Disabled'
function showStartup(list,data,generation) {
  const top = add(list,'div','')
  top.className = 'bar'
  add(top,'b','Next sign-in')
  add(top,'small',data.broker ? 'Administrator broker ready' : 'Broker offline · Preview only')
  add(top,'button','Refresh').onclick = () => settingsPage('startup')
  const review = document.createElement('div')
  review.id = 'startupReview'
  for (const row of data.rows) {
    const line = add(list,'div','')
    line.className = 'serviceRow'
    const name = add(line,'div',displayName(row.title))
    if (row.unavailable) {
      add(line,'small','Task or application could not be verified').className = 'warn'
      continue
    }
    add(name,'small',row.publisher)
    const state = add(line,'div',startupState(row.enabled))
    add(state,'small',row.idle ? 'Delay · ' + row.delay.slice(2,-1) + ' min' : 'Busy · Read only')
    if (row.drift) add(state,'small','Desired · ' + startupState(row.desired)).className = 'warn'
    if (row.sourceChanged) add(state,'small','Source changed').className = 'warn'
    const recovery = row.outcome === 'Recovery required'
    if (recovery || row.outcome === 'Pending') add(state,'small',row.outcome).className = 'warn'
    const action = add(line,'button',recovery ? 'Reconcile' : row.enabled ? 'Disable…' : 'Enable…')
    action.disabled = row.outcome === 'Pending' || (!recovery && !row.idle)
    action.onclick = () => preview(row,recovery ? 'adopt' : 'set')
    if (!recovery && (row.drift || row.sourceChanged || 'desired' in row)) {
      const controls = add(name,'div','')
      controls.className = 'startupLinks'
      if (row.drift || row.sourceChanged) add(controls,'button','Adopt observed').onclick = () => preview(row,'adopt')
      add(controls,'button','Stop tracking').onclick = () => preview(row,'external')
    }
  }
  list.append(review)
  async function preview(row,action) {
    review.textContent = 'Checking task and publisher…'
    const check = review.firstChild
    try {
      const draft = await api('startup/preview',{target:row.target,version:row.version,observed:row.enabled,
        binding:row.binding,action,value:!row.enabled})
      if (generation !== settingsGeneration || check !== review.firstChild) return
      const {plan,fingerprint} = draft
      review.replaceChildren()
      add(review,'b',displayName(plan.name))
      add(review,'small',plan.path)
      if (action === 'set') {
        add(review,'p',startupState(plan.before) + ' → ' + startupState(plan.after) + ' at sign-in for this account.')
        add(review,'small','No immediate launch or stop. To reverse, preview and approve ' +
          (plan.before ? 'Enable' : 'Disable') + ' on the idle task.')
      } else add(review,'p',(action === 'external' ? 'Stop tracking this task.' :
        'Adopt ' + startupState(plan.before) + ' as desired.') + ' Only the visualizer journal changes.')
      add(review,'small','Expires ' + clock(plan.expires) + ' · ' + fingerprint)
      if (action === 'set' && !data.broker) {
        add(review,'p','Start WindowsBroker.ps1 from the reviewed release as administrator, then refresh and preview again.').className = 'warn'
        return
      }
      const approve = add(review,'button',action === 'set' ? 'Request administrator approval' : 'Approve this plan')
      approve.onclick = async () => {
        for (const button of list.querySelectorAll('button')) button.disabled = true
        $('message').textContent = action === 'set' ? 'Match the fingerprint in the Windows prompt…' : 'Verifying…'
        try {
          const result = await api('windows/apply',draft)
          if (generation !== settingsGeneration) return
          await settingsPage('startup')
          if (generation+1 === settingsGeneration) $('message').textContent = displayName(row.title) + ' · ' + result.outcome + ' · Receipt ' + result.id
        } catch (e) {
          if (generation !== settingsGeneration) return
          top.querySelector('button').disabled = false
          $('message').textContent = e.message
        }
      }
    } catch (e) { if (check === review.firstChild) review.textContent = e.message }
  }
}

function showBackups(list,data,generation) {
  const bar = add(list,'div','')
  bar.className = 'bar recoveryBar'
  const size = bytes => (bytes/1048576).toFixed(1) + ' MiB'
  add(bar,'b','Visualizer backups · ' + data.count + ' / 50 · ' + size(data.size))
  const create = add(bar,'button','Create and verify')
  create.disabled = Boolean(data.blocked)
  create.onclick = () => run({action:'create'})
  add(list,'small',data.folder)
  add(list,'p','Protected for this Windows account. Verification opens a copy in memory. Live data stays in place.')
  if (data.blocked) add(list,'p',data.blocked).className = 'warn'
  if (data.count > data.rows.length) add(list,'small','Showing the 50 most recent archives.')
  for (const row of data.rows) {
    const line = add(list,'div','')
    line.className = 'serviceRow'
    const name = add(line,'div',row.name)
    add(name,'small',size(row.size) + ' · ' + clock(row.modified))
    const check = row.result
    const state = add(line,'div',!check ? 'Unchecked' : check.failed ? 'Check failed' : 'Passed · Rev ' + check.revision)
    if (check) {
      if (check.failed) state.className = 'warn'
      add(state,'small',clock(row.checked))
      if (check.sha256) {
        const detail = add(state,'details','')
        add(detail,'summary','Evidence')
        for (const [key,count] of Object.entries(check.counts)) add(detail,'small',key + ' · ' + count)
        add(detail,'small','SHA-256 · ' + check.sha256)
      }
    }
    add(line,'button',check ? 'Recheck' : 'Verify').onclick = () => run({action:'verify',name:row.name})
  }
  async function run(request) {
    const buttons = list.querySelectorAll('button:enabled')
    buttons.forEach(b => b.disabled = true)
    $('message').textContent = request.name ? 'Checking ' + request.name + '…' : 'Creating and checking an encrypted backup…'
    try {
      const result = await api('backups',request)
      if (generation !== settingsGeneration) return
      await settingsPage('backups')
      if (generation+1 === settingsGeneration) $('message').textContent = result.name +
        (result.failed ? ' · Check failed. Verify the Windows account and archive integrity.' : ' · Memory restore and integrity check passed.')
    } catch (e) {
      if (generation === settingsGeneration) $('message').textContent = e.message
    } finally { buttons.forEach(b => b.disabled = false) }
  }
}
function bulkCompose(list,data,generation) {
  const choices = snapshot.sources.Docker?.choices || {}
  const services = Object.entries(data).filter(([,row]) => row.uid && !row.sourceChanged).sort()
  const keys = Object.keys(choices).filter(key => services.filter(([,row]) => key in row.observed).length >= 2)
  list.replaceChildren()
  const tools = add(list,'div','')
  tools.className = 'bar bulkTools'
  const key = add(tools,'select',''), value = add(tools,'select','')
  key.setAttribute('aria-label','Compose preference')
  value.setAttribute('aria-label','New override')
  for (const name of keys) key.add(new Option(name,name))
  const back = add(tools,'button','All services')
  back.onclick = () => settingsPage('compose')
  const content = add(list,'div','')
  content.id = 'bulkCompose'
  if (!keys.length) {
    tools.replaceChildren(back)
    add(content,'p','No shared supported preferences with unchanged sources.')
    return
  }
  function selectKey() {
    value.replaceChildren(new Option('Choose value',''))
    for (const item of choices[key.value]) value.add(new Option(item,item))
    value.add(new Option('Inherit','inherit'))
    choose()
  }
  function choose(previous = []) {
    key.disabled = value.disabled = false
    const name = key.value
    content.replaceChildren()
    const bar = add(content,'div','')
    bar.className = 'bar'
    const count = add(bar,'small','')
    const preview = add(bar,'button','Preview staging')
    const selected = new Map()
    const update = () => {
      count.textContent = name + ' · ' + selected.size + ' selected · Choose 2–8'
      preview.disabled = selected.size < 2 || selected.size > 8
    }
    update()
    for (const [target,row] of services) {
      if (!Object.hasOwn(row.observed,name)) continue
      const next = value.value === 'inherit' ? '' : value.value
      const values = {...row.desired}
      const before = values[name] || ''
      if (next) values[name] = next
      else delete values[name]
      const label = add(content,'label','')
      const check = add(label,'input','')
      check.type = 'checkbox'
      check.disabled = !value.value || before === next
      check.onchange = () => {
        if (check.checked) selected.set(target,{target,values,version:row.version || 0,source:row.source})
        else selected.delete(target)
        update()
      }
      if (previous.some(item => item.target === target)) {
        check.checked = true
        check.onchange()
      }
      const service = add(label,'div',target.slice(8))
      add(service,'small','Docker · ' + row.observed[name] + ' / Staged · ' + (before || 'Inherit'))
      if (value.value) add(label,'span',before === next ? 'Unchanged' : '→ ' + (next || 'Inherit'))
    }
    preview.onclick = () => review([...selected.values()],false)
    add(content,'small','Only services with a supported value and unchanged sources appear here.')
  }
  async function review(changes,undo) {
    key.disabled = value.disabled = true
    content.textContent = 'Checking sources and Compose syntax…'
    list.scrollTop = 0
    try {
      const draft = await api('compose/preview',{changes})
      if (generation !== settingsGeneration) return
      content.replaceChildren()
      add(content,'b',undo ? 'Restore previous overrides' : 'Review local overrides')
      add(content,'small','All selected revisions save together. No deployment or restart.')
      for (const item of draft.plan.changes) {
        const line = add(content,'div','')
        line.className = 'bulkDiff'
        add(line,'b',item.target.slice(8))
        composeDiff(line,item.before,item.after)
        add(line,'small','Docker · ' + key.value + '=' + item.observed[key.value])
        add(line,'small','WUD · ' + item.policy + ' · ' + item.baseline)
        add(line,'small','Deployment map · ' + item.fileChain)
      }
      add(content,'small','Expires ' + clock(draft.plan.expires) + ' · ' + draft.fingerprint)
      const actions = add(content,'div','')
      actions.className = 'bar'
      const approve = add(actions,'button',undo ? 'Approve restoration' : 'Approve staging')
      if (!undo) add(actions,'button','Edit selection').onclick = () => choose(changes)
      approve.onclick = async () => {
        actions.textContent = 'Verifying selected services…'
        try {
          const result = await api('compose/apply',draft)
          if (generation !== settingsGeneration) return
          content.replaceChildren()
          list.scrollTop = 0
          add(content,'b',undo ? 'Previous overrides restored' : 'Local overrides saved')
          for (const row of result.receipts) add(content,'p',row.target.slice(8) + ' · ' + row.outcome + ' · Receipt ' + row.id)
          if (!undo) add(content,'button','Preview restoration').onclick = () => review(
            draft.plan.changes.map(({target,source,before},i) => ({target,source,values:before,version:result.receipts[i].id})),true)
        } catch (e) { actions.textContent = e.message }
      }
    } catch (e) { content.textContent = e.message }
  }
  key.onchange = selectKey
  value.onchange = () => choose()
  selectKey()
}
async function settingsPage(page, uid) {
  const generation = ++settingsGeneration
  preference = null
  for (const button of $('settingsNav').children) {
    button.classList.toggle('active',button.dataset.page === page)
    button.setAttribute('aria-pressed',button.dataset.page === page)
  }
  $('message').textContent = ''
  $('monitoring').hidden = page !== 'monitoring'
  $('preferences').hidden = page === 'monitoring'
  $('preferenceForm').hidden = true
  $('mediaForm').hidden = true
  $('seerrConnection').hidden = true
  $('connectSeerr').reset()
  $('connectionReview').replaceChildren()
  const list = $('preferenceList')
  list.hidden = false
  list.replaceChildren()
  if (page === 'monitoring') return
  try {
    $('message').textContent = page === 'media' ? 'Reading application identities and preferences…' :
      page === 'startup' ? 'Checking sign-in tasks and publishers…' : ''
    const data = await api(page === 'receipts' ? 'history' : page)
    if (generation !== settingsGeneration) return
    $('message').textContent = ''
    if (page === 'media') return mediaList(data.apps,uid)
    if (page === 'startup') return showStartup(list,data,generation)
    if (page === 'backups') return showBackups(list,data,generation)
    if (page === 'compose') {
      if (uid === 'bulk') return bulkCompose(list,data,generation)
      const tools = add(list,'div','')
      tools.className = 'bar'
      add(tools,'small','Local overrides only')
      add(tools,'button','Bulk edit').onclick = () => bulkCompose(list,data,generation)
      add(tools,'button','Maintenance review').onclick = () => {
        $('editor').close()
        openBoard('readiness')
      }
      for (const [target,row] of Object.entries(data).sort()) {
        const line = add(list,'div','')
        line.className = 'serviceRow'
        const service = add(line,'div',target.slice(8))
        if (row.policy) add(service,'small','WUD · ' + row.policy)
        if (row.owner) add(service,'small',row.owner.state).className = row.owner.state === 'Same files' ? '' : 'warn'
        const state = add(line,'small',!row.uid ? 'Binding unavailable' : row.sourceChanged ? 'Source changed' :
          !row.override ? 'No override' : row.differences.length ? 'Differs from runtime' : 'Matches runtime')
        if (row.sourceChanged || row.differences?.length) state.className = 'warn'
        if (nodes[row.uid] && !stale(nodes[row.uid].source)) add(line,'button','Review').onclick = () => {
          $('editor').close()
          environment(row.uid)
          $('makeDraft').click()
        }
      }
      return
    }
    if (page === 'receipts') {
      if (!data.receipts.length) add(list,'p','No settings changes recorded.')
      for (const receipt of data.receipts) {
        const item = add(list,'details','')
        const summary = add(item,'summary',receipt.target + ' · ' + receipt.outcome)
        if (['Pending','Recovery required'].includes(receipt.outcome)) summary.className = 'warn'
        add(summary,'small',clock(receipt.approved))
        if (receipt.target === 'Monitoring') {
          for (const key of Object.keys(receipt.after)) {
            if (receipt.before[key] !== receipt.after[key])
              add(item,'small',(registry?.schema?.[key]?.label ?? key) + ' · ' + receipt.before[key] + ' → ' + receipt.after[key])
          }
        } else if (receipt.target.startsWith('startup/')) add(item,'small',startupState(receipt.before) + ' → ' + startupState(receipt.after))
        else if (receipt.target.startsWith('ram/')) add(item,'small',ramDescription(receipt.before) + ' → ' + ramDescription(receipt.after))
        else if (receipt.target.startsWith('compose/')) composeDiff(item,receipt.before,receipt.after)
        else if (receipt.target.startsWith('media/')) mediaDiff(item,receipt.before,receipt.after)
        else add(item,'small',preferenceText(receipt.before) + ' → ' + preferenceText(receipt.after))
        add(item,'small','Receipt ' + receipt.id + ' · ' + receipt.actor + ' · ' + (receipt.finished ? clock(receipt.finished) : 'Unfinished'))
        add(item,'small',receipt.fingerprint)
      }
      return
    }
    add(list,'p','Windows builds a fresh environment from stored values. A user preference overrides the machine value.')
    const table = add(list,'table','')
    const head = add(add(table,'thead',''),'tr','')
    for (const heading of ['Preference','Scope','Stored','Fresh session','Desired']) add(head,'th',heading)
    const body = add(table,'tbody','')
    for (const row of data.rows) {
      const tr = add(body,'tr','')
      const cell = add(tr,'td','')
      const edit = add(cell,'button',row.label)
      edit.onclick = () => inspectPreference(row)
      add(cell,'small',row.key)
      add(tr,'td',row.scope)
      add(tr,'td',preferenceText(row[row.scope])).dataset.label = 'Stored'
      add(tr,'td',preferenceText(row.effective)).dataset.label = 'Fresh session'
      const desired = add(tr,'td','desired' in row ? preferenceText(row.desired) : 'External')
      desired.dataset.label = 'Desired'
      if (row.drift) add(desired,'small','Drift').className = 'warn'
      if (['Pending','Recovery required'].includes(row.outcome)) add(desired,'small',row.outcome).className = 'warn'
    }
    add(list,'small','Read from the registry · ' + clock(data.observed))
  } catch (e) { if (generation === settingsGeneration) $('message').textContent = e.message }
}
function inspectPreference(row) {
  preference = row
  $('preferenceList').hidden = true
  $('preferenceForm').hidden = false
  $('preferenceReview').replaceChildren()
  $('preferenceName').textContent = row.label + ' · ' + row.scope
  const facts = $('preferenceFacts')
  facts.replaceChildren()
  for (const [name,value] of Object.entries({'Key':row.key,'Machine':row.machine,'User':row.user,
    'Fresh session':row.effective,'Collector process':row.process,'Desired':'desired' in row ? row.desired : 'External'})) {
    add(facts,'dt',name)
    add(facts,'dd',preferenceText(value))
  }
  const input = $('preferenceValue')
  input.replaceChildren(new Option('Unset',''))
  for (const v of row.choices) input.add(new Option(v,v))
  input.value = (row.drift ? row.desired : row[row.scope]) ?? ''
  $('undoPreference').disabled = !('restore' in row)
  $('preferenceImpact').textContent = (row.scope === 'machine' ?
    'All users · Requires the Windows broker and a separate local approval. ' : 'Current Windows user only. ') +
    'Existing processes keep their environment. Sign in again to refresh inherited values.'
  const actions = $('driftActions')
  actions.replaceChildren()
  for (const [label,action] of [['Adopt observed','adopt'],['Mark externally managed','external']]) {
    const button = add(actions,'button',label)
    button.type = 'button'
    button.onclick = () => previewPreference(action)
  }
}
$('preferenceValue').onchange = () => { $('preferenceReview').replaceChildren(); $('message').textContent = '' }
$('undoPreference').onclick = () => {
  $('preferenceValue').value = preference.restore ?? ''
  $('preferenceValue').onchange()
}
$('preferenceForm').onsubmit = e => { e.preventDefault(); previewPreference('set') }
async function previewPreference(action) {
  const row = preference
  const value = $('preferenceValue').value || null
  const box = $('preferenceReview')
  const generation = ++settingsGeneration
  box.replaceChildren()
  $('message').textContent = ''
  try {
    const draft = await api('windows/preview',{action,target:row.target,observed:row[row.scope],version:row.version,value})
    if (preference !== row || generation !== settingsGeneration || ($('preferenceValue').value || null) !== value) return
    const {plan,fingerprint} = draft
    if (action === 'set') {
      add(box,'b',plan.key + ' · ' + preferenceText(plan.before) + ' → ' + preferenceText(plan.after))
      add(box,'p',plan.path + ' · Fresh session after change · ' + preferenceText(plan.effective))
      if (plan.scope === 'machine' && plan.source.user !== null)
        add(box,'small','This account has a user override. Other users can still be affected.').className = 'warn'
      add(box,'small','Rollback restores ' + preferenceText(plan.before) + ' through a new approved change.')
    } else {
      add(box,'b',action === 'adopt' ? 'Track the observed value as desired' : 'Stop tracking drift for this preference')
      add(box,'p','Only the local registry journal changes. Windows keeps ' + preferenceText(plan.before) + '.')
    }
    add(box,'small','Expires ' + clock(plan.expires) + ' · ' + fingerprint)
    const approve = add(box,'button',action === 'set' && row.scope === 'machine' ? 'Request machine approval' : 'Approve this plan')
    approve.type = 'button'
    approve.onclick = async () => {
      approve.disabled = true
      $('message').textContent = row.scope === 'machine' && action === 'set' ? 'Waiting for local Windows approval…' : 'Verifying…'
      try {
        const result = await api('windows/apply',draft)
        if (preference !== row) return
        await settingsPage('windows')
        $('message').textContent = row.key + ' · ' + result.outcome + ' · Receipt ' + result.id
      } catch (e) { if (preference === row) $('message').textContent = e.message }
    }
  } catch (e) { if (generation === settingsGeneration) $('message').textContent = e.message }
}

const mediaFields = {
  dl_limit:['Download (KiB/s)'], up_limit:['Upload (KiB/s)'],
  alt_dl_limit:['Alternate download (KiB/s)'], alt_up_limit:['Alternate upload (KiB/s)'],
  rssSyncInterval:['RSS sync interval (min)'],
  theme:['Appearance',['auto','dark','light'],['Automatic','Dark','Light']],
  firstDayOfWeek:['Week starts on',[0,1,2,3,4,5,6],['Sunday','Monday','Tuesday','Wednesday','Thursday','Friday','Saturday']],
  showRelativeDates:['Relative dates',[true,false],['On','Off']],
  enableColorImpairedMode:['Color vision accessibility',[true,false],['On','Off']],
  hideAvailable:['Hide available titles',[true,false],['On','Off']],
  hideRequested:['Hide requested titles',[true,false],['On','Off']]
}
const appName = key => key === 'qbittorrent' ? 'qBittorrent' : key[0].toUpperCase() + key.slice(1)
function mediaValue(key,value) {
  if (key.endsWith('_limit')) return value ? value + ' KiB/s' : 'Unlimited'
  if (key === 'rssSyncInterval') return value + ' min'
  const [,values,labels] = mediaFields[key]
  return labels[values.indexOf(value)]
}
function mediaDiff(box,before,after) {
  for (const [key,[label]] of Object.entries(mediaFields)) {
    if (before[key] !== after[key]) add(box,'p',label + ' · ' + mediaValue(key,before[key]) + ' → ' + mediaValue(key,after[key]))
  }
}
function mediaList(apps,uid) {
  const list = $('preferenceList')
  for (const item of apps) {
    const row = add(list,'div','')
    row.className = 'serviceRow'
    const name = add(row,'div',appName(item.app))
    if (item.unavailable) {
      add(row,'small','API unavailable or identity unverified').className = 'warn'
      if (item.connection?.deadline) add(row,'button','Connection').onclick = () => inspectMedia(item)
      continue
    }
    add(name,'small',(item.version ? 'v' + item.version : 'Stored configuration') + (item.drift ? ' · Drift' : ''))
    if (['Pending','Recovery required'].includes(item.outcome)) add(name,'small',item.outcome).className = 'warn'
    const health = add(row,'div',item.connection ? item.connection.state :
      item.reports == null ? 'Health unavailable' : item.reports + ' health reports')
    if (item.reports || item.queueWarning) health.className = 'warn'
    if (item.queued != null) add(health,'small',item.queued + ' queued' + (item.queueWarning ? ' · Check queue' : ''))
    if (item.tasks) {
      const rss = item.tasks.RssSync
      const jobs = add(name,'button',Object.keys(item.tasks).length + ' jobs' +
        (rss ? ' · RSS ' + rss.interval + ' min' : '') + (item.rss?.drift ? ' · Drift' : ''))
      jobs.className = 'jobLink'
      jobs.onclick = () => inspectMedia(item,true)
    }
    const edit = add(row,'button',item.supported ? 'Edit' : 'Inspect')
    edit.onclick = () => inspectMedia(item)
    if (uid === item.binding.uid) inspectMedia(item)
    if (uid?.jobs === item.binding.uid) inspectMedia(item,true)
  }
}
$('returnMedia').onclick = () => settingsPage('media')
function showJobs(app,box) {
  const copies = app.backups, latest = copies?.[0]
  const backup = app.tasks?.Backup
  const late = latest && backup?.interval && Date.now()/1000-latest.time > backup.interval*60
  const summary = add(box,'details','')
  add(summary,'summary',!copies ? 'Scheduled backups unavailable' : !latest ? 'No scheduled backup listed' :
    copies.length + ' scheduled backups · Latest ' + clock(latest.time) + (late ? ' · Older than one interval' : '')).className = late ? 'warn' : ''
  for (const row of copies || []) add(summary,'small',clock(row.time) + ' · ' + (row.size/1048576).toFixed(2) + ' MiB')
  add(summary,'small','Application listing only. Run verification to check the latest local archive.')
  const verify = add(summary,'button','Open verification')
  verify.type = 'button'
  verify.onclick = () => {
    $('editor').close()
    openBoard('verification')
    $('findTile').value = app.app + ' backup'
    checkResults()
  }
  if (!app.tasks) return add(box,'p','No schedule available.')
  const table = add(box,'table','')
  const head = add(add(table,'thead',''),'tr','')
  for (const name of ['Job','Interval','Last execution','Next scheduled']) add(head,'th',name)
  const body = add(table,'tbody','')
  for (const [name,job] of Object.entries(app.tasks).sort((a,b) => a[1].next-b[1].next)) {
    const row = add(body,'tr','')
    add(row,'td',name.replace(/([a-z])([A-Z])/g,'$1 $2'))
    const interval = job.interval
    add(row,'td',!interval ? 'Off' : interval % 1440 === 0 ? interval/1440 + ' d' :
      interval % 60 === 0 ? interval/60 + ' h' : interval + ' min')
    const last = add(row,'td',job.last > 0 ? clock(job.last) : 'Unknown')
    if (job.seconds != null) add(last,'small',job.seconds < .01 ? '<0.01 s' : Number(job.seconds.toFixed(2)) + ' s')
    add(row,'td',interval && job.next > 0 ? clock(job.next) : '—')
  }
  add(box,'small','Native application schedule · Execution times do not confirm success.')
}
function inspectMedia(app,jobs = false) {
  settingsGeneration++
  $('message').textContent = ''
  const item = jobs ? app.rss || {app:app.app,version:app.version,supported:false} : app
  preference = item
  const tabs = $('mediaTabs')
  tabs.replaceChildren()
  $('mediaJobs').replaceChildren()
  if (!app.connection) {
    for (const [label,mode] of [['Display',false],['Jobs and backups',true]]) {
      const tab = add(tabs,'button',label)
      tab.type = 'button'
      tab.classList.toggle('active',jobs === mode)
      tab.setAttribute('aria-pressed',jobs === mode)
      tab.onclick = () => { if (jobs !== mode) inspectMedia(app,mode) }
    }
  }
  $('preferenceList').hidden = true
  $('mediaForm').hidden = false
  $('mediaName').textContent = appName(item.app) + (item.version ? ' · ' + item.version : '')
  $('mediaStatus').textContent = item.unavailable ? 'Application unavailable. You can disconnect the stored key.' :
    item.connection && !item.supported ? 'Read only · Connect an API key to edit discovery settings.' :
    item.supported ? 'Read from the application at ' + clock(item.observed) +
    (item.drift ? ' · External changes detected' : '') : 'Read only · This version or schema has not been verified.'
  const form = $('mediaFields')
  form.replaceChildren()
  $('mediaReview').replaceChildren()
  if (item.app === 'qbittorrent' && !item.unavailable) {
    const saved = item.stored
    $('mediaStatus').textContent = item.values ? 'Web API ' + item.apiVersion + ' · ' +
      (item.alternative ? 'Alternate' : 'Normal') + ' limits active · ' + clock(item.observed) :
      item.unverified ? 'API verification failed. Check the key, version and Docker binding.' :
      'File only · Connect an API key to verify live rates and edit limits.'
    if (item.values) {
      add(form,'p','Download ' + (item.down/1024).toFixed(1) + ' KiB/s · Upload ' + (item.up/1024).toFixed(1) + ' KiB/s')
      if (!item.supported) add(form,'small','Saved limits differ from the API. Editing blocked.').className = 'warn'
      else add(form,'small','Use 0 for unlimited.')
    }
    const summary = add(form,'details','')
    summary.open = !item.supported
    add(summary,'summary','qBittorrent.conf · Saved preferences')
    for (const key of ['dl_limit','up_limit','alt_dl_limit','alt_up_limit'])
      add(summary,'small',mediaFields[key][0] + ' · ' + (saved[key] == null ? 'Not explicit' : mediaValue(key,saved[key])))
    add(summary,'small','Queue · ' + (saved.queue == null ? 'Unknown' : saved.queue ? 'On' : 'Off') +
      ' · Max active ' + (saved.active ?? '—') + ' · Downloads ' + (saved.downloads ?? '—') + ' · Uploads ' + (saved.uploads ?? '—'))
  }
  if (jobs) {
    $('mediaStatus').textContent = 'Native API · ' + clock(app.observed) +
      (app.rss ? ' · Scheduler ' + item.effective + ' min' + (item.drift ? ' · External changes detected' : '') :
        app.app === 'prowlarr' ? ' · Read only' : ' · RSS settings unavailable')
    if (app.rss && !item.supported) add(form,'small',item.effective !== item.values.rssSyncInterval ?
      'Read only · The saved and scheduled intervals differ.' : 'Read only · Unsupported interval, version or schema.').className = 'warn'
    if (item.outcome === 'Recovery required') add(form,'small','Recovery required · Check History before adopting.').className = 'warn'
    showJobs(app,$('mediaJobs'))
  }
  for (const [key,[title,values,labels]] of Object.entries(mediaFields)) {
    if (!item.values || !Object.hasOwn(item.values,key)) continue
    const label = add(form,'label',title)
    const input = add(label,values ? 'select' : 'input','')
    input.name = key
    input.disabled = !item.supported
    if (values) values.forEach((v,i) => input.add(new Option(labels[i],JSON.stringify(v))))
    else if (key.endsWith('_limit')) Object.assign(input,{type:'number',required:true,min:0,max:2097151,step:1})
    else Object.assign(input,{type:'number',required:true,min:10,max:120,step:1,title:'10–120 minutes'})
    input.value = JSON.stringify(item.values[key])
    if (item.desired && item.values[key] !== item.desired[key]) add(label,'small','Desired · ' + mediaValue(key,item.desired[key])).className = 'warn'
  }
  if (item.connection) {
    if (item.app === 'seerr' && !item.unavailable) add(form,'small','Hide blocklisted titles · ' + (item.hideBlocklisted ? 'On' : 'Off') + ' · Read only')
    showConnection(item)
  }
  $('mediaForm').querySelector('[type=submit]').closest('.bar').hidden = !item.supported
  $('mediaForm').querySelector('[type=submit]').disabled = !item.supported
  $('mediaRestore').disabled = !item.supported || !item.restore
  const drift = $('mediaDrift')
  drift.replaceChildren()
  if (item.supported) {
    if (item.drift) {
      const restore = add(drift,'button','Load desired')
      restore.type = 'button'
      restore.onclick = () => {
        for (const [k,v] of Object.entries(item.desired)) $('mediaForm').elements[k].value = JSON.stringify(v)
        $('mediaForm').onchange()
      }
    }
    for (const [label,action] of [['Adopt observed','adopt'],['Mark externally managed','external']]) {
      const button = add(drift,'button',label)
      button.type = 'button'
      button.onclick = () => previewMedia(action)
    }
  }
}
function showConnection(item) {
  const name = appName(item.app)
  const panel = $('seerrConnection')
  const {deadline,state,version} = item.connection
  panel.hidden = false
  panel.open = !item.supported
  panel.querySelector('summary').textContent = name + ' connection · ' + state +
    (deadline ? ' · Key v' + version + ' · Expires ' + clock(deadline) : '')
  const form = $('connectSeerr')
  form.querySelector('small').textContent = 'Use an existing ' + name + ' API key. Windows protects it for this account. Only this container can receive it.'
  form.hidden = Boolean(item.unavailable)
  panel.ontoggle = () => { if (!panel.open) $('seerrKey').value = '' }
  form.querySelector('button').textContent = deadline ? 'Preview replacement' : 'Preview connection'
  $('disconnectSeerr').hidden = !deadline
  const box = $('connectionReview')
  form.oninput = () => { settingsGeneration++; box.replaceChildren(); $('mediaReview').replaceChildren(); $('message').textContent = '' }
  form.onsubmit = event => { event.preventDefault(); review('connect') }
  $('disconnectSeerr').onclick = () => review('disconnect')
  async function review(action) {
    const generation = ++settingsGeneration
    const data = {action,version}
    if (action === 'connect') Object.assign(data,{days:Number($('seerrDays').value),key:$('seerrKey').value})
    $('seerrKey').value = ''
    $('mediaReview').replaceChildren()
    box.textContent = 'Preparing review…'
    $('message').textContent = ''
    try {
      const pending = api(item.app+'/preview',data)
      delete data.key
      const draft = await pending
      if (generation !== settingsGeneration) return
      const {plan,fingerprint} = draft
      box.replaceChildren()
      add(box,'p',plan.before + ' → ' + plan.after)
      if (plan.binding) {
        add(box,'small','Verify on 127.0.0.1 port ' + plan.binding.port + ' · ' + plan.binding.uid.slice(0,22))
        add(box,'small','Store for this Windows account until ' + clock(plan.deadline) + '. Replacing a key requires re-entry to undo.')
      } else add(box,'small','Remove the local key. Reconnecting requires re-entry. The key remains valid in ' + name + '.')
      add(box,'small','No ' + name + ' settings will change. Approval expires ' + clock(plan.expires) + ' · ' + fingerprint)
      const button = add(box,'button',plan.binding ? 'Approve and verify key' : 'Approve disconnect')
      button.onclick = async () => {
        button.disabled = true
        try {
          const result = await api(item.app+'/apply',draft)
          if (preference !== item || !$('editor').open) return
          await settingsPage('media',item.binding?.uid)
          $('message').textContent = name + ' connection · ' + result.outcome + ' · Receipt ' + result.id
        } catch (e) { if (preference === item) box.textContent = e.message }
      }
    } catch (e) { if (generation === settingsGeneration) box.textContent = e.message }
  }
}
$('mediaRestore').onclick = () => {
  for (const [k,v] of Object.entries(preference.restore)) $('mediaForm').elements[k].value = JSON.stringify(v)
  $('mediaForm').onchange()
}
$('mediaForm').oninput = $('mediaForm').onchange = () => { settingsGeneration++; $('mediaReview').replaceChildren(); $('message').textContent = '' }
$('mediaForm').onsubmit = e => { e.preventDefault(); previewMedia('set') }
async function previewMedia(action) {
  $('connectionReview').replaceChildren()
  $('seerrKey').value = ''
  const generation = ++settingsGeneration
  const item = preference
  const box = $('mediaReview')
  box.replaceChildren()
  $('message').textContent = 'Checking the application…'
  try {
    const values = action === 'set' ? Object.fromEntries([...new FormData($('mediaForm'))].map(([k,v]) =>
      [k,k === 'rssSyncInterval' ? Number(v) : JSON.parse(v)])) : undefined
    const draft = await api('media/preview',{app:item.app,section:item.section,action,revision:item.revision,source:item.source,values})
    if (generation !== settingsGeneration) return
    $('message').textContent = ''
    const {plan,fingerprint} = draft
    if (action === 'set') {
      mediaDiff(box,plan.before,plan.after)
      if (plan.app === 'qbittorrent') {
        add(box,'small','qBittorrent · ' + plan.path + ' · ' + (plan.alternative ? 'Alternate' : 'Normal') +
          ' limits currently apply. This affects all transfers, including scheduled mode changes. Zero removes a limit.')
      } else if (plan.section === 'rss') {
        add(box,'small',appName(item.app) + ' · ' + plan.path + ' · Applies to all enabled RSS indexers without restart.')
        add(box,'small',plan.after.rssSyncInterval < plan.before.rssSyncInterval ?
          'More frequent requests may hit indexer limits. An overdue sync may start immediately.' :
          'Less frequent polling may delay discovery or miss releases.')
        add(box,'small','Verification checks the saved interval and native schedule. It cannot undo a sync that already ran.')
      } else add(box,'small','All ' + appName(item.app) + ' users · ' + plan.path + ' · Reload the application to see changes.')
      add(box,'small','The previous preferences are recorded for rollback. Unrelated changes block automatic restoration.')
    } else {
      add(box,'p',action === 'adopt' ? 'Track these observed values. No application write.' : 'Stop tracking drift. No application write.')
      for (const [key,value] of Object.entries(plan.before)) add(box,'small',mediaFields[key][0] + ' · ' + mediaValue(key,value))
    }
    add(box,'small','Expires ' + clock(plan.expires) + ' · ' + fingerprint)
    const approve = add(box,'button','Approve this plan')
    approve.type = 'button'
    approve.onclick = async () => {
      approve.disabled = true
      $('message').textContent = 'Verifying application…'
      try {
        const result = await api('media/apply',draft)
        if (preference !== item) return
        await settingsPage('media')
        $('message').textContent = appName(item.app) + ' · ' + result.outcome + ' · Receipt ' + result.id
      } catch (e) { if (preference === item) $('message').textContent = e.message }
    }
  } catch (e) { if (generation === settingsGeneration) $('message').textContent = e.message }
}
