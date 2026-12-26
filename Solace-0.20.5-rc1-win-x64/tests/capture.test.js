// Run from the project root with node --test tests/capture.test.js.
const test = require("node:test");
const assert = require("node:assert/strict");
const vm = require("node:vm");
const fs = require("node:fs");

let Capture;
vm.runInNewContext(fs.readFileSync("web/capture.js", "utf8"), {
  AudioWorkletProcessor: class {
    constructor() {
      this.port = {postMessage: value => this.result = value};
    }
  },
  registerProcessor: (_, processor) => { Capture = processor; }
});

function feed(worklet, seconds, amplitude=0) {
  const samples = new Float32Array(128).fill(amplitude);
  for (let i = 0; i < seconds * 125; i++) {
    if (!worklet.process([[samples]])) break;
  }
}
const automatic = () => new Capture({processorOptions:{automatic:true}});

test("a brief pause stays in the same turn, a longer one submits", () => {
  const worklet = automatic();
  feed(worklet, 0.6, 0.05);
  feed(worklet, 0.8);
  assert.equal(worklet.result, undefined);
  feed(worklet, 0.6, 0.05);
  feed(worklet, 1.5);
  assert.equal(worklet.result.BYTES_PER_ELEMENT, 2);
  assert.ok(worklet.result.length > 3 * 16000);
});
test("quiet input and short clicks end without submission", () => {
  const worklet = automatic();
  feed(worklet, 0.04, 0.1);
  feed(worklet, 12, 0.002);
  assert.equal(worklet.result, "silence");
});
test("continuous sound is discarded at the recording limit", () => {
  const worklet = automatic();
  feed(worklet, 30, 0.2);
  assert.equal(worklet.result, "limit");
});
test("manual dictation waits for the mic button through silence", () => {
  const worklet = new Capture({processorOptions:{automatic:false}});
  feed(worklet, 0.4, 0.08);
  feed(worklet, 14);
  assert.equal(worklet.result, undefined);
  worklet.port.onmessage();
  assert.equal(worklet.result.length, 14.4 * 16000);
});

test("wake mode ignores silence and brief clicks then emits one bounded phrase", () => {
  const worklet = new Capture({processorOptions:{wake:true}});
  feed(worklet, 35);
  feed(worklet, 0.04, 0.1);
  feed(worklet, 2);
  assert.equal(worklet.result, undefined);
  feed(worklet, 1, 0.08);
  feed(worklet, 1);
  assert.ok(worklet.result.length > 2 * 16000);
  assert.ok(worklet.result.length <= 4 * 16000);
});
test("wake mode discards long noise and recovers after quiet", () => {
  const worklet = new Capture({processorOptions:{wake:true}});
  feed(worklet, 10, 0.1);
  feed(worklet, 1);
  assert.equal(worklet.result, undefined);
  feed(worklet, 1, 0.08);
  feed(worklet, 1);
  assert.ok(worklet.result.length);
});

const monitor = () => new Capture({processorOptions:{automatic:true,monitor:true}});

test("quiet playback and isolated clicks never submit or trigger a timeout", () => {
  const worklet = monitor();
  for (let i = 0; i < 4; i++) {
    feed(worklet, 10, 0.006);
    feed(worklet, 0.08, 0.08);
  }
  assert.equal(worklet.result, undefined);
  assert.ok(worklet.used <= 9600);
});

test("sustained sound interrupts once and keeps the initial syllable", () => {
  const worklet = monitor();
  const messages = [];
  worklet.port.postMessage = value => messages.push(value);
  feed(worklet, 2);
  feed(worklet, 0.08, 0.12);
  feed(worklet, 0.04);
  assert.equal(messages.length, 0);
  feed(worklet, 0.16, 0.05);
  assert.deepEqual(messages, ["interrupt"]);
  worklet.port.onmessage({data:"resume"});
  feed(worklet, 0.8, 0.05);
  feed(worklet, 1.4);
  assert.equal(messages.length, 2);
  assert.ok(messages[1].some(value => value > 3500));
  assert.ok(messages[1].length < 16000 * 3);
});

test("natural playback completion resumes ordinary hands-free listening", () => {
  const worklet = monitor();
  feed(worklet, 20);
  worklet.port.onmessage({data:"resume"});
  feed(worklet, 0.6, 0.016);
  feed(worklet, 1.5);
  assert.equal(worklet.result.BYTES_PER_ELEMENT, 2);
});
