# Restore the optional private connection after a Compose backend recreation.
$ErrorActionPreference = 'Stop'
$liveRoot = Join-Path $env:LOCALAPPDATA 'OpenAgency\live-omni'
$profiles = Get-Content -Raw -Encoding UTF8 -LiteralPath (Join-Path $PSScriptRoot 'profiles.json') | ConvertFrom-Json
if (-not (Test-Path -LiteralPath (Join-Path $liveRoot $profiles.reference_audio) -PathType Leaf)) {
    throw 'Live camera reference audio is missing.'
}
foreach ($entry in $profiles.agents.PSObject.Properties) {
    $model = $entry.Value.directory
    if (-not (Get-ChildItem -LiteralPath (Join-Path $liveRoot $model) -Filter "*.safetensors" -File)) {
        throw "Missing local checkpoint for $model in $liveRoot"
    }
}
docker volume inspect agency-live-runtime --format '{{.Name}}'
if ($LASTEXITCODE -ne 0) { throw 'Local live runtime volume is missing.' }
$networks = docker network list --format '{{.Name}}'
if ($LASTEXITCODE -ne 0) { throw 'Docker Desktop is unavailable.' }
if ($networks -notcontains 'agency-live-private') {
    docker network create --internal agency-live-private
    if ($LASTEXITCODE -ne 0) { throw 'Could not create the private network.' }
}
$internal = docker network inspect agency-live-private --format '{{.Internal}}'
if ($internal -ne 'true') { throw 'Live worker requires an internal network.' }
$attached = docker network inspect agency-live-private --format '{{range .Containers}}{{println .Name}}{{end}}'
if ($attached -notcontains 'open-agency-backend') {
    docker network connect agency-live-private open-agency-backend
    if ($LASTEXITCODE -ne 0) { throw 'Start the Agency backend first.' }
}
$containers = docker container list --all --format '{{.Names}}'
if ($containers -notcontains 'agency-live-omni') {
    docker run -d --restart unless-stopped --gpus all --name agency-live-omni --network agency-live-private --cap-drop ALL --security-opt no-new-privileges `
        -v agency-live-runtime:/runtime:ro -v "${liveRoot}:/models:ro" -v "${PSScriptRoot}:/worker:ro" `
        -e HF_HUB_OFFLINE=1 -e OMP_NUM_THREADS=3 -e HF_HOME=/tmp/hf -e NUMBA_CACHE_DIR=/tmp/numba -e PYTHONDONTWRITEBYTECODE=1 `
        -w /worker python:3.12-slim /runtime/venv/bin/python -u worker.py
} elseif ($attached -notcontains 'agency-live-omni') {
    docker start agency-live-omni
}
if ($LASTEXITCODE -ne 0) { throw 'Could not start the live worker.' }
docker inspect agency-live-omni --format '{{.State.Status}}'
