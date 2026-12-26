# One window per request. Only the explicit activate mode can invoke a control.
param(
    [Parameter(Mandatory)][ValidateSet("screen","ocr","inspect","activate")][string]$Mode,
    [Parameter(Mandatory)][long]$Handle,
    [Parameter(Mandatory)][int]$ProcessId,
    [Parameter(Mandatory)][int]$ThreadId
)
$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
Add-Type -AssemblyName System.Drawing
Add-Type -TypeDefinition @"
using System;
using System.Runtime.InteropServices;
public static class WindowReader {
    [StructLayout(LayoutKind.Sequential)]
    public struct Rect { public int left, top, right, bottom; }
    [DllImport("user32.dll")] public static extern bool GetClientRect(IntPtr h, out Rect rect);
    [DllImport("user32.dll")] public static extern bool ClientToScreen(IntPtr h, ref Rect point);
    [DllImport("user32.dll")] public static extern int GetWindowThreadProcessId(IntPtr h, out int pid);
    [DllImport("user32.dll")] public static extern bool IsIconic(IntPtr h);
    [DllImport("user32.dll")] public static extern bool IsWindowVisible(IntPtr h);
    [DllImport("user32.dll")] public static extern bool IsWindowEnabled(IntPtr h);
    [DllImport("user32.dll")] public static extern bool IsChild(IntPtr parent, IntPtr child);
    [DllImport("user32.dll", EntryPoint="GetWindowLongW")] static extern int Style(IntPtr h, int index);
    [DllImport("user32.dll", CharSet=CharSet.Unicode)] static extern int GetClassName(IntPtr h, System.Text.StringBuilder name, int max);
    [DllImport("user32.dll", EntryPoint="SendMessageTimeoutW")] static extern IntPtr SendMessageTimeout(
        IntPtr h, uint msg, IntPtr w, IntPtr l, uint flags, uint timeout, out IntPtr value);
    public static bool PushButton(IntPtr parent, IntPtr child, int pid) {
        int owner;
        var name = new System.Text.StringBuilder(64);
        return IsChild(parent,child) && IsWindowVisible(child) && IsWindowEnabled(child)
            && GetWindowThreadProcessId(child,out owner) != 0 && owner == pid
            && GetClassName(child,name,64) > 0 && name.ToString() == "Button"
            && (Style(child,-16) & 15) <= 1;
    }
    public static bool Press(IntPtr parent, IntPtr child, int pid) {
        IntPtr result;
        return PushButton(parent,child,pid) && SendMessageTimeout(child,0xF5,IntPtr.Zero,
            IntPtr.Zero,2,2000,out result) != IntPtr.Zero;
    }
    [DllImport("user32.dll")] public static extern bool PrintWindow(IntPtr h, IntPtr dc, uint flags);
    [DllImport("user32.dll")] static extern IntPtr SetThreadDpiAwarenessContext(IntPtr context);
    // Automation reports physical pixels. Preserve the caller's logical coordinate space.
    public static Rect PhysicalClient(IntPtr h) {
        IntPtr old = SetThreadDpiAwarenessContext(new IntPtr(-4));
        if (old == IntPtr.Zero) throw new InvalidOperationException();
        try {
            Rect r;
            if (!GetClientRect(h, out r) || !ClientToScreen(h, ref r) ||
                    r.right <= 0 || r.bottom <= 0) throw new InvalidOperationException();
            return r;
        } finally { SetThreadDpiAwarenessContext(old); }
    }
}
"@
$hwnd = [IntPtr]::new($Handle)
function Assert-Target {
    $owner = 0
    $thread = [WindowReader]::GetWindowThreadProcessId($hwnd, [ref]$owner)
    if ($owner -ne $ProcessId -or $thread -ne $ThreadId -or ![WindowReader]::IsWindowEnabled($hwnd) -or
        [WindowReader]::IsIconic($hwnd) -or ![WindowReader]::IsWindowVisible($hwnd)) {
        throw "Window changed"
    }
}
function Wait-WinRT($Operation, [Type]$ResultType) {
    $method = [System.WindowsRuntimeSystemExtensions].GetMethods() |
        Where-Object { $_.Name -eq "AsTask" -and $_.IsGenericMethod -and
            $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' } |
        Select-Object -First 1
    $task = $method.MakeGenericMethod($ResultType).Invoke($null, @($Operation))
    $task.GetAwaiter().GetResult()
}
function Read-Client {
    if ($Mode -eq "ocr") {
        Add-Type -AssemblyName System.Runtime.WindowsRuntime
        $null = [Windows.Media.Ocr.OcrEngine,Windows.Foundation,ContentType=WindowsRuntime]
        $null = [Windows.Graphics.Imaging.BitmapDecoder,Windows.Foundation,ContentType=WindowsRuntime]
        $null = [Windows.Graphics.Imaging.SoftwareBitmap,Windows.Foundation,ContentType=WindowsRuntime]
        $engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
        if (!$engine) { throw "No OCR language" }
        if ($width -gt [Windows.Media.Ocr.OcrEngine]::MaxImageDimension -or $height -gt [Windows.Media.Ocr.OcrEngine]::MaxImageDimension) { throw "Too large" }
    }
    $bitmap = [Drawing.Bitmap]::new($width, $height, [Drawing.Imaging.PixelFormat]::Format32bppRgb)
    $stream = [IO.MemoryStream]::new()
    try {
        $graphics = [Drawing.Graphics]::FromImage($bitmap)
        try {
            $dc = $graphics.GetHdc()
            try {
                Assert-Target
                # PW_CLIENTONLY | PW_RENDERFULLCONTENT
                if (![WindowReader]::PrintWindow($hwnd, $dc, 3)) { throw "Capture failed" }
            } finally { $graphics.ReleaseHdc($dc) }
        } finally { $graphics.Dispose() }
        $bitmap.Save($stream, [Drawing.Imaging.ImageFormat]::Bmp)
        $stream.Position = 0
        if ($Mode -eq "screen") {
            Assert-Target
            $stream.CopyTo([Console]::OpenStandardOutput())
            return
        }
        $random = [IO.WindowsRuntimeStreamExtensions]::AsRandomAccessStream($stream)
        $decoder = Wait-WinRT ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($random)) ([Windows.Graphics.Imaging.BitmapDecoder])
        $pixels = Wait-WinRT ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
        $result = Wait-WinRT ($engine.RecognizeAsync($pixels)) ([Windows.Media.Ocr.OcrResult])
        foreach ($line in $result.Lines) {
            $box = @($line.Words)[0].BoundingRect
            Add-Row "text" $line.Text $box.X $box.Y
            if ($rows.Count -ge 100) { break }
        }
    } finally {
        if ($pixels) { $pixels.Dispose() }
        if ($random) { $random.Dispose() }
        $stream.Dispose()
        $bitmap.Dispose()
    }
}
function Add-Row($Kind, $Label, $X, $Y) {
    if ($X -ge 0 -and $Y -ge 0 -and $X -lt $width -and $Y -lt $height) {
        if ($Label.Length -gt 4096) { $Label = "[oversized label withheld]" }
        $rows.Add(@{kind=$Kind; text=[string]$Label; x=[int]$X; y=[int]$Y})
    }
}
function Get-Action($Element) {
    $info = $Element.Current
    if ($info.IsPassword -or $info.IsOffscreen -or !$info.IsEnabled -or
        !$info.Name -or $info.Name.Length -gt 160 -or $info.BoundingRectangle.IsEmpty) { return }
    $kind = $info.ControlType.ProgrammaticName.Split('.')[-1]
    $operation = $null
    $pattern = $null
    if ($kind -in @("Button","Hyperlink","MenuItem") -and
        $Element.TryGetCurrentPattern([Windows.Automation.InvokePattern]::Pattern, [ref]$pattern)) {
        $operation = "invoke"
    } elseif ($kind -eq "TabItem" -and
        $Element.TryGetCurrentPattern([Windows.Automation.SelectionItemPattern]::Pattern, [ref]$pattern)) {
        $operation = "select"
    } elseif ($kind -eq "CheckBox" -and
        $Element.TryGetCurrentPattern([Windows.Automation.TogglePattern]::Pattern, [ref]$pattern)) {
        $operation = "toggle"
    } elseif ($kind -in @("Pane","Button") -and
        [WindowReader]::PushButton($hwnd, [IntPtr]$info.NativeWindowHandle, $ProcessId)) {
        $operation = "press"
    }
    if (!$operation) { return }
    $state = if ($operation -eq "toggle") { $pattern.Current.ToggleState.ToString() } else { "" }
    $runtime = $Element.GetRuntimeId()
    if (!$runtime) { return }
    $identity = @($Handle,$ProcessId,$ThreadId,$root.Current.Name,$info.ProcessId,($runtime -join ","),
        $info.AutomationId,$info.ClassName,$kind,$info.Name,$info.BoundingRectangle.ToString(),
        $operation,$state)
    $bytes = [Text.Encoding]::UTF8.GetBytes((ConvertTo-Json -Compress -InputObject $identity))
    $hash = [BitConverter]::ToString($sha.ComputeHash($bytes)).Replace("-","").ToLowerInvariant()
    return @{id=$hash; operation=$operation; state=$state; pattern=$pattern; handle=$info.NativeWindowHandle; label=$info.Name}
}
function Read-Controls {
    Add-Type -AssemblyName UIAutomationClient,UIAutomationTypes,WindowsBase
    $origin = [WindowReader]::PhysicalClient($hwnd)
    $root = [Windows.Automation.AutomationElement]::FromHandle($hwnd)
    $walker = [Windows.Automation.TreeWalker]::ControlViewWalker
    $pending = [Collections.Queue]::new()
    $pending.Enqueue($root)
    $visited = 0
    $sha = [Security.Cryptography.SHA256]::Create()
    $selected = $null
    while ($pending.Count -and $visited -lt 400 -and $rows.Count -lt 100) {
        $element = $walker.GetFirstChild($pending.Dequeue())
        while ($element -and $visited -lt 400 -and $rows.Count -lt 100) {
            $visited++
            $current = $element.Current
            if (!$current.IsPassword -and !$current.IsOffscreen) {
                $pending.Enqueue($element)
                $kind = $current.ControlType.ProgrammaticName.Split('.')[-1]
                if ($kind -eq "Pane" -and $current.ClassName -in @("Button","Edit","ComboBox","ListBox")) {
                    $kind = $current.ClassName
                }
                $bounds = $current.BoundingRectangle
                if (!$bounds.IsEmpty -and $kind -notin @("Pane","Group","Document","Window","Text","Custom")) {
                    $label = if ($kind -eq "Edit") { "" } else { $current.Name }
                    if (!$current.IsEnabled) { $kind += " disabled" }
                    $x = ($bounds.X + $bounds.Width/2 - $origin.left) * $width / $origin.right
                    $y = ($bounds.Y + $bounds.Height/2 - $origin.top) * $height / $origin.bottom
                    $before = $rows.Count
                    Add-Row $kind $label $x $y
                    if ($rows.Count -gt $before -and $label -and $current.IsEnabled) {
                        $action = Get-Action $element
                        if ($action -and $action.label -ceq $label) {
                            $rows[$before].id = $action.id
                            $rows[$before].operation = $action.operation
                            $rows[$before].state = $action.state
                            if ($Mode -eq "activate" -and $action.id -ceq $requested) {
                                if ($selected) { throw "Duplicate control" }
                                $selected = $element
                            }
                        }
                    }
                }
            }
            $element = $walker.GetNextSibling($element)
        }
    }
    $script:limited = ($visited -ge 400 -or $rows.Count -ge 100)
    if ($Mode -eq "activate") {
        if (!$selected) { throw "Control unavailable" }
        $action = Get-Action $selected
        Assert-Target
        if (!$action -or $action.id -cne $requested) { throw "Control changed" }
        switch ($action.operation) {
            "invoke" { $action.pattern.Invoke() }
            "select" { $action.pattern.Select() }
            "toggle" { $action.pattern.Toggle() }
            "press" {
                if (![WindowReader]::Press($hwnd,[IntPtr]$action.handle,$ProcessId)) { throw "Press failed" }
            }
            default { throw "Unsupported control" }
        }
    }
}
if ($Mode -eq "activate") {
    $requested = [Console]::ReadLine()
    if ($requested -cnotmatch '^[0-9a-f]{64}$') { throw "Invalid control ID" }
}
Assert-Target
$rect = [WindowReader+Rect]::new()
if (![WindowReader]::GetClientRect($hwnd,[ref]$rect)) { throw "No client area" }
$width = $rect.right
$height = $rect.bottom
if ($width -lt 1 -or $height -lt 1 -or [long]$width * $height -gt 16000000) { throw "Invalid dimensions" }
$limited = $false
$rows = [Collections.Generic.List[object]]::new()
if ($Mode -eq "screen") { Read-Client; return }
if ($Mode -eq "ocr") { Read-Client } else { Read-Controls }
if ($Mode -eq "activate") { [Console]::Write('{"activated":true}'); return }
Assert-Target
[Console]::Write((ConvertTo-Json -Compress -Depth 4 -InputObject @{width=$width; height=$height; rows=$rows; limited=$limited}))
