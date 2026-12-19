$ErrorActionPreference = 'Stop'

$repository = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
$sourceWheel = Join-Path $repository 'data\platform-e0\max_postiz_agent-0.15.28-py3-none-any.whl'
$sourceSnapshotZip = Join-Path $repository 'data\platform-e0\source-snapshot.zip'
$expectedWheelSha256 = '95a6f0206e264ba3edcd6408dae953fc00489bf64619d28a0684484a12d5c446'
$expectedSnapshotSha256 = '7a0c665dd8dae4398eaf7249d7aafd10a5c6333212b289e464c89b7c86dd54ab'
$sandbox = Join-Path ([IO.Path]::GetTempPath()) ('e2-runner-test-' + [guid]::NewGuid().ToString('N'))
$sandboxRoot = Join-Path $sandbox 'repository'
$privateTemp = Join-Path $sandbox 'private-temp'
$testPython = Join-Path $sandboxRoot '.venv\Scripts\python.exe'
$probeFile = Join-Path $sandbox 'child-environment.json'
$scriptPath = Join-Path $sandboxRoot 'multifunctional-platform\scripts\check-e2-local.ps1'
$trackedEnvironment = @(
    'TEST_DATABASE_URL', 'E2_DOCKER_CONTROL', 'E2_RUNNER_TEST_PROBE', 'PYTHONPATH',
    'E2_RUNNER_TEST_DSN', 'E2_RUNNER_TEST_DATABASE_URL',
    'E2_RECOVERY_TEST_DSN', 'E2_RECOVERY_TEST_DATABASE_URL',
    'E2_RUNNER_TEST_ABSENT_DSN', 'E2_RUNNER_TEST_ABSENT_DATABASE_URL',
    'TEMP', 'TMP', 'PYTHONHOME', 'PYTHONSAFEPATH'
)
$previousEnvironment = @{}
foreach ($name in $trackedEnvironment) {
    $previousEnvironment[$name] = @{
        Present = Test-Path "Env:$name"
        Value = [Environment]::GetEnvironmentVariable($name, 'Process')
    }
}
$originalLocation = (Get-Location).Path

