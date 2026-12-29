<#
.SYNOPSIS
Test WUD trigger associations against the supplied groups.
.DESCRIPTION
Check group settings and test whether WUD associates each service with the expected dashboard action.
.EXAMPLE
Get-Help .\TestRoutes.ps1 -Full
.NOTES
Name: TestRoutes.ps1
Component: HomeLabVisualiser
Maintainer: HomeLab
Execution: Developer test
Trigger: Developer
Parameters: Groups lists the expected routes. Files maps paths to staged content. Directory locates the files. Live checks the installed routes.
Dependencies: PowerShell 7.5 and WUD
Permissions: Deployment account with access to the protected service files
Inputs: Groups, Files, Directory and Live
Outputs: Route validation result
Logging: Standard output and errors
ExitCodes: Returns normally on success. Errors stop the caller.
SideEffects: Runs association checks with Node in Docker.
Recovery: Correct the group definitions before retrying verification.
#>
param($Groups,$Files,$Directory,[switch]$Live)
$ErrorActionPreference='Stop'
$config=($Files["D:\Docker\Maintenance\WUD-Custom-Updates\wud.managed.json"]|ConvertFrom-Json -AsHashtable).services.wud.environment
foreach($group in $Groups){
    $prefix='WUD_TRIGGER_COMMAND_'+$group.ToUpperInvariant()
    if($config[$prefix+'_AUTO'] -cne 'false' -or $config[$prefix+'_INCLUDEBYDEFAULT'] -cne 'false' -or
       $config[$prefix+'_CMD'] -cne "node /home/node/app/Request-ManagedUpdate.cjs $group"){throw "Unsafe group $group"}
}
$test=@'
const assert = require('node:assert/strict');
const input = JSON.parse(require('fs').readFileSync(0,'utf8'));
const headers = {Authorization:'Basic '+Buffer.from(process.env.WUD_AUTH_ADMIN_USER+':'+process.env.WUD_AUTH_ADMIN_PASSWORD).toString('base64')};
async function get(path) {
    const r=await fetch('http://127.0.0.1:10432/api/'+path,{headers,signal:AbortSignal.timeout(5000)});
    assert.equal(r.status,200);
    return r.json();
}
async function test() {
    const rows=await get('containers');
    const projected={};
    new Function('exports','require',input.routes)(projected,p=>{
        assert.equal(p,'./Manual.json');
        return input.policy;
    });
    assert.deepEqual(projected.groups.sort(),input.groups.sort());
    const registry=require('./dist/registry').getState();
    const {getAssociatedTriggerIds}=require('./dist/triggers/associatedTriggers');
    // Only this throwaway Node process sees the staged registry.
    Object.assign(require('./Route.cjs'), projected);
    registry.trigger=Object.fromEntries(input.groups.map(name=>['command.'+name,{type:'command',name,configuration:{auto:false,includebydefault:false}}]));
    const targets=new Set();
    for(const c of rows) {
        const excluded=(c.image.name.startsWith('local/') && !input.policy[c.name]?.local) || c.image.tag.value==='local' ||
            ['artex-ghidra-offline-ghidra-1','artex-ghidra-1','artex-gsc','artex-scopesentry','local-interactsh'].includes(c.name) ||
            (['dockge','artex-scopesentry-mongo','artex-scopesentry-redis'].includes(c.name) && !input.policy[c.name]);
        const expected=projected.route(c);
        assert.equal(Boolean(expected),!excluded,c.name);
        const ids=Array.from(getAssociatedTriggerIds(c).keys());
        assert.deepEqual(ids,excluded?[]:['command.'+expected],c.name);
        assert.equal(getAssociatedTriggerIds({...c,watcher:'another'}).size,0);
        assert.equal(getAssociatedTriggerIds({...c,image:{...c.image,name:'unreviewed'}}).size,0);
        if (input.policy[c.name]?.local) {
            const rule=input.policy[c.name];
            assert.equal(projected.localBuild(c),rule.local);
            assert.ok(projected.fixedChannel(c.name));
            // The API serializes absent optional fields as null. Rehydrate the watcher record.
            const copy=JSON.parse(JSON.stringify(c,(_,value)=>value??undefined));
            copy.image.digest.repo=rule.initial;
            const digest='sha256:'+'a'.repeat(64);
            const registry={getImageManifestDigest:async image=>{
                assert.equal(image.name,rule.repo);
                assert.equal(image.tag.value,rule.tag);
                return {indexDigest:digest,digest:'sha256:'+'b'.repeat(64)};
            }};
            const {validate}=require('./dist/model/container');
            copy.result=await projected.localVersion(copy,registry);
            const pending=validate(structuredClone(copy));
            assert.equal(pending.updateAvailable,true);
            assert.equal(pending.updateKind.kind,'digest');
            assert.equal(pending.updateKind.remoteValue,digest);
            assert.equal(copy.image.digest.value,rule.base);
            copy.image.digest.repo='sha256:'+'c'.repeat(64);
            copy.image.tag.value='wud-'+digest.slice(7);
            copy.result=await projected.localVersion(copy,registry);
            assert.equal(validate(structuredClone(copy)).updateAvailable,false);
            assert.equal(copy.image.digest.value,digest);
            const platform={getImageManifestDigest:async (image,pin)=>{
                if(pin)assert.equal(pin,digest);
                return {digest:'sha256:'+'b'.repeat(64)};
            }};
            copy.result=await projected.localVersion(copy,platform);
            assert.equal(validate(structuredClone(copy)).updateAvailable,false);
            copy.image.tag.value='other';
            await assert.rejects(projected.localVersion(copy,registry),/Unknown local image/);
        }
        if (input.live) {
            const actual=await get('containers/'+c.id+'/triggers');
            assert.deepEqual(actual.map(t=>t.id),ids,c.name);
            if(ids.length)assert.equal(actual[0].configuration.auto,false);
        }
        if(!excluded)targets.add(c.name);
    }
    const master='nextcloud-aio-mastercontainer';
    if(input.live)assert.ok(targets.has(master));
    for(const name of Object.keys(input.policy)){
        if(name!=='flaresolverr' && (input.live || name!==master))assert.ok(targets.has(name),name);
    }
    assert.equal(projected.route({name:master,watcher:'local',image:{registry:{name:'ghcr.public'},name:'nextcloud-releases/all-in-one'}}),'aio');
    assert.ok(projected.fixedChannel(master));
    for(const [name,repo,group] of [['dockge','louislam/dockge','applications'],
        ['artex-scopesentry-mongo','library/mongo','applications'],['artex-scopesentry-redis','library/redis','redis']]){
        if(!input.policy[name])continue;
        assert.equal(projected.route({name,watcher:'local',image:{registry:{name:'hub.public'},name:repo}}),group);
        assert.ok(projected.fixedChannel(name));
    }
    console.log((input.live?'Live':'Staged')+' WUD associations verified: '+targets.size+' services, '+input.groups.length+' manual groups, '+(rows.length-targets.size)+' exclusions');
}
test().then(()=>process.exit(0)).catch(e=>{console.error(e.message);process.exit(1)});
'@
@{routes=$Files["$Directory\Route.cjs"];policy=($Files["$Directory\Manual.json"]|ConvertFrom-Json -AsHashtable);groups=$Groups;live=[bool]$Live}|ConvertTo-Json -Depth 10 -Compress|docker exec -i wud node -e $test
if($LASTEXITCODE){throw 'WUD association test failed'}
