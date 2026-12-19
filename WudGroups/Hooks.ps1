function Add-WindowHooks($source) {
    $before = @'
 if ($Container -eq 'open-webui' -and !(Test-Path "$PSScriptRoot\media-kuma.json")) {
    Copy-Item (Join-Path $root 'kuma-verification-policy.json') "$PSScriptRoot\media-kuma.json"
 }
 function Set-Window([int]$id) {
    $answer = & 'C:\Program Files\AWAC\.venv\Scripts\python.exe' -I -B "$PSScriptRoot\Window.py" $Container $id
    if ($LASTEXITCODE) {throw 'Kuma maintenance operation failed'}
    if (!$id -and $answer -notmatch '^[1-9][0-9]*$') {throw 'Missing maintenance ID'}
    return [int]$answer
 }
 $window = Set-Window 0
'@
    $anchor = 'Reserve-ManagedAttempt $Container $CandidateImage $new.Id $approvalHash (Join-Path $dir ''receipt.json'')'
    $source = Replace-Exact $source $anchor ($before+[char]10+$anchor) 1
    $source = Replace-Exact $source 'Send-ManagedKumaPush $Container;Wait-ManagedKuma $Container $candidateBaseline' '$window=Set-Window $window;$candidateBaseline=@(Get-ManagedKumaRows $Container);Send-ManagedKumaPush $Container;Wait-ManagedKuma $Container $candidateBaseline' 1
    $source = Replace-Exact $source '$rollbackBaseline=@(Get-ManagedKumaRows $Container)' 'if($window){$window=Set-Window $window};$rollbackBaseline=@(Get-ManagedKumaRows $Container)' 1
    return Replace-Exact $source '}finally{$lock.Dispose()}' '}finally{try{if(Get-Variable window -Scope Script -ValueOnly -ErrorAction SilentlyContinue){$null=Set-Window $window}}finally{$lock.Dispose()}}' 1
}
