param([switch]$Check, [switch]$DeviceCheck, [switch]$Guided, [switch]$Backup)
$ErrorActionPreference = 'Stop'
$app = Join-Path $PSScriptRoot 'Solace-0.20.5-rc1-win-x64'
$python = Join-Path $app '.venv\Scripts\python.exe'

function Test-SolaceLaptop {
    Push-Location -LiteralPath $app
    try {
        & $python -E configuration.py
        if ($LASTEXITCODE) { throw 'Local configuration failed.' }
        & $python -E -m pip check
        if ($LASTEXITCODE) { throw 'Python dependencies need attention.' }
        foreach ($path in 'data\owner.auth','workspace\Solace-Quickstart.md','web\index.html') {
            if (!(Test-Path -LiteralPath $path -PathType Leaf)) {throw "Missing $path"}
        }
        & $python -E -c "import diagnostics,sys; status=diagnostics._model(); print('Ollama chat model', status); sys.exit(status!='ok')"
        if ($LASTEXITCODE) {throw 'Open Ollama and check the local chat model.'}
        & $python -I (Join-Path $PSScriptRoot 'solace_terminal.py') --check
        if ($LASTEXITCODE) {throw 'AI terminal configuration failed. Local web chat is still available.'}
        Write-Host 'Laptop checks passed. No cloud request was made.' -ForegroundColor Green
    } finally { Pop-Location }
}

function Test-SolaceDevices {
    $problems = @()
    Push-Location -LiteralPath $app
    try {
        Add-Type -AssemblyName System.Speech
        $languages = [System.Speech.Recognition.SpeechRecognitionEngine]::InstalledRecognizers() |
            ForEach-Object { $_.Culture.Name }
        if ($languages -contains 'en-US') { Write-Host 'US English speech recognizer installed.' }
        else { $problems += 'Install US English speech recognition in Windows for dictation.' }
        & $python -E -c "import speech_input as s; print('Windows voices available', len(s.voices())); print('Test audio generated in memory, bytes', len(s.synthesize('Hello from Solace.', 0)))"
        if ($LASTEXITCODE) { $problems += 'Windows voice synthesis failed.' }
        & $python -E -c "import desktop,sys; result=desktop.catalog(['calculator']); print(result); sys.exit(result.strip().endswith(('disabled','unavailable')))"
        if ($LASTEXITCODE) { $problems += 'Calculator discovery failed or disabled.' }
        if ($problems.Count) {
            if ($DeviceCheck) { throw ($problems -join ' ') }
            foreach ($issue in $problems) { Write-Warning $issue }
        }
    } finally { Pop-Location }
}

if ($DeviceCheck) { Test-SolaceDevices; exit 0 }
if ($Check) { Test-SolaceLaptop; exit 0 }
$Host.UI.RawUI.WindowTitle = 'Solace | Laptop'
while ($true) {
    Write-Host "`n  SOLACE    /    Laptop" -ForegroundColor Cyan
    Write-Host '  1   Local web chat and voice    http://127.0.0.1:8000/'
    Write-Host '  2   AI terminal and desktop tools    Gemini or /local'
    Write-Host '  3   Check laptop setup'
    Write-Host '  4   Read the quick-start instructions'
    Write-Host '  5   Apply short replies and index the guide'
    Write-Host '  6   Guided voice and desktop test'
    Write-Host '  7   Back up local databases and test recovery'
    Write-Host '  Q   Quit'
    try {
        if ($Backup) { $choice = '7'; $Backup = $false }
        elseif ($Guided) { $choice = '6'; $Guided = $false }
        else { $choice = Read-Host 'Choose one' }
        switch ($choice) {
            '1' { & "$PSScriptRoot\Start-Solace.ps1"; return }
            '2' { & "$PSScriptRoot\Start-Terminal.ps1"; return }
            '3' { Test-SolaceLaptop }
            '4' { Get-Content -LiteralPath "$PSScriptRoot\START-HERE.md" | Out-Host -Paging }
            '5' { & "$PSScriptRoot\Personal-Setup.ps1"; return }
            '6' {
                Test-SolaceDevices
                Write-Host 'V   Voice test in the local web chat'
                Write-Host 'D   Desktop test in the standalone console'
                switch (Read-Host 'Choose V or D, or press Enter to return') {
                    'v' {
                        Write-Host 'After login, open http://127.0.0.1:8000/ and Connect with the new token.'
                        Write-Host 'Select Local. Open Voice settings and select Preview. Check that you hear it.'
                        Write-Host 'Close settings. Click the microphone, wait for Listening and say What is four plus five?'
                        Write-Host 'Click the microphone again. Review the draft, send it and select Read aloud.'
                        Write-Host 'Expect nine. Stop with Ctrl+C and reopen Home for the desktop test.'
                        & "$PSScriptRoot\Start-Solace.ps1"
                        return
                    }
                    'd' {
                        Write-Host 'After signing in, type /open calculator and review the confirmation.'
                        Write-Host 'Confirm to launch Calculator. Return here and type exit when done.'
                        Push-Location -LiteralPath $app
                        try { & $python -E desktop.py } finally { Pop-Location }
                    }
                }
            }
            'q' { return }
            '7' {
                Write-Host 'Close other Solace sessions first. Manual backups stay on this drive.'
                Write-Host 'Workspace files, settings and owner identity are separate.'
                if ((Read-Host 'Type backup to create encrypted copies and test recovery') -eq 'backup') {
                    & $python -I (Join-Path $PSScriptRoot 'laptop_backup.py')
                    if ($LASTEXITCODE) { Write-Warning 'Recovery check did not complete.' }
                }
            }
            default { Write-Host 'Choose 1 through 7 or Q.' }
        }
    } catch { Write-Host $_.Exception.Message -ForegroundColor Yellow }
}