try {
    foreach ($path in @($sourceWheel, $sourceSnapshotZip)) {
        if (-not (Test-Path -LiteralPath $path)) {
            throw 'E2_RUNNER_TEST_PINNED_ARTIFACT_MISSING'
        }
    }
    $wheelSha256 = (Get-FileHash -LiteralPath $sourceWheel -Algorithm SHA256).Hash.ToLowerInvariant()
    if ($wheelSha256 -ne $expectedWheelSha256) {
        throw 'E2_RUNNER_TEST_PINNED_WHEEL_MISMATCH'
    }
    $snapshotSha256 = (Get-FileHash -LiteralPath $sourceSnapshotZip -Algorithm SHA256).Hash.ToLowerInvariant()
    if ($snapshotSha256 -ne $expectedSnapshotSha256) {
        throw 'E2_RUNNER_TEST_PINNED_SNAPSHOT_MISMATCH'
    }

    $null = New-Item -ItemType Directory -Path (Join-Path $sandboxRoot 'multifunctional-platform\scripts') -Force
    $null = New-Item -ItemType Directory -Path $privateTemp -Force
    $snapshotRoot = Join-Path $sandboxRoot 'data\platform-e0\build-source-20261125'
    $null = New-Item -ItemType Directory -Path $snapshotRoot -Force
    $null = New-Item -ItemType Directory -Path (Join-Path $sandboxRoot 'data\platform-e0') -Force
    Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'check-e2-local.ps1') -Destination $scriptPath
    Copy-Item -LiteralPath $sourceWheel -Destination (Join-Path $sandboxRoot 'data\platform-e0\max_postiz_agent-0.15.28-py3-none-any.whl')
    Expand-Archive -LiteralPath $sourceSnapshotZip -DestinationPath $snapshotRoot
    py -3.12 -m venv (Join-Path $sandboxRoot '.venv')
    if ($LASTEXITCODE -ne 0) { throw 'E2_RUNNER_TEST_VENV_CREATE_FAILED' }
    & $testPython -m pip install --no-deps --no-build-isolation `
        (Join-Path $sandboxRoot 'data\platform-e0\max_postiz_agent-0.15.28-py3-none-any.whl')
    if ($LASTEXITCODE -ne 0) { throw 'E2_RUNNER_TEST_PINNED_WHEEL_INSTALL_FAILED' }

    $fakePytest = @'
import json
import os
from pathlib import Path

Path(os.environ['E2_RUNNER_TEST_PROBE']).write_text(json.dumps({
    'dsn_present': any(name.endswith('_DSN') for name in os.environ),
    'database_url_present': any('DATABASE_URL' in name for name in os.environ),
    'docker_control_present': any(name.startswith('E2_DOCKER_') for name in os.environ),
    'recovery_control_present': any(name.startswith('E2_RECOVERY_') for name in os.environ),
    'pythonpath': os.environ.get('PYTHONPATH'),
}), encoding='utf-8')
raise SystemExit(23)
'@
    $sitePackages = Join-Path $sandboxRoot '.venv\Lib\site-packages'
    Set-Content -LiteralPath (Join-Path $sitePackages 'pytest.py') -Value $fakePytest -Encoding UTF8

    Set-Content -LiteralPath (Join-Path $privateTemp 'zipfile.py') `
        -Value 'from pathlib import Path; Path(__file__).with_name("shadow-marker").write_text("shadowed", encoding="ascii")' `
        -Encoding ASCII
    $env:TEMP = $privateTemp
    $env:TMP = $privateTemp
    $resolvedPrivateTemp = [IO.Path]::GetFullPath($privateTemp).TrimEnd('\') + '\'
    $resolvedRunnerTemp = [IO.Path]::GetFullPath([IO.Path]::GetTempPath()).TrimEnd('\') + '\'
    if (-not [string]::Equals($resolvedRunnerTemp, $resolvedPrivateTemp, [StringComparison]::OrdinalIgnoreCase)) {
        throw 'E2_RUNNER_TEST_PRIVATE_TEMP_NOT_ACTIVE'
    }
    $importProbe = Join-Path $privateTemp 'import-shadow-probe.py'
    $shadowMarker = Join-Path $privateTemp 'shadow-marker'
    Remove-Item Env:PYTHONPATH, Env:PYTHONHOME, Env:PYTHONSAFEPATH -ErrorAction SilentlyContinue
    Set-Content -LiteralPath $importProbe -Value @'
import sysconfig
import zipfile
from pathlib import Path

stdlib = Path(sysconfig.get_paths()['stdlib']).resolve()
module = Path(zipfile.__file__).resolve()
print('stdlib-ok' if module.is_relative_to(stdlib) else 'unexpected-module')
'@ -Encoding ASCII
    $unsafeImportOutput = @(& $testPython $importProbe)
    $unsafeImportExit = $LASTEXITCODE
    if ($unsafeImportExit -ne 0 -or -not (Test-Path -LiteralPath $shadowMarker)) {
        throw 'E2_RUNNER_TEST_IMPORT_SHADOW_NEGATIVE_CONTROL_FAILED'
    }
    Remove-Item -LiteralPath $shadowMarker -Force
    $safeImportOutput = @(& $testPython -P $importProbe)
    $safeImportExit = $LASTEXITCODE
    if ($safeImportExit -ne 0 -or (Test-Path -LiteralPath $shadowMarker) -or
        ($safeImportOutput -join '').Trim() -ne 'stdlib-ok') {
        throw 'E2_RUNNER_TEST_SAFE_PATH_CONTROL_FAILED'
    }
    $env:TEST_DATABASE_URL = 'E2_SENTINEL_DATABASE_URL'
    $env:E2_DOCKER_CONTROL = 'E2_SENTINEL_DOCKER_CONTROL'
    $env:E2_RUNNER_TEST_DSN = 'E2_SENTINEL_PRIVATE_DSN'
    $env:E2_RUNNER_TEST_DATABASE_URL = 'E2_SENTINEL_PRIVATE_DATABASE_URL'
    $env:E2_RECOVERY_TEST_DSN = 'E2_SENTINEL_RECOVERY_DSN'
    $env:E2_RECOVERY_TEST_DATABASE_URL = 'E2_SENTINEL_RECOVERY_DATABASE_URL'
    Remove-Item Env:E2_RUNNER_TEST_ABSENT_DSN, Env:E2_RUNNER_TEST_ABSENT_DATABASE_URL -ErrorAction SilentlyContinue
    $env:E2_RUNNER_TEST_PROBE = $probeFile
    $env:PYTHONPATH = 'E2_SENTINEL_PYTHONPATH'
    $runnerError = $null
    try {
        & $scriptPath
    }
    catch {
        $runnerError = $_
    }

    if ($null -eq $runnerError -or $runnerError.ToString() -notmatch 'exit code 23') {
        throw 'E2_RUNNER_TEST_NONZERO_EXIT_NOT_PROPAGATED'
    }
    $childEnvironment = Get-Content -LiteralPath $probeFile -Raw | ConvertFrom-Json
    $expectedPythonPath = (Join-Path $snapshotRoot 'src') + ';' + (Join-Path $snapshotRoot 'tests')
    if ($childEnvironment.dsn_present -or $childEnvironment.database_url_present -or
        $childEnvironment.docker_control_present -or $childEnvironment.recovery_control_present -or
        $childEnvironment.pythonpath -ne $expectedPythonPath) {
        throw ('E2_RUNNER_TEST_CHILD_ENVIRONMENT_INVALID ' +
            (ConvertTo-Json -InputObject $childEnvironment -Compress) + ' expected=' + $expectedPythonPath)
    }
    if ($env:TEST_DATABASE_URL -ne 'E2_SENTINEL_DATABASE_URL' -or
        $env:E2_DOCKER_CONTROL -ne 'E2_SENTINEL_DOCKER_CONTROL' -or
        $env:E2_RUNNER_TEST_DSN -ne 'E2_SENTINEL_PRIVATE_DSN' -or
        $env:E2_RUNNER_TEST_DATABASE_URL -ne 'E2_SENTINEL_PRIVATE_DATABASE_URL' -or
        $env:E2_RECOVERY_TEST_DSN -ne 'E2_SENTINEL_RECOVERY_DSN' -or
        $env:E2_RECOVERY_TEST_DATABASE_URL -ne 'E2_SENTINEL_RECOVERY_DATABASE_URL' -or
        (Test-Path Env:E2_RUNNER_TEST_ABSENT_DSN) -or
        (Test-Path Env:E2_RUNNER_TEST_ABSENT_DATABASE_URL) -or
        (Test-Path Env:PYTHONHOME) -or (Test-Path Env:PYTHONSAFEPATH) -or
        $env:E2_RUNNER_TEST_PROBE -ne $probeFile -or $env:PYTHONPATH -ne 'E2_SENTINEL_PYTHONPATH') {
        throw 'E2_RUNNER_TEST_ENVIRONMENT_NOT_RESTORED'
    }
    if ((Get-Location).Path -ne $originalLocation) {
        throw 'E2_RUNNER_TEST_LOCATION_NOT_RESTORED'
    }

    $sourceInit = Join-Path $snapshotRoot 'src\max_postiz_agent\__init__.py'
    Add-Content -LiteralPath $sourceInit -Value "`n# intentional verifier-failure fixture`n" -Encoding UTF8
    $verifyError = $null
    try {
        & $scriptPath
    }
    catch {
        $verifyError = $_
    }
    if ($null -eq $verifyError -or $verifyError.ToString() -notmatch 'exit code 1') {
        throw 'E2_RUNNER_TEST_VERIFY_FAILURE_NOT_PROPAGATED'
    }
    if ($env:TEST_DATABASE_URL -ne 'E2_SENTINEL_DATABASE_URL' -or
        $env:E2_DOCKER_CONTROL -ne 'E2_SENTINEL_DOCKER_CONTROL' -or
        $env:E2_RUNNER_TEST_DSN -ne 'E2_SENTINEL_PRIVATE_DSN' -or
        $env:E2_RUNNER_TEST_DATABASE_URL -ne 'E2_SENTINEL_PRIVATE_DATABASE_URL' -or
        $env:E2_RECOVERY_TEST_DSN -ne 'E2_SENTINEL_RECOVERY_DSN' -or
        $env:E2_RECOVERY_TEST_DATABASE_URL -ne 'E2_SENTINEL_RECOVERY_DATABASE_URL' -or
        (Test-Path Env:E2_RUNNER_TEST_ABSENT_DSN) -or
        (Test-Path Env:E2_RUNNER_TEST_ABSENT_DATABASE_URL) -or
        (Test-Path Env:PYTHONHOME) -or (Test-Path Env:PYTHONSAFEPATH) -or
        $env:E2_RUNNER_TEST_PROBE -ne $probeFile -or
        $env:PYTHONPATH -ne 'E2_SENTINEL_PYTHONPATH' -or
        $env:TEMP -ne $privateTemp -or $env:TMP -ne $privateTemp -or
        (Get-ChildItem -LiteralPath $privateTemp -Filter 'verify-e2-wheel-*.py' -File).Count -ne 0 -or
        (Get-Location).Path -ne $originalLocation) {
        throw 'E2_RUNNER_TEST_VERIFY_FAILURE_DID_NOT_RESTORE_STATE'
    }
    Write-Output 'E2 local runner propagated pytest exit 23 and restored process environment/location'
    Write-Output 'E2 local runner propagated verifier exit 1 and removed its temporary script'
}
finally {
    foreach ($name in $trackedEnvironment) {
        $prior = $previousEnvironment[$name]
        if ($prior.Present) { [Environment]::SetEnvironmentVariable($name, $prior.Value, 'Process') }
        else { Remove-Item -LiteralPath "Env:$name" -ErrorAction SilentlyContinue }
    }

    if (Test-Path -LiteralPath $sandbox) {
        $resolvedSandbox = [IO.Path]::GetFullPath($sandbox)
        $resolvedTemp = [IO.Path]::GetFullPath([IO.Path]::GetTempPath()).TrimEnd('\') + '\'
        $sandboxItem = Get-Item -LiteralPath $resolvedSandbox -Force
        if (-not $resolvedSandbox.StartsWith($resolvedTemp, [StringComparison]::OrdinalIgnoreCase) -or
            ($sandboxItem.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
            throw 'E2_RUNNER_TEST_SANDBOX_PATH_INVALID'
        }
        Remove-Item -LiteralPath $resolvedSandbox -Recurse -Force
    }
}
