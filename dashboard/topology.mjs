/**
 * Summary: Project the inventory graph.
 * Description: Project the inventory graph. Compute simulations, exports and environment previews for the dashboard.
 * Name: topology.mjs
 * Component: HomeLabVisualiser
 * Maintainer: HomeLab
 * Execution: Application
 * Trigger: Dashboard or Node import
 * Parameters: Graph data and options supplied to individual exports
 * Dependencies: JavaScript ES modules
 * Permissions: No elevated access
 * Inputs: Topology snapshots and filters
 * Outputs: Projected nodes, links and simulation results
 * Logging: Caller handles diagnostics
 * ExitCodes: Module returns values or throws
 * SideEffects: Computes views in memory
 * Recovery: Reload the source graph and rerun the projection
 * Example: Run node --test test_topology.mjs
 */
const contextual = new Set(['recorded on', 'listed in', 'catalog of', 'attached to', 'grouped under', 'registered on', 'same binding',
  'matching publication', 'started by', 'publishes', 'mentions script', 'possible backup of', 'same container name',
  'execution of', 'reported wait', 'coordinator task'])
// A peer relationship or a check can exist without a runtime dependency.
const observations = new Map([
  ['TCP peer','tcpPeers'], ['active connection','networkPeers'], ['known peer of','networkPeers'],
  ['collector checks','monitors'], ['possible monitor target','monitors']
])
const conditional = new Map([
  ['uses image', 'Needed on recreation'],
  ['depends on', 'Compose startup condition'],
  ['requires driver', 'Windows driver dependency reported by the Service Control Manager.'],
  ['requires service', 'Windows startup dependency. A running service may respond differently.'],
  ['proxies to', 'Upstream inferred from a shared network alias'],
  ['managed by', 'Controller association does not prove a runtime requirement'],
  ['joins', 'Network use unverified'],
  ['references script', 'At next invocation'],
  ['configured to launch', 'At next invocation'],
  ['configured certificate', 'On TLS use or reload'],
  ['matches A template', 'When using this resolver'],
  ['path on', 'Drive inferred from path'],
  ['mounts', 'Workload use unverified'],
])

export function evidence(edge) {
  if (edge.evidence) return edge.evidence
  if (['same container name','reported wait','coordinator task','execution of','catalog of','managed by','collector checks','possible monitor target'].includes(edge.relation)) return 'correlated'
  if (['path on','same binding','matching publication','proxies to','matches A template','mentions script','possible backup of'].includes(edge.relation))
    return 'correlated'
  if (['depends on','requires service','requires driver','configured on','configured certificate','references script','configured to launch','uses image','configured data disk','grouped under','registered on'].includes(edge.relation))
    return 'configured'
  return 'observed'
}

