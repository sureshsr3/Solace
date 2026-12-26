$ErrorActionPreference = 'Stop'
$Host.UI.RawUI.WindowTitle = 'Solace - personal AI terminal'
Push-Location -LiteralPath $PSScriptRoot
try {
    $python = Join-Path $PSScriptRoot 'Solace-0.20.5-rc1-win-x64\.venv\Scripts\python.exe'
    Write-Host 'Ordinary questions can go to Google Gemini. Use /local for local chat.'
    Write-Host 'Enter your owner passphrase at the private prompt. Type exit to close.'
    & $python -I .\solace_terminal.py
    if ($LASTEXITCODE -ne 0) { Read-Host 'Press Enter to close' | Out-Null }
} finally {
    Pop-Location
}
