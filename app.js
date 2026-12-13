import {evidence, simulate} from './topology.mjs'

const $ = id => document.getElementById(id)
if (location.hash) {
  sessionStorage.token = location.hash.slice(1)
  history.replaceState(null, '', '/')
}
let snapshot, selected, nodes = {}, edges = [], tracing = false
const clock = seconds => new Date(seconds * 1000).toLocaleString()
const stale = source => source.pending || source.error || snapshot.collectorError || Date.now()/1000 - source.observed > 2 * (snapshot.effective?.pollSeconds || 60) + 30
function add(parent, tag, text) {
  const el = document.createElement(tag)
  el.textContent = text
  parent.append(el)
  return el
}
function shortName(id) {
  const node = nodes[id]
  return ['program','script','bind'].includes(node.kind) ? node.name.split(/[\\/]/).pop() || node.name : node.name
}
function link(parent, id, caption) {
  const n = nodes[id]
  const button = add(parent, 'button', n.name)
  const info = add(button, 'small', [caption, n.kind, stale(n.source) ? 'stale' : n.health || n.state].filter(Boolean).join(' · '))
  if (stale(n.source) || n.health === 'unhealthy' || ['down','stale'].includes(n.state)) info.className = 'warn'
  if (selected === id) button.className = 'active'
  button.onclick = () => choose(id)
  return button
}
function inventory() {
  $('inventory').replaceChildren()
  const term = $('query').value.trim().toLowerCase()
  const ids = Object.keys(nodes).filter(id => {
    const {source, ...item} = nodes[id]
    return (!$('kind').value || item.kind === $('kind').value) &&
      (id + JSON.stringify(item)).toLowerCase().includes(term)
  }).sort((a,b) => nodes[a].name.localeCompare(nodes[b].name))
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
  const {paths, direct, layers, blocked, unknown} = result
  add(box, 'p', direct + ' direct / ' + (paths.size-direct) + ' indirect candidates')
  if (direct > 1) add(box, 'small', 'Shared dependency. Failover has not been verified.')
  if (unknown.length) add(box, 'small', unknown.length + ' stale or missing links excluded.').className = 'warn'
  if (!paths.size) add(box, 'small', 'No current dependency paths found. Unobserved dependencies may exist.')
  if (blocked.length) {
    const warning = add(box, 'details', '')
    add(warning,'summary','Cycle or blocked path (' + blocked.length + ')').className = 'warn'
    for (const id of blocked) link(warning,id,'Review before maintenance')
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
      add(detail,'summary',shortName(id)).title = nodes[id].name
      const scope = path.depth === 1 ? 'Direct' : 'Indirect'
      add(detail.querySelector('summary'),'small',scope + (path.conditional ? ' / conditional' : ' / dependent'))
      detail.ontoggle = () => {
        if (!detail.open || detail.childElementCount > 1) return
        for (let step = path; step; step = paths.get(step.via.b)) {
          const {a,b,relation,condition,source} = step.via
          add(detail,'div',nodes[a].name + ' ' + relation + ' ' + nodes[b].name)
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
function render() {
  inventory()
  if (!nodes[selected]) {
    selected = Object.keys(nodes).find(id => nodes[id].name === 'awac-gateway') || Object.keys(nodes)[0]
    tracing = false
    inventory()
  }
  for (const id of ['map','facts','impact','title','status']) $(id).replaceChildren()
  document.getElementById("diagram").replaceChildren()
  showMetrics(selected)
  showRuns(selected)
  if (!selected) return
  diagram()
  const {source, name, kind, ...details} = nodes[selected]
  $('title').textContent = name
  $('status').textContent = [kind, details.state, details.health, stale(source) ? 'Stale' : clock(source.observed)].filter(Boolean).join(' · ')
  for (const [key,value] of Object.entries({identity:selected, method:source.method, ...details})) {
    add($('facts'),'dt',key)
    if (['heartbeat','expires','validFrom'].includes(key)) {
      add($('facts'),'dd',value ? clock(value) : 'None observed')
    } else if (Array.isArray(value) && key !== 'environment') {
      const cell = add($('facts'),'dd',value.length ? '' : 'None observed')
      for (const entry of value) add(cell,'div',entry)
    } else if (key === 'received' || key === 'sent') {
      add($('facts'),'dd',value == null ? 'Unavailable' : (value / 2**20).toFixed(2) + ' MiB')
    } else if (key === 'workingSet') {
      add($('facts'),'dd',(value / 2**20).toFixed(1) + ' MiB')
    } else if (key === 'environment') {
      const cell = add($('facts'),'dd',value.length ? '' : 'No keys observed')
      for (const variable of value) {
        const button = add(cell,'button',variable)
        button.title = 'Find containers using this key'
        button.onclick = () => {
          $('kind').value = 'container'
          $('query').value = JSON.stringify(variable)
          inventory()
        }
      }
    } else if (['Size','FreeSpace'].includes(key) && value != null) {
      add($('facts'),'dd',(value / 2**30).toFixed(1) + ' GiB')
    } else add($('facts'),'dd',value ?? 'Not monitored')
  }
  if (kind === 'proxy') {
    add($('status'),'div',details.scheme + '://' + details.upstream + ':' + details.port)
    add($('status'),'small',details.mapping || 'Docker mapping unavailable')
    add($('status'),'small','Configuration only. Traffic and external reachability are unverified.')
  }
  if (kind === 'certificate')
    add($('status'),'small', 'Configured leaf certificate only. Hostname, trust chain and served certificate are unverified.')
  if (kind === 'listener') add($('status'),'small',details.scope + '. Firewall reachability is unverified.')
  if (kind === 'monitor' && details.state === 'down' && !stale(source))
    add($('status'),'span',' · Review the failing check in Uptime Kuma before diagnosing the target.').className = 'warn'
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
      source.method = ({Proxy:'Nginx Proxy Manager generated configuration', DNS:'CoreDNS A template', Network:'Windows NetTCPIP / NetAdapter', Docker:'Docker inspect', Windows:'PowerShell / CIM / Task Scheduler', WSL:'Lxss registry and WSL running list', AWAC:'AWAC-Telemetry', Kuma:'Uptime Kuma · latest stored heartbeat'})[key]
      for (const [id,n] of Object.entries(source.nodes)) if (n.kind !== 'host' || !nodes[id] || key === 'Windows') nodes[id] = {...n,source}
      edges.push(...source.edges.map(e => ({...e,source})))
    }
    showSources()
    const filter = $('kind').value
    $('kind').replaceChildren(new Option('All types',''))
    for (const kind of [...new Set(Object.values(nodes).map(n => n.kind))].sort()) $('kind').add(new Option(kind,kind))
    $('kind').value = filter
    if ($('kind').selectedIndex < 0) $('kind').selectedIndex = 0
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
      $('kind').value = kind
      inventory()
      $('inventory').querySelector('button')?.click()
      document.querySelector('aside').scrollTop = 0
    }
    showIncidents()
    $('changes').replaceChildren()
    for (const [at,name,event] of snapshot.changes) {
      add(add($('changes'),'p',name + ' · ' + event),'small',clock(at))
    }
    if (!snapshot.changes.length) add($('changes'),'p','No recorded changes')
    render()
  } catch {
    refresh.tag = null
    $('coverage').textContent = 'Disconnected · displayed data may be stale'
  } finally { refresh.busy = false }
}
$('query').oninput = $('kind').onchange = inventory
$('simulate').onclick = () => { tracing = true; trace() }
$('scenario').onchange = trace
$('export').onclick = () => {
  if (!snapshot) return
  const a = document.createElement('a')
  a.href = URL.createObjectURL(new Blob([JSON.stringify(snapshot)],{type:'application/json'}))
  a.download = 'topology.json'
  a.click()
  URL.revokeObjectURL(a.href)
}
refresh()
setInterval(() => { if (!document.hidden) refresh() }, 2000)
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
    shape('title',{},group).textContent = nodes[id].name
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
    ctx.fillStyle = index === 1 ? '#67dbc4' : '#8baedd'
    for (const row of rows) {
      const x = 590 - (source.observed - row[0]) / 3600 * 590
      const h = Math.max(2, row[index] / scale * 58)
      ctx.fillRect(x, 60-h, 8, h)
    }
    add(line, 'small', 'Peak ' + peak + '%')
  }
  add(box, 'small', 'RAM ' + sample.usage + (host ? '' : ' · Network RX/TX ' + sample.network + ' · Block read/write ' + sample.io))
  add(box, 'small', rows.length + ' samples in the past hour' + (host ? '' : ' · CPU can exceed 100% across cores'))
}