export function simulate(nodes, edges, root, scenario, stale) {
  const incoming = new Map()
  const instances = new Map()
  const unknown = new Set()
  const related = []
  for (const edge of edges) {
    if (observations.has(edge.relation)) { related.push(edge); continue }
    if (contextual.has(edge.relation)) continue
    if (!incoming.has(edge.b)) incoming.set(edge.b, [])
    incoming.get(edge.b).push(edge)
    if (edge.relation === 'instantiated by' && !(edge.source && stale(edge.source))) {
      if (!instances.has(edge.a)) instances.set(edge.a, new Set())
      instances.get(edge.a).add(edge.b)
    }
  }

  const paths = new Map([[root, {depth:0, conditional:false}]])
  const queue = [root]
  const links = []
  for (const id of queue) {
    for (const edge of incoming.get(id) || []) {
      const child = nodes[edge.a]
      if (!child || stale(child.source) || stale(nodes[id].source) || (edge.source && stale(edge.source))) {
        unknown.add(edge.a)
        continue
      }
      links.push(edge)
      if (paths.has(edge.a)) continue
      paths.set(edge.a, {depth:paths.get(id).depth + 1, via:edge})
      queue.push(edge.a)
    }
  }

  // A spare instance is only a candidate if this scenario does not also reach it.
  for (const [id, path] of paths) {
    if (id === root) continue
    const edge = path.via
    path.alternatives = [...(instances.get(id) || [])].filter(other => !paths.has(other) &&
      nodes[other]?.state === 'running' && nodes[other].health !== 'unhealthy' && !stale(nodes[other].source))
    path.reason = conditional.get(edge.relation)
    if (path.alternatives.length) path.reason = 'Other running instances, failover unverified'
    if (scenario === 'degradation') path.reason ||= 'Sensitivity to degradation unverified'
    path.conditional = Boolean(path.reason || paths.get(edge.b).conditional)
  }

  // Topological layers put dependencies first. Never order an unresolved cycle.
  const pending = new Map(queue.map(id => [id, 0]))
  const downstream = new Map()
  for (const {a,b} of links) {
    pending.set(a, pending.get(a) + 1)
    if (!downstream.has(b)) downstream.set(b, [])
    downstream.get(b).push(a)
  }
  let ready = queue.filter(id => pending.get(id) === 0)
  const layers = []
  while (ready.length) {
    layers.push(ready)
    const next = []
    for (const id of ready) {
      pending.delete(id)
      for (const target of downstream.get(id) || []) {
        pending.set(target, pending.get(target) - 1)
        if (!pending.get(target)) next.push(target)
      }
    }
    ready = next
  }
  const context = {tcpPeers:new Set(),networkPeers:new Set(),monitors:new Set()}
  for (const edge of related) {
    if (paths.has(edge.b) && !paths.has(edge.a) && nodes[edge.a] && !stale(nodes[edge.a].source) && !(edge.source && stale(edge.source)))
      context[observations.get(edge.relation)].add(edge.a)
  }
  const relatedCounts = Object.fromEntries(Object.entries(context).map(([key,ids]) => [key,ids.size]))
  const incompleteServices = queue.filter(id =>
    ['service','driver'].includes(nodes[id].kind) && nodes[id].serviceCoverage !== 'Observed').length
  paths.delete(root)
  const direct = [...paths.values()].filter(path => path.depth === 1).length
  return {paths, direct, layers, blocked:[...pending.keys()], unknown:[...unknown], relatedCounts, incompleteServices}
}

// The Windows client supplies only the graph, over stdin. Never interpret labels as code.
export function desktopGraph({nodes,edges,root,scenario,format,anonymous,selected}) {
  if (format) {
    const ids = new Set(selected.filter(id => Object.hasOwn(nodes,id)))
    const links = edges.filter(e => ids.has(e.a) && ids.has(e.b))
    return {text:exportGraph(nodes,ids,links,format,anonymous),count:ids.size,links:links.length}
  }
  if (!nodes[root] || nodes[root].source) throw Error('Current evidence required')
  const {paths,direct,layers,blocked,unknown,relatedCounts,incompleteServices} = simulate(nodes,edges,root,scenario,Boolean)
  const steps = new Map()
  if (!blocked.length && !unknown.length && !incompleteServices)
    layers.forEach((layer,i) => layer.forEach(id => steps.set(id,i+1)))
  const rows = [...paths].map(([id,p]) => ({id,depth:p.depth,parent:p.via.b,relation:p.via.relation,
    condition:p.via.condition,collector:p.via.collector,observed:p.via.observed,evidence:evidence(p.via),
    reason:p.reason,conditional:p.conditional,alternatives:p.alternatives,step:steps.get(id)}))
  return {rows,direct,blocked,unknown:unknown.length,incompleteServices,relatedCounts}
}

class DeclarationError extends Error {}

if (typeof process !== 'undefined' && process.argv[2] === '--desktop') {
  const {readFileSync} = await import('node:fs')
  // A Windows StreamWriter can prefix the redirected pipe with a UTF-8 byte order mark.
  const request = JSON.parse(readFileSync(0,'utf8').replace(/^\uFEFF/,''))
  if (request.action === 'environment' || request.action === 'inputs') {
    const {text,keys,emptyKeys,observed,choices} = request
    try {
      const result = request.action === 'inputs' ? inputReview(text,request.uid,request.links) :
        {rows:environmentDraft(text,keys,emptyKeys,observed,choices)}
      process.stdout.write(JSON.stringify(result))
    } catch (error) {
      if (!(error instanceof DeclarationError)) throw error
      process.stdout.write(JSON.stringify({error:error.message}))
    }
  } else process.stdout.write(JSON.stringify(desktopGraph(request)))
}

