import assert from 'node:assert/strict'
import test from 'node:test'
import {simulate} from './topology.mjs'

function analyze(edges, root, scenario = 'loss') {
  const nodes = Object.fromEntries(edges.flatMap(e => [e.a,e.b]).map(id =>
    [id, {name:id, state:'running', source:{stale:id==='missing'}}]))
  return simulate(nodes, edges, root, scenario, s => s.stale)
}

test('replicas outside the affected set are possible alternatives only', () => {
  const edges = [
    {a:'api',b:'one',relation:'instantiated by'},
    {a:'api',b:'two',relation:'instantiated by'},
    {a:'one',b:'host',relation:'runs on'},
    {a:'two',b:'host',relation:'runs on'},
    {a:'web',b:'api',relation:'depends on',condition:'api:service_healthy:false'}
  ]
  const one = analyze(edges, 'one')
  assert.deepEqual(one.paths.get('api').alternatives,['two'])
  assert.equal(one.paths.get('web').conditional,true)
  const all = analyze(edges, 'host')
  assert.equal(all.direct,2)
  assert.deepEqual(all.paths.get('api').alternatives,[])
  assert.deepEqual(all.layers,[['host'],['one','two'],['api'],['web']])
  assert.equal(analyze(edges, 'host', 'degradation').paths.get('one').conditional,true)
})

test('cycle blocks ordering and context links do not imply impact', () => {
  const result = analyze([
    {a:'api',b:'worker',relation:'depends on'},
    {a:'worker',b:'api',relation:'depends on'},
    {a:'child',b:'api',relation:'started by'},
    {a:'missing',b:'api',relation:'depends on'}
  ], 'api')
  assert.equal(result.paths.size,1)
  assert.deepEqual(result.blocked,['api','worker'])
  assert.deepEqual(result.unknown,['missing'])
})
