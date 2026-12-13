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
