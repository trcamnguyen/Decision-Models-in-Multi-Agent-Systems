# Install the pinned native tau2 checkout, then run preflight, smoke and the
# paired 24-task Telecom pilot. Execute in a normal PowerShell with network
# access to GitHub, Python package indexes and the configured model providers.
[CmdletBinding()]
param(
    [string]$Tau2Root = (Join-Path $PSScriptRoot '..\..\..\tau2-bench'),
    [ValidateSet('setup', 'preflight', 'smoke', 'pilot', 'main300')]
    [string]$Stage = 'pilot',
    [ValidateSet('pilot24', 'main300')]
    [string]$Dataset = 'pilot24',
    [ValidateRange(1, 8)]
    [int]$Jobs = 1,
    [switch]$RetryInfrastructure,
    [switch]$UseExistingRuntime
)

$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest
$revision = 'ac0d50e8897c12788a52b16cf57cc1d148715637'
$projectRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
$Tau2Root = [System.IO.Path]::GetFullPath($Tau2Root)
Set-Location -LiteralPath $projectRoot

function Invoke-Checked {
    param([string]$Executable, [string[]]$Arguments)
    & $Executable @Arguments | Out-Host
    if ($LASTEXITCODE -ne 0) {
        throw "$Executable failed with exit code $LASTEXITCODE"
    }
}

Get-Command git -ErrorAction Stop | Out-Null
if (-not $UseExistingRuntime) { Get-Command uv -ErrorAction Stop | Out-Null }
if (-not (Test-Path -LiteralPath $Tau2Root)) {
    Write-Host 'Cloning pinned tau2-bench source...'
    Invoke-Checked git @('clone', '-c', 'core.autocrlf=false', '--no-checkout',
                         'https://github.com/sierra-research/tau2-bench.git', $Tau2Root)
    Invoke-Checked git @('-C', $Tau2Root, 'checkout', '--detach', $revision)
} else {
    if (-not (Test-Path -LiteralPath (Join-Path $Tau2Root '.git'))) {
        throw "Refusing to modify an existing non-Git directory: $Tau2Root"
    }
    $head = (& git -C $Tau2Root rev-parse HEAD).Trim()
    if ($LASTEXITCODE -ne 0 -or $head -ne $revision) {
        throw "Existing checkout is not at the pinned revision: $revision. Check it manually or select another -Tau2Root."
    }
    & git -C $Tau2Root diff --quiet HEAD --
    if ($LASTEXITCODE -ne 0) {
        throw 'Existing pinned checkout has tracked changes.'
    }
}

$nativePython = Join-Path $Tau2Root '.venv\Scripts\python.exe'
if ($UseExistingRuntime) {
    if (-not (Test-Path -LiteralPath $nativePython -PathType Leaf)) {
        throw "No existing native Python environment: $nativePython. Run setup without -UseExistingRuntime first."
    }
    Write-Host 'Using the existing native Python environment (no sync).'
} else {
    Write-Host 'Installing the official locked Python environment...'
    Invoke-Checked uv @('sync', '--project', $Tau2Root, '--locked', '--python', '3.12')
}
$env:TAU2_ROOT = $Tau2Root
$env:TAU2_DATA_DIR = Join-Path $Tau2Root 'data'
$env:PYTHONPATH = Join-Path $projectRoot 'src'
# Native task/policy assets contain Unicode; Windows' legacy code page cannot
# decode some of the pinned release files opened without an explicit encoding.
$env:PYTHONUTF8 = '1'
# Upstream debug logs include private scenario IDs and full caller history.
if (-not $env:LOGURU_LEVEL) { $env:LOGURU_LEVEL = 'CRITICAL' }

function Invoke-Telecom {
    if ($UseExistingRuntime) {
        Invoke-Checked $nativePython (@('-m', 'routerlab.telecom.cli') + $args)
    } else {
        $command = @('run', '--project', $Tau2Root, '--locked',
                     'python', '-m', 'routerlab.telecom.cli') + $args
        Invoke-Checked uv $command
    }
}

