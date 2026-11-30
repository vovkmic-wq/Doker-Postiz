param(
    [Parameter(Mandatory = $true)]
    [string]$ContextPath,
    [Parameter(Mandatory = $true)]
    [string]$ReceiptPath
)

$ErrorActionPreference = "Stop"
$context = (Resolve-Path -LiteralPath $ContextPath).Path
$receiptFullPath = [System.IO.Path]::GetFullPath($ReceiptPath)
$receiptParent = Split-Path -Parent $receiptFullPath
if (-not (Test-Path -LiteralPath $receiptParent -PathType Container)) { throw "CANDIDATE_RECEIPT_PARENT_MISSING" }
if (Test-Path -LiteralPath $receiptFullPath) { throw "CANDIDATE_RECEIPT_ALREADY_EXISTS" }
$lockPath = Join-Path $context "runtime.lock.json"
$lockHash = (Get-FileHash -Algorithm SHA256 -LiteralPath $lockPath).Hash.ToLowerInvariant()
if ($lockHash -ne "5b8a109a6607d2ef06864386154aa5daa7d2dfe867985b4433439a5a20e892a9") {
    throw "CANDIDATE_RUNTIME_LOCK_HASH_MISMATCH"
}
$lock = Get-Content -Raw -LiteralPath $lockPath | ConvertFrom-Json
if ($lock.agent_version -ne "0.15.28" -or $lock.opencode_version -ne "2.4.2" -or
    $lock.candidate_only -ne $true -or $lock.runtime_accepted -ne $false -or
    $lock.production_eligible -ne $false -or
    $lock.image_tag -ne "max-postiz-opencode-candidate:2.4.2-agent-0.15.28") {
    throw "CANDIDATE_LOCK_INVALID"
}
$imageTag = $lock.image_tag
$expectedBaseId = $lock.base_image_id
$baseTag = $lock.base_image_tag
if ($expectedBaseId -ne "sha256:72abd7503e31896f499d7bd8407d8bfced6a7a5084753394763e1a5e4f472971" -or
    $baseTag -ne "max-postiz-e1-01528:locked") { throw "CANDIDATE_BASE_PIN_INVALID" }
$dockerfilePath = Join-Path $context "Dockerfile"
$dockerfileHash = (Get-FileHash -Algorithm SHA256 -LiteralPath $dockerfilePath).Hash.ToLowerInvariant()
if ($dockerfileHash -ne $lock.dockerfile_sha256) { throw "CANDIDATE_DOCKERFILE_HASH_MISMATCH" }
$dockerignoreHash = (Get-FileHash -Algorithm SHA256 -LiteralPath (Join-Path $context ".dockerignore")).Hash.ToLowerInvariant()
if ($dockerignoreHash -ne $lock.dockerignore_sha256) { throw "CANDIDATE_DOCKERIGNORE_HASH_MISMATCH" }

function Get-Image($Reference) {
    $raw = docker image inspect $Reference
    if ($LASTEXITCODE -ne 0) { throw "DOCKER_IMAGE_INSPECT_FAILED" }
    return ($raw | ConvertFrom-Json)[0]
}

function Assert-LayerPrefix($BaseLayers, $CandidateLayers) {
    if ($CandidateLayers.Count -lt $BaseLayers.Count) { throw "CANDIDATE_BASE_LAYERS_MISSING" }
    for ($index = 0; $index -lt $BaseLayers.Count; $index++) {
        if ($CandidateLayers[$index] -ne $BaseLayers[$index]) { throw "CANDIDATE_BASE_LAYER_MISMATCH" }
    }
}

$base = Get-Image $expectedBaseId
if ($base.Id -ne $expectedBaseId) { throw "E1_BASE_IMAGE_ID_MISMATCH" }

$existingBaseTag = docker image inspect $baseTag 2>$null
if ($LASTEXITCODE -eq 0) {
    $tagId = ($existingBaseTag | ConvertFrom-Json)[0].Id
    if ($tagId -ne $expectedBaseId) { throw "E1_LOCKED_TAG_CONFLICT" }
} else {
    docker image tag $expectedBaseId $baseTag
    if ($LASTEXITCODE -ne 0) { throw "E1_BASE_TAG_FAILED" }
}

$pinnedBase = Get-Image $baseTag
if ($pinnedBase.Id -ne $expectedBaseId) { throw "E1_LOCKED_TAG_ID_MISMATCH" }
$existingCandidate = docker image inspect $imageTag 2>$null
if ($LASTEXITCODE -eq 0) { throw "CANDIDATE_IMAGE_TAG_ALREADY_EXISTS" }

docker build --network=none --build-arg "EDITORIAL_BASE=$baseTag" `
    -f $dockerfilePath -t $imageTag $context
if ($LASTEXITCODE -ne 0) { throw "CANDIDATE_IMAGE_BUILD_FAILED" }

$candidate = Get-Image $imageTag
Assert-LayerPrefix $base.RootFS.Layers $candidate.RootFS.Layers
$record = @{
    contract = "opencode-candidate-build-v1"
    created_at_utc = [DateTime]::UtcNow.ToString("o")
    runtime_lock_sha256 = $lockHash
    dockerfile_sha256 = $dockerfileHash
    dockerignore_sha256 = $dockerignoreHash
    npm_sha512 = $lock.npm_sha512
    binary_sha256 = $lock.binary_sha256
    base_image_id = $base.Id
    base_tag = $baseTag
    candidate_image_id = $candidate.Id
    candidate_tag = $imageTag
    base_layers_verified = $base.RootFS.Layers.Count
    candidate_layers = $candidate.RootFS.Layers.Count
    layer_prefix_verified = $true
    agent_version = "0.15.28"
    opencode_version = "2.4.2"
    candidate_only = $true
    runtime_accepted = $false
    production_eligible = $false
}
$receiptJson = $record | ConvertTo-Json -Compress
$temporaryReceipt = $receiptFullPath + ".tmp-" + [Guid]::NewGuid().ToString("N")
try {
    $bytes = [System.Text.UTF8Encoding]::new($false).GetBytes($receiptJson + "`n")
    $stream = [System.IO.File]::Open($temporaryReceipt, [System.IO.FileMode]::CreateNew,
        [System.IO.FileAccess]::Write, [System.IO.FileShare]::None)
    try { $stream.Write($bytes, 0, $bytes.Length); $stream.Flush($true) } finally { $stream.Dispose() }
    [System.IO.File]::Move($temporaryReceipt, $receiptFullPath)
} finally {
    if (Test-Path -LiteralPath $temporaryReceipt) { Remove-Item -LiteralPath $temporaryReceipt -Force }
}
$record.receipt_path = $receiptFullPath
$record.receipt_sha256 = (Get-FileHash -Algorithm SHA256 -LiteralPath $receiptFullPath).Hash.ToLowerInvariant()
Write-Output ($record | ConvertTo-Json -Compress)
