param([switch]$SelfTest, [switch]$Tray)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName PresentationFramework
Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing
$shell = Join-Path $PSHOME 'powershell.exe'
$root = $PSScriptRoot
$homeScript = 'Solace-Home.ps1'
$routes = @{
    Live = @('Start-Live.ps1','')
    Chat = @('Start-Solace.ps1','')
    Terminal = @('Start-Terminal.ps1','')
    Setup = @('Personal-Setup.ps1','')
    Devices = @($homeScript,'-Guided')
    Backup = @($homeScript,'-Backup')
    Health = @($homeScript,'-Check')
}
[xml]$markup = @'
<Window xmlns="http://schemas.microsoft.com/winfx/2006/xaml/presentation"
 Title="Solace" Width="850" Height="700" MinWidth="600" MinHeight="420"
 WindowStartupLocation="CenterScreen" Background="#FAF8F2" Foreground="#302E27"
 FontFamily="Segoe UI" FontSize="15" UseLayoutRounding="True">
 <Window.Resources>
  <Style TargetType="Button">
   <Setter Property="Background" Value="#FFFFFF"/>
   <Setter Property="Foreground" Value="#302E27"/>
   <Setter Property="BorderBrush" Value="#DED9CD"/>
   <Setter Property="Cursor" Value="Hand"/>
   <Setter Property="Margin" Value="5"/>
   <Setter Property="Padding" Value="16,10"/>
   <Setter Property="HorizontalContentAlignment" Value="Stretch"/>
   <Setter Property="Template">
    <Setter.Value>
     <ControlTemplate TargetType="Button">
      <Border Name="tile" Background="{TemplateBinding Background}" BorderBrush="{TemplateBinding BorderBrush}"
       BorderThickness="1" CornerRadius="12" Padding="{TemplateBinding Padding}">
       <ContentPresenter VerticalAlignment="Center"/>
      </Border>
      <ControlTemplate.Triggers>
       <Trigger Property="IsMouseOver" Value="True"><Setter TargetName="tile" Property="BorderBrush" Value="#B54520"/></Trigger>
       <Trigger Property="IsKeyboardFocused" Value="True"><Setter TargetName="tile" Property="BorderBrush" Value="#116BA0"/><Setter TargetName="tile" Property="BorderThickness" Value="3"/></Trigger>
       <Trigger Property="IsPressed" Value="True"><Setter TargetName="tile" Property="Opacity" Value="0.75"/></Trigger>
       <Trigger Property="IsEnabled" Value="False"><Setter TargetName="tile" Property="Opacity" Value="0.55"/></Trigger>
      </ControlTemplate.Triggers>
     </ControlTemplate>
    </Setter.Value>
   </Setter>
  </Style>
 </Window.Resources>
 <DockPanel Margin="28,18">
  <DockPanel DockPanel.Dock="Top" Margin="6,0,6,8">
   <Button Name="Guide" Content="Quick guide" DockPanel.Dock="Right" Padding="14,7"/>
   <Button Name="DesktopChat" Content="Desktop chat" DockPanel.Dock="Right" Padding="14,7" Background="#FCE2CE"/>
   <Path Stroke="#C85029" StrokeThickness="3" VerticalAlignment="Center" Data="M20 1V39 M1 20H39 M6 6L34 34 M6 34L34 6 M13 3L27 37 M3 13L37 27 M3 27L37 13 M13 37L27 3"/>
   <TextBlock FontFamily="Georgia" FontSize="32" FontWeight="Bold" VerticalAlignment="Center" Margin="10,0">Solace</TextBlock>
  </DockPanel>
  <DockPanel DockPanel.Dock="Bottom" Margin="6,8,0,0">
   <Button Name="HideTray" Content="Hide in tray" DockPanel.Dock="Right" Padding="12,6" Margin="0,0,5,0"/>
   <CheckBox Name="AutoStart" Content="Start in tray when I sign in to Windows" VerticalAlignment="Center" FontSize="14"/>
  </DockPanel>
  <Border DockPanel.Dock="Bottom" Background="#EEEAE0" CornerRadius="10" Padding="14,10" Margin="5,10,5,0">
   <TextBlock Name="Status" TextWrapping="Wrap" FontSize="14" AutomationProperties.LiveSetting="Polite">Sign in only in the private terminal. Closing this window leaves open sessions running.</TextBlock>
  </Border>
  <ScrollViewer VerticalScrollBarVisibility="Auto">
   <StackPanel>
    <TextBlock Margin="6,4,0,6" FontWeight="SemiBold" Foreground="#885034" FontSize="13">START A SESSION</TextBlock>
    <UniformGrid Name="Sessions" Columns="3"/>
    <TextBlock Margin="6,16,0,6" FontWeight="SemiBold" Foreground="#885034" FontSize="13">LAPTOP TOOLS</TextBlock>
    <UniformGrid Name="Tools" Columns="2"/>
   </StackPanel>
  </ScrollViewer>
 </DockPanel>
