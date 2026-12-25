param(
    [Parameter(Mandatory)][string]$Recording,
    [Parameter(Mandatory)][string]$Model,
    [ValidateSet("confirmed", "partial", "conflict")][string]$Case = "confirmed",
    [switch]$Live,
    [switch]$Linked
)

$ErrorActionPreference = "Stop"
$root = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot "..")).Path
$clip = (Get-Item -LiteralPath $Recording -ErrorAction Stop)
if ($clip.PSIsContainer -or $clip.Extension -ne ".wav") { throw "Supply one recorded WAV." }
$network = "agency-notice-" + [guid]::NewGuid().ToString("N")
$previous = $env:BROWSER_RUNTIME_SIGNING_SECRET
$browser = $null
$origin = "BROWSER_LOCAL_ALLOWED_ORIGINS=http://notice:8020"
$created = docker network create $network
if ($LASTEXITCODE -ne 0) { throw "Could not create the disposable test network." }
try {
    $env:BROWSER_RUNTIME_SIGNING_SECRET = [guid]::NewGuid().ToString("N") + [guid]::NewGuid().ToString("N")
    $browser = docker run --rm -d --network $network --network-alias reader --shm-size 512m `
        -e APP_ENV=development -e BROWSER_PROVIDER=patchright -e $origin -e BROWSER_RUNTIME_SIGNING_SECRET `
        open-agency-browser-runtime:latest
    if ($LASTEXITCODE -ne 0) { throw "Could not start the disposable browser." }
    $trial = @("--model", $Model, "--case", $Case)
    if ($Live) { $trial += "--live" }
    if ($Linked) { $trial += "--linked" }
    docker run --rm --network $network --network-alias notice -e APP_ENV=test -e PYTHONPATH=/app:/ `
        -e $origin -e BROWSER_RUNTIME_SIGNING_SECRET -e BROWSER_RUNTIME_URL=http://reader:8010 `
        -e MAIN_AGENT_TERMINAL_FIRST=true -e MAIN_AGENT_ROUTER_ENABLED=false -e OTEL_SDK_DISABLED=true `
        -e AGENCY_LOCAL_TRANSCRIPTION_MODEL_DIR=/speech/small.en -e HF_HUB_OFFLINE=1 `
        -e AGENCY_LOCAL_PIPER_MODEL=/speech/jarvis-medium/jarvis-medium.onnx `
        -e AGENCY_LOCAL_PIPER_EXECUTABLE=/opt/piper/bin/piper -e AGENCY_SPEECH_OUTPUT_PROVIDER=piper `
        -e AGENCY_RECORDED_TRANSCRIPTION_PROVIDER=faster-whisper -v open-agency_local_speech_models:/speech:ro `
        -v "${root}/app:/app/app:ro" -v "${root}/evals:/evals:ro" -v "${root}/docs:/app/docs:ro" `
        -v "$($clip.FullName):/input.wav:ro" open-agency-backend:latest `
        python -B -u /evals/voice_notices.py @trial /input.wav
    if ($LASTEXITCODE -ne 0) { throw "Check the recorded trial result before accepting the reply." }
}
finally {
    $env:BROWSER_RUNTIME_SIGNING_SECRET = $previous
    if ($browser -match "^[0-9a-f]{64}$") { docker stop --time 5 $browser | Out-Null }
    docker network rm $created | Out-Null
}
