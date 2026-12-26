param($Parent, [switch]$SelfTest)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName PresentationFramework
Add-Type -AssemblyName System.Net.Http
[xml]$layout = @'
<Window xmlns="http://schemas.microsoft.com/winfx/2006/xaml/presentation"
 Title="Solace | Desktop chat" Width="800" Height="710" MinWidth="560" MinHeight="560"
 WindowStartupLocation="CenterOwner" Background="#FAF8F2" Foreground="#302E27"
 FontFamily="Segoe UI" FontSize="15" UseLayoutRounding="True">
 <Window.Resources>
  <Style TargetType="Button">
   <Setter Property="Padding" Value="14,8"/>
   <Setter Property="Background" Value="#FFFFFF"/>
   <Setter Property="BorderBrush" Value="#D6D0C5"/>
   <Setter Property="Cursor" Value="Hand"/>
  </Style>
 </Window.Resources>
 <DockPanel Name="Surface" Margin="24">
  <DockPanel Name="Header" DockPanel.Dock="Top" Margin="0,0,0,15">
   <Button DockPanel.Dock="Right" Name="Disconnect" Content="Disconnect" Visibility="Collapsed"/>
   <Button DockPanel.Dock="Right" Name="Clear" Content="New chat" Margin="0,0,8,0" Visibility="Collapsed"/>
   <TextBlock FontFamily="Georgia" FontSize="26" FontWeight="Bold" VerticalAlignment="Center">Solace</TextBlock>
  </DockPanel>
  <Border DockPanel.Dock="Top" Name="Login" Background="#FCE2CE" CornerRadius="12" Padding="18">
   <StackPanel>
    <TextBlock FontWeight="SemiBold" FontSize="18">Connect to local chat</TextBlock>
    <TextBlock Margin="0,7,0,12" TextWrapping="Wrap">Choose Start local chat on the dashboard first. Sign in privately in the terminal and paste only the launch token here. Keep the terminal open.</TextBlock>
    <DockPanel>
     <Button DockPanel.Dock="Right" Name="Connect" Content="Connect" Margin="10,0,0,0"/>
     <PasswordBox Name="Token" AutomationProperties.Name="Launch token" MaxLength="256" Padding="8" VerticalContentAlignment="Center"/>
    </DockPanel>
   </StackPanel>
  </Border>
  <StackPanel DockPanel.Dock="Top" Name="Library" Visibility="Collapsed">
   <DockPanel>
    <Button Name="Refresh" DockPanel.Dock="Left" Content="Saved chats" Margin="0,0,8,0"/>
    <Button Name="Resume" DockPanel.Dock="Right" Content="Open" Margin="8,0,0,0"/>
    <ComboBox Name="Threads" AutomationProperties.Name="Saved conversations" VerticalContentAlignment="Center"/>
   </DockPanel>
   <DockPanel Margin="0,8,0,0">
    <Button Name="Remove" DockPanel.Dock="Right" Content="Delete current chat" Foreground="#A13718" Padding="8,4" Visibility="Collapsed"/>
    <CheckBox Name="Save" VerticalAlignment="Center" Content="Save this chat on this laptop"/>
   </DockPanel>
  </StackPanel>
  <TextBlock DockPanel.Dock="Bottom" Name="Notice" Margin="0,10,0,0" TextWrapping="Wrap" FontSize="14" Foreground="#73503B" AutomationProperties.LiveSetting="Polite">Temporary by default. Choose Save before sending your first question.</TextBlock>
  <StackPanel Name="Compose" DockPanel.Dock="Bottom" Visibility="Collapsed">
   <Expander Header="Voice and appearance" Name="Preferences" Margin="0,5">
    <WrapPanel Margin="0,6,0,0">
     <StackPanel Margin="0,0,8,0"><TextBlock Text="Voice"/>
      <ComboBox Name="Speaker" SelectedIndex="0" Width="143" Padding="6" AutomationProperties.Name="Voice">
       <ComboBoxItem>Heart (US)</ComboBoxItem><ComboBoxItem>Bella (US)</ComboBoxItem>
       <ComboBoxItem>Michael (US)</ComboBoxItem><ComboBoxItem>Fenrir (US)</ComboBoxItem>
       <ComboBoxItem>Emma (UK)</ComboBoxItem><ComboBoxItem>Windows</ComboBoxItem>
      </ComboBox>
     </StackPanel>
     <StackPanel Margin="0,0,8,0"><TextBlock Text="Delivery"/>
      <ComboBox Name="Delivery" SelectedIndex="0" Width="136" Padding="6" AutomationProperties.Name="Delivery">
       <ComboBoxItem>Conversational</ComboBoxItem><ComboBoxItem>Calm</ComboBoxItem><ComboBoxItem>Lively</ComboBoxItem>
      </ComboBox>
     </StackPanel>
     <StackPanel Margin="0,0,8,0"><TextBlock Text="Pace"/>
      <ComboBox Name="Pace" SelectedIndex="1" Width="95" Padding="6" AutomationProperties.Name="Pace">
       <ComboBoxItem>Slower</ComboBoxItem><ComboBoxItem>Normal</ComboBoxItem><ComboBoxItem>Faster</ComboBoxItem>
      </ComboBox>
     </StackPanel>
     <StackPanel Margin="0,0,8,0"><TextBlock Text="Theme"/>
      <ComboBox Name="Theme" SelectedIndex="0" Width="96" Padding="6" AutomationProperties.Name="Theme">
       <ComboBoxItem>Paper</ComboBoxItem><ComboBoxItem>Mist</ComboBoxItem><ComboBoxItem>Night</ComboBoxItem>
      </ComboBox>
     </StackPanel>
     <Button Name="Preview" Content="Preview" VerticalAlignment="Bottom" Padding="12,6"/>
    </WrapPanel>
   </Expander>
   <WrapPanel Name="VoiceBar" Margin="0,6,0,0">
    <Button Name="Dictate" Content="Dictate" Padding="10,6"/>
    <Button Name="Read" Content="Read latest" Margin="6,0" Padding="10,6"/>
    <Button Name="Hands" Content="Hands-free" Padding="10,6"/>
    <Button Name="StopVoice" Content="Stop voice" Margin="6,0" Padding="10,6" Foreground="#A13718" IsEnabled="False"/>
    <CheckBox Name="AutoRead" Content="Read replies" VerticalAlignment="Center" Margin="4,4"/>
   </WrapPanel>
   <DockPanel Name="SourceRow" Margin="0,10,0,10">
    <ComboBox DockPanel.Dock="Left" Name="Mode" SelectedIndex="0" Padding="8,5" Width="145" AutomationProperties.Name="Answer source">
     <ComboBoxItem Tag="local">Local AI</ComboBoxItem>
     <ComboBoxItem Tag="documents">Documents</ComboBoxItem>
     <ComboBoxItem Tag="memory">Memory</ComboBoxItem>
    </ComboBox>
    <TextBlock VerticalAlignment="Center" Margin="12,0,0,0" FontSize="13" TextWrapping="Wrap">Enter to send   /   Shift+Enter for a new line</TextBlock>
   </DockPanel>
   <DockPanel>
    <Button Name="Send" DockPanel.Dock="Right" Background="#B34523" Foreground="White" Width="82" Content="Send" Margin="10,0,0,0"/>
    <TextBox Name="Draft" AutomationProperties.Name="Question" TextWrapping="Wrap" AcceptsReturn="True" MinLines="2" MaxLines="6" MaxLength="8000" Padding="10" VerticalScrollBarVisibility="Auto"/>
   </DockPanel>
  </StackPanel>
  <DockPanel Name="Paging" DockPanel.Dock="Top" Visibility="Collapsed" Margin="0,4">
   <Button Name="Earlier" Content="Earlier" Padding="10,3" DockPanel.Dock="Left"/>
   <Button Name="Latest" Content="Latest" Padding="10,3" DockPanel.Dock="Right"/>
   <Button Name="Later" Content="Later" Padding="10,3" DockPanel.Dock="Right" Margin="0,0,5,0"/>
   <TextBlock Name="Range" VerticalAlignment="Center" TextAlignment="Center"/>
  </DockPanel>
  <ScrollViewer Name="Scroll" VerticalScrollBarVisibility="Auto" Margin="0,14,0,0">
   <StackPanel Name="Messages"/>
  </ScrollViewer>
 </DockPanel>
