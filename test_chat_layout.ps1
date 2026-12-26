$ErrorActionPreference = 'Stop'
. "$PSScriptRoot\Desktop-Chat.ps1" -SelfTest
try {
    $ui.Library.Visibility = $ui.Compose.Visibility = $ui.Remove.Visibility = 'Visible'
    $ui.Disconnect.Visibility = $ui.Clear.Visibility = $ui.Paging.Visibility = 'Visible'
    $ui.Login.Visibility = 'Collapsed'
    $ui.Notice.Text = 'Another session changed this chat. Copy your draft, refresh Saved chats and reopen it.'
    $ui.Draft.Text = (1..6) -join [Environment]::NewLine
    Add-ChatText 'You' 'Sample text' '#FCE2CE'
    foreach ($size in @(@(540,520),@(780,670),@(1060,720))) {
        $w,$h = $size
        Resize-ChatSurface ($h+40) ($w+20)
        foreach ($expanded in @($true,$false)) {
            $ui.Preferences.IsExpanded = $expanded
            $chat.Content.Measure([Windows.Size]::new($w,$h))
            $chat.Content.Arrange([Windows.Rect]::new(0,0,$w,$h))
            $chat.Content.UpdateLayout()
            if ($ui.Scroll.ActualHeight -lt 60 -or $ui.Send.ActualWidth -lt 60 -or $ui.Draft.ActualHeight -lt 30) {
                throw "Chat controls or messages clipped at $w by $h."
            }
        }
    }
    Write-Output 'Six desktop layout checks passed.'
} finally { $client.Dispose() }
