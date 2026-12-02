<#
Run a routerlab v7 config against the Modal-hosted Qwen2.5-Coder-7B worker
(laya_td_mbpp_pilot/modal_qwen.py). The endpoint and its DPAPI-protected key
are read from the pilot's .research/modal_qwen_connection.json, placed in
WORKER_BASE_URL / WORKER_API_KEY for this process only, and never printed.

With -Shards N (N > 1) the manifest is split round-robin into N shards
(scripts/shards.py), N routerlab processes run in parallel (each limited to
-ThreadsPerShard CPU threads), and the shard runs are merged into
runs/<run_name>/<RunId>. The Modal app must allow N containers
(max_containers) for this to be N times faster; each container still serves
one request at a time, so per-request generation is unchanged.

Examples (from the routerlab directory):
  .\scripts\run_v7_modal.ps1 -Limit 1 -FastCheck -RunId smoke
  .\scripts\run_v7_modal.ps1 -Manifest manifests\mbpp_plus_v7_dev100_s42.json -RunId dev100 -Shards 3
  .\scripts\run_v7_modal.ps1 -Manifest manifests\mbpp_plus_v7_dev100_s42.json -RunId dev100 -Shards 3 -Resume
#>
param(
    [string]$Config = 'configs\mbpp_e3_laya_modal_qwen25_coder_7b_v7.yaml',
    [string]$Manifest,
    [int]$Limit = 0,
    [string]$RunId,
    [int]$Shards = 1,
    [int]$ThreadsPerShard = 4,
    [switch]$FastCheck,
    [switch]$FailFast,
    [switch]$Resume,
    [string]$Python = (Join-Path $env:USERPROFILE '.venvs\kltn-v7\Scripts\python.exe'),
    [string]$HfHome = (Join-Path $env:USERPROFILE 'kltn-hf'),
    [string]$ConnectionFile
)

$ErrorActionPreference = 'Stop'
$routerlab = Split-Path -Parent $PSScriptRoot
if ($Shards -gt 1 -and (-not $Manifest -or -not $RunId)) {
    throw '-Shards needs -Manifest and -RunId.'
}
if (-not $ConnectionFile) {
    # kltn-hf is a junction to <KLTN>\laya_td_mbpp_pilot\.research\huggingface
    $hfTarget = (Get-Item -LiteralPath $HfHome).Target | Select-Object -First 1
    $ConnectionFile = Join-Path (Split-Path -Parent $hfTarget) 'modal_qwen_connection.json'
}
if (-not (Test-Path -LiteralPath $ConnectionFile)) {
    throw "Modal connection file not found: $ConnectionFile"
}
if (-not (Test-Path -LiteralPath $Python)) {
    throw "Python not found: $Python"
}

$connection = Get-Content -LiteralPath $ConnectionFile -Raw | ConvertFrom-Json
$secure = ConvertTo-SecureString $connection.protected_key
$apiKey = [pscredential]::new('modal-qwen', $secure).GetNetworkCredential().Password
$baseUrl = $connection.base_url.TrimEnd('/')
if (([uri]$baseUrl).Scheme -ne 'https') { throw 'The Modal endpoint must use HTTPS.' }

function Wait-Worker([string]$Url, [string]$Key) {
    Add-Type -AssemblyName System.Net.Http
    $client = [System.Net.Http.HttpClient]::new()
    $client.DefaultRequestHeaders.Authorization = [System.Net.Http.Headers.AuthenticationHeaderValue]::new('Bearer', $Key)
    $client.Timeout = [TimeSpan]::FromSeconds(165)
    $clock = [System.Diagnostics.Stopwatch]::StartNew()
    Write-Host 'Waiting for the Modal Qwen worker (a cold GPU start can take several minutes)...'
    try {
        while ($clock.Elapsed -lt [TimeSpan]::FromMinutes(15)) {
            try {
                $response = $client.GetAsync("$Url/models").GetAwaiter().GetResult()
                if ($response.IsSuccessStatusCode) {
                    Write-Host ("Worker ready after {0:N0}s." -f $clock.Elapsed.TotalSeconds)
                    return
                }
                if ([int]$response.StatusCode -in 401, 403) { throw 'Modal rejected the stored key (401/403).' }
            } catch [System.Net.Http.HttpRequestException] {
            } catch [System.Threading.Tasks.TaskCanceledException] {
            }
            Start-Sleep -Seconds 10
        }
        throw 'Modal worker did not become ready within 15 minutes.'
    } finally {
        $client.Dispose()
    }
}

