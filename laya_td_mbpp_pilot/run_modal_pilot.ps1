param(
    [ValidateSet('doctor', 'smoke', 'run', 'evaluate')]
    [string]$Action = 'doctor',
    [ValidateRange(1, 20)]
    [int]$Limit = 1,
    [string]$RunDir
)

$ErrorActionPreference = 'Stop'
if ($Action -eq 'evaluate' -and -not $RunDir) {
    throw 'Pass -RunDir with the directory from the completed run.'
}

function Wait-ModalQwen([string]$BaseUrl, [string]$ApiKey) {
    Add-Type -AssemblyName System.Net.Http
    $modelUri = [uri]($BaseUrl.TrimEnd('/') + '/models')
    if ($modelUri.Scheme -ne 'https') {
        throw 'The Modal endpoint must use HTTPS.'
    }

    $handler = [System.Net.Http.HttpClientHandler]::new()
    $handler.AllowAutoRedirect = $false
    $client = [System.Net.Http.HttpClient]::new($handler)
    $client.DefaultRequestHeaders.Authorization = [System.Net.Http.Headers.AuthenticationHeaderValue]::new('Bearer', $ApiKey)
    $client.Timeout = [TimeSpan]::FromSeconds(165)
    $deadline = [TimeSpan]::FromMinutes(15)
    $clock = [System.Diagnostics.Stopwatch]::StartNew()
    $requestUri = $modelUri
    Write-Host 'Checking Modal Qwen readiness (up to 15 minutes if the GPU starts cold)...'
    try {
        while ($clock.Elapsed -lt $deadline) {
            $timeLeft = $deadline - $clock.Elapsed
            $cancellation = [System.Threading.CancellationTokenSource]::new($timeLeft)
            $response = $null
            try {
                $response = $client.GetAsync($requestUri, $cancellation.Token).GetAwaiter().GetResult()
            } catch {
                Write-Host 'The readiness request did not complete. Rechecking Modal...'
            } finally {
                $cancellation.Dispose()
            }

            if ($response) {
                try {
                    $status = [int]$response.StatusCode
                    if ($status -eq 200) {
                        return
                    }
                    if ($status -eq 303) {
                        $location = $response.Headers.Location
                        if (-not $location) { throw 'Modal returned HTTP 303 without a polling URL.' }
                        $nextUri = [uri]::new($requestUri, $location)
                        if ($nextUri.Scheme -ne $modelUri.Scheme -or $nextUri.Authority -ne $modelUri.Authority) {
                            throw 'Modal returned a polling URL outside the configured origin.'
                        }
                        $requestUri = $nextUri
                        Write-Host 'Modal is still starting Qwen. Following its readiness URL...'
                        continue
                    }
                    if ($status -notin @(408, 429, 502, 503, 504)) {
                        throw "Modal readiness check failed (HTTP $status). Check the endpoint and Proxy Token."
                    }
                    Write-Host "Modal is temporarily unavailable (HTTP $status). Rechecking..."
                } finally {
                    $response.Dispose()
                }
            }

            if ($clock.Elapsed -lt $deadline) { Start-Sleep -Seconds 3 }
        }
        throw 'Qwen did not become ready within 15 minutes. Check: modal app logs slm-qwen-pilot --tail 50'
    } finally {
        $client.Dispose()
    }
}

$savedPath = $env:Path
$savedPythonPath = $env:PYTHONPATH
$savedBaseUrl = $env:WORKER_BASE_URL
$savedApiKey = $env:WORKER_API_KEY
$savedModelCache = $env:HF_HOME
$savedModelOffline = $env:HF_HUB_OFFLINE
$savedUtf8 = $env:PYTHONUTF8

Push-Location -LiteralPath $PSScriptRoot
try {
    if (-not (Get-Command docker.exe -ErrorAction SilentlyContinue)) {
        $dockerBin = Join-Path $env:USERPROFILE 'AppData\Local\Programs\DockerDesktop\resources\bin'
        if (Test-Path -LiteralPath (Join-Path $dockerBin 'docker.exe')) {
            $env:Path = "$dockerBin;$env:Path"
        }
    }
    $env:PYTHONPATH = Join-Path $PSScriptRoot 'src'
    $env:HF_HOME = Join-Path $PSScriptRoot '.research\huggingface'
    $env:HF_HUB_OFFLINE = '1'
    $env:PYTHONUTF8 = '1'
    if ($Action -ne 'evaluate') {
        $connectionPath = Join-Path $PSScriptRoot '.research\modal_qwen_connection.json'
        if (-not (Test-Path -LiteralPath $connectionPath)) {
            throw 'Modal Qwen connection has not been configured yet.'
        }
        $connection = Get-Content -LiteralPath $connectionPath -Raw | ConvertFrom-Json
        $protectedKey = ConvertTo-SecureString $connection.protected_key
        $proxyCredential = [pscredential]::new('modal-qwen', $protectedKey)
        $env:WORKER_BASE_URL = $connection.base_url
        $env:WORKER_API_KEY = $proxyCredential.GetNetworkCredential().Password

        Wait-ModalQwen $env:WORKER_BASE_URL $env:WORKER_API_KEY
    }

    $python = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
    $arguments = @('-m', 'slm_mas.cli', $Action)
    if ($Action -eq 'evaluate') {
        $arguments += @('--run-dir', $RunDir)
    } else {
        $arguments += @('--config', 'configs/pilot_laya_mbpp.local.yaml')
    }
    if ($Action -eq 'smoke') {
        $arguments += @('--limit', [string]$Limit)
    }
    & $python @arguments
    $pilotExitCode = $LASTEXITCODE
} finally {
    $env:Path = $savedPath
    $env:PYTHONPATH = $savedPythonPath
    $env:WORKER_BASE_URL = $savedBaseUrl
    $env:WORKER_API_KEY = $savedApiKey
    $env:HF_HOME = $savedModelCache
    $env:HF_HUB_OFFLINE = $savedModelOffline
    $env:PYTHONUTF8 = $savedUtf8
    Pop-Location
}
exit $pilotExitCode
