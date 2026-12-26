class Capture extends AudioWorkletProcessor {
  constructor(options) {
    super();
    this.automatic = options.processorOptions?.automatic;
    this.wake = options.processorOptions?.wake;
    this.monitor = options.processorOptions?.monitor;
    this.activity = 0;
    this.gap = 0;
    this.voiced = 0;
    this.lastSound = 0;
    this.samples = new Int16Array(16000 * (this.wake ? 4 : 30));
    this.used = 0;
    this.port.onmessage = event => {
      if (event?.data === "resume") {
        this.monitor = false;
      } else this.finish();
    };
  }
  finish() {
    if (!this.samples) return;
    const clip = this.samples.slice(0, this.used);
    this.samples = null;
    this.port.postMessage(clip, [clip.buffer]);
  }
  process(inputs) {
    if (!this.samples) return false;
    const channel = inputs[0][0];
    if (channel) {
      if (this.wake) return this.listen(channel);
      if (this.monitor) return this.detectInterruption(channel);
      if (this.automatic) {
        let power = 0;
        for (const sample of channel) power += sample * sample;
        if (power > channel.length * 0.013 ** 2) {
          this.lastSound = this.used;
          this.voiced += channel.length;
        }
        const quiet = this.used - this.lastSound;
        if (this.voiced >= 16000 * 0.15) {
          if (quiet >= 16000 * 1.25) {
            this.finish();
            return false;
          }
        } else {
          if (quiet > 8000) this.voiced = 0;
          if (this.used >= 16000 * 12) {
            this.port.postMessage("silence");
            return false;
          }
        }
      }
      for (const sample of channel) {
        this.samples[this.used++] = Math.max(-32768, Math.min(32767, sample * 32768));
        if (this.used === this.samples.length) {
          if (this.automatic) this.port.postMessage("limit");
          else this.finish();
          return false;
        }
      }
    }
    return true;
  }

  detectInterruption(channel) {
    // Retain only 0.5–0.6 seconds until sustained sound interrupts playback.
    if (this.used >= 9600) {
      this.samples.copyWithin(0, this.used - 8000, this.used);
      this.used = 8000;
    }
    let power = 0;
    for (const sample of channel) {
      power += sample * sample;
      this.samples[this.used++] = Math.max(-32768, Math.min(32767, sample * 32768));
    }
    if (power > channel.length * 0.018 ** 2) {
      this.activity += channel.length;
      this.gap = 0;
    } else {
      this.gap += channel.length;
      if (this.gap > 1600) this.activity = 0;
    }
    if (this.activity >= 3200) {
      this.monitor = false;
      this.voiced = this.activity;
      this.lastSound = this.used;
      this.port.postMessage("interrupt");
    }
    return true;
  }

  listen(channel) {
    let energy = 0;
    for (const sample of channel) energy += sample * sample;
    const loud = energy > channel.length * 0.013 ** 2;
    this.quiet = loud ? 0 : (this.quiet || 0) + channel.length;
    if (this.overflow) {
      if (this.quiet >= 9600) this.overflow = false;
      return true;
    }
    if (loud) this.voiced += channel.length;
    // Keep a short lead-in, even after minutes of silence.
    if (!this.voiced && this.used >= 9600) {
      this.samples.copyWithin(0, this.used - 8000, this.used);
      this.used = 8000;
    }
    if (this.used + channel.length > this.samples.length) {
      this.overflow = true;
      this.used = this.voiced = 0;
      return true;
    }
    for (const sample of channel) {
      this.samples[this.used++] = Math.max(-32768, Math.min(32767, sample * 32768));
    }
    if (this.quiet >= 14400 && this.voiced) {
      if (this.voiced >= 2400) {
        this.finish();
        return false;
      }
      this.voiced = 0;
    }
    return true;
  }
}
registerProcessor("capture", Capture);