// Render a bounded neighborhood. Grouping changes presentation only.
export function project(nodes, edges, root, mode, expanded, term = '', vertical = false) {
  const layers = new Map()
  const projects = new Map()
  for (const e of edges) {
    if (e.relation === 'instantiated by') projects.set(e.b, nodes[e.a].name.split('/')[0])
  }
  if (mode === 'stacks') {
    edges = edges.filter(e => e.relation === 'proxies to' || e.relation === 'joins')
    for (const [id, n] of Object.entries(nodes)) {
      if (n.kind === 'proxy') layers.set(id,-1)
      if (n.kind === 'container') layers.set(id,0)
      if (n.kind === 'network') layers.set(id,1)
    }
  } else {
    layers.set(root,0)
    for (let depth = 1; depth <= (mode === 'both' ? 1 : 2); depth++) {
      for (const {a,b} of edges) {
        if (mode !== 'out' && layers.get(b) === 1-depth && !layers.has(a)) layers.set(a,-depth)
        if (mode !== 'in' && layers.get(a) === depth-1 && !layers.has(b)) layers.set(b,depth)
      }
    }
  }
  const buckets = new Map()
  for (const [id,level] of layers) {
    const n = nodes[id]
    if (!n) continue
    const label = projects.get(id) || n.kind
    if (term && (mode === 'stacks' || id !== root) && !(n.name + ' ' + label).toLowerCase().includes(term)) continue
    const key = 'bucket:' + level + ':' + n.kind + ':' + label
    if (!buckets.has(key)) buckets.set(key,{key, label, level, members:[]})
    buckets.get(key).members.push(id)
  }
  const columns = new Map()
  const owners = new Map()
  const items = []
  let hidden = 0
  for (const group of buckets.values()) {
    const {key, level, members} = group
    const fold = members.length > (mode === 'stacks' ? (level === 0 ? 1 : 24) : 4)
    const shown = fold && !expanded.has(key) ? [] : members.slice(0,40)
    const column = columns.get(level) || []
    columns.set(level, column)
    if (fold) {
      column.push({...group, id:key, open:expanded.has(key)})
      for (const id of members) owners.set(id,key)
      if (expanded.has(key)) hidden += members.length - shown.length
    }
    for (const id of shown) {
      column.push({id, level, label:nodes[id].name})
      owners.set(id,id)
    }
  }
  if (mode === 'stacks') {
    const order = new Map(columns.get(0)?.map((item,i) => [item.id,i]))
    const rank = new Map()
    for (const {a,b} of edges) {
      if (order.has(owners.get(b))) rank.set(a,order.get(owners.get(b)))
      if (order.has(owners.get(a))) rank.set(b,order.get(owners.get(a)))
    }
    for (const level of [-1,1]) {
      columns.get(level)?.sort((a,b) => (rank.get(a.id) ?? Infinity) - (rank.get(b.id) ?? Infinity))
    }
  }
  let y = 0
  for (const level of [...columns.keys()].sort((a,b) => a-b)) {
    const column = columns.get(level)
    const across = Math.min(2,column.length)
    column.forEach((item, i) => {
      item.x = vertical ? (i % across - (across-1)/2)*240 : level * 380
      item.y = vertical ? y + Math.floor(i/across)*70 : (i - (column.length-1)/2) * 74
      items.push(item)
    })
    y += Math.ceil(column.length/across)*70 + 80
  }
  const links = new Map()
  for (const edge of edges) {
    const a = owners.get(edge.a)
    const b = owners.get(edge.b)
    if (!a || !b || a === b) continue
    const key = JSON.stringify([a,b,edge.relation])
    if (links.has(key)) links.get(key).count++
    else links.set(key,{a,b,relation:edge.relation, type:evidence(edge), count:1})
  }
  return {items, links:[...links.values()], hidden}
}

