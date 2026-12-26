$ErrorActionPreference = 'Stop'
$Host.UI.RawUI.WindowTitle = 'Solace Live | Hey Solace'
Push-Location -LiteralPath $PSScriptRoot
try {
    $lockPath = Join-Path $PSScriptRoot '.live.lock'
    $guard = [IO.File]::Open($lockPath,'OpenOrCreate','ReadWrite','ReadWrite')
    try { $guard.Lock(0,1) }
    catch [IO.IOException] { throw 'Solace Live is already running. Return to the existing window.' }
    & .\Solace-0.20.5-rc1-win-x64\.venv\Scripts\python.exe -I -u .\solace_live.py
    if ($LASTEXITCODE) { throw 'Live mode ended. Check the message above.' }
} catch {
    Write-Host $_.Exception.Message
    Read-Host 'Press Enter to close' | Out-Null
} finally {
    if ($guard) { $guard.Dispose() }
    Pop-Location
}
