using System;
using System.Globalization;
using System.IO;
using System.Diagnostics;
using System.Threading;
using System.Text;
using System.Speech.Recognition;
using System.Speech.Synthesis;

// One utterance per instance. Callbacks publish results for the UI timer.
public sealed class SolaceSpeech : IDisposable {
    SpeechRecognitionEngine mic;
    SpeechSynthesizer speaker;
    Process worker;
    static Process warm;
    public volatile bool Done;
    public bool Failed;
    public string TestError;
    public string Text;

    public void Listen(Stream sample) {
        mic = new SpeechRecognitionEngine(CultureInfo.GetCultureInfo("en-US"));
        mic.LoadGrammar(new DictationGrammar());
        mic.InitialSilenceTimeout = TimeSpan.FromSeconds(10);
        mic.RecognizeCompleted += (sender, e) => {
            Failed = e.Cancelled || e.Error != null;
            if (!Failed && e.Result != null) Text = e.Result.Text;
            Done = true;
        };
        if (sample == null) mic.SetInputToDefaultAudioDevice();
        else mic.SetInputToWaveStream(sample);
        mic.RecognizeAsync(RecognizeMode.Single);
    }

    public void Read(string text, Stream output) {
        speaker = new SpeechSynthesizer();
        if (output == null) speaker.SetOutputToDefaultAudioDevice();
        else speaker.SetOutputToWaveStream(output);
        speaker.SpeakCompleted += (sender, e) => {
            Failed = e.Cancelled || e.Error != null;
            Done = true;
        };
        speaker.SpeakAsync(text);
    }

    // The WPF dispatcher owns the worker. Only one speech job can run at once.
    public static void Prepare(string folder) {
        if (warm != null && !warm.HasExited) return;
        Release();
        var start = new ProcessStartInfo(System.IO.Path.Combine(folder, @".voice\Scripts\python.exe"), "-E -P natural_voice.py worker");
        start.WorkingDirectory = folder;
        start.UseShellExecute = false;
        start.CreateNoWindow = true;
        start.RedirectStandardInput = true;
        start.RedirectStandardOutput = true;
        start.RedirectStandardError = true;
        warm = Process.Start(start);
        warm.BeginErrorReadLine();
    }

    public static void Release() {
        var child = warm;
        warm = null;
        if (child == null) return;
        try { if (!child.HasExited) child.Kill(); }
        catch (InvalidOperationException) { }
        finally { child.Dispose(); }
    }

    public void Narrate(string folder, string text, int voice, int style, int rate, Stream output) {
        Prepare(folder);
        var child = worker = warm;
        ThreadPool.QueueUserWorkItem(delegate {
            try {
                byte[] data = Encoding.UTF8.GetBytes(text);
                var writer = new BinaryWriter(child.StandardInput.BaseStream, Encoding.UTF8, true);
                writer.Write(data.Length);
                writer.Write((byte)voice);
                writer.Write((byte)style);
                writer.Write((byte)rate);
                writer.Write(output != null);
                writer.Write(data);
                writer.Flush();
                var reader = new BinaryReader(child.StandardOutput.BaseStream, Encoding.UTF8, true);
                int size = reader.ReadInt32();
                if (output != null) {
                    if (size <= 44 || size > 67108864) throw new InvalidDataException();
                    byte[] audio = reader.ReadBytes(size);
                    if (audio.Length != size) throw new EndOfStreamException();
                    output.Write(audio, 0, size);
                } else if (size != 0) throw new InvalidDataException();
            } catch (Exception error) { Failed = true; TestError = error.GetType().Name; }
            finally { Done = true; }
        });
    }

    public void Dispose() {
        if (worker != null && worker == warm && (!Done || Failed)) Release();
        worker = null;
        if (mic != null) {
            try { if (!Done) mic.RecognizeAsyncCancel(); }
            finally { mic.Dispose(); mic = null; }
        }
        if (speaker != null) {
            try { if (!Done) speaker.SpeakAsyncCancelAll(); }
            finally { speaker.Dispose(); speaker = null; }
        }
    }
}