</Window>
'@
$chat = [Windows.Markup.XamlReader]::Load([System.Xml.XmlNodeReader]::new($layout))
if ($Parent) { $chat.Owner = $Parent }
$ui = @{}
foreach ($node in $layout.SelectNodes('//*[@Name]')) { $ui[$node.Name] = $chat.FindName($node.Name) }
function Resize-ChatSurface($height, $width) {
    $small = $height -lt 700 -or $width -lt 650
    $ui.Preferences.FontSize = if ($small) { 13 } else { 15 }
    $ui.Speaker.Width = if ($small) { 118 } else { 143 }
    $ui.Delivery.Width = if ($small) { 125 } else { 136 }
    $ui.Pace.Width = if ($small) { 78 } else { 95 }
    $ui.Theme.Width = if ($small) { 83 } else { 96 }
    $ui.Surface.Margin = if ($small) { '10' } else { '24' }
    $ui.Header.Margin = if ($small) { '0,0,0,4' } else { '0,0,0,15' }
    $ui.SourceRow.Margin = if ($small) { '0,4' } else { '0,10' }
    $ui.Draft.MinLines = if ($small) { 1 } else { 2 }
    $ui.Draft.MaxLines = if ($small) { 2 } else { 6 }
    $ui.Draft.Padding = if ($small) { '5' } else { '10' }
    $ui.Scroll.Margin = if ($small) { '0,4,0,0' } else { '0,14,0,0' }
}
$chat.Add_SizeChanged({ Resize-ChatSurface $_.NewSize.Height $_.NewSize.Width })
$handler = [Net.Http.HttpClientHandler]::new()
$handler.UseProxy = $false
$handler.AllowAutoRedirect = $false
$handler.UseCookies = $false
$client = [Net.Http.HttpClient]::new($handler)
$client.BaseAddress = 'http://127.0.0.1:8000/api/v1/'
$client.Timeout = [TimeSpan]::FromSeconds(150)
$state = @{pending=$null; turns=@(); connected=$false; last=[DateTime]::UtcNow}
$poll = [Windows.Threading.DispatcherTimer]::new()
$poll.Interval = [TimeSpan]::FromMilliseconds(150)
$voice = @{job=$null; hands=$false; phase='off'; sample=$null; output=$null}
$speechSource = Join-Path $PSScriptRoot 'DesktopSpeech.cs'
$prefsPath = Join-Path $PSScriptRoot 'desktop-preferences.json'
$choices = 'Speaker','Delivery','Pace','Theme'
function Set-DesktopTheme {
    $i = $ui.Theme.SelectedIndex
    $chat.Background = @('#FAF8F2','#EAF2F4','#20252C')[$i]
    $ui.Login.Background = if ($i -eq 2) { '#523A31' } else { '#FCE2CE' }
    $chat.Foreground = $ui.Preferences.Foreground = $ui.AutoRead.Foreground = $ui.Save.Foreground = if ($i -eq 2) { '#F7F3EB' } else { '#302E27' }
    $ui.Notice.Foreground = @('#73503B','#345566','#FFD3AA')[$i]
    $ui.Delivery.IsEnabled = $ui.Pace.IsEnabled = $ui.Speaker.SelectedIndex -ne 5
    foreach ($card in $ui.Messages.Children) {
        $card.Background = if ($i -eq 2) { if ($card.Tag -eq '#FCE2CE') { '#523A31' } else { '#333E48' } } else { $card.Tag }
        $card.Child.Children[0].Foreground = if ($i -eq 2) { '#FFC69A' } else { '#835030' }
        $card.Child.Children[1].Foreground = $chat.Foreground
    }
}
if (!$SelfTest -and (Test-Path -LiteralPath $prefsPath)) {
    try {
        $saved = Get-Content -LiteralPath $prefsPath -Raw | ConvertFrom-Json
        foreach ($name in $choices) {
            if ($saved.$name -is [int] -or $saved.$name -is [long]) {
                if ($saved.$name -ge 0 -and $saved.$name -lt $ui[$name].Items.Count) { $ui[$name].SelectedIndex = $saved.$name }
            }
        }
    } catch { $ui.Notice.Text = 'Could not load preferences. Check your voice settings.' }
}
Set-DesktopTheme
foreach ($choice in $choices) {
    $ui[$choice].Add_SelectionChanged({
        Set-DesktopTheme
        if (!$SelfTest) {
            $values = @{}
            foreach ($name in $choices) { $values[$name] = $ui[$name].SelectedIndex }
            try { $values | ConvertTo-Json | Set-Content -LiteralPath $prefsPath -Encoding UTF8 }
            catch { $ui.Notice.Text = 'Settings apply only to this session. Unable to save preferences.' }
        }
    })
}

