"""Exercise WPF against disposable Solace stores and loopback Ollama."""
from pathlib import Path
from unittest.mock import patch
import os
import secrets
import subprocess
import sys
import tempfile

base = Path(__file__).resolve().parent
sys.path.insert(0, str(base / "Solace-0.20.5-rc1-win-x64"))
from system_check import audit, auth, serve, Memory, DocumentIndex
sys.path.insert(0, str(base))
from personal_api import ConversationalProvider, ContextMemory

test = r"""
. .\Desktop-Chat.ps1 -SelfTest
$client.BaseAddress = "http://127.0.0.1:$env:TEST_PORT/api/v1/"
function Click-Button($name) {
    $ui[$name].RaiseEvent([Windows.RoutedEventArgs]::new([Windows.Controls.Button]::ClickEvent))
}
function Wait-Response {
    if (!$state.pending) { throw 'Request missing' }
    $watch = [Diagnostics.Stopwatch]::StartNew()
    while ($state.pending) {
        if ($watch.Elapsed.TotalSeconds -gt 155) { throw 'Timeout' }
        Update-Chat
        Start-Sleep -Milliseconds 50
    }
}
$ui.Token.Password = 'x' * 43
Click-Button Connect
Wait-Response
if ($state.connected) { throw 'Accepted invalid token' }
$ui.Token.Password = $env:TEST_TOKEN
Click-Button Connect
Wait-Response
if (!$state.connected) { throw $ui.Notice.Text }
function Ask-Test($index,$text,$pattern) {
    $ui.Mode.SelectedIndex = $index
    $ui.Draft.Text = $text
    $count = $state.turns.Count
    Click-Button Send
    Wait-Response
    if ($state.turns.Count -ne ($count+1)) { throw $ui.Notice.Text }
    if ($state.turns[-1].answer -notmatch $pattern) { throw "Unexpected response for $index - $($state.turns[-1].answer)" }
    Write-Output "Answer verified for $index"
}
Ask-Test 0 'Explain the water cycle in three short sentences.' 'water|evapor'
if (!$state.firstReplyMs) { throw 'No partial reply displayed' }
Write-Output "First visible text $($state.firstReplyMs) ms, completed $([int]([datetime]::UtcNow - $state.last).TotalMilliseconds) ms"
Click-Button Clear
$ui.Draft.Text = 'Describe a tree in three sentences.'
Click-Button Send
Click-Button Send
if ($state.pending -or $state.request -or !$ui.Draft.Text -or $state.turns.Count) { throw 'Stop did not preserve draft' }
Click-Button Clear
Ask-Test 0 'What is 4 plus 5?' '9|nine'
Ask-Test 0 'What is one more than your previous answer?' '10|ten'
Ask-Test 1 'When does orchard harvest start?' 'April'
Ask-Test 2 'What is the orchard name?' 'pear'
Click-Button Clear
if ($state.turns.Count -or $ui.Messages.Children.Count -or $ui.Draft.CanUndo) { throw 'Reset failed' }
Click-Button Refresh
Wait-Response
if ($ui.Threads.Items.Count) { throw 'Temporary chat persisted' }
$ui.Save.IsChecked = $true
Ask-Test 0 'What is 2 plus 5?' '7|seven'
$key = $state.id
if (!$key) { throw 'Missing saved ID' }
Click-Button Disconnect
$ui.Token.Password = $env:TEST_TOKEN
Click-Button Connect
Wait-Response
Click-Button Refresh
Wait-Response
if ($ui.Threads.Items.Count -ne 1) { throw $ui.Notice.Text }
Click-Button Resume
Wait-Response
if ($state.id -ne $key -or $state.turns.Count -ne 1) { throw $ui.Notice.Text }
Ask-Test 0 'What is 8 plus 1?' '9|nine'
if ($state.id -ne $key) { throw 'Unexpected new chat' }
$state.turns = @($state.turns[0])
$ui.Draft.Text = 'stale draft'
Click-Button Send
Wait-Response
if ($ui.Notice.Text -notlike 'Another session*' -or !$ui.Draft.Text) { throw 'Stale revision handling failed' }
Request-History 'delete' $key
Wait-Response
if ($state.id -or $state.turns.Count -or $ui.Save.IsChecked) { throw 'Delete failed' }
Click-Button Refresh
Wait-Response
if ($ui.Threads.Items.Count) { throw 'Deleted chat remains' }
Write-Output 'Saved chat, reconnect, resume, conflict and deletion passed'
function Wait-Speech {
    for ($i=0; $i -lt 600 -and !$voice.job.Done; $i++) { Start-Sleep -Milliseconds 100 }
    if ($voice.job.Failed) { throw "Synthetic speech failed $($voice.job.TestError)" }
    if (!$voice.job.Done) { throw 'Speech timeout' }
    Update-Voice
}
$voice.output = [IO.MemoryStream]::new()
$state.turns = @(@{answer='What is four plus five?'})
$ui.Speaker.SelectedIndex = 5
Sync-Voice
Click-Button Read
Wait-Speech
$sample = $voice.output.ToArray()
if ($sample.Length -lt 44) { throw 'No speech audio' }
Click-Button Clear
$voice.sample = [IO.MemoryStream]::new($sample)
Click-Button Dictate
Wait-Speech
if ($ui.Draft.Text -notmatch 'four|4' -or $state.pending) { throw 'Dictation failed' }
Click-Button Clear
$voice.output = [IO.MemoryStream]::new()
$voice.sample = [IO.MemoryStream]::new($sample)
$voice.hands = $true
$ui.Speaker.SelectedIndex = 0
Start-Voice listen
Wait-Speech
Wait-Response
if ($voice.phase -ne 'speak' -or $state.turns[-1].answer -notmatch 'nine|9') { throw $ui.Notice.Text }
$voice.sample = [IO.MemoryStream]::new($sample)
Wait-Speech
if ($voice.phase -ne 'listen' -or !$voice.hands) { throw 'Did not resume listening' }
if ($voice.output.Length -lt 44) { throw 'No neural speech' }
Click-Button StopVoice
if ($voice.job -or $voice.hands -or !$ui.Send.IsEnabled) { throw 'Voice stop failed' }
Write-Output 'Synthetic dictation, hands-free reply, playback, resume and stop passed'
$voice.output = [IO.MemoryStream]::new()
Click-Button Read
[SolaceSpeech]::Release()
for ($i=0; $i -lt 100 -and !$voice.job.Done; $i++) { Start-Sleep -Milliseconds 50 }
Update-Voice
if ($voice.job -or $voice.hands -or !$ui.Send.IsEnabled) { throw 'Voice failure left controls busy' }
$voice.output = [IO.MemoryStream]::new()
Click-Button Read
Wait-Speech
if ($voice.output.Length -lt 44) { throw 'Speech worker did not restart' }
Write-Output 'Speech worker interruption and restart passed'
$ui.Draft.Text = 'discard'
Click-Button Disconnect
if ($state.connected -or $ui.Draft.Text -or $client.DefaultRequestHeaders.Authorization) { throw 'Disconnect failed' }
$client.Dispose()
Write-Output 'Desktop chat checks passed'
"""

if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp, patch("auth.secret", return_value=secrets.token_urlsafe(24)):
        root = Path(tmp)
        audit.start(root / "audit.db")
        owner = auth.Owner(root / "owner.auth")
        owner.enroll()
        workspace = root / "workspace"
        workspace.mkdir()
        (workspace / "orchard.txt").write_text("Orchard harvest starts in April.")
        DocumentIndex(workspace, root / "documents.db").index("orchard.txt")
        Memory(root / "memory.db").remember("orchard", "Silver pear")
        token = secrets.token_urlsafe(32)
        with (patch("api.LocalProvider", ConversationalProvider), patch("api.SemanticMemory", ContextMemory),
              serve((owner, owner.login()), root, token, workspace) as port):
            subprocess.run(["powershell.exe", "-NoProfile", "-STA", "-Command", test],
                           cwd=base, check=True, env=dict(os.environ, TEST_PORT=str(port), TEST_TOKEN=token))
