param([switch]$TestAudio)
$ErrorActionPreference='Stop'
Add-Type -AssemblyName System.Speech
[Console]::OutputEncoding=[Text.UTF8Encoding]::new($false)
$engine=[System.Speech.Recognition.SpeechRecognitionEngine]::new([cultureinfo]'en-US')
$builder=[System.Speech.Recognition.GrammarBuilder]::new()
$builder.Culture=$engine.RecognizerInfo.Culture
$builder.Append([System.Speech.Recognition.Choices]::new([string[]]@('Hey Solace','Hello Solace','Hey Solis')))
$wake=[System.Speech.Recognition.Grammar]::new($builder)
$wake.Name='wake'
$wake.Priority=10
$engine.LoadGrammar($wake)
$dictation=[System.Speech.Recognition.DictationGrammar]::new()
$engine.LoadGrammar($dictation)
function Get-Utterance($mode, $sample) {
    if ($mode -eq 'wake') {
        $wake.Enabled = $true
        $dictation.Enabled = $false
    } else {
        $dictation.Enabled = $true
        $wake.Enabled = $false
    }
    $engine.InitialSilenceTimeout = [timespan]::FromSeconds(10)
    try {
        if ($TestAudio) {
            $stream=[IO.MemoryStream]::new()
            $voice=[System.Speech.Synthesis.SpeechSynthesizer]::new()
            $voice.SetOutputToWaveStream($stream)
            $voice.Speak($sample)
            $voice.SetOutputToNull()
            $voice.Dispose()
            $stream.Position=0
            $engine.SetInputToWaveStream($stream)
        } else {
            $engine.SetInputToDefaultAudioDevice()
            [Console]::WriteLine('MIC_READY')
        }
        $result=$engine.Recognize()
        if ($mode -eq 'wake') {
            if (!$result) {return 'QUIET'}
            if ($result.Grammar.Name -eq 'wake' -and $result.Confidence -ge 0.60) {return 'WAKE'}
            return 'WAIT'
        }
        if ($result) {return $result.Text}
        return ''
    } finally {
        $engine.SetInputToNull()
        if ($TestAudio -and $stream) { $stream.Dispose() }
    }
}
try {
    if ($TestAudio) {
        foreach ($sample in 'What is the weather today','Hey there','Hello everyone','Open Calculator') {
            if ((Get-Utterance wake $sample) -eq 'WAKE') {throw "False wake for $sample"}
        }
        if ((Get-Utterance wake 'Hey Solace') -ne 'WAKE') {throw 'Wake not detected'}
        if ((Get-Utterance wake 'Hello Solace') -ne 'WAKE') {throw 'Alternate wake not detected'}
        $text=Get-Utterance ask 'What time is it'
        if ($text -notmatch 'time') {throw 'Dictation failed'}
        Write-Output 'Wake, unrelated speech and dictation passed.'
        exit 0
    }
    [Console]::WriteLine('READY')
    while ($mode=[Console]::ReadLine()) {
        if ($mode -notin 'wake','ask') {break}
        [Console]::WriteLine([string](Get-Utterance $mode ''))
    }
} finally { $engine.Dispose() }