if ($Stage -eq 'setup') {
    Write-Host "Pinned runtime installed in $Tau2Root. Continue with -Stage smoke."
    return
}

if ($Stage -eq 'main300') { $Dataset = 'main300' }
if ($Dataset -eq 'main300' -and $Stage -eq 'smoke') {
    throw 'Use -Dataset main300 -Stage preflight to validate pilot reuse without model calls.'
}
$manifest = if ($Dataset -eq 'main300') { 'manifests/telecom_text_main300_s42.json' }
            else { 'manifests/telecom_text_v1_pilot24_s42.json' }
$count = (Get-Content -LiteralPath $manifest -Raw -Encoding UTF8 | ConvertFrom-Json).episodes.Count
function Get-PilotArguments([string]$Policy) {
    if ($Dataset -eq 'main300') {
        '--reuse-pilot'
        "runs/telecom/$Policy/pilot24-$Policy-s42"
    }
}
$policies = @('single', 'fixed', 'jev')
foreach ($policy in $policies) {
    Write-Host "Native preflight: $policy"
    $extra = @(Get-PilotArguments $policy)
    Invoke-Telecom preflight --config "configs/telecom/full50_$policy.yaml" --manifest $manifest @extra
}
if ($Stage -eq 'preflight') { return }

function Invoke-EpisodeRun {
    param([string]$Policy, [string]$RunId, [int]$Limit = 0)
    $runPath = "runs/telecom/$Policy/$RunId"
    $command = @('run', '--config', "configs/telecom/full50_$Policy.yaml",
                 '--manifest', $manifest, '--run-id', $RunId)
    $command += @(Get-PilotArguments $Policy)
    if ($Limit -gt 0) { $command += @('--limit', [string]$Limit) }
    elseif ($Jobs -gt 1) { $command += @('--jobs', [string]$Jobs) }
    if (Test-Path -LiteralPath (Join-Path $runPath 'protocol.json')) {
        $command += '--resume'
        if ($RetryInfrastructure) { $command += '--retry-infrastructure' }
    } elseif (Test-Path -LiteralPath $runPath) {
        throw "Run directory exists without protocol.json: $runPath"
    }
    Invoke-Telecom @command
    $metrics = Get-Content -LiteralPath (Join-Path $runPath 'metrics.json') -Raw | ConvertFrom-Json
    $expected = if ($Limit -gt 0) { $Limit } else { $count }
    if ($metrics.recorded -ne $expected -or $metrics.infrastructure_failures -ne 0) {
        throw "Incomplete run or infrastructure failure: $runPath"
    }
    if ($Limit -gt 0 -and ($metrics.official_evaluated -ne $Limit -or $metrics.protocol_failures -ne 0)) {
        throw "Smoke did not reach official native scoring: $runPath. Inspect it before pilot."
    }
    return $runPath
}

if ($Dataset -eq 'pilot24') {
    foreach ($policy in $policies) {
        Write-Host "Native smoke: $policy"
        $null = Invoke-EpisodeRun -Policy $policy -RunId "smoke-pilot24-$policy-s42" -Limit 1
    }
}
if ($Stage -eq 'smoke') {
    Write-Host 'All three smoke tests reached official scoring.'
    return
}

$runs = @()
foreach ($policy in $policies) {
    Write-Host "$Dataset ($count episodes): $policy"
    $runs += Invoke-EpisodeRun -Policy $policy -RunId "$Dataset-$policy-s42"
}
$report = "runs/telecom/${Dataset}_paired_comparison_s42.json"
$compare = @('compare', '--runs') + $runs + @('--output', $report)
Invoke-Telecom @compare
$comparison = Get-Content -LiteralPath $report -Raw | ConvertFrom-Json
if ($comparison.planned -ne $count -or $comparison.paired_episodes -ne $count -or $comparison.runs.Count -ne 3) {
    throw "Expected $count matched episodes across all three policies: $report"
}
Write-Host "Paired comparison: $report"