export function exportGraph(nodes, ids, edges, format, anonymous) {
  const keys = new Map()
  const components = [...ids].map((uid,index) => {
    const id = 'n' + (index+1)
    keys.set(uid,id)
    const item = nodes[uid]
    return {id, name:anonymous ? item.kind + ' ' + id : item.name, kind:item.kind, state:item.state}
  })
  const links = edges.map(e => ({from:keys.get(e.a),to:keys.get(e.b),relation:e.relation,evidence:evidence(e)}))
  const escape = value => String(value).replace(/[\x00-\x1f]/g,' ').replaceAll('&','&amp;')
    .replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;')
  if (format === 'json') return JSON.stringify({components,links},null,2)
  if (format === 'graphml') {
    const fields = ['name','kind','state','relation','evidence']
    const data = (key,value) => '<data key="'+key+'">'+escape(value)+'</data>'
    return [
      '<?xml version="1.0" encoding="UTF-8"?>',
      '<graphml xmlns="http://graphml.graphdrawing.org/xmlns">',
      ...fields.map((key,i) => '<key id="'+key+'" for="'+(i<3?'node':'edge')+'" attr.name="'+key+'" attr.type="string"/>'),
      '<graph edgedefault="directed">',
      ...components.map(n => '<node id="'+n.id+'">'+fields.slice(0,3).map(k => data(k,n[k])).join('')+'</node>'),
      ...links.map(e => '<edge source="'+e.from+'" target="'+e.to+'">'+data('relation',e.relation)+data('evidence',e.evidence)+'</edge>'),
      '</graph></graphml>'
    ].join('\n')
  }
  if (format === 'mmd') {
    const label = s => s.replace(/[^\p{L}\p{N} ._:/-]/gu,' ')
    return ['flowchart LR', ...components.map(n => n.id+'["'+label(n.name)+' / '+label(n.state)+'"]'),
      ...links.map(e => e.from+' -->|'+label(e.relation)+'| '+e.to)].join('\n')
  }
  const tables = [['Components',['id','name','kind','state'],components], ['Relationships',['from','relation','to','evidence'],links]]
  if (format === 'md') {
    const cell = s => escape(s).replace(/[^a-zA-Z0-9 .]/gu,c => '&#'+c.codePointAt(0)+';')
    return tables.map(([title,cols,rows]) => ['## '+title,'',cols.join(' | '),cols.map(() => '---').join(' | '),
      ...rows.map(row => cols.map(k => cell(row[k])).join(' | '))].join('\n')).join('\n\n')
  }
  if (format !== 'html') throw Error('Unknown topology format')
  return '<!doctype html><html lang="en"><meta charset="utf-8"><meta name="color-scheme" content="dark light"><meta http-equiv="Content-Security-Policy" content="default-src &#39;none&#39;"><title>Homelab topology</title><h1>Homelab topology</h1>' +
    '<p>'+components.length+' components · '+links.length+' relationships'+(anonymous?' · Names omitted':'')+'</p>' +
    tables.map(([title,cols,rows]) => '<h2>'+title+'</h2><table border="1" cellpadding="6"><tr>'+
      cols.map(k => '<th scope="col">'+k+'</th>').join('')+'</tr>'+
      rows.map(row => '<tr>'+cols.map(k => '<td>'+escape(row[k])+'</td>').join('')+'</tr>').join('')+'</table>').join('')+'</html>'
}