function Get-RunArguments([string]$ManifestPath, [string]$Id) {
    $arguments = @('-m', 'routerlab', 'run', '--config', $Config)
    if ($ManifestPath) { $arguments += @('--manifest', $ManifestPath) }
    if ($Limit -gt 0) { $arguments += @('--limit', "$Limit") }
    if ($Id) { $arguments += @('--run-id', $Id) }
    if ($FastCheck) { $arguments += '--fast-check' }
    if ($FailFast) { $arguments += '--fail-fast' }
    if ($Resume) { $arguments += '--resume' }
    return , $arguments
}

$names = 'WORKER_BASE_URL', 'WORKER_API_KEY', 'PYTHONPATH', 'HF_HOME', 'HF_HUB_CACHE', 'HF_HUB_OFFLINE',
    'PYTHONIOENCODING', 'OMP_NUM_THREADS', 'MKL_NUM_THREADS'
$saved = @{}
foreach ($name in $names) { $saved[$name] = [Environment]::GetEnvironmentVariable($name, 'Process') }
Push-Location -LiteralPath $routerlab
$code = 1
try {
    $env:WORKER_BASE_URL = $baseUrl
    $env:WORKER_API_KEY = $apiKey
    $env:PYTHONPATH = Join-Path $routerlab 'src'
    $env:HF_HOME = $HfHome
    $env:HF_HUB_CACHE = Join-Path $HfHome 'hub'
    $env:HF_HUB_OFFLINE = '1'
    $env:PYTHONIOENCODING = 'utf-8'
    Wait-Worker $baseUrl $apiKey

    if ($Shards -le 1) {
        & $Python @(Get-RunArguments $Manifest $RunId)
        $code = $LASTEXITCODE
    } else {
        $env:OMP_NUM_THREADS = "$ThreadsPerShard"
        $env:MKL_NUM_THREADS = "$ThreadsPerShard"
        $runName = (& $Python -c "import sys; from routerlab.config import load_config; print(load_config(sys.argv[1]).run_name)" $Config).Trim()
        $shardDir = Join-Path 'runs' (Join-Path '_shards' "$runName-$RunId")
        $logDir = Join-Path $shardDir 'logs'
        New-Item -ItemType Directory -Force -Path $logDir | Out-Null
        $shardManifests = & $Python scripts\shards.py split --manifest $Manifest --shards $Shards --out-dir $shardDir
        if ($LASTEXITCODE -ne 0) { throw 'Could not split the manifest.' }
        $processes = @()
        $shardRuns = @()
        for ($index = 1; $index -le $Shards; $index++) {
            $id = "$RunId-shard${index}of$Shards"
            $shardRuns += Join-Path 'runs' (Join-Path $runName $id)
            $arguments = Get-RunArguments $shardManifests[$index - 1].Trim() $id
            $processes += Start-Process -FilePath $Python -ArgumentList $arguments -NoNewWindow -PassThru `
                -RedirectStandardOutput (Join-Path $logDir "shard$index.out.log") `
                -RedirectStandardError (Join-Path $logDir "shard$index.err.log")
            Write-Host "Started shard $index/$Shards (pid $($processes[-1].Id)); log: $logDir\shard$index.*.log"
            Start-Sleep -Seconds 20  # stagger Laya loading to limit the RAM peak
        }
        $processes | Wait-Process
        $failed = @($processes | Where-Object { $_.ExitCode -ne 0 })
        foreach ($process in $failed) { Write-Warning "A shard (pid $($process.Id)) exited with code $($process.ExitCode); see $logDir" }
        $merged = Join-Path 'runs' (Join-Path $runName $RunId)
        & $Python scripts\shards.py merge --manifest $Manifest --out $merged --overwrite @shardRuns
        $code = $LASTEXITCODE
        if ($failed.Count -gt 0 -and $code -eq 0) { $code = 2 }
        Write-Host "Merged run: $merged (re-run with -Resume to finish missing tasks)"
    }
} finally {
    Pop-Location
    foreach ($name in $saved.Keys) {
        [Environment]::SetEnvironmentVariable($name, $saved[$name], 'Process')
    }
}
exit $code