</Window>
'@
$window = [Windows.Markup.XamlReader]::Load([System.Xml.XmlNodeReader]::new($markup))
$status = $window.FindName('Status')
$iconPath = Join-Path $root 'Solace.ico'
$window.Icon = [Windows.Media.Imaging.BitmapFrame]::Create([uri]$iconPath)
$autoStart = $window.FindName('AutoStart')
$startupDir = [Environment]::GetFolderPath('Startup')
$linkArgs = "-NoProfile -STA -WindowStyle Hidden -File `"$root\Solace-Desktop.ps1`" -Tray"
function Test-SolaceStartup($path) {
    if (!(Test-Path -LiteralPath $path)) { return $false }
    $link = (New-Object -ComObject WScript.Shell).CreateShortcut($path)
    if ($link.TargetPath -ne $shell -or $link.Arguments -ne $linkArgs) {
        throw 'An unrelated startup shortcut already uses this name.'
    }
    return $true
}
function Set-SolaceStartup($path, $enabled) {
    if (Test-SolaceStartup $path) {
        if (!$enabled) { Remove-Item -LiteralPath $path -ErrorAction Stop }
    } elseif ($enabled) {
        $link = (New-Object -ComObject WScript.Shell).CreateShortcut($path)
        $link.TargetPath = $shell
        $link.Arguments = $linkArgs
        $link.WorkingDirectory = $root
        $link.IconLocation = "$iconPath,0"
        $link.Description = 'Start the Solace dashboard in the notification area'
        $link.Save()
    }
    if ((Test-SolaceStartup $path) -ne $enabled) { throw 'Startup change did not take effect.' }
}
try {
    if (!$startupDir) { throw 'Missing startup folder.' }
    $startupPath = Join-Path $startupDir 'Solace Desktop Tray.lnk'
    $autoStart.IsChecked = Test-SolaceStartup $startupPath
} catch {
    $autoStart.IsEnabled = $false
    $status.Text = 'Startup controls unavailable. Check your Windows Startup folder.'
}
$autoStart.Add_Click({
    try {
        Set-SolaceStartup $startupPath $autoStart.IsChecked
        $status.Text = if ($autoStart.IsChecked) { 'At sign-in only the dashboard starts in the tray. Chat and voice stay off.' }
                       else { 'Automatic startup is off.' }
    } catch {
        $autoStart.IsChecked = !$autoStart.IsChecked
        $status.Text = 'Could not change automatic startup. Check the Windows Startup folder.'
    }
})
$buttons = @{}
$script:running = $null
$timer = [Windows.Threading.DispatcherTimer]::new()
$timer.Interval = [TimeSpan]::FromMilliseconds(500)

function Start-SolaceAction($key) {
    if ($key -eq 'Workspace') {
        $folder = Join-Path $root 'Solace-0.20.5-rc1-win-x64\workspace'
        if (!(Test-Path -LiteralPath $folder -PathType Container)) { throw 'Document folder is missing.' }
        Invoke-Item -LiteralPath $folder
        return
    }
    if ($key -eq 'Browser') {
        Start-Process 'http://127.0.0.1:8000/'
        return
    }
    if ($script:running) { return }
    $file, $option = $routes[$key]
    $path = Join-Path $root $file
    if (!(Test-Path -LiteralPath $path -PathType Leaf)) { throw "Missing $file" }
    $style = if ($key -eq 'Health') { 'Hidden' } else { 'Normal' }
    $script:running = Start-Process -FilePath $shell -WorkingDirectory $root -WindowStyle $style -PassThru -ArgumentList "-NoProfile -File `"$path`" $option"
    $script:active = $key
    foreach ($name in $routes.Keys) { $buttons[$name].IsEnabled = $false }
    $status.Text = switch ($key) {
        'Live' { 'Sign in in the Live terminal. Say Hey Solace and wait for a tone. Use Ctrl+C in that terminal to stop.' }
        'Chat' { 'Enter your passphrase in the terminal, then choose Desktop chat above and paste the launch token. Stop with Ctrl+C in the terminal.' }
        'Health' { 'Checking dependencies, Ollama and Gemini configuration on this laptop...' }
        default { 'Continue in the private terminal. Close that session to use another tool.' }
    }
    $timer.Start()
}

