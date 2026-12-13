const contextual = new Set(['attached to', 'grouped under', 'registered on', 'same binding',
  'matching publication', 'started by', 'publishes'])
const conditional = new Map([
  ['uses image', 'Needed on recreation'],
  ['depends on', 'Compose startup condition'],
  ['joins', 'Network use unverified'],
  ['references script', 'At next invocation'],
  ['configured to launch', 'At next invocation'],
  ['configured certificate', 'On TLS use or reload'],
  ['matches A template', 'When using this resolver'],
  ['path on', 'Drive inferred from path'],
  ['mounts', 'Workload use unverified'],
])

export function evidence(edge) {
  if (['path on','same binding','matching publication','proxies to','matches A template'].includes(edge.relation))
    return 'correlated'
  if (['depends on','configured on','configured certificate','references script','configured to launch','uses image'].includes(edge.relation))
    return 'configured'
  return 'observed'
}

export function simulate(nodes, edges, root, scenario, stale) {
  const incoming = new Map()
  const instances = new Map()
  const unknown = new Set()
  for (const edge of edges) {
    if (contextual.has(edge.relation)) continue
    if (!incoming.has(edge.b)) incoming.set(edge.b, [])
    incoming.get(edge.b).push(edge)
    if (edge.relation === 'instantiated by') {
      if (!instances.has(edge.a)) instances.set(edge.a, [])
      instances.get(edge.a).push(edge.b)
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
    path.alternatives = (instances.get(id) || []).filter(other => !paths.has(other) &&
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
  paths.delete(root)
  const direct = [...paths.values()].filter(path => path.depth === 1).length
  return {paths, direct, layers, blocked:[...pending.keys()], unknown:[...unknown]}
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
