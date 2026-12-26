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
        second=Path(directory)/"second.html"
        second.write_text("<title>Second example</title><h1>Second example</h1>")
        proc = subprocess.Popen([str(exe), "--user-data-dir="+directory, "--no-first-run",
            "--no-default-browser-check", "--disable-background-networking",
            "--disable-sync", page.as_uri(),second.as_uri()])
        try:
            paths = {exe:"chrome"}
            for _ in range(60):
                choices = [w for w in s.windows.available(paths) if w.pid==proc.pid and "example" in w.title]
                if choices:
                    break
                time.sleep(.25)
            assert len(choices)==1
            win = choices[0]
            time.sleep(1)
            screen=s.Screen()
            def check():
                front=s.foreground()[0]
                assert front.pid==proc.pid and front.hwnd==win.hwnd, "Sample Chrome is not foreground"
                return front.title
            for _ in range(160):
                if s.windows.win32gui.GetForegroundWindow()==win.hwnd:
                    break
                time.sleep(.25)
            original=check()
            for text in ("Change the tab to next one", "Previous tab"):
                before=check()
                answer=screen.handle(text,check)
                print(answer,flush=True)
                assert check()!=before and "example" in check()
            assert check()==original
            print("Verified both directions")
        finally:
            for w in s.windows.available({exe:"chrome"}):
                if w.pid==proc.pid:
                    s.windows.win32gui.PostMessage(w.hwnd,16,0,0)
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.terminate()