function Sync-Voice {
    $available = !$voice.job -and !$voice.hands -and !$state.pending
    $ui.Preferences.IsEnabled = $available
    $ui.Dictate.IsEnabled = $ui.Hands.IsEnabled = $ui.AutoRead.IsEnabled = $available
    $ui.Read.IsEnabled = $available -and $state.turns.Count -gt 0
    $ui.StopVoice.IsEnabled = !!($voice.job -or $voice.hands)
    if ($voice.job) {
        $ui.Library.IsEnabled = $ui.Send.IsEnabled = $ui.Mode.IsEnabled = $ui.Clear.IsEnabled = $false
        $ui.Draft.IsReadOnly = $true
    }
}
function Stop-Voice {
    $voice.hands = $false
    $voice.phase = 'off'
    if ($voice.job) {
        try { $voice.job.Dispose() } catch { }
        $voice.job = $null
    }
    Set-ChatBusy ($null -ne $state.pending)
}
function Get-SpokenReply($turn) {
    if ($turn.mode -ne 'documents') { return $turn.answer }
    $spoken = ($turn.answer -split '\r?\nRetrieved sources:\r?\n',2)[0]
    $spoken = ($spoken -replace '\s*\[\d+\]', '').Trim()
    if ($spoken) { return $spoken }
    return 'Please check the sources on screen.'
}
function Start-Voice($phase) {
    if (!$state.connected -or $state.pending -or $voice.job) { return }
    try {
        Initialize-Speech
        $voice.job = [SolaceSpeech]::new()
        $voice.phase = $phase
        $voice.started = [datetime]::UtcNow
        if ($phase -eq 'listen') {
            if ($voice.hands -and $ui.Speaker.SelectedIndex -ne 5) { [SolaceSpeech]::Prepare($PSScriptRoot) }
            if ($SelfTest -and !$voice.sample) { throw 'Missing test input' }
            $voice.job.Listen($voice.sample)
            $ui.Notice.Text = if ($voice.hands) { 'Listening. Pause to send automatically. Escape stops voice.' } else { 'Listening. Pause to finish your draft. Escape cancels.' }
        } else {
            if ($SelfTest -and !$voice.output) { throw 'Missing test output' }
            $line = if ($phase -eq 'preview') { "Hey, good to see you! How was your day? Take your time, I'm listening." } else { Get-SpokenReply $state.turns[-1] }
            if ($ui.Speaker.SelectedIndex -eq 5) {
                $voice.job.Read($line,$voice.output)
            } else {
                $voice.job.Narrate($PSScriptRoot,$line,$ui.Speaker.SelectedIndex,$ui.Delivery.SelectedIndex,$ui.Pace.SelectedIndex,$voice.output)
            }
            $ui.Notice.Text = 'Preparing and speaking locally. Microphone off. Escape stops voice.'
        }
        Sync-Voice
    } catch {
        if ($SelfTest) { throw }
        Stop-Voice
        $ui.Notice.Text = 'Voice unavailable. Check Windows audio devices, microphone access and US English speech.'
    }
}
function Update-Voice {
    if (!$voice.job) { return }
    $limit = if ($voice.phase -eq 'listen') { 30 } else { 180 }
    if (([datetime]::UtcNow - $voice.started).TotalSeconds -ge $limit) {
        Stop-Voice
        $ui.Notice.Text = 'Voice timed out. Select Dictate or Read latest to try again.'
        return
    }
    if (!$voice.job.Done) { return }
    $phase = $voice.phase
    $hands = $voice.hands
    $text = $voice.job.Text
    $failed = $voice.job.Failed
    Stop-Voice
    if ($failed -or ($phase -eq 'listen' -and !$text)) {
        $ui.Notice.Text = if ($phase -eq 'listen') { 'Voice stopped. Check your microphone or try speaking again.' } else { 'Playback failed. Check the output device or choose Windows under Voice and appearance.' }
        return
    }
    if ($phase -eq 'listen') {
        $draft = ($ui.Draft.Text + ' ' + $text).Trim()
        if ($draft.Length -gt 8000) { $ui.Notice.Text = 'Dictation exceeds the draft limit. Shorten the draft first.'; return }
        $ui.Draft.Text = $draft
        $ui.Draft.CaretIndex = $draft.Length
        $ui.Notice.Text = 'Review your draft before sending.'
        if ($hands) { $voice.hands = $true; Send-Chat }
        else { [void]$ui.Draft.Focus() }
    } elseif ($hands) {
        $voice.hands = $true
        Start-Voice listen
    } else { $ui.Notice.Text = 'Playback finished.' }
}

