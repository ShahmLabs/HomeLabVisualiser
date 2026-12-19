<#
.SYNOPSIS
Review WUD coordinator recovery.
.DESCRIPTION
Check maintenance locks and mobile dependencies before a reviewed update or rollback.
.PARAMETER MediaRelease
Extend the December 20 package with guarded registry updates for seven media services.
.PARAMETER CurrentRelease
Review the December 20 AWAC release and the hidden WUD task launcher.
.PARAMETER RefreshMobilePins
Review changes to mobile identities. Off by default.
.PARAMETER WakeController
Request controller wake. Off by default.
.PARAMETER Approve
Optional reviewed fingerprint.
.PARAMETER Expires
Approval expires in ten minutes by default.
.PARAMETER Rollback
Optional revision digest for restoration.
.EXAMPLE
.\Review-WudResume.ps1
.NOTES
Name: Review-WudResume.ps1
Component: HomeLabVisualiser
Maintainer: HomeLab
Execution: Manual
Trigger: Developer
Dependencies: PowerShell 7.5, WUD, AWAC and Task Scheduler
Permissions: Administrator for protected maintenance operations
Inputs: Current coordinator scripts, mobile state and locks
Outputs: Review result or approved recovery changes
Logging: Standard output and PowerShell errors
ExitCodes: Success returns normally. Unhandled errors fail the invocation.
SideEffects: May update coordinator files or wake the controller
Recovery: Use the matching rollback digest and verify coordinator state
#>
#requires -Version 7.5
[CmdletBinding()]
param([switch]$MediaRelease, [switch]$CurrentRelease, [switch]$RefreshMobilePins, [switch]$WakeController, [string]$Approve, [datetimeoffset]$Expires = [datetimeoffset]::UtcNow.AddMinutes(10),
    [ValidatePattern('^[A-F0-9]{64}\z', Options='None')][string]$Rollback)
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest
$root = 'D:\Docker\Maintenance\WUD-Custom-Updates'
$v19 = Join-Path $root 'V19-Automatic'
$hevc = 'D:\Docker\Automation\Media-HEVC-Worker'
$runner = 'Invoke-WUDV19Automatic.ps1'
$check = 'Assert-WUDV16Readiness.ps1'
$manifest = 'PackageHashes.json'
$stop = 'coordinator-stop.request'
$drain = 'maintenance-drain.request.json'
$before = [ordered]@{
    $runner = '8AB67148612FA8FD1D6C7261CAC796F6BBC0EC227B6C027A188BC91405E99C23'
    $check = '223182E86F94D5885FDEDCBEDF981F41117276FDF5B5CA28E97C3EDC997FFCE8'
    $manifest = '20ECB077F087F6782AC2F9E2409797FE7F9544E337324D3CBF5B71D3A33EA34E'
}
$holds = [ordered]@{
    $stop = '883E6FC6D1F00E84D63708EA1D9979B8948CB5E6CAEC69E8D5F30D4823D38969'
    $drain = 'B861430CF66058D3F95139B4CBC1D7959F0F8ED12C83256653813BF07AC3BF20'
}
$idle = 'Assert-AwacIdle.py'
$activePlan = 'C:\Program Files\AWAC\state\activation-plan.json'
$guardPlan = 'A7F66F15E6CE47E3811F71F3508A8C91CB017BF7374867D4CFE0600713B6755A'
$refreshIdle = $RefreshMobilePins -and (Get-FileHash -LiteralPath $activePlan).Hash -ceq $guardPlan
if ($RefreshMobilePins) {
    $holds.Clear()
    if ($refreshIdle) { $before[$idle] = 'BC94D4966D434E6AF5BA3CCA2115F134AF6390B4DFA23CFB69254F9AB024DD72' }
    $before[$runner] = 'B3EF06E5AE2FFBAC73B15E1CAF92CA7589E1CE9ED49DEE71530FF66700B44B27'
    $before[$check] = 'B08B5A23DFF48A8944D018BC189632F47D530C298B0CD01F0C080BB3CA011FC1'
    $before[$manifest] = '01E1A3CAB04500D5B9B1B20F164FE963CE3047184C9218720E586E857657CA22'
}
if ($WakeController) {
    $RefreshMobilePins = $true
    $refreshIdle = $false
    $holds.Clear()
    $before = [ordered]@{
        $runner = '7BB2F5D567FA233751580D8DDE8D1511715CB158DBDD2F964035940DA8728422'
        $check = 'A55462C9D93C88DA9DD5983D5E39C8889AB2740DC7488466F8F2FC7FA011F232'
        $manifest = 'ADD5FD94CD92DB859D6C89E3B5DE53723B8C0EF206612068F9FAB69258F7B0C2'
    }
    $launcher = 'C:\Program Files\AWAC\Start-AWACController.ps1'
    $originalHash = 'FAB1E7A1459F1864B2577E4F81532EB83BCED30E840C2EACD638F6221E1B3B18'
}
if ($CurrentRelease) {
    if ($WakeController) { throw 'Select one AWAC release' }
    $RefreshMobilePins = $true
    $refreshIdle = $true
    $holds.Clear()
    $before = [ordered]@{
        $runner = '1CECE9FA23DA6124BDBAD2CAD1706061DAF15FEB0B4B401ED347A5A9238B7D76'
        $check = 'B288EDBE0E22E57715A417A295AF1DF1006F39E36036D4678EE6526A09E41C7E'
        $idle = '872747E55AF9E4FD893281FCEED65CEA3D97FEAA4F95562B8C88D2AC257E7799'
        $manifest = '16285EF6D53D49077451883B3705DED0D12FB266EFCAE8856AD7A2D89437A94F'
    }
}
if ($MediaRelease) {
    if ($CurrentRelease -or $WakeController) { throw 'Select one release' }
    $RefreshMobilePins = $true
    $refreshIdle = $false
    $holds.Clear()
    $before = [ordered]@{
        $runner = '37C2D4D8459D4ADD34D536F05D75FDD46B3DF31B84D138BC9EC5B25093317C99'
        $check = 'A12A4A9AE439D454B9611659E8CDB4A44BFE3814C34C6893F304E99D79787481'
        $manifest = '9498642AF517807195038BCDF63FF7163B1AFB47BC9E2C77179374F96F66B92E'
    }
    $baseFolder = if ($Rollback) { "$root\Recovery-$Rollback" } else { $v19 }
    $installedRunner = (Get-FileHash "$baseFolder\$runner").Hash
    $hasWait = $installedRunner -ceq '0D985B6E9ECC794BBD2E28C39094BF370C84168AC301BF98036C4EE184F10A71'
    $hasMedia = $hasWait -or $installedRunner -ceq '395AE02C20AD60A9305C96EC33A210F41C01508AC5FD2483EBEFCE39036BF425'
    if ($hasWait) {
        $before[$runner] = $installedRunner
        $before[$check] = '7059CB930C34214E229098931647B0800950DCF28525A9581B673630914E98B0'
        $before[$manifest] = '1EE0AE3F121361504BA45F81F9B4EE4B06579B2CA5793CE2D2CA9034458A9B61'
    } elseif ($hasMedia) {
        $before[$runner] = '395AE02C20AD60A9305C96EC33A210F41C01508AC5FD2483EBEFCE39036BF425'
        $before[$check] = '41FAC98819F272D4F72916CBD232124BC624D8ACE5E53D3D5C093D1B6E73D02B'
        $before[$manifest] = '58B5325A227A773C320E84776CA40F83BFB01693E8D763AF59390CC670FE4173'
    }
}
$policy = '04F67D5B3816554257E254FB779B58C4C1BF88E3299283FB02EA81CC2F7453C4'
function Assert-FileHash($path,$expected) {
    if ((Get-Item -LiteralPath $path -Force).Attributes.HasFlag([IO.FileAttributes]::ReparsePoint) -or
        (Get-FileHash -LiteralPath $path).Hash -cne $expected) { throw "Unexpected source: $path" }
}
function Get-TextHash([string]$text) {
    [Convert]::ToHexString([Security.Cryptography.SHA256]::HashData([Text.Encoding]::UTF8.GetBytes($text)))
}
$source = if ($Rollback) { "$root\Recovery-$Rollback" } else { $v19 }
function Assert-Prerequisites {
    Assert-FileHash "$root\update-policy.json" $policy
    if ($RefreshMobilePins) { return }
    Assert-FileHash "$hevc\BackgroundTasks\HEVC-Unattended-Coordinator.xml" 'A3F00CAEF092FD43303C8408E0F1CF44FAFF4C349CEE2153BC582872C8E1A21A'
    Assert-FileHash "$hevc\Invoke-Media-HEVC-Unattended.ps1" '5CE9EF6E1A86A235D25AA60A6205BC601F893D49CF4D24B329C34378F39E801F'
    Assert-FileHash "$hevc\Invoke-HEVC-Staging-Retention.ps1" 'E634BD0D5B7DD644D0F8206E511DFD3968426ABEDE83BC09958B9CE9CF04F1B0'
    Assert-FileHash "$hevc\Invoke-Media-HEVC-Torrent-Cleanup.ps1" '32419EE79BF979EFD7D4A3B5DD35B03BA72AAFB07850C2EAB90B09B40DCDC544'
}
function Assert-Sources {
    Assert-Prerequisites
    if ($WakeController) { Assert-FileHash $launcher $originalHash }
    foreach ($name in $before.Keys) { Assert-FileHash "$v19\$name" $before[$name] }
    foreach ($name in $holds.Keys) { Assert-FileHash "$hevc\$name" $holds[$name] }
    $pins = Get-Content -LiteralPath "$v19\$manifest" -Raw | ConvertFrom-Json -AsHashtable
    foreach ($name in $pins.Keys) { Assert-FileHash "$v19\$name" $pins[$name] }
}
function Assert-Reversal {
    Assert-Prerequisites
    if ($WakeController) { Assert-FileHash $launcher $newHash }
    if ((Get-Item -LiteralPath $source -Force).Attributes.HasFlag([IO.FileAttributes]::ReparsePoint)) { throw 'Redirected recovery folder' }
    $saved = Get-Content -Raw -LiteralPath "$source\plan.json" | ConvertFrom-Json -AsHashtable
    $expected = $forward | ConvertTo-Json -Compress -Depth 4 | ConvertFrom-Json -AsHashtable
    $expected.expires = $saved.expires
    if ((Get-TextHash ($saved | ConvertTo-Json -Compress -Depth 4)) -cne $Rollback -or
        (Get-TextHash ($expected | ConvertTo-Json -Compress -Depth 4)) -cne $Rollback -or
        !(Get-Content -LiteralPath "$source\operation.log" -Tail 1).EndsWith(" $Rollback Verified locked readiness. No deployment requested.")) {
        throw 'No matching verified operation'
    }
    foreach ($name in $before.Keys) {
        Assert-FileHash "$source\$name.original" $before[$name]
        Assert-FileHash "$v19\$name" $after[$name]
    }
    foreach ($name in $pins.Keys) { Assert-FileHash "$v19\$name" $pins[$name] }
    foreach ($name in $holds.Keys) {
        Assert-FileHash "$source\$name.original" $holds[$name]
        if (Test-Path -LiteralPath "$hevc\$name") { throw 'New HEVC request exists' }
    }
}
if (!$Rollback) { Assert-Sources }
# This predicate is embedded in both phases, including the dispatcher's staged readiness copy.
$predicate = @'
function Test-ReviewedMobileHost($task) {
    if ($task.TaskName -cne 'AWAC-Mobile-Web' -or $task.TaskPath -cne '\' -or $task.State -ne 'Running') { return $false }
    $base = 'C:\Program Files\AWAC'
    $exe = "$base\Mobile\awac-mobile-host.exe"
    if (@($task.Actions).Count -ne 1 -or $task.Actions[0].Execute -ine $exe -or
        $task.Actions[0].Arguments -or $task.Actions[0].WorkingDirectory -ine "$base\Mobile" -or
        $task.Settings.MultipleInstances -ne 'IgnoreNew' -or $task.Settings.ExecutionTimeLimit -ne 'PT0S') { return $false }
    $running = @(Get-Process -Name awac-mobile-host -ErrorAction SilentlyContinue)
    if ($running.Count -ne 1 -or $running[0].Path -ine $exe) { return $false }
    $controller = Get-ScheduledTask -TaskPath '\' -TaskName 'Custom - AWAC - Controller' -ErrorAction Stop
    if ($controller.State -ne 'Running' -or @($controller.Actions).Count -ne 1 -or
        $controller.Actions[0].Execute -ine 'C:\Program Files\PowerShell\7\pwsh.exe' -or
        $controller.Actions[0].Arguments -cne '-NoProfile -NonInteractive -ExecutionPolicy Bypass -File "C:\Program Files\AWAC\Start-AWACController.ps1"') { return $false }
    $pins = @{
        'Mobile\awac-mobile-host.exe' = '6C1BB142F8D80E1FAA7332238ACE3A3354E6FBC0AFC30CC3674CE3D3A7B2731C'
        'Mobile\bridge.py' = 'B8F1C84CD45DE74732F8A4880646BB7BE044B67A511BC3C1BCDC8EAC075B56B9'
        'Start-AWACController.ps1' = '06C7C559DA7D2CB6831ED489B672F1AD4B71A9646522B291E6880CF760F0F358'
        'state\production_host_acceptance.py' = 'E4A50EA935F92A3B9BC6B60639435B372E052830172EB266D4FC01AB14160C39'
        'state\native-residency\code-rp-gemma4-12b-q5-v1\residency_runtime.py' = '2D871F2DBDE8DC3A53D27B0872877EFAF064D44E2B8294EB47AE41BF1C748612'
        'state\native-residency\code-rp-gemma4-12b-q5-v1\residency_requests.py' = '3101D8BB918A49A8AC289334FBB77134F10294BF2227266CF4D37AAA2DDE56C5'
    }
    foreach ($name in $pins.Keys) {
        if ((Get-FileHash -LiteralPath "$base\$name" -ErrorAction Stop).Hash -cne $pins[$name]) { return $false }
    }
    return $true
}
'@
$predicate = $predicate.Replace("`r",'')
if ($MediaRelease) {
    Assert-FileHash "$source\$runner" $before[$runner]
    $text = [IO.File]::ReadAllText("$source\$runner")
    $start = $text.IndexOf('function Test-ReviewedMobileHost')
    $previous = $text.Substring($start,$text.IndexOf('$maintenance = ')-$start).TrimEnd()
    $launcherPin = 'C9D552C1BF5173FB3DC9DA42E98CF777C6135B32F9CFDF6E1E76BCD351ACA905'
    Assert-FileHash 'C:\Program Files\AWAC\Start-AWACController.ps1' $launcherPin
    $predicate = $previous.Replace('0EF1E05C902FAF7FC458253E43F677B0D27FCD0EA0D78771B0D200A7F3F3F4A4',$launcherPin)
} elseif ($CurrentRelease) {
    $text = [IO.File]::ReadAllText("$source\$runner")
    $previous = $text.Substring($text.IndexOf('function Test-ReviewedMobileHost'),$text.IndexOf('$maintenance = ')-$text.IndexOf('function Test-ReviewedMobileHost')).TrimEnd()
    $predicate = $previous
    $identities = @{
        'Mobile\awac-mobile-host.exe' = 'EBF834B0FAB8C270B973B9C3AA25EDBD295EFDC0AE0EBE483B5CE28EF7C2DB50'
        'Mobile\bridge.py' = 'C19B4DD1C04EC95A4AF078E9C2F45B4583055F480F347954022A0772076D55E7'
        'Start-AWACController.ps1' = '0EF1E05C902FAF7FC458253E43F677B0D27FCD0EA0D78771B0D200A7F3F3F4A4'
        'state\production_host_memory.py' = 'F6A7D3EB30AED4BAE21BE0CD0338437E75D2FC02A9AE46B301584D9883A22CCA'
        'state\native-residency\code-direct-27b-v1\residency_runtime.py' = 'EADB20A77F2FA93DC990257DBDC1D0BCDFB3DFDEE5E097530B86595FB3EAB59E'
        'state\native-residency\code-direct-27b-v1\residency_requests.py' = '4DDEEA12CEE6E621C99BCE4E078E37F6F59393F3AB6A970462B41121AA4F67BF'
    }
    foreach ($path in $identities.Keys) {
        Assert-FileHash "C:\Program Files\AWAC\$path" $identities[$path]
        $pattern = [regex]::Escape("'$path' = '") + '([0-9A-F]{64})'
        $old = [regex]::Matches($previous,$pattern)
        if ($old.Count -ne 1) { throw "Unexpected identity entry: $path" }
        $predicate = $predicate.Replace($old[0].Groups[1].Value,$identities[$path])
    }
    $python = 'C:\Program Files\Python313\pythonw.exe'
    $pythonHash = '9C1437A2E692E9EC9D8B9EB0FD8A6432F8376510AC81B174437AD6A216C2C84B'
    Assert-FileHash $python $pythonHash
    $prefix = '-I -S -B -c "import sys,subprocess as s;sys.exit(s.call(sys.argv[1:],creationflags=s.CREATE_NO_WINDOW))" "C:\Program Files\PowerShell\7\pwsh.exe" '
    $task = Get-ScheduledTask -TaskPath '\' -TaskName 'Custom - WUD - Automatic Update Coordinator V19'
    $argsExpected = $prefix + '-NoProfile -NonInteractive -WindowStyle Hidden -ExecutionPolicy Bypass -File "' + "$v19\$runner" + '" -ScheduledRun -Apply -ConfirmNoConcurrentMaintenance'
    if ($task.Actions.Count -ne 1 -or $task.Actions[0].Execute -ine $python -or $task.Actions[0].Arguments -cne $argsExpected) { throw 'Unexpected scheduled action' }
} elseif ($RefreshMobilePins) {
    $previous = $predicate
    $predicate = $predicate.Replace('06C7C559DA7D2CB6831ED489B672F1AD4B71A9646522B291E6880CF760F0F358','4D5FCD1835AE305E1CA0C1F48977FA4A75C0B49373DB76BB461F136EFB87BB81').
        Replace('E4A50EA935F92A3B9BC6B60639435B372E052830172EB266D4FC01AB14160C39','480A05B30577E0A997C64444E9E5376D890E11BF631586B3364A1ADBABEDF4BD').
        Replace('2D871F2DBDE8DC3A53D27B0872877EFAF064D44E2B8294EB47AE41BF1C748612','45DF7B9B72F76E139EA63E95551B47489446B75C3C27DECE64BAFF393FD61AE1').
        Replace('3101D8BB918A49A8AC289334FBB77134F10294BF2227266CF4D37AAA2DDE56C5','79BF470885DA2BA274AA5064AC5FCF43B82DF19C73A68E51885F4B64111447B6')
    if ($WakeController -or (Get-FileHash -LiteralPath 'C:\Program Files\AWAC\Start-AWACController.ps1').Hash -ceq 'FAB1E7A1459F1864B2577E4F81532EB83BCED30E840C2EACD638F6221E1B3B18') {
        $predicate = $predicate.Replace('4D5FCD1835AE305E1CA0C1F48977FA4A75C0B49373DB76BB461F136EFB87BB81','FAB1E7A1459F1864B2577E4F81532EB83BCED30E840C2EACD638F6221E1B3B18').
            Replace('state\production_host_acceptance.py','state\production_host_memory.py').
            Replace('480A05B30577E0A997C64444E9E5376D890E11BF631586B3364A1ADBABEDF4BD','215CE86BC52E10D1003085A71117E2C977752DB7465A519CD72F08EB38671D79')
    }
    if ($WakeController) {
        $previous = $predicate
        $original = if ($Rollback) { "$source\launcher.original" } else { $launcher }
        Assert-FileHash $original $originalHash
        $anchor = '    class NativeBootGate(BootGate):'
        $wake = @'
        def startup_live(self, config, *, fenced):
            import socket, time
            woke = False
            def wait(delay):
                nonlocal woke
                sys.modules['production_host'].progress_pulse(self.state)
                deadline = time.monotonic() + delay
                while not woke and time.monotonic() < deadline:
                    try:
                        with socket.create_connection(('127.0.0.1', 11434), timeout=.4):
                            woke = True
                            print('Gateway listening, retrying full startup validation', datetime.datetime.now(datetime.timezone.utc))
                            return
                    except OSError:
                        time.sleep(max(0, min(3, deadline - time.monotonic())))
                time.sleep(max(0, deadline - time.monotonic()))
            result = super().startup_live(config, fenced=fenced, sleep=wait)
            print('Startup validation complete', datetime.datetime.now(datetime.timezone.utc))
            return result
'@
        $updated = [IO.File]::ReadAllText($original).Replace($anchor,$anchor + [char]10 + $wake.Replace("`r",''))
        $null = [scriptblock]::Create($updated)
        $newHash = Get-TextHash $updated
        if ($newHash -cne '000BF42A4AF0F8F686966EE810950092DBC2AB430F3EB471CF21DF7786F8C69D') { throw 'Unexpected launcher candidate' }
        if ($Rollback) { $predicate = $predicate.Replace($originalHash,$newHash) }
    }
    $files = [regex]::Matches($predicate,"'([^']+)' = '([A-F0-9]{64})'")
    if ($files.Count -ne 6) { throw 'Incomplete AWAC identity' }
    foreach ($file in $files) {
        Assert-FileHash ("C:\Program Files\AWAC\" + $file.Groups[1].Value) $file.Groups[2].Value
    }
}
$next = @{}
$after = [ordered]@{}
Assert-FileHash "$source\$manifest" $before[$manifest]
$next[$manifest] = [IO.File]::ReadAllText("$source\$manifest")
foreach ($name in @($runner,$check)) {
    Assert-FileHash "$source\$name" $before[$name]
    $body = [IO.File]::ReadAllText("$source\$name")
    if ($RefreshMobilePins) {
        if (!$body.Contains($previous)) { throw 'Unexpected Mobile check' }
        $next[$name] = if ($WakeController) { $body.Replace($previous,$previous.Replace($originalHash,$newHash)) } else { $body.Replace($previous,$predicate) }
    } else {
        $anchor = '$maintenance = '
        $match = '$_.TaskName -match '
        foreach ($token in @($anchor,$match)) {
            if ([regex]::Matches($body,[regex]::Escape($token)).Count -ne 1) { throw 'Unexpected WUD structure' }
        }
        $next[$name] = $body.Replace($anchor,$predicate + [char]10 + $anchor).Replace($match,'-not (Test-ReviewedMobileHost $_) -and ' + $match)
    }
    if ($CurrentRelease -and $name -eq $runner) {
        $expected = '$ownTask.Actions[0].Execute -ine (Join-Path $PSHOME ''pwsh.exe'') -or $ownTask.Actions[0].Arguments -cne $expectedArgs'
        $replacement = '$ownTask.Actions[0].Execute -ine ''' + $python + ''' -or (Get-FileHash -LiteralPath ''' + $python + ''').Hash -cne ''' + $pythonHash + ''' -or $ownTask.Actions[0].Arguments -cne (''' + $prefix + ''' + $expectedArgs)'
        if (!$next[$name].Contains($expected)) { throw 'Unexpected launcher guard' }
        $next[$name] = $next[$name].Replace($expected,$replacement)
    }
    if ($MediaRelease -and $name -eq $runner) {
        $hook = [IO.File]::ReadAllText("$PSScriptRoot\WudMedia.ps1").Replace("`r`n","`n")
        $entry = 'function Get-TrialAttempts'
        $finish = "} else { throw 'Trial receipt or running image evidence is inconclusive.' }"
        foreach ($anchor in $entry,$finish) {
            if ([regex]::Matches($body,[regex]::Escape($anchor)).Count -ne 1) { throw 'Unexpected runner structure' }
        }
        if ($hasMedia) {
            $start = $body.IndexOf('# Embedded in the pinned V19 runner.')
            $next[$name] = $body.Substring(0,$start)+$hook+[char]10+$body.Substring($body.IndexOf($entry))
        } else {
            $next[$name] = $next[$name].Replace($entry,$hook+[char]10+$entry).Replace($finish,$finish+[char]10+'    Invoke-MediaUpdates')
        }
    }
    if ($MediaRelease -and $name -eq $check) {
        $start = '$controller = @(Get-ScheduledTask'
        $end = 'if ($active.Count) { throw'
        if ($hasWait) {
            $prior = $next[$name]
            $loop = $prior.IndexOf('$waitClock = [Diagnostics.Stopwatch]::StartNew()')
            $scan = $prior.IndexOf('$active = @(Get-ScheduledTask')
            $done = $prior.IndexOf('    if (!$active.Count) { break }')
            $next[$name] = $prior.Substring(0,$loop)+$prior.Substring($scan,$done-$scan)+$prior.Substring($prior.IndexOf($end))
        }
        $wait = @'
    if (!$active.Count -or $waitClock.Elapsed.TotalSeconds -ge 45) { break }
    Start-Sleep -Seconds 2
}
'@
        $next[$name] = $next[$name].Replace($start,'$waitClock = [Diagnostics.Stopwatch]::StartNew()'+[char]10+'while ($true) {'+[char]10+$start).Replace($end,$wait+[char]10+$end)
    }
    $null = [scriptblock]::Create($next[$name])
    $after[$name] = Get-TextHash $next[$name]
    $next[$manifest] = $next[$manifest].Replace($before[$name],$after[$name])
}
if ($refreshIdle) {
    Assert-FileHash "$source\$idle" $before[$idle]
    $body = [IO.File]::ReadAllText("$source\$idle")
    $oldPlan = 'F1C8AD404AC9C5B471DF83F901A7423DC93D84A71549FCEBEFAC450FF4A0F6E5'
    if ($CurrentRelease) {
        $oldPlan = $guardPlan
        $guardPlan = '85E19C84E97C6DBC15EA869330E120E4F19C62AB6269116DFCACA086CDBC6BA2'
        Assert-FileHash $activePlan $guardPlan
    }
    if ([regex]::Matches($body,"(?m)^ACTIVE_PLAN='$oldPlan'\r?$").Count -ne 1) { throw 'Unexpected AWAC idle check' }
    $next[$idle] = $body.Replace("ACTIVE_PLAN='$oldPlan'","ACTIVE_PLAN='$guardPlan'")
    $after[$idle] = Get-TextHash $next[$idle]
    $next[$manifest] = $next[$manifest].Replace($before[$idle],$after[$idle])
}
$after[$manifest] = Get-TextHash $next[$manifest]
$pins = $next[$manifest] | ConvertFrom-Json -AsHashtable
foreach ($name in $after.Keys) {
    if ($name -eq $manifest) { continue }
    if ($pins[$name] -cne $after[$name]) { throw 'Invalid proposed package' }
}
. ([scriptblock]::Create($predicate))
if ($Approve -and !$Rollback) {
    $now = [datetimeoffset]::UtcNow.ToOffset([TimeSpan]::FromHours(3))
    if ($now.Hour -in @(3,4,5,15,16,17) -or ($now.Hour -in @(2,14) -and $now.Minute -ge 50)) {
        throw 'Outside the WUD readiness window. No files changed.'
    }
}
if (!$RefreshMobilePins -or $Approve) {
    $mobile = Get-ScheduledTask -TaskName 'AWAC-Mobile-Web' -TaskPath '\'
    if (!(Test-ReviewedMobileHost $mobile)) { throw 'Mobile or controller identity not verified' }
}
$mobile = [pscustomobject]@{TaskName='AWAC-Mobile-Web';TaskPath='\';State='Queued'}
if (Test-ReviewedMobileHost $mobile) { throw 'Queued task must block' }
$plan = [ordered]@{operation='Resume HEVC and recognize reviewed AWAC Mobile host in WUD V19';hevc=$hevc;archive=$holds
    target=$v19;before=$before;after=$after;policy=$policy;script=(Get-FileHash -LiteralPath $PSCommandPath).Hash
    actor=[Security.Principal.WindowsIdentity]::GetCurrent().User.Value;expires=$Expires.ToUnixTimeSeconds()}
if ($RefreshMobilePins) { $plan.operation = 'Refresh reviewed AWAC identities in WUD V19 and update package hashes' }
if ($MediaRelease) { $plan.operation = 'Enable V19 media updates after a successful Open WebUI check' }
if ($WakeController) {
    $plan.operation = 'Wake AWAC on gateway startup and synchronize WUD launcher checks'
    $plan.launcher = @($launcher,$originalHash,$newHash)
}
$forward = $plan
if ($Rollback) {
    Assert-Reversal
    $plan = [ordered]@{operation='Restore HEVC holds and WUD V19';rollbackOf=$Rollback;hevc=$hevc;restore=$holds
        target=$v19;before=$after;after=$before;policy=$policy;script=$forward.script;actor=$forward.actor;expires=$forward.expires}
    if ($RefreshMobilePins) { $plan.operation = 'Restore previous WUD V19 AWAC identity hashes' }
    if ($WakeController) { $plan.launcher = @($launcher,$newHash,$originalHash) }
}
$id = Get-TextHash ($plan | ConvertTo-Json -Compress -Depth 4)
$backup = "$root\Recovery-$id"
if (!$Approve) { return [pscustomobject]@{Fingerprint=$id;Expires=$Expires.ToString('o');Backup=$backup;After=$plan.after;Operation=$plan.operation} }
function Assert-Approval {
    $remaining = ($Expires - [datetimeoffset]::UtcNow).TotalSeconds
    if ($Approve -cne $id -or $remaining -le 0 -or $remaining -gt 600) { throw 'Wrong or expired plan' }
}
function Set-Launcher($text,$expected,$target) {
    $temp = "$launcher.$id.tmp"
    Assert-FileHash $launcher $expected
    $file = [IO.File]::Open($temp,'CreateNew','Write','None')
    try { $file.Write([Text.Encoding]::UTF8.GetBytes($text)) } finally { $file.Dispose() }
    Assert-FileHash $temp $target
    [IO.File]::Replace($temp,$launcher,"$launcher.$id.$expected.bak")
    Assert-FileHash $launcher $target
}
function Restore-Originals($archive) {
    $failed = @()
    if ($WakeController -and (Get-FileHash $launcher).Hash -ceq $newHash) {
        Assert-FileHash "$archive\launcher.original" $originalHash
        Set-Launcher ([IO.File]::ReadAllText("$archive\launcher.original")) $newHash $originalHash
    }
    foreach ($name in @($drain,$stop,$runner,$check,$idle,$manifest)) {
        if ($name -eq $idle -and !$refreshIdle) { continue }
        if ($RefreshMobilePins -and $name -in $drain,$stop) { continue }
        try {
            $original = "$archive\$name.original"
            if (!$Rollback -and !(Test-Path -LiteralPath $original)) { continue }
            if ($holds.Contains($name)) {
                Assert-FileHash $original $holds[$name]
                [IO.File]::Move($original,"$hevc\$name")
                Assert-FileHash "$hevc\$name" $holds[$name]
            } else {
                Assert-FileHash $original $before[$name]
                Assert-FileHash "$v19\$name" $after[$name]
                [IO.File]::Replace($original,"$v19\$name","$backup\$name.rejected")
                Assert-FileHash "$v19\$name" $before[$name]
            }
        } catch { $failed += $name }
    }
    if ($failed.Count) { Write-Record "Recovery required: $failed"; throw "Recovery required: $failed" }
    Assert-Sources
    Write-Record 'Rollback verified'
}
Assert-Approval
$locks = @()
$mutex = [Threading.Mutex]::new($false,'Local\MediaHEVCUnattendedController')
$held = $false
try {
    $held = $mutex.WaitOne(0)
    if (!$held) { throw 'HEVC coordinator busy' }
    foreach ($path in @("$root\v19-automatic-runner.lock",'D:\Docker\Compose\wud\State\Registry-Recovery\recovery.lock',
        "$root\manual-bridge\worker.lock","$root\coordinator.lock","$root\managed-update.lock")) {
        $locks += [IO.File]::Open($path,'Open','ReadWrite','None')
    }
    if ($Rollback) { Assert-Reversal }
    else { Assert-Sources }
    if (Get-ScheduledTask | Where-Object { $_.State -in 'Running','Queued' -and
        $_.TaskName -match 'HEVC|WUD.*(?:Coordinator|Recovery|Backup|Retention)' }) { throw 'Maintenance busy' }
    if (!(Test-ReviewedMobileHost (Get-ScheduledTask -TaskName 'AWAC-Mobile-Web' -TaskPath '\'))) { throw 'Mobile changed' }
    $null = New-Item -ItemType Directory -Path $backup -ErrorAction Stop
    $journal = "$backup\operation.log"
    function Write-Record($message) {
        Add-Content -LiteralPath $journal -Value "$([datetimeoffset]::UtcNow.ToString('o')) $id $message"
    }
    $plan | ConvertTo-Json -Depth 4 | Set-Content -LiteralPath "$backup\plan.json"
    if ($Rollback) {
        Assert-Approval
        Assert-Reversal
        Write-Record "Restoring $Rollback"
        Restore-Originals $source
        return "Verified reversal $id"
    }
    foreach ($name in $before.Keys) {
        [IO.File]::Copy("$v19\$name","$backup\$name")
        Assert-FileHash "$backup\$name" $before[$name]
        [IO.File]::WriteAllText("$backup\$name.new",$next[$name])
        Assert-FileHash "$backup\$name.new" $after[$name]
    }
    foreach ($name in $holds.Keys) {
        [IO.File]::Copy("$hevc\$name","$backup\$name")
        Assert-FileHash "$backup\$name" $holds[$name]
    }
    Assert-Approval
    Write-Record 'Backups verified'
    try {
        if ($WakeController) {
            [IO.File]::Copy($launcher,"$backup\launcher.original")
            Assert-FileHash "$backup\launcher.original" $originalHash
            Set-Launcher $updated $originalHash $newHash
        }
        foreach ($name in $before.Keys) {
            Assert-FileHash "$v19\$name" $before[$name]
            [IO.File]::Replace("$backup\$name.new","$v19\$name","$backup\$name.original")
            Assert-FileHash "$v19\$name" $after[$name]
            Write-Record "Replaced $name"
        }
        foreach ($name in $holds.Keys) {
            Assert-FileHash "$hevc\$name" $holds[$name]
            [IO.File]::Move("$hevc\$name","$backup\$name.original")
            Assert-FileHash "$backup\$name.original" $holds[$name]
            Write-Record "Archived $name"
        }
        & "$v19\$check" -ManagedLock $locks[-1] -ExpectedPolicySHA256 $policy
        foreach ($name in $before.Keys) { Assert-FileHash "$v19\$name" $after[$name] }
        foreach ($name in $holds.Keys) { if (Test-Path -LiteralPath "$hevc\$name") { throw 'New hold detected' } }
        Write-Record 'Verified locked readiness. No deployment requested.'
        "Verified $id"
    } catch {
        $failure = $_
        Restore-Originals $backup
        throw $failure
    }
} finally {
    foreach ($lock in $locks) { $lock.Dispose() }
    if ($held) { $mutex.ReleaseMutex() }
    $mutex.Dispose()
}
