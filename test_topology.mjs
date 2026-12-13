import assert from 'node:assert/strict'
import test from 'node:test'
import {project, simulate, exportGraph, environmentDraft, compareEnvironment} from './topology.mjs'

test('compare only ranked settings and distinguish incomplete evidence from differences', () => {
  const item = {uid:'a',keys:{TZ:'UTC',TOKEN:'masked'},scope:'environment',shadowed:[]}
  const docker = {nodes:{a:{environment:['TZ'],name:'web'}},preferences:{a:{TZ:'Asia/Amman'}},
    choices:{TZ:['UTC','Asia/Amman']},environment:[item,{...item,shadowed:['TZ']},
      {...item,scope:'interpolation candidate'},{...item,partial:true},{...item,keys:{TZ:'masked'}}]}
  assert.deepEqual(compareEnvironment(docker).map(r => r.result),['Differs','Partial coverage','Unknown'])
  docker.preferences.a = {}
  assert.equal(compareEnvironment(docker)[0].result,'Unknown')
})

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

test('stack groups retain all network links when collapsed and split on expansion', () => {
  const nodes = {
    one:{name:'one',kind:'container'}, two:{name:'two',kind:'container'},
    service:{name:'stack/app',kind:'compose'}, net:{name:'bridge',kind:'network'}
  }
  const edges = ['one','two'].flatMap(id => [
    {a:'service',b:id,relation:'instantiated by'}, {a:id,b:'net',relation:'joins'}
  ])
  const groups = new Set()
  const collapsed = project(nodes,edges,'one','stacks',groups)
  assert.equal(collapsed.links.length,1)
  assert.equal(collapsed.links[0].count,2)
  groups.add(collapsed.links[0].a)
  const expanded = project(nodes,edges,'one','stacks',groups)
  assert.equal(expanded.links.length,2)
  assert.deepEqual(expanded.links.map(e => e.a),['one','two'])
  assert.equal(project(nodes,edges,'one','stacks',groups,'no match').items.length,0)
})

test('scoped exports omit original identifiers and isolate untrusted labels', () => {
  const nodes = {secret:{kind:'service',state:'unknown',name:'<script>alert(1)</script>',environment:['PASSWORD']}}
  const ids = new Set(['secret'])
  for (const format of ['mmd','json','html','md','graphml']) {
    const hidden = exportGraph(nodes,ids,[],format,true)
    assert.doesNotMatch(hidden,/script|secret|PASSWORD/)
    if (format !== 'json') assert.doesNotMatch(exportGraph(nodes,ids,[],format,false),/<script>/)
  }
})

test('environment drafts stay masked and scoped, rejecting ambiguous references', () => {
  const rows = environmentDraft("TOKEN=private\nX=${TOKEN}\nEMPTY=\nUNSET",['EMPTY','X'],['EMPTY'])
  assert.equal(JSON.stringify(rows).includes('private'),false)
  assert.deepEqual(rows[1].refs,['TOKEN'])
  assert.equal(rows[2].current,'Empty')
  assert.equal(rows[3].state,'Unset')
  assert.throws(() => environmentDraft('A=${B}\nB=${A}',[]), /cycle/)
  assert.throws(() => environmentDraft('A=${B}', ['B']), /Missing/)
  assert.throws(() => environmentDraft('TOKEN=x\nTOKEN=y',[]), /Duplicate/)
})

test('environment import returns only exact literal choices supported on this service', () => {
  const choices = {TZ:['UTC'],LANG:['C']}
  const read = text => environmentDraft(text,['TZ','TOKEN'],[],{TZ:'UTC'},choices)
  const rows = read("TOKEN=private\r\nLANG=C\r\nexport TZ='UTC'")
  assert.deepEqual(rows.map(row => row.choice),[undefined,undefined,'UTC'])
  assert.doesNotMatch(JSON.stringify(rows),/private/)
  for (const value of ['private','UTC # private','','${TOKEN}']) {
    const result = read('TOKEN=UTC\nTZ='+value)
    assert.equal(result[1].choice,undefined)
    assert.doesNotMatch(JSON.stringify(result),/private/)
  }
})
