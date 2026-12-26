param([long]$Handle)
$ErrorActionPreference = "Stop"
Add-Type -AssemblyName UIAutomationClient,UIAutomationTypes,WindowsBase
$element = [Windows.Automation.AutomationElement]::FocusedElement
$root = [Windows.Automation.AutomationElement]::FromHandle([IntPtr]$Handle)
$node = $element
for ($i=0; $i -lt 50 -and $node; $i++) {
    if ([Windows.Automation.Automation]::Compare($node, $root)) { break }
    $node = [Windows.Automation.TreeWalker]::RawViewWalker.GetParent($node)
}
if (!$node -or $i -ge 50) { exit 1 }
$info = $element.Current
if (!$info.HasKeyboardFocus -or $info.IsPassword -or !$info.IsEnabled -or $info.IsOffscreen) { exit 1 }
if ($info.ControlType.ProgrammaticName -notin 'ControlType.Edit','ControlType.Document') { exit 1 }
$pattern = $null
if ($element.TryGetCurrentPattern([Windows.Automation.ValuePattern]::Pattern,[ref]$pattern)) {
    if ($pattern.Current.IsReadOnly) { exit 1 }
} elseif ($info.ControlType.ProgrammaticName -eq 'ControlType.Document') { exit 1 }
[Console]::Write(($element.GetRuntimeId() -join ','))
