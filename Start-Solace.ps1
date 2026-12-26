# Personal web launcher for the verified Solace installation.
$ErrorActionPreference = 'Stop'
$Host.UI.RawUI.WindowTitle = 'Solace - private owner terminal'
$root = Join-Path $PSScriptRoot 'Solace-0.20.5-rc1-win-x64'
Push-Location -LiteralPath $root
try {
    $python = Join-Path $root '.venv\Scripts\python.exe'
    & $python -E configuration.py
    if ($LASTEXITCODE -ne 0) { throw 'Review the configuration error above.' }
    if (-not (Test-Path -LiteralPath 'data\owner.auth')) {
        Write-Host 'First launch. Choose a unique passphrase of at least 15 characters.'
        Write-Host 'Type it twice here. Input stays hidden. Keep it in your password manager.'
        & $python -E main.py --setup
        if ($LASTEXITCODE -ne 0) { throw 'Enrollment did not finish. Relaunch to try again.' }
    }
    Write-Host 'Sign in with your owner passphrase. Keep this terminal open and private.'
    Write-Host 'Choose Desktop chat or open the local URL. Connect with the launch token.'
    Write-Host 'Use Ctrl+C here to stop the server.'
    & $python -I (Join-Path $PSScriptRoot 'personal_api.py')
    if ($LASTEXITCODE -ne 0) { throw 'Sign-in or startup failed. Check the message above.' }
} catch {
    Write-Host $_.Exception.Message
    Read-Host 'Press Enter to close' | Out-Null
    exit 1
} finally {
    Pop-Location
}
