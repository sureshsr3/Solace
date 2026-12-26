$ErrorActionPreference = 'Stop'
$Host.UI.RawUI.WindowTitle = 'Solace - personal setup'
Push-Location -LiteralPath $PSScriptRoot
try {
    & .\Solace-0.20.5-rc1-win-x64\.venv\Scripts\python.exe -I .\personalize.py
    $result = $LASTEXITCODE
    Read-Host 'Press Enter to close' | Out-Null
    exit $result
} finally {
    Pop-Location
}
