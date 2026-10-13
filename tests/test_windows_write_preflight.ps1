# No external test framework and no real security-policy mutations.
$ErrorActionPreference = 'Stop'
. "$PSScriptRoot/../scripts/launcher/windows-write-preflight.ps1"
function Assert-True($Condition, $Message) { if (-not $Condition) { throw $Message } }
function New-BlockEvent($Target, $Process) {
    $item = [pscustomobject]@{ Target=$Target; Process=$Process }
    $item | Add-Member ScriptMethod ToXml {
        '<Event><EventData><Data Name="Path">' + [Security.SecurityElement]::Escape($this.Target) + '</Data><Data Name="Process Name">' + [Security.SecurityElement]::Escape($this.Process) + '</Data></EventData></Event>'
    }
    return $item
}
$root = 'C:\Agency'
$script:testTool = 'C:\Program Files\Git\usr\bin\bash.exe'
$events = @(
    (New-BlockEvent 'C:\Agency\certs' $script:testTool),
    (New-BlockEvent 'C:\Agency-other\certs' $script:testTool),
    (New-BlockEvent 'C:\Agency\certs' 'C:\untrusted.exe'),
    (New-BlockEvent 'C:\Agency\certs' '\Device\HarddiskVolume3\Program Files\Git\usr\bin\bash.exe')
)
$matches = @(Get-AgencyBlockedTools $root @($script:testTool) $events)
Assert-True ($matches.Count -eq 2) 'Only known tools blocked within the repository should match, including NT paths.'

# Exercise orchestration using mocks, without elevation or Defender changes.
$script:repaired = $false
$script:probeCount = 0
function Test-AgencyWriteAccess { param($Root,$Bash); $script:probeCount++; return $script:repaired }
function Get-WinEvent { param($FilterHashtable,$MaxEvents,$ErrorAction); return @() }
function Get-AgencyBlockedTools { param($Root,$Candidates,$Events); return @($script:testTool) }
function Read-Host { param($Prompt); return 'yes' }
function Invoke-AgencyDefenderRepair { param($Applications); $script:repaired = $true; return $true }
$result = Invoke-AgencyWritePreflight $root $script:testTool $true
Assert-True ($result -eq 1 -and -not $script:repaired) 'Unattended setup must not change security settings.'
$script:probeCount = 0
$result = Invoke-AgencyWritePreflight $root $script:testTool $false
Assert-True ($result -eq 10 -and $script:probeCount -eq 2) 'Successful repair must retry the actual write probe.'
$script:repaired = $false
function Read-Host { param($Prompt); return 'no' }
$result = Invoke-AgencyWritePreflight $root $script:testTool $false
Assert-True ($result -eq 1 -and -not $script:repaired) 'Declining must stop setup without changes.'
function Read-Host { param($Prompt); return 'yes' }
function Invoke-AgencyDefenderRepair { param($Applications); return $false }
$result = Invoke-AgencyWritePreflight $root $script:testTool $false
Assert-True ($result -eq 1) 'UAC denial or managed policy failure must stop setup.'
function Get-AgencyBlockedTools { param($Root,$Candidates,$Events); return @() }
$result = Invoke-AgencyWritePreflight $root $script:testTool $false
Assert-True ($result -eq 1) 'Ordinary permission failures must not trigger elevation.'
$script:repaired = $true
$result = Invoke-AgencyWritePreflight $root $script:testTool $true
Assert-True ($result -eq 0) 'Writable repositories must proceed without prompting or elevation.'
Write-Host 'All Windows write preflight tests passed.'