function Add-SolaceTile($group,$key,$title,$detail,$color) {
    $button = [Windows.Controls.Button]::new()
    $button.Tag = $key
    if ($color) { $button.Background = $color }
    [Windows.Automation.AutomationProperties]::SetName($button,$title)
    $box = [Windows.Controls.StackPanel]::new()
    $label = [Windows.Controls.TextBlock]::new()
    $label.Text = $title
    $label.FontWeight = 'SemiBold'
    $label.FontSize = 18
    $label.TextWrapping = 'Wrap'
    $hint = [Windows.Controls.TextBlock]::new()
    $hint.Text = $detail
    $hint.Foreground = '#59564F'
    $hint.TextWrapping = 'Wrap'
    $hint.Margin = '0,5,0,0'
    [void]$box.Children.Add($label)
    [void]$box.Children.Add($hint)
    $button.Content = $box
    $button.Add_Click({
        try { Start-SolaceAction $this.Tag }
        catch { $status.Text = "Could not open this tool. $($_.Exception.Message)" }
    })
    $buttons[$key] = $button
    [void]$window.FindName($group).Children.Add($button)
}
Add-SolaceTile Sessions Live 'Solace Live' 'Say Hey Solace from other apps. Current questions use web search.' '#FCE2CE'
Add-SolaceTile Sessions Chat 'Start local chat' 'Sign in first. Then choose Desktop chat above for text and voice.'
Add-SolaceTile Sessions Terminal 'AI terminal' 'Desktop commands and Gemini. Use /local to keep questions on this laptop.' '#E2EDE6'
Add-SolaceTile Tools Browser 'Open browser' 'Visit local chat after the server starts.'
Add-SolaceTile Tools Health 'Check laptop' 'Test the local model and configuration.'
Add-SolaceTile Tools Devices 'Voice and desktop' 'Try dictation, playback and app launching.'
Add-SolaceTile Tools Setup 'Personal setup' 'Apply short replies and index the guide.'
Add-SolaceTile Tools Backup 'Backup and recovery' 'Create encrypted copies and test recovery.'
Add-SolaceTile Tools Workspace 'Document folder' 'View the local files available for indexing.'
$timer.Add_Tick({
    if (!$script:running.HasExited) { return }
    $timer.Stop()
    $code = $script:running.ExitCode
    $script:running.Dispose()
    $script:running = $null
    foreach ($name in $routes.Keys) { $buttons[$name].IsEnabled = $true }
    $status.Text = if ($script:active -eq 'Health') {
        if ($code -eq 0) { 'Laptop checks passed. No cloud request was made.' }
        else { 'Check failed. Open Solace Home and choose 3 for details.' }
    } else { 'Terminal closed. Choose another session or tool.' }
})
$window.FindName('DesktopChat').Add_Click({
    try { & "$root\Desktop-Chat.ps1" -Parent $window }
    catch { $status.Text = 'Desktop chat could not open. Use Open browser for local chat.' }
})
$window.FindName('Guide').Add_Click({
    Start-Process -FilePath "$env:SystemRoot\System32\notepad.exe" -ArgumentList "`"$root\START-HERE.md`"" -WindowStyle Normal
})
function Show-SolaceDesktop {
    $target = $window
    if ($window.OwnedWindows.Count) { $target = $window.OwnedWindows[0] }
    if (!$target.IsVisible) { $target.Show() }
    if ($target.WindowState -eq 'Minimized') { $target.WindowState = 'Normal' }
    [void]$target.Activate()
}
function Hide-SolaceDesktop {
    if ($window.OwnedWindows.Count) { Show-SolaceDesktop; return }
    $window.Hide()
    $window.WindowState = 'Normal'
}
$window.FindName('HideTray').Add_Click({ Hide-SolaceDesktop })
$window.Add_StateChanged({ if ($window.WindowState -eq 'Minimized') { Hide-SolaceDesktop } })
$trayIcon = [Windows.Forms.NotifyIcon]::new()
$trayIcon.Icon = [Drawing.Icon]::new($iconPath,32,32)
$trayIcon.Text = 'Solace - open dashboard'
$menu = [Windows.Forms.ContextMenuStrip]::new()
$openItem = $menu.Items.Add('Show Solace')
$chatItem = $menu.Items.Add('Desktop chat')
$checkItem = $menu.Items.Add('Check laptop')
[void]$menu.Items.Add([Windows.Forms.ToolStripSeparator]::new())
$exitItem = $menu.Items.Add('Exit dashboard')
$trayIcon.ContextMenuStrip = $menu
$trayIcon.Add_MouseClick({ if ($_.Button -eq 'Left') { Show-SolaceDesktop } })
$openItem.Add_Click({ Show-SolaceDesktop })
$menu.Add_Opening({
    $checkItem.Enabled = !$script:running -and !$window.OwnedWindows.Count
    $exitItem.Enabled = !$window.OwnedWindows.Count
})
$chatItem.Add_Click({
    Show-SolaceDesktop
    if (!$window.OwnedWindows.Count) {
        $window.FindName('DesktopChat').RaiseEvent([Windows.RoutedEventArgs]::new([Windows.Controls.Button]::ClickEvent))
    }
})
$checkItem.Add_Click({
    Show-SolaceDesktop
    try { Start-SolaceAction Health } catch { $status.Text = 'Unable to launch laptop checks.' }
})
$exitItem.Add_Click({ if (!$window.OwnedWindows.Count) { $window.Close() } })
if ($SelfTest) {
    foreach ($name in $routes.Keys) {
        if (!$buttons[$name] -or !(Test-Path (Join-Path $root $routes[$name][0]))) { throw $name }
    }
    $window.Content.Measure([Windows.Size]::new(780,620))
    $window.Content.Arrange([Windows.Rect]::new(0,0,780,620))
    $window.Content.UpdateLayout()
    foreach ($tile in $buttons.Values) { if (!$tile.ActualWidth) { throw $tile.Tag } }
    $testPath = Join-Path ([IO.Path]::GetTempPath()) ("Solace-" + [guid]::NewGuid() + '.lnk')
    Set-SolaceStartup $testPath $true
    Set-SolaceStartup $testPath $false
    Write-Output 'Dashboard layout, launcher targets and temporary startup shortcut passed.'
    return
}
$lockFile = Join-Path $root '.dashboard.lock'
$sessionLock = [IO.File]::Open($lockFile,'OpenOrCreate','ReadWrite','ReadWrite')
try {
    $sessionLock.Lock(0,1)
} catch [IO.IOException] {
    if (!$Tray) { [IO.File]::SetLastWriteTimeUtc($lockFile,[datetime]::UtcNow) }
    $sessionLock.Dispose()
    $trayIcon.Dispose()
    return
}
$script:lastWake = [IO.File]::GetLastWriteTimeUtc($lockFile)
$wake = [Windows.Threading.DispatcherTimer]::new()
$wake.Interval = [TimeSpan]::FromMilliseconds(650)
$wake.Add_Tick({
    $stamp = [IO.File]::GetLastWriteTimeUtc($lockFile)
    if ($stamp -ne $script:lastWake) {
        $script:lastWake = $stamp
        Show-SolaceDesktop
    }
})
$frame = [Windows.Threading.DispatcherFrame]::new()
$window.Add_Closed({ $frame.Continue = $false })
try {
    $trayIcon.Visible = $true
    $wake.Start()
    if (!$Tray) { $window.Show() }
    [Windows.Threading.Dispatcher]::PushFrame($frame)
} finally {
    $wake.Stop()
    $timer.Stop()
    $trayIcon.Visible = $false
    $trayIcon.Icon.Dispose()
    $trayIcon.Dispose()
    $menu.Dispose()
    $sessionLock.Dispose()
}
