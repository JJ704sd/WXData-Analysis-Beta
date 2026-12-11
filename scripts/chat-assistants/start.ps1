[CmdletBinding()]
param(
    [Parameter(Mandatory=$true)][ValidateSet('wechat','wecom')][string]$Client,
    [Parameter(Mandatory=$true)][ValidateSet('group','direct')][string]$ConversationMode,
    [string]$Python,
    [string]$DataDirectory,
    [string[]]$ScanRoot,
    [switch]$Capabilities,
    [switch]$Legacy
)
$ErrorActionPreference = 'Stop'
$repo = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..\..'))
$sourceRoot = if ($Legacy) { $repo } else { Join-Path $repo 'deliverables\supplier-profile-v80' }

# Regular desktop launches prefer the verified portable bundle on this machine.
# Explicit source options and capability queries go to the source entry point.
if (-not ($Legacy -or $Capabilities -or $Python -or $DataDirectory -or $ScanRoot)) {
    $packages = Join-Path $sourceRoot 'WeBridge\build\desktop-v98\packages'
    $matrixPath = Join-Path $packages 'release-matrix.json'
    if (Test-Path -LiteralPath $matrixPath -PathType Leaf) {
        $matrix = Get-Content -LiteralPath $matrixPath -Raw -Encoding UTF8 | ConvertFrom-Json
        $product = $matrix.products | Where-Object {
            $_.client -eq $Client -and $_.conversationMode -eq $ConversationMode
        }
        if ($product) {
            $directory = Join-Path $packages ($product.archive -replace '\.zip\z')
            $launcher = Join-Path $directory 'Start.cmd'
            if (Test-Path -LiteralPath $launcher -PathType Leaf) {
                & $launcher
                exit $LASTEXITCODE
            }
        }
    }
}

if (-not $Python) {
    $localPython = Join-Path $sourceRoot '.venv\Scripts\python.exe'
    if (-not $Legacy -and -not (Test-Path -LiteralPath $localPython)) {
        $localPython = Join-Path $repo '.venv\Scripts\python.exe'
    }
    $Python = if (Test-Path -LiteralPath $localPython) { $localPython } else { 'python' }
}
$arguments = @((Join-Path $sourceRoot 'WeBridge\scripts\local_chat_bootstrap.py'),
    '--client', $Client, '--conversation-mode', $ConversationMode)
if ($DataDirectory) { $arguments += @('--data-dir', $DataDirectory) }
foreach ($root in $ScanRoot) { $arguments += @('--scan-root', $root) }
if ($Capabilities) { $arguments += '--capabilities' }
& $Python @arguments
exit $LASTEXITCODE