// Never evaluate expressions or consult the process environment for a proposed project file.
export function inputReview(text, uid, links) {
  const file = new Map(environmentDraft(text,[]).map(row => [row.key,row]))
  const rows = [], keys = new Set()
  for (const link of links) {
    if (!uid || link.uid !== uid || link.rank !== 'Highest observed') continue
    if (![link.key,link.input].every(k => typeof k === 'string' && /^[A-Za-z_][A-Za-z_0-9]{0,127}$/.test(k)))
      throw new DeclarationError('Unsupported input name')
    keys.add(link.input)
    const found = file.get(link.input)
    const state = !found ? 'Missing' : found.refs.length ? 'Expression' :
      found.state === 'Masked' ? 'Listed' : found.state
    const required = link.rule === 'Must be nonempty' || link.rule === 'Must be set'
    const review = required && (['Missing','Unset','Expression'].includes(state) ||
      (state === 'Empty' && link.rule === 'Must be nonempty'))
    rows.push({input:link.input,key:link.key,rule:link.rule,state,review})
  }
  if (!rows.length) throw new DeclarationError('No current declarations for this container')
  const template = '# Compose inputs only. Uncomment and fill in the entries you need.\r\n' +
    [...keys].sort().map(k => '# '+k+'=\r\n').join('')
  return {rows,template}
}

export function environmentDraft(text, keys, emptyKeys, observed = {}, choices = {}) {
  const rows = new Map()
  for (const [index, raw] of text.split(/\r?\n/).entries()) {
    const line = raw.trim()
    if (!line || line.startsWith('#')) continue
    const match = /^(?:export\s+)?([A-Za-z_][A-Za-z_0-9]{0,127})\s*(?:=(.*))?$/.exec(line)
    if (!match) throw new DeclarationError('Unsupported declaration on line ' + (index+1))
    const [,key,rawValue] = match
    if (rows.has(key)) throw new DeclarationError('Duplicate declaration on line ' + (index+1))
    if (rows.size >= 512) throw new DeclarationError('Limit 512 declarations')
    const value = rawValue?.trim() || ''
    if (/^['"]/.test(value) && !/^(['"])[^\r\n]*\1$/.test(value)) throw new DeclarationError('Unsupported quoting on line ' + (index+1))
    const literal = value.startsWith("'")
    const plain = /^['"]/.test(value) ? value.slice(1,-1) : value
    const bare = /^\$([A-Za-z_][A-Za-z_0-9]{0,127})$/.exec(plain)
    const refs = literal ? [] : bare ? [bare[1]] : [...value.matchAll(/\$\{([A-Za-z_][A-Za-z_0-9]{0,127})\}/g)].map(m => m[1])
    if (!literal && !bare && value.replace(/\$\{[A-Za-z_][A-Za-z_0-9]{0,127}\}/g,'').includes('$'))
      throw new DeclarationError('Use a standalone or braced reference on line ' + (index+1))
    const state = rawValue === undefined ? 'Unset' : ['', "''", '""'].includes(value) ? 'Empty' : 'Masked'
    const current = !keys.includes(key) ? 'Absent' : emptyKeys?.includes(key) ? 'Empty' : 'Present'
    const row = {key,state,current,refs:[...new Set(refs)]}
    if (current === 'Present' && Object.hasOwn(observed,key) && Object.hasOwn(choices,key) &&
        choices[key].includes(observed[key])) {
      row.observed = observed[key]
      if (state === 'Masked' && choices[key].includes(plain)) row.choice = plain
    }
    row.comparison = state === 'Unset' ? 'Unset in file' : current === 'Absent' ? 'File only' :
      state === 'Empty' ? (current === 'Empty' ? 'Both empty' : 'Differs') :
      row.choice === undefined ? 'Not compared' : row.choice === row.observed ? 'Matches' : 'Differs'
    rows.set(key,row)
  }
  const pending = new Set(), done = new Set()
  function check(key) {
    if (pending.has(key)) throw new DeclarationError('Reference cycle involving ' + key)
    if (done.has(key)) return
    pending.add(key)
    for (const ref of rows.get(key).refs) {
      if (!rows.has(ref) || rows.get(ref).state === 'Unset') throw new DeclarationError('Missing draft reference for ' + key)
      check(ref)
    }
    pending.delete(key)
    done.add(key)
  }
  for (const key of rows.keys()) check(key)
  return [...rows.values()]
}
