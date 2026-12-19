$ErrorActionPreference = 'Stop'

$repository = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
$source = Join-Path $repository 'data\platform-e0\build-source-20261125'
$python = Join-Path $repository '.venv\Scripts\python.exe'
$wheel = Join-Path $repository 'data\platform-e0\max_postiz_agent-0.15.28-py3-none-any.whl'
$expectedWheelSha256 = '95a6f0206e264ba3edcd6408dae953fc00489bf64619d28a0684484a12d5c446'

foreach ($path in @($source, $python, $wheel)) {
    if (-not (Test-Path -LiteralPath $path)) {
        throw "Pinned local E2 input is missing: $path"
    }
}

$actualWheelSha256 = (Get-FileHash -LiteralPath $wheel -Algorithm SHA256).Hash.ToLowerInvariant()
if ($actualWheelSha256 -ne $expectedWheelSha256) {
    throw 'Pinned 0.15.28 wheel SHA-256 mismatch'
}

$verifySource = @'
import hashlib
import importlib.metadata
from pathlib import Path
import sys
import zipfile

root = Path(sys.argv[1]).resolve()
wheel = Path(sys.argv[2]).resolve()
import max_postiz_agent

assert importlib.metadata.version("max-postiz-agent") == "0.15.28"
assert max_postiz_agent.__version__ == "0.15.28"
assert Path(max_postiz_agent.__file__).resolve().is_relative_to(root / "src")
with zipfile.ZipFile(wheel) as archive:
    metadata = next(name for name in archive.namelist() if name.endswith(".dist-info/METADATA"))
    assert "Version: 0.15.28\n" in archive.read(metadata).decode("utf-8").replace("\r\n", "\n")
    package_files = [name for name in archive.namelist()
                     if name.startswith("max_postiz_agent/") and not name.endswith("/")]
    mismatches = [name for name in package_files
                  if not (root / "src" / name).is_file()
                  or (root / "src" / name).read_bytes() != archive.read(name)]
assert not mismatches, mismatches
pins = {
    "tests/test_hourly_reserve_controller.py": "38ef94400a242dab3fcdf4ad97478a100dede874cb8d3f6a9ff38ad92331091a",
    "tests/test_oom_quarantine.py": "80f8a0a4352fd4c6da5242ed4fd269a2d030aa0696991ac1a8c35192a93b4a52",
}
for relative, expected in pins.items():
    actual = hashlib.sha256((root / relative).read_bytes()).hexdigest()
    assert actual == expected, (relative, actual)
print("verified exact 0.15.28 wheel, 205 package files and two recovery fixtures")
'@

$previous = @{}
$names = @([Environment]::GetEnvironmentVariables('Process').Keys)
foreach ($name in $names) {
    if ($name -match '(^|_)DSN$|DATABASE_URL$|^E2_DOCKER_|^E2_RECOVERY_') {
        $previous[$name] = [Environment]::GetEnvironmentVariable($name, 'Process')
        Remove-Item -LiteralPath "Env:$name" -ErrorAction SilentlyContinue
    }
}
$hadPythonPath = Test-Path Env:PYTHONPATH
$previousPythonPath = $env:PYTHONPATH
$env:PYTHONPATH = "$source\src;$source\tests"
$verifyScript = Join-Path ([IO.Path]::GetTempPath()) ('verify-e2-wheel-' + [guid]::NewGuid().ToString('N') + '.py')
$locationPushed = $false
$result = 0
try {
    $verifySource | Set-Content -LiteralPath $verifyScript -Encoding UTF8
    Push-Location $repository
    $locationPushed = $true
    & $python -P $verifyScript $source $wheel
    $result = $LASTEXITCODE
    if ($result -eq 0) {
        & $python -m pytest -q -p no:cacheprovider -p conftest (Join-Path $repository 'multifunctional-platform\deployment\e2')
        $result = $LASTEXITCODE
    }
}
finally {
    if ($locationPushed) { Pop-Location }
    Remove-Item -LiteralPath $verifyScript -Force -ErrorAction SilentlyContinue
    if ($hadPythonPath) { $env:PYTHONPATH = $previousPythonPath }
    else { Remove-Item Env:PYTHONPATH -ErrorAction SilentlyContinue }
    foreach ($name in $previous.Keys) {
        [Environment]::SetEnvironmentVariable($name, $previous[$name], 'Process')
    }
}
if ($result -ne 0) {
    throw "Pinned local E2 validation failed with exit code $result"
}
