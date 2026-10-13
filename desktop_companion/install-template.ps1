# Open Agency user-level companion installer. No admin rights or startup service.
$ErrorActionPreference = 'Stop'
if ([Environment]::OSVersion.Platform -ne 'Win32NT') { throw 'This installer requires Windows.' }
$installRoot = Join-Path $env:LOCALAPPDATA 'OpenAgency\Companion'
New-Item -ItemType Directory -Path $installRoot -Force | Out-Null
$payload = '__AGENCY_ARCHIVE__'
Add-Type -AssemblyName System.IO.Compression
$memory = [IO.MemoryStream]::new([Convert]::FromBase64String($payload))
$archive = [IO.Compression.ZipArchive]::new($memory)
try {
  foreach ($entry in $archive.Entries) {
    # Archive is generated from a fixed backend inventory; additionally fence writes.
    $destination = [IO.Path]::GetFullPath((Join-Path $installRoot $entry.FullName))
    $prefix = [IO.Path]::GetFullPath($installRoot).TrimEnd('\') + '\'
    if (-not $destination.StartsWith($prefix, [StringComparison]::OrdinalIgnoreCase)) { throw 'Invalid installer archive path.' }
    New-Item -ItemType Directory -Path (Split-Path -Parent $destination) -Force | Out-Null
    $source = $entry.Open()
    $target = [IO.File]::Create($destination)
    try { $source.CopyTo($target) } finally { $source.Dispose(); $target.Dispose() }
  }
} finally { $archive.Dispose(); $memory.Dispose() }
$python = Join-Path $installRoot '.venv-desktop\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python)) {
  & py -3 -m venv (Join-Path $installRoot '.venv-desktop')
  if ($LASTEXITCODE -ne 0) { throw 'Python 3 is required. Install Python and run this installer again.' }
}
& $python -m pip install -r (Join-Path $installRoot 'desktop_companion\requirements.txt')
if ($LASTEXITCODE -ne 0) { throw 'Companion dependency installation failed.' }
$launcher = Join-Path $installRoot 'desktop_companion\Start-Companion.cmd'
$protocol = 'HKCU:\Software\Classes\agency-connect'
New-Item -Path $protocol -Force | Out-Null
Set-Item -Path $protocol -Value 'URL:Open Agency companion'
New-ItemProperty -Path $protocol -Name 'URL Protocol' -Value '' -Force | Out-Null
New-Item -Path "$protocol\shell\open\command" -Force | Out-Null
# Ignore every URL argument: this handler only opens our fixed local launcher.
Set-Item -Path "$protocol\shell\open\command" -Value ('"' + $env:ComSpec + '" /d /c ""' + $launcher + '""')
Start-Process -WindowStyle Hidden -FilePath (Join-Path $installRoot '.venv-desktop\Scripts\pythonw.exe') -ArgumentList '-m','desktop_companion.app' -WorkingDirectory $installRoot
Write-Host 'Companion installed. Return to Agency and click Connect apps, then choose allowed windows in the companion.'
