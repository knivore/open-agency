# Windows launcher write-access preflight. Dot-source to test without running it.
[CmdletBinding()]
param([string]$RepositoryPath, [string]$GitBashPath, [switch]$NonInteractive)

function Test-AgencyWriteAccess {
    param([string]$Root, [string]$Bash)
    $probe = Join-Path $Root ('.agency-write-probe-' + [guid]::NewGuid().ToString('N'))
    $success = $true
    try {
        [IO.File]::WriteAllText($probe, 'Agency write check')
        # Test the actual Git Bash processes, not just PowerShell's permissions.
        $env:AGENCY_WRITE_PROBE = $probe.Replace('\', '/')
        & $Bash --noprofile --norc -c 'printf probe > "$AGENCY_WRITE_PROBE.bash"; a=$?; mkdir "$AGENCY_WRITE_PROBE.dir"; b=$?; cp "$AGENCY_WRITE_PROBE" "$AGENCY_WRITE_PROBE.copy"; c=$?; mv "$AGENCY_WRITE_PROBE.copy" "$AGENCY_WRITE_PROBE.moved"; d=$?; sed -i "s/Agency/agency/" "$AGENCY_WRITE_PROBE.moved"; e=$?; test "$a$b$c$d$e" = 00000' 2>$null
        $success = $LASTEXITCODE -eq 0
    } catch { $success = $false }
    finally {
        Remove-Item Env:AGENCY_WRITE_PROBE -ErrorAction SilentlyContinue
        foreach ($suffix in @('', '.bash', '.dir', '.copy', '.moved')) {
            # Only this invocation's unique probe paths; no recursive cleanup.
            Remove-Item -LiteralPath ($probe + $suffix) -Force -ErrorAction SilentlyContinue
        }
    }
    return $success
}

function Get-AgencyBlockedTools {
    param([string]$Root, [string[]]$Candidates, [object[]]$Events)
    $rootPrefix = [IO.Path]::GetFullPath($Root).TrimEnd('\') + '\'
    foreach ($eventRecord in $Events) {
        try {
            [xml]$xml = $eventRecord.ToXml()
            $fields = @{}
            foreach ($field in $xml.Event.EventData.Data) { $fields[$field.Name] = $field.InnerText }
            $target = [Environment]::ExpandEnvironmentVariables([string]$fields['Path'])
            if (-not ($target.TrimEnd('\') -ieq $rootPrefix.TrimEnd('\') -or
                $target.StartsWith($rootPrefix, [StringComparison]::OrdinalIgnoreCase))) { continue }
            $process = [string]$fields['Process Name']
            foreach ($candidate in $Candidates) {
                # Defender may report NT device paths instead of drive letters.
                $deviceSuffix = $candidate.Substring(2)
                if ($process -ieq $candidate -or
                    ($process -match '^\\Device\\HarddiskVolume\d+\\' -and
                     $process.Substring($process.IndexOf('\', 8) + 1) -ieq $deviceSuffix.TrimStart('\'))) {
                    $candidate
                }
            }
        } catch { continue }
    }
}

function Invoke-AgencyDefenderRepair {
    param([string[]]$Applications)
    # Encode literal paths, never interpolate log text into executable commands.
    $literals = @($Applications | ForEach-Object { "'" + $_.Replace("'", "''") + "'" }) -join ','
    $command = "try { Add-MpPreference -ControlledFolderAccessAllowedApplications @($literals) -ErrorAction Stop; exit 0 } catch { exit 1 }"
    $encoded = [Convert]::ToBase64String([Text.Encoding]::Unicode.GetBytes($command))
    try {
        $process = Start-Process -FilePath "$env:SystemRoot\System32\WindowsPowerShell\v1.0\powershell.exe" `
            -ArgumentList @('-NoProfile', '-EncodedCommand', $encoded) -Verb RunAs -WindowStyle Hidden -Wait -PassThru -ErrorAction Stop
        return $process.ExitCode -eq 0
    } catch { return $false }
}

function Invoke-AgencyWritePreflight {
    param([string]$Root, [string]$Bash, [bool]$Unattended)
    $Root = [IO.Path]::GetFullPath($Root)
    $gitRoot = Split-Path (Split-Path $Bash)
    if ((Split-Path $gitRoot -Leaf) -eq 'usr') { $gitRoot = Split-Path $gitRoot }
    $candidates = @(
        "$gitRoot\bin\bash.exe", "$gitRoot\usr\bin\bash.exe",
        "$gitRoot\usr\bin\mkdir.exe", "$gitRoot\usr\bin\cp.exe",
        "$gitRoot\usr\bin\mv.exe", "$gitRoot\usr\bin\sed.exe",
        "$gitRoot\mingw64\bin\git.exe",
        "$env:SystemRoot\System32\WindowsPowerShell\v1.0\powershell.exe"
    )
    foreach ($name in @('python.exe', 'python3.exe', 'node.exe')) {
        $tool = Get-Command $name -ErrorAction SilentlyContinue
        if ($tool) { $candidates += $tool.Source }
    }
    $candidates = @($candidates | Where-Object { Test-Path -LiteralPath $_ -PathType Leaf } | Sort-Object -Unique)
    $repairedAny = $false
    for ($attempt = 0; $attempt -lt 3; $attempt++) {
        if (Test-AgencyWriteAccess -Root $Root -Bash $Bash) { if ($repairedAny) { return 10 }; return 0 }
        Write-Host "Agency cannot write to $Root"
        $blocked = @()
        # Defender publishes block events asynchronously after the failed write.
        for ($logAttempt = 0; $logAttempt -lt 3; $logAttempt++) {
            $events = @(Get-WinEvent -FilterHashtable @{
                LogName='Microsoft-Windows-Windows Defender/Operational'; Id=1123
                StartTime=(Get-Date).AddMinutes(-10)
            } -MaxEvents 100 -ErrorAction SilentlyContinue)
            $blocked = @(Get-AgencyBlockedTools -Root $Root -Candidates $candidates -Events $events | Sort-Object -Unique)
            if ($blocked.Count -or $logAttempt -eq 2) { break }
            Start-Sleep -Milliseconds 750
        }
        if (-not $blocked.Count) {
            Write-Host 'No matching Defender block was found. Check folder permissions and Windows Security Protection history. No security settings were changed.'
            return 1
        }
        Write-Host 'Controlled Folder Access blocked these Agency launcher tools:'
        $blocked | ForEach-Object { Write-Host "  $_" }
        Write-Host 'Allowing them grants write access to protected folders, not only this repository. Defender remains enabled.'
        Write-Host 'Manual fix: Windows Security > Virus & threat protection > Manage ransomware protection > Allow an app through Controlled folder access.'
        if ($Unattended) { Write-Host 'Run setup interactively to approve a repair, then retry.'; return 1 }
        $answer = Read-Host 'Allow only the listed tools? Windows will request administrator approval [y/N]'
        if ($answer -notin @('y', 'yes')) { Write-Host 'No changes made. Setup stopped.'; return 1 }
        if (-not (Invoke-AgencyDefenderRepair -Applications $blocked)) {
            Write-Host 'Repair was cancelled or denied. Company policy may require IT assistance. Setup stopped.'
            return 1
        }
        $repairedAny = $true
        Write-Host 'Rechecking write access with fresh launcher processes...'
    }
    Write-Host 'Write access is still blocked. Review Protection history or contact your administrator.'
    return 1
}

if ($MyInvocation.InvocationName -ne '.') {
    if (-not $RepositoryPath -or -not $GitBashPath) { throw 'RepositoryPath and GitBashPath are required.' }
    exit (Invoke-AgencyWritePreflight -Root $RepositoryPath -Bash $GitBashPath -Unattended ($NonInteractive -or $env:AGENCY_NO_PAUSE_ON_ERROR -eq 'true'))
}
