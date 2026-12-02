<#
Run a routerlab v7 config against the Modal-hosted Qwen2.5-Coder-7B worker
(laya_td_mbpp_pilot/modal_qwen.py). The endpoint and its DPAPI-protected key
are read from the pilot's .research/modal_qwen_connection.json, placed in
WORKER_BASE_URL / WORKER_API_KEY for this process only, and never printed.

Examples (from the routerlab directory):
  .\scripts\run_v7_modal.ps1 -Limit 1 -FastCheck -RunId smoke
  .\scripts\run_v7_modal.ps1 -Manifest manifests\mbpp_plus_v7_dev20_s42.json -RunId dev20
  .\scripts\run_v7_modal.ps1 -Manifest manifests\mbpp_plus_v7_dev20_s42.json -RunId dev20 -Resume
#>
param(
    [string]$Config = 'configs\mbpp_e3_laya_modal_qwen25_coder_7b_v7.yaml',
    [string]$Manifest,
    [int]$Limit = 0,
    [string]$RunId,
    [switch]$FastCheck,
    [switch]$FailFast,
    [switch]$Resume,
    [string]$Python = (Join-Path $env:USERPROFILE '.venvs\kltn-v7\Scripts\python.exe'),
    [string]$HfHome = (Join-Path $env:USERPROFILE 'kltn-hf'),
    [string]$ConnectionFile
)

$ErrorActionPreference = 'Stop'
$routerlab = Split-Path -Parent $PSScriptRoot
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

$saved = @{}
foreach ($name in 'WORKER_BASE_URL', 'WORKER_API_KEY', 'PYTHONPATH', 'HF_HOME', 'HF_HUB_CACHE', 'HF_HUB_OFFLINE', 'PYTHONIOENCODING') {
    $saved[$name] = [Environment]::GetEnvironmentVariable($name, 'Process')
}
Push-Location -LiteralPath $routerlab
try {
    $env:WORKER_BASE_URL = $baseUrl
    $env:WORKER_API_KEY = $apiKey
    $env:PYTHONPATH = Join-Path $routerlab 'src'
    $env:HF_HOME = $HfHome
    $env:HF_HUB_CACHE = Join-Path $HfHome 'hub'
    $env:HF_HUB_OFFLINE = '1'
    $env:PYTHONIOENCODING = 'utf-8'
    Wait-Worker $baseUrl $apiKey

    $arguments = @('-m', 'routerlab', 'run', '--config', $Config)
    if ($Manifest) { $arguments += @('--manifest', $Manifest) }
    if ($Limit -gt 0) { $arguments += @('--limit', "$Limit") }
    if ($RunId) { $arguments += @('--run-id', $RunId) }
    if ($FastCheck) { $arguments += '--fast-check' }
    if ($FailFast) { $arguments += '--fail-fast' }
    if ($Resume) { $arguments += '--resume' }
    & $Python @arguments
    $code = $LASTEXITCODE
} finally {
    Pop-Location
    foreach ($name in $saved.Keys) {
        [Environment]::SetEnvironmentVariable($name, $saved[$name], 'Process')
    }
}
exit $code
