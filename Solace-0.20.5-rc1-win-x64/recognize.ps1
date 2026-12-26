# The only input is raw PCM on stdin. Never open the system microphone.
param([switch]$WakeOnly)
$ErrorActionPreference = "Stop"
Add-Type -AssemblyName System.Speech
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
$audio = [System.IO.MemoryStream]::new()
$engine = $null
try {
    [Console]::OpenStandardInput().CopyTo($audio)
    $audio.Position = 0
    $format = [System.Speech.AudioFormat.SpeechAudioFormatInfo]::new(16000,
        [System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen,
        [System.Speech.AudioFormat.AudioChannel]::Mono)
    $engine = [System.Speech.Recognition.SpeechRecognitionEngine]::new([cultureinfo]"en-US")
    $engine.LoadGrammar([System.Speech.Recognition.DictationGrammar]::new())
    if ($WakeOnly) {
        # Leave dictation enabled so unrelated speech can win over a forced match.
        $builder = [System.Speech.Recognition.GrammarBuilder]::new()
        $builder.Culture = $engine.RecognizerInfo.Culture
        $builder.Append("Hey Solace")
        $grammar = [System.Speech.Recognition.Grammar]::new($builder)
        $grammar.Name = "wake"
        $engine.LoadGrammar($grammar)
    }
    $engine.SetInputToAudioStream($audio, $format)
    # Single recognition stops at the first pause. Collect every utterance up to EOF.
    Register-ObjectEvent $engine SpeechRecognized -SourceIdentifier Phrase
    Register-ObjectEvent $engine RecognizeCompleted -SourceIdentifier Finished
    $engine.InitialSilenceTimeout = [TimeSpan]::FromSeconds(30)
    $engine.RecognizeAsync([System.Speech.Recognition.RecognizeMode]::Multiple)
    $done = Wait-Event -SourceIdentifier Finished -Timeout 36
    if (!$done -or $done.SourceEventArgs.Error) { throw "Dictation failed" }
    $results = @(Get-Event | Where-Object SourceIdentifier -eq Phrase |
        ForEach-Object { $_.SourceEventArgs.Result })
    if ($WakeOnly) {
        if ($results.Count -eq 1 -and $results[0].Grammar.Name -eq "wake" -and $results[0].Confidence -ge 0.70) {
            [Console]::Write("match")
        } else {
            [Console]::Write("miss")
        }
    } else {
        [Console]::Write(($results.Text -join " "))
    }
} finally {
    Unregister-Event -SourceIdentifier Phrase -ErrorAction SilentlyContinue
    Unregister-Event -SourceIdentifier Finished -ErrorAction SilentlyContinue
    if ($engine) { $engine.Dispose() }
    $audio.Dispose()
}
