import os, sys, subprocess, time
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parent))
import solace_live
import live_screen as s

form = """
Add-Type -AssemblyName PresentationFramework
[Windows.Media.RenderOptions]::ProcessRenderMode='SoftwareOnly'
$form=New-Object Windows.Window
$form.Title='Solace sample window'
$form.Width=550
$form.Height=250
$panel=New-Object Windows.Controls.StackPanel
$form.Content=$panel
$label=New-Object Windows.Controls.TextBlock
$label.Text='Sample reading test'
$label.FontSize=30
$button=New-Object Windows.Controls.Button
$button.Content='Next'
$button.FontSize=22
$button.Add_Click({$form.Title='Solace verified'})
$edit=New-Object Windows.Controls.TextBox
$null=$panel.Children.Add($label)
$null=$panel.Children.Add($button)
$null=$panel.Children.Add($edit)
$form.Add_ContentRendered({$form.Activate();$edit.Focus();[Console]::WriteLine(([Windows.Interop.WindowInteropHelper]::new($form)).Handle.ToInt64())})
$form.ShowDialog() | Out-Null
"""
if __name__ == "__main__":
    proc = subprocess.Popen(["powershell.exe","-NoProfile","-STA","-Command",form],
                            stdout=subprocess.PIPE,creationflags=subprocess.CREATE_NO_WINDOW)
    try:
        hwnd = int(proc.stdout.readline())
        time.sleep(.6)
        target = s.windows.inspect(hwnd,{Path(s.windows.psutil.Process(proc.pid).exe()):"sample"})
        assert target and target.pid == proc.pid
        fixture = (target,{Path(s.windows.psutil.Process(proc.pid).exe()):"sample"})
        with patch.object(s.reader.auth,"session_active",return_value=True), patch.object(s,"foreground",return_value=fixture):
            screen = s.Screen()
            def ask(text):
                result = screen.handle(text,lambda:None)
                print(text, result,flush=True)
                return result
            assert "Sample" in ask("read this screen")
            assert "Sample" in ask("what is on my screen?")
            assert "Next" in ask("list buttons")
            assert "activated" in ask("click number one")
            time.sleep(.4)
            assert s.windows.win32gui.GetWindowText(hwnd) == "Solace verified"
            print("Verified button effect")
    finally:
        proc.terminate()
        proc.wait(timeout=5)


