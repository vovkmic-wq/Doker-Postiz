# Collect a bounded private fixture archive from stdin, seal it for the current
# Windows account and validate the stored copy by decrypting it from disk.
[CmdletBinding()]
param(
    [Parameter(Mandatory)][ValidatePattern('^[a-fA-F0-9]{64}$')][string]$ExpectedSha256,
    [Parameter(Mandatory)][string]$Destination
)
$ErrorActionPreference = 'Stop'
if (!$IsWindows) { throw 'Windows and the receiving account DPAPI profile are required.' }
$path = [IO.Path]::GetFullPath($Destination)
$inputStream = [Console]::OpenStandardInput()
$buffer = [byte[]]::new(65536)
$plain = [IO.MemoryStream]::new()
try {
    while (($n = $inputStream.Read($buffer, 0, $buffer.Length)) -gt 0) {
        if ($plain.Length + $n -gt 32MB) { throw 'Fixture archive exceeds 32 MiB.' }
        $plain.Write($buffer, 0, $n)
    }
    if ($plain.Length -eq 0) { throw 'Empty fixture archive.' }
    $bytes = $plain.ToArray()
    $sha = [Convert]::ToHexString([Security.Cryptography.SHA256]::HashData($bytes))
    if ($sha -ne $ExpectedSha256) { throw 'Source checksum mismatch.' }
    $scope = [Security.Cryptography.DataProtectionScope]::CurrentUser
    $sealed = [Security.Cryptography.ProtectedData]::Protect($bytes, $null, $scope)
    $temporary = "$path.$([guid]::NewGuid()).partial"
    $file = [IO.File]::Open($temporary, 'CreateNew', 'Write', 'None')
    try {
        $file.Write($sealed, 0, $sealed.Length)
        $file.Flush($true)
    } finally { $file.Dispose() }
    $decoded = [Security.Cryptography.ProtectedData]::Unprotect([IO.File]::ReadAllBytes($temporary), $null, $scope)
    if ([Convert]::ToHexString([Security.Cryptography.SHA256]::HashData($decoded)) -ne $sha) {
        throw 'Stored archive decryption/checksum mismatch.'
    }
    [IO.File]::Move($temporary, $path, $false)
    [pscustomobject]@{source_sha256=$sha.ToLowerInvariant(); source_bytes=$bytes.Length; protected_bytes=$sealed.Length} | ConvertTo-Json -Compress
} finally {
    foreach ($array in @($buffer, $bytes, $decoded)) {
        if ($null -ne $array) { [array]::Clear($array, 0, $array.Length) }
    }
    $plain.Dispose()
    if ($temporary -and [IO.File]::Exists($temporary)) { [IO.File]::Delete($temporary) }
}
