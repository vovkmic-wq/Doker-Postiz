# Return a verified private archive to stdout for a receiving isolated restore process.
[CmdletBinding()]
param(
    [Parameter(Mandatory)][ValidatePattern('^[a-fA-F0-9]{64}$')][string]$ExpectedSha256,
    [Parameter(Mandatory)][string]$Source
)
$ErrorActionPreference = 'Stop'
if (!$IsWindows) { throw 'The receiving Windows account DPAPI profile is required.' }
$item = Get-Item -LiteralPath $Source
if ($item.Length -gt 33MB) { throw 'Protected fixture exceeds the archive limit.' }
$bytes = [Security.Cryptography.ProtectedData]::Unprotect(
    [IO.File]::ReadAllBytes($item.FullName), $null, [Security.Cryptography.DataProtectionScope]::CurrentUser)
try {
    if (!$bytes.Length -or $bytes.Length -gt 32MB -or
        [Convert]::ToHexString([Security.Cryptography.SHA256]::HashData($bytes)) -ne $ExpectedSha256) {
        throw 'Archive integrity check failed.'
    }
    $stream = [Console]::OpenStandardOutput()
    $stream.Write($bytes, 0, $bytes.Length)
    $stream.Flush()
} finally { [array]::Clear($bytes, 0, $bytes.Length) }
