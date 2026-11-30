[CmdletBinding()]
param()

$ErrorActionPreference = 'Stop'
$envPath = [System.IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..\.env'))
if (-not (Test-Path -LiteralPath $envPath -PathType Leaf)) {
    throw 'Project .env was not found. Copy .env.example to .env first.'
}

$secureKey = Read-Host 'Gemini API key (input is hidden)' -AsSecureString
$pointer = [IntPtr]::Zero
$key = $null
try {
    $pointer = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secureKey)
    $key = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($pointer)
    if ([string]::IsNullOrWhiteSpace($key) -or $key -match '\s' -or $key.Contains('"') -or $key.Contains("'")) {
        throw 'The key is empty or contains unsupported whitespace/quoting characters.'
    }

    $lines = [System.Collections.Generic.List[string]]::new()
    foreach ($line in [System.IO.File]::ReadAllLines($envPath)) { $lines.Add($line) }
    $updates = [ordered]@{
        'LLM_PROVIDER' = 'gemini'
        'LLM_MODEL' = 'gemini-3.8-flash'
        'LLM_API_KEY' = $key
        'LLM_BASE_URL' = 'https://generativelanguage.googleapis.com/v1beta'
    }
    foreach ($name in $updates.Keys) {
        $prefix = $name + '='
        $found = $false
        for ($index = 0; $index -lt $lines.Count; $index++) {
            if ($lines[$index].StartsWith($prefix, [StringComparison]::Ordinal)) {
                $lines[$index] = $prefix + $updates[$name]
                $found = $true
                break
            }
        }
        if (-not $found) { $lines.Add($prefix + $updates[$name]) }
    }
    [System.IO.File]::WriteAllLines($envPath, $lines, [System.Text.UTF8Encoding]::new($false))
    Write-Output 'Gemini backend configuration saved locally. The key was not displayed.'
} finally {
    if ($pointer -ne [IntPtr]::Zero) { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($pointer) }
    if ($secureKey) { $secureKey.Dispose() }
    $key = $null
}
