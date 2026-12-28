/**
 * Summary: Test graph projection, simulation and export.
 * Description: Test graph projection, simulation and export. Run with the Node test runner.
 * Name: test_topology.mjs
 * Component: HomeLabVisualiser
 * Maintainer: HomeLab
 * Execution: Manual
 * Trigger: Developer
 * Parameters: Node test flags, all cases by default
 * Dependencies: Node.js and topology.mjs
 * Permissions: Developer account
 * Inputs: Graph fixtures
 * Outputs: Test assertions
 * Logging: Console output and errors
 * ExitCodes: 0 on success, nonzero on unhandled failure
 * SideEffects: Starts test subprocesses
 * Recovery: Correct the failing fixture or graph implementation and rerun
 * Example: node --test test_topology.mjs
 */
import assert from 'node:assert/strict'
import test from 'node:test'
import {spawnSync} from 'node:child_process'
import {fileURLToPath} from 'node:url'
import {project, simulate, exportGraph, environmentDraft, inputReview, desktopGraph} from './topology.mjs'

function analyze(edges, root, scenario = 'loss') {
  const nodes = Object.fromEntries(edges.flatMap(e => [e.a,e.b]).map(id =>
    [id, {name:id, state:'running', source:{stale:id==='missing'}}]))
  return simulate(nodes, edges, root, scenario, s => s.stale)
}

test('desktop pipe accepts a Windows UTF-8 preamble and keeps proxy correlations conditional', () => {
  const request = {root:'app',nodes:{app:{source:false},route:{source:false}},
    edges:[{a:'route',b:'app',relation:'proxies to'}]}
  const result = spawnSync(process.execPath,[fileURLToPath(new URL('./topology.mjs',import.meta.url)),'--desktop'],
    {input:'\uFEFF'+JSON.stringify(request),encoding:'utf8',windowsHide:true})
  assert.equal(result.status,0)
  const [hop] = JSON.parse(result.stdout).rows
  assert.equal(hop.evidence,'correlated')
  assert.equal(hop.conditional,true)
})

test('desktop traces withhold cyclic ordering and scoped exports omit private identifiers', () => {
  const nodes = Object.fromEntries(['host','api','db','old'].map(id =>
    [id,{name:'private-'+id,kind:'service',state:'running',source:false,serviceCoverage:'Observed'}]))
  const edges = [{a:'api',b:'host',relation:'runs on'},{a:'db',b:'api',relation:'depends on'},
    {a:'old',b:'host',source:true,relation:'runs on'}]
  const request = {nodes,edges,root:'host'}
  const trace = desktopGraph(request)
  assert.equal(trace.unknown,1)
  assert.ok(trace.rows.every(row => row.step === undefined))
  assert.equal(trace.rows[1].conditional,true)
  edges.pop()
  assert.equal(desktopGraph(request).rows[1].step,3)
  nodes.db.serviceCoverage = 'Partial'
  const incomplete = desktopGraph(request)
  assert.equal(incomplete.incompleteServices,1)
  assert.ok(incomplete.rows.every(row => row.step === undefined))
  nodes.db.serviceCoverage = 'Observed'
  const graph = desktopGraph({...request,format:'json',anonymous:true,selected:['api','host']})
  assert.equal(graph.links,1)
  assert.doesNotMatch(graph.text,/private-|host|api/)
  edges.push({a:'api',b:'db',relation:'depends on'})
  assert.ok(desktopGraph(request).rows.every(row => row.step === undefined))
  nodes.host.source=true
  assert.throws(() => desktopGraph(request))
})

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