function Clear-Conversation {
    $state.offset = 0
    $ui.Paging.Visibility = 'Collapsed'
    $state.id = ''
    $ui.Save.IsChecked = $false
    $ui.Save.IsEnabled = $true
    $ui.Remove.Visibility = 'Collapsed'
    $state.turns = @()
    $ui.Messages.Children.Clear()
    $ui.Draft.IsUndoEnabled = $false
    $ui.Draft.Clear()
    $ui.Draft.IsUndoEnabled = $true
}
function Set-ChatBusy($busy) {
    $ui.Paging.IsEnabled = !$busy
    $ui.Library.IsEnabled = !$busy
    $ui.Send.IsEnabled = !$busy -or $state.action -eq 'ask'
    $ui.Connect.IsEnabled = $ui.Token.IsEnabled = $ui.Mode.IsEnabled = $ui.Clear.IsEnabled = !$busy
    $ui.Draft.IsReadOnly = $busy
    $ui.Send.Content = if ($busy) { 'Stop' } else { 'Send' }
    Sync-Voice
}
function Initialize-Speech {
    if (!('SolaceSpeech' -as [type])) {
        Add-Type -AssemblyName System.Speech
        Add-Type -Path $speechSource -ReferencedAssemblies ([System.Speech.Synthesis.SpeechSynthesizer].Assembly.Location)
    }
}
function Close-ReplyStream {
    if ($state.reader) { $state.reader.Dispose() }
    if ($state.stream) {
        $state.stream.Dispose()
        $state.stream = $null
    }
    if ($state.request) {
        $state.request.Dispose()
        $state.request = $null
    }
    if ($state.preview) {
        $ui.Messages.Children.Remove($state.preview)
        $state.preview = $null
    }
    $state.reader = $null
    $state.partial = $null
}
function Disconnect-Chat($message) {
    Stop-Voice
    if ('SolaceSpeech' -as [type]) { [SolaceSpeech]::Release() }
    $ui.AutoRead.IsChecked = $false
    $client.CancelPendingRequests()
    Close-ReplyStream
    $state.pending = $null
    $state.retryWaiting = $false
    $state.connected = $false
    $client.DefaultRequestHeaders.Clear()
    $ui.Threads.Items.Clear()
    $state.target = ''
    $ui.Library.Visibility = 'Collapsed'
    $ui.Token.Clear()
    Clear-Conversation
    Set-ChatBusy $false
    $ui.Login.Visibility = 'Visible'
    $ui.Compose.Visibility = $ui.Clear.Visibility = $ui.Disconnect.Visibility = 'Collapsed'
    $ui.Notice.Text = $message
}
function Add-ChatText($who,$text,$color) {
    $card = [Windows.Controls.Border]::new()
    $card.Background = $color
    $card.Tag = $color
    $card.CornerRadius = '12'
    $card.Margin = '0,0,6,10'
    $card.Padding = '15,11'
    $panel = [Windows.Controls.StackPanel]::new()
    $label = [Windows.Controls.TextBlock]::new()
    $label.FontWeight = 'SemiBold'
    $label.Foreground = '#835030'
    $label.Text = $who
    $body = [Windows.Controls.TextBox]::new()
    $body.IsReadOnly = $true
    $body.Background = 'Transparent'
    $body.BorderThickness = '0'
    $body.TextWrapping = 'Wrap'
    $body.Margin = '0,4,0,0'
    $body.Text = $text
    [void]$panel.Children.Add($label)
    [void]$panel.Children.Add($body)
    $card.Child = $panel
    [void]$ui.Messages.Children.Add($card)
    if ($ui.Theme.SelectedIndex -eq 2) {
        $card.Background = if ($color -eq '#FCE2CE') { '#523A31' } else { '#333E48' }
        $label.Foreground = '#FFC69A'
        $body.Foreground = $chat.Foreground
    }
    $ui.Scroll.ScrollToEnd()
}
$pageSize = 25
function Update-PageControls {
    $count = $state.turns.Count
    if ($count -le $pageSize) { $ui.Paging.Visibility = 'Collapsed'; return }
    $ui.Paging.Visibility = 'Visible'
    $end = $count - $state.offset
    $start = [Math]::Max(1, $end - $pageSize + 1)
    $ui.Range.Text = "Exchanges $start-$end of $count"
    $ui.Earlier.IsEnabled = $start -gt 1
    $ui.Latest.IsEnabled = $ui.Later.IsEnabled = $state.offset -gt 0
}
function Show-ChatPage([int]$offset) {
    $count = $state.turns.Count
    if ($offset -lt 0 -or $offset -ge $count) { return }
    $state.offset = $offset
    $ui.Messages.Children.Clear()
    $end = $count - $offset
    for ($i=[Math]::Max(0,$end-$pageSize); $i -lt $end; $i++) {
        $turn = $state.turns[$i]
        Add-ChatText 'You' $turn.question '#FCE2CE'
        Add-ChatText ("Solace   /   " + $turn.mode) $turn.answer '#FFFFFF'
    }
    Update-PageControls
}
$ui.Earlier.Add_Click({ Show-ChatPage ($state.offset + $pageSize) })
$ui.Later.Add_Click({ Show-ChatPage ($state.offset - $pageSize) })
$ui.Latest.Add_Click({ Show-ChatPage 0 })
function Start-ChatRead($path) {
    $state.readPath = $path
    $state.readAttempts = 1
    $state.retryWaiting = $false
    $state.readStarted = [Diagnostics.Stopwatch]::StartNew()
    $state.pending = $client.GetAsync($path)
}
function Continue-ChatRead {
    # Only these idempotent requests can be repeated. Never replay a turn or deletion.
    if ($state.action -notin 'login','list','open') { return $false }
    if ($state.readStarted.Elapsed.TotalSeconds -ge 20 -and !$state.pending.IsCompleted) {
        $client.CancelPendingRequests()
        $state.pending = $null
        $state.retryWaiting = $false
        if (!$state.connected) { $client.DefaultRequestHeaders.Clear() }
        Set-ChatBusy $false
        $ui.Notice.Text = 'Local server timed out. Check the terminal and try again.'
        return $true
    }
    if (!$state.pending.IsCompleted) { return $true }
    if ($state.retryWaiting) {
        $state.retryWaiting = $false
        $state.readAttempts++
        $state.pending = $client.GetAsync($state.readPath)
        return $true
    }
    if ($state.readAttempts -ge 3 -or $state.pending.IsCanceled) { return $false }
    if ($state.pending.IsFaulted) {
        if ($state.pending.Exception.GetBaseException() -isnot [IO.IOException] -and
            $state.pending.Exception.GetBaseException() -isnot [Net.Sockets.SocketException] -and
            $state.pending.Exception.GetBaseException() -isnot [Net.WebException]) { return $false }
    } else {
        $reply = $state.pending.Result
        if ([int]$reply.StatusCode -notin 408,502,503,504 -or $reply.Headers.RetryAfter) { return $false }
        $reply.Dispose()
    }
    $state.retryWaiting = $true
    $state.pending = [Threading.Tasks.Task]::Delay(500 * $state.readAttempts)
    $ui.Notice.Text = "Local server unavailable. Retrying read ($($state.readAttempts) of 2)..."
    return $true
}
function Connect-Chat {
    if ($state.pending -or $state.connected) { return }
    $state.action = 'login'
    $key = $ui.Token.Password.Trim()
    $ui.Token.Clear()
    if ($key -cnotmatch '^[A-Za-z0-9_-]{43}$') { $ui.Notice.Text = 'Paste the complete launch token from the terminal.'; return }
    $client.DefaultRequestHeaders.Authorization = [Net.Http.Headers.AuthenticationHeaderValue]::new('Bearer',$key)
    Start-ChatRead 'session'
    Set-ChatBusy $true
    $ui.Notice.Text = 'Checking the local session...'
}
function Get-Excerpt([string]$text,$limit) {
    if ($text.Length -le $limit) { return $text }
    if ([char]::IsHighSurrogate($text[$limit-1])) { $limit-- }
    return $text.Substring(0,$limit)
}
function Request-History($action,$id='') {
    if (!$state.connected -or $state.pending) { return }
    if ($action -ne 'list' -and $id -cnotmatch '^[a-f0-9]{32}$') { return }
    $state.action = $action
    $state.target = $id
    $state.last = [DateTime]::UtcNow
    switch ($action) {
        'list' { Start-ChatRead 'conversations' }
        'open' { Start-ChatRead "conversations/$id" }
        'delete' { $state.pending = $client.DeleteAsync("conversations/$id") }
    }
    Set-ChatBusy $true
    $ui.Notice.Text = 'Updating saved chats...'
}
function Show-SavedChat($id) {
    $state.id = $id
    $ui.Save.IsChecked = $true
    $ui.Save.IsEnabled = $false
    $ui.Remove.Visibility = 'Visible'
    $ui.Notice.Text = "Saved on this laptop. Exchanges in this chat: $($state.turns.Count)"
}
function Send-Chat {
    if (!$state.connected -or $state.pending -or $voice.job) { return }
    $question = $ui.Draft.Text.Trim()
    if (!$question) { return }
    if ($state.offset) { Show-ChatPage 0 }
    $mode = $ui.Mode.SelectedItem.Tag
    $history = @($state.turns | Where-Object { $_.mode -eq $mode } | Select-Object -Last 4 | ForEach-Object {
        @{question=(Get-Excerpt $_.question 800);answer=(Get-Excerpt $_.answer 1600)}
    })
    $state.action = 'ask'
    $voice.silent = $false
    $body = @{question=$question;mode=$mode}
    $path = 'chat'
    if ($ui.Save.IsChecked) {
        $path = 'conversations'
        $body.id = [string]$state.id
        $body.revision = $state.turns.Count
    } else { $body.history = $history }
    $json = ConvertTo-Json -InputObject $body -Depth 5 -Compress
    $data = [Net.Http.StringContent]::new($json,[Text.Encoding]::UTF8,'application/json')
    $state.last = [DateTime]::UtcNow
    if ($mode -eq 'local') {
        $state.request = [Net.Http.HttpRequestMessage]::new([Net.Http.HttpMethod]::Post,"$path/stream")
        $state.request.Content = $data
        $state.pending = $client.SendAsync($state.request,[Net.Http.HttpCompletionOption]::ResponseHeadersRead)
    } else {
        $state.pending = $client.PostAsync($path,$data)
    }
    if ($ui.AutoRead.IsChecked -and $ui.Speaker.SelectedIndex -ne 5) {
        try { Initialize-Speech; [SolaceSpeech]::Prepare($PSScriptRoot) } catch { }
    }
    $state.waitShown = 0
    Set-ChatBusy $true
    $ui.Notice.Text = 'Thinking on this laptop...'
}
function Read-ReplyFrames {
    # Bound the work on each UI tick so Stop and Disconnect stay responsive.
    for ($n=0; $n -lt 64 -and $state.pending.IsCompleted; $n++) {
        $line = $state.pending.GetAwaiter().GetResult()
        if (!$line) { throw 'Stream ended early' }
        $packet = ConvertFrom-Json -InputObject $line
        if ($packet.error) {
            $state.stream.StatusCode = [Net.HttpStatusCode][int]$packet.error
            return $packet
        }
        if ($packet.done) {
            if ($packet.done -isnot [bool] -or !$state.partial.ToString().Trim()) { throw 'Incomplete reply' }
            return @{answer=$state.partial.ToString(); id=$packet.id; revision=$packet.revision}
        }
        if ($packet.delta -isnot [string]) { throw 'Invalid stream' }
        [void]$state.partial.Append($packet.delta)
        if ($state.partial.Length -gt 262144) { throw 'Reply too large' }
        $state.pending = $state.reader.ReadLineAsync()
    }
    if ($state.partial.Length) {
        if (!$state.preview) {
            Add-ChatText 'Solace   /   Writing...' '' '#FFFFFF'
            $state.preview = $ui.Messages.Children[$ui.Messages.Children.Count-1]
            $state.firstReplyMs = [int]([datetime]::UtcNow - $state.last).TotalMilliseconds
        }
        $state.preview.Child.Children[1].Text = $state.partial.ToString()
        $ui.Scroll.ScrollToEnd()
    }
}
function Update-Chat {
    if ($state.connected -and ([DateTime]::UtcNow - $state.last).TotalSeconds -ge 300) {
        Disconnect-Chat 'Session timed out. Restart local chat for a fresh token.'
        return
    }
    if (!$state.pending) { return }
    if (Continue-ChatRead) { return }
    if ($state.request -and ([datetime]::UtcNow - $state.last).TotalSeconds -ge 150) {
        $ui.Send.RaiseEvent([Windows.RoutedEventArgs]::new([Windows.Controls.Button]::ClickEvent))
        $ui.Notice.Text = 'Reply timed out. Your draft is still available. Check saved chats before retrying.'
        return
    }
    if (!$state.pending.IsCompleted) {
        if ($state.action -eq 'ask') {
            $elapsed = [int][Math]::Floor(([datetime]::UtcNow - $state.last).TotalSeconds)
            if ($elapsed -ge $state.waitShown + 5) {
                $state.waitShown = $elapsed
                $ui.Notice.Text = "$($ui.Mode.SelectedItem.Content) working for $elapsed seconds. Stop keeps your draft."
            }
        }
        return
    }
    $streamResult = $null
    if ($state.request) {
        try {
            if (!$state.stream) {
                $state.stream = $state.pending.GetAwaiter().GetResult()
                if ($state.stream.IsSuccessStatusCode) {
                    $state.reader = [IO.StreamReader]::new($state.stream.Content.ReadAsStreamAsync().GetAwaiter().GetResult(),[Text.Encoding]::UTF8)
                    $state.partial = [Text.StringBuilder]::new()
                    $state.pending = $state.reader.ReadLineAsync()
                }
            }
            if ($state.stream.IsSuccessStatusCode) {
                $streamResult = Read-ReplyFrames
                if (!$streamResult) { return }
            }
        } catch {
            $state.pending = $null
            Close-ReplyStream
            Stop-Voice
            $ui.Notice.Text = 'Reply interrupted. Draft retained. Check saved chats before retrying.'
            return
        }
    }
    $task = $state.pending
    $state.pending = $null
    $response = $null
    Set-ChatBusy $false
    try {
        if ($state.stream) { $response = $state.stream }
        else { $response = $task.GetAwaiter().GetResult() }
        if ([int]$response.StatusCode -in 401,403) {
            Disconnect-Chat 'Access denied or expired. Check the launch token and session.'
            return
        }
        if (!$response.IsSuccessStatusCode) {
            $ui.Notice.Text = "Local request failed (HTTP $([int]$response.StatusCode)). Check the source or Ollama."
            switch ([int]$response.StatusCode) {
                409 { $ui.Notice.Text = 'Another session changed this chat. Copy your draft, refresh Saved chats and reopen it.' }
                404 { $ui.Notice.Text = 'Chat unavailable. Refresh Saved chats or start a new chat.' }
                422 { $ui.Notice.Text = 'Request rejected. Check for sensitive information or invalid input.' }
            }
            if (!$state.connected) { $client.DefaultRequestHeaders.Clear() }
            return
        }
        if ($state.action -eq 'delete') {
            Clear-Conversation
            $ui.Threads.Items.Clear()
            $ui.Notice.Text = 'Chat deleted. New temporary chat.'
            return
        }
        if ($streamResult) {
            $result = $streamResult
            Close-ReplyStream
        } else {
            $result = ConvertFrom-Json -InputObject ($response.Content.ReadAsStringAsync().GetAwaiter().GetResult())
        }
        if ($state.action -eq 'list') {
            $ui.Threads.Items.Clear()
            foreach ($entry in $result) {
                $item = [Windows.Controls.ComboBoxItem]::new()
                $item.Tag = $entry.id
                $date = ([datetimeoffset]::Parse($entry.updated)).ToLocalTime().ToString('MMM d, HH:mm')
                $item.Content = "$date   " + ($entry.title -replace '\s+', ' ')
                $item.ToolTip = $item.Content
                [void]$ui.Threads.Items.Add($item)
            }
            if ($ui.Threads.Items.Count) {
                $ui.Threads.SelectedIndex = 0
                $ui.Notice.Text = 'Select a conversation and choose Open. Most recent first.'
            } else { $ui.Notice.Text = 'No saved chats yet.' }
            return
        }
        if ($state.action -eq 'open') {
            if (!$result) { throw 'Empty conversation' }
            foreach ($turn in $result) {
                if ($turn.mode -notin 'local','memory','documents' -or
                    $turn.answer -isnot [string] -or $turn.question -isnot [string]) { throw 'Invalid saved exchange' }
            }
            Clear-Conversation
            $state.turns = @($result)
            Show-ChatPage 0
            foreach ($option in $ui.Mode.Items) {
                if ($option.Tag -eq $state.turns[-1].mode) { $ui.Mode.SelectedItem = $option }
            }
            Show-SavedChat $state.target
            Sync-Voice
            return
        }
        if (!$state.connected) {
            if ($result.owner -isnot [bool] -or !$result.owner) { Disconnect-Chat 'Use the owner launch token.'; return }
            $state.connected = $true
            $ui.Library.Visibility = 'Visible'
            $state.last = [DateTime]::UtcNow
            $ui.Login.Visibility = 'Collapsed'
            $ui.Compose.Visibility = $ui.Clear.Visibility = $ui.Disconnect.Visibility = 'Visible'
            Add-ChatText 'Solace' 'What would you like to ask? Choose Documents to search your indexed files or Memory to use saved facts.' '#E2EDE6'
        } else {
            if ($result.answer -isnot [string] -or !$result.answer.Trim()) { throw 'Invalid answer' }
            if ($ui.Save.IsChecked -and ($result.id -cnotmatch '^[a-f0-9]{32}$' -or
                ($state.id -and $state.id -ne $result.id) -or $result.revision -ne ($state.turns.Count + 1))) {
                throw 'Unconfirmed saved reply'
            }
            $q = $ui.Draft.Text.Trim()
            $state.turns += @{mode=$ui.Mode.SelectedItem.Tag;question=$q;answer=$result.answer}
            Add-ChatText 'You' $q '#FCE2CE'
            Add-ChatText ("Solace   /   " + $ui.Mode.SelectedItem.Content) $result.answer '#FFFFFF'
            while ($ui.Messages.Children.Count -gt 2 * $pageSize) { $ui.Messages.Children.RemoveAt(0) }
            Update-PageControls
            $ui.Draft.Clear()
        }
        if ($ui.Save.IsChecked) {
            Show-SavedChat $result.id
            $ui.Threads.Items.Clear()
        } else {
            $ui.Save.IsEnabled = !$state.turns.Count
            $ui.Notice.Text = 'Temporary chat. Each source uses its own last four exchanges.'
        }
        [void]$ui.Draft.Focus()
        Sync-Voice
        if ($state.action -eq 'ask' -and !$voice.silent -and ($voice.hands -or $ui.AutoRead.IsChecked) -and ($SelfTest -or $chat.IsActive)) {
            Start-Voice speak
        }
    } catch {
        if (!$state.connected) { $client.DefaultRequestHeaders.Clear() }
        $ui.Notice.Text = if ($state.action -eq 'delete' -or ($state.action -eq 'ask' -and $ui.Save.IsChecked)) {
            'Unable to confirm changes. Refresh Saved chats before retrying.'
        } else { 'Request failed. Check the local terminal and try again.' }
    } finally {
        if ($state.request) { Close-ReplyStream }
        if ($response) { $response.Dispose() }
        if ($voice.hands -and !$voice.job) { Stop-Voice }
    }
}
$ui.Mode.Add_SelectionChanged({
    if ($state.connected -and !$state.pending) {
        $ui.Notice.Text = switch ($ui.Mode.SelectedItem.Tag) {
            'memory' { 'Ask about a saved preference by name, then try "What was it again?"' }
            'documents' { 'Answers use your indexed documents. Check the cited passages.' }
            default { 'Local AI uses the recent Local AI exchanges in this chat.' }
        }
    }
})
$ui.Save.Add_Click({
    $ui.Notice.Text = if ($ui.Save.IsChecked) { 'Completed exchanges will be saved in encrypted local history.' } else { 'Temporary chat. This conversation will not be saved.' }
})
$ui.Refresh.Add_Click({ Request-History 'list' })
$ui.Resume.Add_Click({
    if (!$ui.Threads.SelectedItem) { $ui.Notice.Text = 'Choose Saved chats first.'; return }
    if ($ui.Draft.Text -or (!$state.id -and $state.turns.Count)) {
        if ([Windows.MessageBox]::Show($chat,'Discard this draft or temporary conversation and open the selected chat?','Open saved chat','YesNo','Question','No') -ne 'Yes') { return }
    }
    Request-History 'open' $ui.Threads.SelectedItem.Tag
})
$ui.Remove.Add_Click({
    if ($state.id -and [Windows.MessageBox]::Show($chat,'Delete this entire conversation and draft? Existing backups may retain copies.','Delete current chat','YesNo','Warning','No') -eq 'Yes') {
        Request-History 'delete' $state.id
    }
})
$ui.Connect.Add_Click({ Connect-Chat })
$ui.Token.Add_KeyDown({ if ($_.Key -eq 'Return' -and !$state.pending) { Connect-Chat } })
$ui.Disconnect.Add_Click({ Disconnect-Chat 'Disconnected here. Stop the server separately with Ctrl+C.' })
$ui.Clear.Add_Click({ Clear-Conversation; Sync-Voice; $ui.Notice.Text = 'New temporary chat.' })
$ui.Send.Add_Click({
    if ($state.pending) {
        Stop-Voice
        $client.CancelPendingRequests()
        Close-ReplyStream
        $state.pending = $null
        Set-ChatBusy $false
        $ui.Notice.Text = 'Stopped. Your draft is ready to edit.'
        if ($ui.Save.IsChecked) { $ui.Notice.Text = 'Stopped waiting. Check Saved chats before retrying because the server may finish saving.' }
    } else { Send-Chat }
})
$ui.Draft.Add_PreviewKeyDown({
    if ($_.Key -eq 'Return' -and [Windows.Input.Keyboard]::Modifiers -eq 'None') {
        $_.Handled = $true
        Send-Chat
    }
})
$ui.Preview.Add_Click({ Start-Voice preview })
$ui.Dictate.Add_Click({ Start-Voice listen })
$ui.Read.Add_Click({ if ($state.turns.Count) { Start-Voice speak } })
$ui.Hands.Add_Click({
    if ($ui.Draft.Text) { $ui.Notice.Text = 'Send or clear your draft first.'; return }
    $saving = if ($ui.Save.IsChecked) { 'Saving is ON.' } else { 'This chat is temporary.' }
    $prompt = "Nearby speech can be sent automatically to the selected local source. Replies play aloud and the microphone resumes after playback. $saving Press Escape to stop. Start now?"
    if ([Windows.MessageBox]::Show($chat,$prompt,'Hands-free conversation','YesNo','Question','No') -eq 'Yes' -and $state.connected) {
        $voice.hands = $true
        Start-Voice listen
    }
})
function Cancel-Voice {
    if ($voice.job -or $voice.hands) {
        if ($state.pending) { $voice.silent = $true }
        Stop-Voice
        $ui.Notice.Text = if ($state.pending) { 'Voice stopped. The sent question is still processing.' } else { 'Voice stopped.' }
    }
}
$ui.StopVoice.Add_Click({ Cancel-Voice })
$chat.Add_PreviewKeyDown({ if ($_.Key -eq 'Escape') { Cancel-Voice } })
$chat.Add_Deactivated({ Cancel-Voice })
$poll.Add_Tick({ Update-Chat; Update-Voice })
if ($SelfTest) { return }
try {
    $poll.Start()
    [void]$chat.ShowDialog()
} finally {
    $poll.Stop()
    Disconnect-Chat ''
    $client.Dispose()
}
