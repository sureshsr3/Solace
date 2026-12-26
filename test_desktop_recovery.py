"""Fault injection for the desktop client. Only an ephemeral loopback fixture is used."""
from collections import Counter
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import subprocess
from threading import Thread


class Fixture(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, body, status=200):
        data = body.encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        self.server.calls[self.path] += 1
        count = self.server.calls[self.path]
        if self.path.endswith("/session"):
            self.reply('{"owner":true}', 503 if count < 3 else 200)
        elif self.path.endswith("/conversations"):
            self.reply("[]", 502 if count <= 3 else 200)
        else:
            self.reply('[{"mode":"local","question":"incomplete"}]')

    def do_DELETE(self):
        self.server.calls["delete"] += 1
        self.reply("{}", 503)

    def do_POST(self):
        q = json.loads(self.rfile.read(int(self.headers["Content-Length"])))["question"]
        self.server.calls[q] += 1
        if q == "interrupted":
            self.reply('{"delta":"unfinished"}\n')
        elif q == "unavailable":
            self.reply("{}", 503)
        elif q == "expired":
            self.reply('{"delta":"partial"}\n{"error":401}\n')
        elif q == "stale":
            self.reply('{"delta":"partial"}\n{"error":409}\n')
        elif q == "wrong-revision":
            self.reply('{"delta":"partial"}\n{"done":true,"revision":8,"id":"' + "a"*32 + '"}\n')
        else:
            self.reply('{"delta":"complete"}\n{"done":true}\n')


TEST = r"""
. .\Desktop-Chat.ps1 -SelfTest
$client.BaseAddress = "http://127.0.0.1:$env:TEST_PORT/api/v1/"
function Wait-Idle {
    $clock = [Diagnostics.Stopwatch]::StartNew()
    while ($state.pending) {
        if ($clock.Elapsed.TotalSeconds -gt 12) { throw 'Controls stayed busy' }
        Update-Chat
        Start-Sleep -Milliseconds 10
    }
    if ($state.preview -or $state.stream -or $state.request -or $state.reader) { throw 'Stream retained' }
}
$ui.Token.Password = 't' * 43
Connect-Chat
Wait-Idle
if (!$state.connected -or $state.readAttempts -ne 3) { throw 'Session did not recover' }
Request-History list
Wait-Idle
if ($state.readAttempts -ne 3 -or $ui.Notice.Text -notmatch '502') { throw 'Retry bound failed' }
Request-History list
Wait-Idle
if ($state.readAttempts -ne 1) { throw 'Retry count did not reset' }
Write-Output 'Transient session recovery and read retry limit passed'
foreach ($q in 'interrupted','unavailable','stale','wrong-revision') {
    $ui.Save.IsChecked = $true
    $ui.Draft.Text = $q
    $voice.hands = $true
    Send-Chat
    Wait-Idle
    if ($voice.hands -or $state.turns.Count -or $ui.Draft.Text -ne $q -or !$ui.Send.IsEnabled) { throw $q }
}
Request-History open ('a' * 32)
Wait-Idle
if ($ui.Draft.Text -ne 'wrong-revision') { throw 'Broken transcript replaced draft' }
Request-History delete ('a' * 32)
Wait-Idle
if (!$state.connected -or !$ui.Draft.Text) { throw 'Failed delete changed the chat' }
Write-Output 'Incomplete stream, stale save, unavailable service and malformed history passed'
Clear-Conversation
for ($i=1; $i -le 100; $i++) {
    $ui.Draft.Text = 'ok'
    Send-Chat
    Wait-Idle
    if ($state.turns.Count -ne $i -or $state.turns[-1].answer -ne 'complete') { throw "Lost turn $i" }
    if ($ui.Messages.Children.Count -gt 50) { throw 'Too many rendered cards' }
}
Show-ChatPage 75
if ($ui.Earlier.IsEnabled -or $ui.Range.Text -ne 'Exchanges 1-25 of 100') { throw 'First page failed' }
Show-ChatPage 0
if ($ui.Later.IsEnabled -or $ui.Range.Text -ne 'Exchanges 76-100 of 100') { throw 'Last page failed' }
$ui.Draft.Text = 'expired'
Send-Chat
Wait-Idle
if ($state.connected -or $client.DefaultRequestHeaders.Authorization -or $state.turns.Count -or $ui.Draft.Text) {
    throw 'Session expiry did not clear private state'
}
Write-Output '100 exchanges in one session and streamed authorization expiry passed'
$client.Dispose()
"""


if __name__ == "__main__":
    with ThreadingHTTPServer(("127.0.0.1", 0), Fixture) as server:
        server.calls = Counter()
        Thread(target=server.serve_forever, daemon=True).start()
        try:
            subprocess.run(["powershell.exe", "-NoProfile", "-STA", "-Command", TEST],
                           cwd=Path(__file__).resolve().parent, timeout=100, check=True,
                           env=dict(os.environ, TEST_PORT=str(server.server_port)))
        finally:
            server.shutdown()
        for operation in ("interrupted", "unavailable", "stale", "wrong-revision", "delete", "expired"):
            if server.calls[operation] != 1:
                raise AssertionError(f"Unexpected count for {operation}")
        if server.calls["ok"] != 100:
            raise AssertionError("Unexpected message replay")
        print("Verified request counts. No duplicated messages or deletes.")
