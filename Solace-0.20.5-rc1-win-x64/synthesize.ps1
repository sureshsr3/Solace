# Render plain text into a memory stream. Only the requesting browser plays it.
param([switch]$ListVoices, [switch]$Named)
$ErrorActionPreference = "Stop"
Add-Type -AssemblyName System.Speech
$reader = [System.IO.StreamReader]::new([Console]::OpenStandardInput(), [Text.Encoding]::UTF8)
$audio = [System.IO.MemoryStream]::new()
$voice = [System.Speech.Synthesis.SpeechSynthesizer]::new()
try {
    if ($ListVoices) {
        [Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
        foreach ($installed in $voice.GetInstalledVoices()) {
            if ($installed.Enabled) { [Console]::WriteLine($installed.VoiceInfo.Name) }
        }
        return
    }
    if ($Named) {
        $name = $reader.ReadLine()
        $voice.SelectVoice($name)
        if ($voice.Voice.Name -ne $name) { throw "Voice unavailable" }
    }
    $voice.SetOutputToWaveStream($audio)
    $voice.Rate = [int]$reader.ReadLine()
    $voice.Speak([string]$reader.ReadToEnd())
    $voice.SetOutputToNull()
    $audio.Position = 0
    $audio.CopyTo([Console]::OpenStandardOutput())
} finally {
    $voice.Dispose()
    $audio.Dispose()
    $reader.Dispose()
}
