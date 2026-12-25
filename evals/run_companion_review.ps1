param(
    [Parameter(Mandatory)][string]$Model,
    [Parameter(Mandatory)][string]$Clips,
    [Parameter(Mandatory)][string]$Wake,
    [ValidateSet("lunch", "dinner")][string]$First = "dinner",
    [ValidateRange(0, 2)][int]$LoseReceipts = 0,
    [switch]$BriefOutage,
    [switch]$StopOnly
)

$ErrorActionPreference = "Stop"
$root = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot "..")).Path
$clipsPath = (Resolve-Path -LiteralPath $Clips).Path
$wakePath = (Resolve-Path -LiteralPath $Wake).Path
$capture = Join-Path ([IO.Path]::GetTempPath()) ("companion-" + [guid]::NewGuid().ToString("N") + ".pcm")
$previous = $env:TRIAL_KEY
$test = @("--model", $Model, "--first", $First)
$flags = @()
if ($StopOnly) { $flags += "--stop-only" }
if ($LoseReceipts) { $flags += @("--lose-receipts", "$LoseReceipts") }
$clientFlags = $flags
if ($BriefOutage) {
    if ($LoseReceipts -ne 1) { throw "Use -LoseReceipts 1 to disconnect just after acceptance." }
    $clientFlags += "--brief-outage"
}
$container = $null
try {
    $env:TRIAL_KEY = [guid]::NewGuid().ToString("N")
    $container = docker run -d -p "127.0.0.1::8000" -e APP_ENV=test -e TRIAL_KEY -e AGENCY_INTERNAL_API_KEY= `
        -e PYTHONPATH=/app:/evals -e LOG_LEVEL=ERROR -e OTEL_SDK_DISABLED=true `
        -e MAIN_AGENT_TERMINAL_FIRST=true -e MAIN_AGENT_ROUTER_ENABLED=false -e HF_HUB_OFFLINE=1 `
        -v "${root}/app:/app/app:ro" -v "${root}/evals:/evals:ro" -v "${root}/docs:/app/docs:ro" `
        -v "${root}/.agency/voice-wake:/wake:ro" -e AGENCY_VOICE_WAKE_ASSETS_DIR=/wake `
        -v open-agency_local_speech_models:/speech:ro -e AGENCY_LOCAL_TRANSCRIPTION_MODEL_DIR=/speech/small.en `
        -e AGENCY_LOCAL_TRANSCRIPTION_RECHECK_DIR=/speech/large-v3-turbo `
        -e AGENCY_LOCAL_PIPER_MODEL=/speech/jarvis-medium/jarvis-medium.onnx `
        -e AGENCY_LOCAL_PIPER_EXECUTABLE=/opt/piper/bin/piper -e AGENCY_SPEECH_OUTPUT_PROVIDER=piper `
        -e AGENCY_RECORDED_TRANSCRIPTION_PROVIDER=faster-whisper open-agency-backend:latest `
        python -B -u /evals/companion_review.py @test @flags
    if ($LASTEXITCODE -ne 0 -or $container -notmatch '^[0-9a-f]{64}$') { throw "Fixture startup failed." }
    $port = (docker port $container 8000/tcp).Split(":")[-1]
    for ($i = 0; $i -lt 120; $i++) {
        $ready = docker logs $container 2>$null | Where-Object { $_ -match '^\{"ready"' } | Select-Object -First 1
        if ($ready -or (docker inspect $container --format '{{.State.Running}}') -ne "true") { break }
        Start-Sleep -Milliseconds 500
    }
    if (!$ready) { throw "Fixture failed to create a disposable chat." }
    $chat = ($ready | ConvertFrom-Json).ready
    $events = node "$PSScriptRoot/companion_review.cjs" $port $chat $First $clipsPath $wakePath $capture @clientFlags |
        ForEach-Object { Write-Host $_; $_ | ConvertFrom-Json }
    if ($LASTEXITCODE -ne 0) { throw "Companion trial failed." }
    $verified = docker logs $container 2>$null | Where-Object { $_ -match '^\{"verified"' }
    if (!$verified) { throw "Workflow evidence missing." }
    $verified
    docker logs $container 2>$null | Where-Object { $_ -match '^\{".*_prompt_tokens"' } |
        ForEach-Object { $_ | ConvertFrom-Json | Select-Object model, started_ms, generation_ms, voice_preload_wait_ms,
            provider_load_ms, provider_prompt_eval_ms, provider_eval_ms, completion_tokens,
            other_prompt_tokens, correction_prompt_tokens, worker_prompt_tokens, report_prompt_tokens | ConvertTo-Json -Compress }
    if ($LoseReceipts) {
        $loss = docker logs $container 2>$null | Where-Object { $_ -match '^\{"(dropped|recovered)"' }
        if (@($loss | Where-Object { $_ -match '^\{"dropped"' }).Count -ne $LoseReceipts -or
            @($loss | Where-Object { $_ -match '^\{"recovered"' }).Count -ne 1) { throw "Retry evidence missing." }
        $loss
    }
    $audio = @{ rate = ($events | Where-Object { $_.rate }).rate
                pcm = [Convert]::ToBase64String([IO.File]::ReadAllBytes($capture)) }
    if ($LoseReceipts) {
        $audio.fresh = @{ rate = ($events | Where-Object { $_.freshRate }).freshRate
                          pcm = [Convert]::ToBase64String([IO.File]::ReadAllBytes("$capture.fresh")) }
    }
    $audio | ConvertTo-Json -Compress | docker exec -i $container python -B /evals/companion_review.py @test @flags --check-audio
    if ($LASTEXITCODE -ne 0) { throw "Review the decoded audio." }
} catch {
    if ($container -match '^[0-9a-f]{64}$') { docker logs --tail 10 $container }
    throw
} finally {
    $env:TRIAL_KEY = $previous
    if ($container -match '^[0-9a-f]{64}$') { docker rm -f $container | Out-Null }
    if (Test-Path -LiteralPath $capture) { Remove-Item -LiteralPath $capture }
    if (Test-Path -LiteralPath "$capture.fresh") { Remove-Item -LiteralPath "$capture.fresh" }
}
