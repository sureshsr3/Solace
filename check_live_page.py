"""Isolated test page. Only targets the Chrome process started for this test."""
from pathlib import Path
import subprocess, sys, tempfile, time
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parent))
import solace_live
import live_screen as s

if __name__ == "__main__":
    exe = s.desktop._target(s.desktop.APPLICATIONS["chrome"]).path
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as directory:
        page = Path(directory)/"test.html"
        page.write_text("""<title>Solace example</title><h1>Sample menu</h1>
            <button style="font-size:36px" onclick="document.title='Sample verified'">Next example</button>
            <input autofocus placeholder="Type here">""")
        proc = subprocess.Popen([str(exe), "--user-data-dir="+directory, "--no-first-run",
            "--no-default-browser-check", "--disable-background-networking",
            "--disable-sync", "--app="+page.as_uri()])
        try:
            paths = {exe:"chrome"}
            for _ in range(60):
                choices = [w for w in s.windows.available(paths) if w.pid==proc.pid and "Solace example" in w.title]
                if choices:
                    break
                time.sleep(.25)
            assert len(choices)==1
            win = choices[0]
            time.sleep(1)
            with patch.object(s.reader.auth,"session_active",return_value=True), patch.object(s,"foreground",return_value=(win,paths)):
                screen=s.Screen()
                # The test harness binds to its own temporary window.
                assert s.foreground()[0] == win, "The test page is not in front"
                def ask(text):
                    assert s.foreground()[0] == win
                    result=screen.handle(text,lambda:None)
                    print(result, flush=True)
                    return result
                assert "activated" in ask("click next example")
                time.sleep(.6)
                assert "Sample verified" in s.windows.win32gui.GetWindowText(win.hwnd)
                print("Confirmed page change")
        finally:
            for w in s.windows.available({exe:"chrome"}):
                if w.pid==proc.pid:
                    s.windows.win32gui.PostMessage(w.hwnd,16,0,0)
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.terminate()