test('peer observations and monitor checks do not create false outages or dependency cycles', () => {
  const edges = [
    {a:'client',b:'worker',relation:'TCP peer'}, {a:'worker',b:'client',relation:'TCP peer'},
    {a:'check',b:'worker',relation:'collector checks'}, {a:'check',b:'worker',relation:'possible monitor target'},
    {a:'service',b:'worker',relation:'hosted by'}, {a:'service',b:'worker',relation:'TCP peer'},
    {a:'remote',b:'worker',relation:'active connection'}
  ]
  const result = analyze(edges,'worker')
  assert.deepEqual(result.layers,[['worker'],['service']])
  assert.deepEqual(result.relatedCounts,{tcpPeers:1,networkPeers:1,monitors:1})
  assert.deepEqual(result.blocked,[])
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

test('inventory membership connects the map without propagating impact', () => {
  const nodes = {model:{kind:'model'},catalog:{kind:'catalog'},controller:{kind:'controller'}}
  const edges = [{a:'model',b:'catalog',relation:'listed in'}, {a:'catalog',b:'controller',relation:'catalog of'}]
  assert.equal(project(nodes,edges,'model','out',new Set()).links.length,2)
  assert.deepEqual(desktopGraph({nodes,edges,root:'controller'}).rows,[])
  assert.deepEqual(desktopGraph({nodes,edges,root:'catalog'}).rows,[])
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
  assert.deepEqual(rows.map(row => row.comparison),['File only','Not compared','Both empty','Unset in file'])
  assert.equal(rows[3].state,'Unset')
  assert.throws(() => environmentDraft('A=${B}\nB=${A}',[]), /cycle/)
  assert.throws(() => environmentDraft('A="$B"\nB=$A',[]), /cycle/)
  assert.deepEqual(environmentDraft("A='$B'",[])[0].refs,[])
  assert.throws(() => environmentDraft('A=${B}', ['B']), /Missing/)
  assert.throws(() => environmentDraft('TOKEN=x\nTOKEN=y',[]), /Duplicate/)
})

test('project input checks and blank templates stay scoped and never return values', () => {
  const use = {uid:'a',key:'TARGET',input:'SOURCE',rule:'Must be nonempty',rank:'Highest observed'}
  const links = [use,{...use,key:'SECOND',rule:'Must be set'},{...use,uid:'b',input:'OTHER'},
    {...use,input:'OLD',rank:'Overridden'}]
  const result = inputReview('SOURCE=\nUNRELATED=private','a',links)
  assert.deepEqual(result.rows.map(r=>r.review),[true,false])
  assert.equal(result.template.split('\r\n').slice(1).join(''),'# SOURCE=')
  assert.equal(inputReview(result.template,'a',links).rows[0].state,'Missing')
  const indirect = inputReview('SOURCE=${VALUE}\nVALUE=private','a',links)
  assert.equal(indirect.rows[0].state,'Expression')
  assert.doesNotMatch(JSON.stringify([result,indirect]),/private|UNRELATED|OTHER|OLD|VALUE/)
})

test('environment import returns only exact literal choices supported on this service', () => {
  const choices = {TZ:['UTC','Etc/UTC'],LANG:['C']}
  const read = text => environmentDraft(text,['TZ','TOKEN'],[],{TZ:'UTC'},choices)
  const rows = read("TOKEN=private\r\nLANG=C\r\nexport TZ='UTC'")
  assert.deepEqual(rows.map(row => row.choice),[undefined,undefined,'UTC'])
  assert.equal(rows[2].comparison,'Matches')
  assert.equal(read('TZ=Etc/UTC')[0].comparison,'Differs')
  const masked = environmentDraft('TZ=UTC',['TZ'],[],{TZ:'private'},choices)[0]
  assert.equal(masked.comparison,'Not compared')
  assert.doesNotMatch(JSON.stringify(masked),/private/)
  assert.doesNotMatch(JSON.stringify(rows),/private/)
  for (const value of ['private','UTC # private','','${TOKEN}']) {
    const result = read('TOKEN=UTC\nTZ='+value)
    assert.equal(result[1].choice,undefined)
    assert.doesNotMatch(JSON.stringify(result),/private/)
  }
})