function showIncidents() {
  const box = $('incidents')
  box.replaceChildren()
  const items = snapshot.incidents || []
  const open = items.filter(item => !item.ended)
  $('incidentCount').textContent = 'Incidents · ' + open.length + ' open'
  if (!items.length) add(box, 'small', 'No incidents recorded')
  for (const item of items.slice(0, open.length + 5)) {
    const target = nodes[item.uid]
    const row = add(box, target ? 'button' : 'div', item.name)
    if (target) row.onclick = () => choose(item.uid)
    if (!item.ended) row.className = 'warn'
    add(row, 'small', item.symptom + ' · ' + item.source)
    add(row, 'small', 'Opened ' + clock(item.opened))
    add(row, 'small', (item.outcome || 'Last observed') + ' ' + clock(item.ended || item.last_seen))
  }
}

let registry
async function settingsRequest(path, data) {
  const response = await fetch('/api/settings' + path, {
    method: data ? 'POST' : 'GET',
    headers: {Authorization:'Bearer ' + sessionStorage.token, 'Content-Type':'application/json'},
    body: data ? JSON.stringify(data) : undefined,
  })
  if (!response.headers.get('Content-Type')?.includes('application/json')) throw Error('Settings unavailable')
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

$('settings').onclick = async () => {
  $('editor').showModal()
  $('draft').hidden = true
  $('message').textContent = 'Loading…'
  $('review').replaceChildren()
  $('revision').textContent = ''
  try {
    registry = await settingsRequest('')
    fields(registry.values)
    $('draft').hidden = false
  } catch (e) { $('message').textContent = e.message }
}
$('close').onclick = () => $('editor').close()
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
    const draft = await settingsRequest('/preview', {revision:registry.revision, values})
    if (Object.keys(values).some(k => Number($('draft').elements[k].value) !== values[k])) return
    const {plan, fingerprint} = draft
    box.replaceChildren()
    for (const [key,value] of Object.entries(plan.values)) {
      if (value !== plan.before[key]) add(box,'p',registry.schema[key].label + ' · ' + plan.before[key] + ' → ' + value)
    }
    add(box,'p',plan.target + ' · Applies on the next scan. Restore through another approved preview.')
    add(box,'small','Expires ' + clock(plan.expires) + ' · ' + fingerprint)
    const approve = add(box,'button','Approve this plan')
    approve.onclick = async () => {
      approve.disabled = true
      try {
        const result = await settingsRequest('/apply', draft)
        registry = {...result, schema:registry.schema}
        fields(result.values)
        $('message').textContent = 'Saved revision ' + result.revision + ' · ' + result.fingerprint
      } catch (e) { $('message').textContent = e.message }
    }
  } catch (e) { $('message').textContent = e.message }
}

function showRuns(id) {
  const box = $('runs')
  box.replaceChildren()
  if (nodes[id]?.kind !== 'task') return
  const source = snapshot.sources.Events
  const runs = source?.runs?.[nodes[id].name] || []
  add(box,'h2','Task Scheduler runs')
  if (!source || stale(source)) add(box,'small','Event log unavailable or stale').className = 'warn'
  if (source?.gap) add(box,'small','Possible gap detected ' + clock(source.gap)).className = 'warn'
  if (!runs.length) {
    add(box,'small','No matching runs in the retained event window.')
    return
  }
  add(box,'small','Application results are unverified. Times and result codes come from the scheduler log.')
  for (const run of runs.slice(0,6)) {
    const row = add(box,'details','')
    const duration = run.durationMs == null ? '' : ' · ' + (run.durationMs / 1000).toFixed(2) + ' s'
    const heading = add(row,'summary',clock(run.events[0].at / 1000) + ' · ' + run.outcome + duration)
    if (run.outcome !== 'Scheduler completed') heading.className = 'warn'
    add(row,'small',run.correlation)
    for (const event of run.events) {
      const result = event.result == null ? '' : ' · Code ' + event.result
      add(row,'div',clock(event.at / 1000) + ' · ' + event.label + result + ' · #' + event.record)
    }
  }
}

$('coverage').onclick = () => $('sources').showModal()
$('dismiss').onclick = () => $('sources').close()
function showSources() {
  const entries = Object.entries(snapshot.sources)
  const fresh = entries.filter(([,s]) => !stale(s) && !s.skipped).length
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
    const time = s.observed ? clock(s.observed) : 'No successful scan'
    const status = s.pending ? 'Cached' : s.error || (stale(s) ? 'Overdue' : s.skipped ? s.skipped + ' unsupported files' : '')
    add($('samples'),'dd',[status,time,s.durationMs != null ? s.durationMs + ' ms' : ''].filter(Boolean).join(' · ')).className = status ? 'warn' : ''
  }
  const tcp = snapshot.sources.Network?.tcp
  $('states').textContent = tcp ? Object.entries(tcp).map(([key,value]) => key + ' ' + value).join(' · ') : 'Unavailable'
}
