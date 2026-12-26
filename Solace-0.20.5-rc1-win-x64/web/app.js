"use strict";
const $ = id => document.getElementById(id);
const dialog = $("login").closest("dialog");
let turns = [], thread = null;
let generation = null;
let voice = null;
let playback = null;
const defaults = {voice:"", rate:0, volume:100};
let preferences = defaults;
let hands = null;
const handsButton = $("handsFree");

function setHandsUI(active) {
  document.body.classList.toggle("hands", active);
  handsButton.setAttribute("aria-pressed", String(active));
  handsButton.querySelector("span").textContent = hands?.wake ? "Stop listening" :
    active ? "End hands-free" : "Start hands-free";
  for (const id of ["composer","save","history","clear","ideas"]) $(id).inert = active;
}

function endHands(notice = "Hands-free mode ended.") {
  if (!hands) return;
  clearTimeout(hands.limit);
  clearTimeout(hands.restart);
  hands = null;
  cancelVoice();
  generation?.abort();
  stopReading();
  setHandsUI(false);
  $("wake").disabled = handsButton.disabled = pending;
  $("notice").textContent = notice;
}

handsButton.onclick = () => startHands(false);
$("wake").onclick = () => startHands(true);
function startHands(wake) {
  if (hands) return endHands();
  if (!session || pending || voice || document.hidden) return;
  if (question.value.trim()) {
    $("notice").textContent = "Send or clear your draft before starting hands-free mode.";
    return;
  }
  stopReading();
  const saving = $("save").checked ? "This chat will be saved on this laptop." : "This chat is temporary.";
  const barge = $("barge").checked;
  const listening = barge ?
    "The microphone stays on during replies. Use headphones to avoid sending speaker audio as a question. " :
    "The mic will reopen after each reply. ";
  const intro = wake ? "Keep the mic on to check short sounds locally for “Hey Solace”? A match, including a false match, starts hands-free mode using " :
    "Start hands-free mode using ";
  if (!confirm(intro + mode + "? Nearby speech will be sent automatically after a pause. " +
               "Replies will play aloud. " + listening + saving +
               " Press Escape to end. Maximum session time is five minutes.")) return;
  if (document.hidden || !session) return;
  hands = {wake, barge, limit:setTimeout(() => endHands("Five-minute voice session ended."), 300000)};
  setHandsUI(true);
  startCapture();
};
document.addEventListener("visibilitychange", () => { if (document.hidden) endHands(); });
document.addEventListener("keydown", e => { if (e.key === "Escape") endHands(); });
const question = $("question");
const modes = [...$("modes").children];
const prompts = {
  local: ["Help me plan my day. My priorities are ", "Explain this concept in simple terms: ", "Brainstorm five ideas for "],
  memory: ["What do you remember about my daily routine?", "What are my preferences?", "What goals have I mentioned?"],
  documents: ["Summarize the main points about ", "Find references to ", "What deadlines are mentioned?"]
};
const labels = {
  local: ["Plan my day", "Explain a concept", "Brainstorm ideas"],
  memory: ["My routine", "My preferences", "My goals"],
  documents: ["Summarize", "Find references", "Check deadlines"]
};
let mode = "local", session = null, pending = false, resume = false, attempt = 0;
function select(value) {
  mode = value;
  modes.forEach(b => b.setAttribute("aria-pressed", b.dataset.mode === mode));
  [...$("ideas").children].forEach((b,i) => b.textContent = labels[mode][i]);
  question.placeholder = {local:"Ask anything…", memory:"Ask about saved memories…",
                          documents:"Ask about indexed documents…"}[mode];
}
modes.forEach(b => b.onclick = () => select(b.dataset.mode));
[...$("ideas").children].forEach((b,i) => b.onclick = () => {
  question.value = prompts[mode][i];
  question.focus();
});
function busy(value) {
  pending = value;
  $("log").setAttribute("aria-busy", String(value));
  $("settings").hidden = !session;
  $("settings").disabled = value;
  $("wake").hidden = handsButton.hidden = !session;
  $("wake").disabled = handsButton.disabled = value && !hands;
  $("mic").disabled = value;
  $("history").disabled = value;
  $("history").hidden = !session?.owner;
  $("saveLabel").hidden = Boolean(session && !session.owner);
  $("temporary").hidden = !$("saveLabel").hidden;
  $("save").disabled = value || turns.length > 0;
  $("clear").disabled = question.disabled = value;
  $("send").setAttribute("aria-label", value ? "Stop response" : "Send question");
  $("send").querySelector("path").setAttribute("d", value ? "M6 6H18V18H6Z" : "M12 21V4m-7 7 7-7 7 7");
  modes.forEach(b => b.disabled = value || Boolean(session && b.dataset.mode !== "local" &&
                                                  !session.scopes.includes(b.dataset.mode)));
}
function clearChat() {
  stopReading();
  turns = [];
  thread = null;
  $("save").checked = false;
  $("save").disabled = false;
  $("log").replaceChildren();
  $("clear").hidden = true;
  document.body.classList.remove("chat");
  question.value = $("notice").textContent = "";
}
$("clear").onclick = () => { clearChat(); question.focus(); };
function disconnect(message = "") {
  attempt++;
  $("voices").close();
  preferences = defaults;
  endHands();
  $("autoSpeak").checked = false;
  $("barge").checked = false;
  cancelVoice();
  generation?.abort();
  if (session) session.controller.abort();
  session = null;
  $("library").close();
  $("threads").replaceChildren();
  $("token").value = "";
  dialog.close();
  clearChat();
  select("local");
  busy(false);
  document.body.classList.remove("online");
  $("connect").querySelector("b").textContent = "Connect";
  $("notice").textContent = message;
}
function openLogin(send) {
  attempt++;
  $("token").value = "";
  resume = send;
  $("error").textContent = "";
  $("token").removeAttribute("aria-invalid");
  dialog.showModal();
  $("token").focus();
}
$("connect").onclick = () => session ? disconnect("Disconnected from this tab.") : openLogin(false);
$("cancel").onclick = () => dialog.close();
$("token").oninput = () => {
  $("token").removeAttribute("aria-invalid");
  $("error").textContent = "";
};
dialog.onclose = () => {
  if (!dialog.open) $("token").value = "";
};
function request(s, path, body, method = body ? "POST" : "GET", signal = s.controller.signal) {
  return fetch("/api/v1/" + path, {
    method, cache:"no-store", redirect:"error",
    headers: {Authorization:"Bearer " + s.token, "Content-Type":"application/json"},
    signal, body:body ? JSON.stringify(body) : undefined
  });
}
$("login").onsubmit = async event => {
  event.preventDefault();
  const id = ++attempt;
  const s = {token:$("token").value.trim(), controller:new AbortController()};
  $("token").value = "";
  try {
    const response = await request(s, "session");
    const info = await response.json();
    if (id !== attempt || !dialog.open) return;
    if (!response.ok || !info.scopes.includes("chat")) {
      $("token").setAttribute("aria-invalid", "true");
      $("token").focus();
      $("error").textContent = response.ok ? "This token needs chat access." : "Invalid or expired token.";
      return;
    }
    let warning = "";
    if (info.owner) {
      const settings = await request(s, "speech/preferences");
      const saved = settings.ok ? await settings.json() : null;
      if (id !== attempt || !dialog.open) return;
      if (settings.status === 401) {
        $("error").textContent = "Session expired.";
        return;
      }
      preferences = saved || defaults;
      if (!saved) warning = "Voice settings unavailable. Using defaults.";
    }
    session = Object.assign(s, info);
    const saveRequested = $("save").checked;
    if (!s.owner) $("save").checked = false;
    dialog.close();
    document.body.classList.add("online");
    $("connect").querySelector("b").textContent = "Disconnect";
    $("notice").textContent = warning;
    busy(false);
    question.focus();
    if (!s.owner && resume && saveRequested) {
      $("notice").textContent = "Only the owner can save chats. Send again for a temporary chat.";
    } else if (!modes.find(b => b.dataset.mode === mode).disabled) {
      if (resume) $("composer").requestSubmit();
    } else {
      select("local");
      $("notice").textContent = "That source is unavailable. Review your question before sending.";
    }
  } catch {
    if (id === attempt) $("error").textContent = "Could not connect to the local server.";
  }
};
async function check() {
  const s = session;
  if (!s || s.checking) return;
  s.checking = true;
  try {
    const response = await request(s,"session");
    if (!response.ok && s === session) disconnect("Session ended. Connect with a fresh token.");
  } catch {
    if (s === session) disconnect("Connection lost. Reconnect to continue.");
  } finally { s.checking = false; }
}
setInterval(check, 10000);
window.addEventListener("pageshow", check);
window.addEventListener("pagehide", () => disconnect());
document.addEventListener("visibilitychange", () => { if (!document.hidden) check(); });
function message(text, user=false) {
  document.body.classList.add("chat");
  $("clear").hidden = false;
  const item = document.createElement("article");
  if (user) item.className = "user";
  else {
    const label = document.createElement("strong");
    label.textContent = "Solace · " + mode;
    item.append(label);
  }
  item.append(document.createTextNode(text));
  $("log").append(item);
  item.scrollIntoView({block:"start"});
  return item;
}
question.onkeydown = event => {
  if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
    event.preventDefault();
    $("composer").requestSubmit();
  }
};
async function readReply(response, item) {
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  const node = item.lastChild;
  const log = $("log");
  let buffer = "", answer = "";
  try {
    while (true) {
      const chunk = await reader.read();
      if (chunk.done) throw Error("Missing completion");
      buffer += chunk.value;
      const lines = buffer.split("\n");
      buffer = lines.pop();
      for (const line of lines) {
        const event = JSON.parse(line);
        if (event.error) return event;
        if (event.done) return {...event, answer};
        if (typeof event.delta !== "string") throw Error("Malformed response");
        const follow = log.scrollHeight - log.scrollTop - log.clientHeight < 60;
        if (!answer) node.data = "";
        node.appendData(event.delta);
        answer += event.delta;
        if (follow) log.scrollTop = log.scrollHeight;
      }
    }
  } finally { reader.cancel().catch(() => {}); }
}
$("composer").onsubmit = async event => {
  event.preventDefault();
  if (hands) return;
  return submitQuestion();
};
async function submitQuestion() {
  if (voice) return;
  if (pending) return generation?.abort();
  const text = question.value.trim();
  if (!text) return question.focus();
  if (!session) return openLogin(true);
  stopReading();
  const s = session;
  const controller = generation = new AbortController();
  busy(true);
  if (!hands) $("send").focus({preventScroll:true});
  $("notice").textContent = hands ? "Thinking…" : "";
  question.value = "";
  const sent = message(text,true);
  const waiting = message("Thinking…");
  try {
    const saved = s.owner && $("save").checked;
    const body = {question:text, mode};
    if (saved && thread) Object.assign(body, {id:thread, revision:turns.length});
    if (!saved) body.history = turns.filter(t => t.mode === mode).slice(-4)
      .map(t => ({question:[...t.question].slice(0,800).join(""), answer:[...t.answer].slice(0,1600).join("")}));
    const path = saved ? "conversations/stream" : "chat/stream";
    const response = await request(s, path, body, "POST", controller.signal);
    const data = response.ok ? await readReply(response, waiting) : {error:response.status};
    if (s !== session) return;
    controller.signal.throwIfAborted();
    if (data.error === 401) return disconnect("Session ended. Connect with a fresh token.");
    if (data.error) {
      endHands();
      waiting.remove();
      sent.remove();
      question.value = text;
      $("notice").textContent = data.error === 409 ? "Chat changed. Reopen it from History." :
        data.error === 404 ? "Chat deleted. Start a new chat." :
        data.error === 422 && saved ? "Could not save. Check for sensitive details." :
        data.error === 403 ? "Access denied for this source." :
        "Could not answer. Check the local model and try again.";
    } else {
      if (saved) thread = data.id;
      turns.push({mode,question:text,answer:data.answer});
      addReader(waiting, data.answer, true);
      if (hands && !playback) endHands("No spoken reply available.");
    }
  } catch {
    if (session === s) {
      endHands();
      waiting.remove();
      sent.remove();
      question.value = text;
      $("notice").textContent = controller.signal.aborted ? "Response stopped." :
        "Response interrupted. Check saved history before retrying.";
    }
  } finally {
    if (session === s) { generation = null; busy(false); if (!hands) question.focus(); }
  }
};

$("closeLibrary").onclick = () => $("library").close();
$("library").onclose = () => $("threads").replaceChildren();
$("history").onclick = () => {
  $("library").showModal();
  loadHistory();
};
let libraryRequest = 0;
async function loadHistory(key="", remove=false) {
  const s = session;
  const id = ++libraryRequest;
  const list = $("threads");
  const active = () => session === s && $("library").open && id === libraryRequest;
  list.textContent = "Loading…";
  try {
    const path = "conversations" + (key ? "/" + key : "");
    const response = await request(s, path, null, remove ? "DELETE" : "GET");
    if (!active()) return;
    if (response.status === 401) return disconnect("Session ended.");
    if (!response.ok) throw Error();
    if (remove) {
      if (thread === key) clearChat();
      $("closeLibrary").focus();
      return loadHistory();
    }
    const result = await response.json();
    if (!active()) return;
    if (key) {
      clearChat();
      thread = key;
      turns = result;
      $("save").checked = true;
      $("library").close();
      for (const turn of turns) {
        select(turn.mode);
        message(turn.question,true);
        addReader(message(turn.answer), turn.answer, false);
      }
      $("log").scrollTop = $("log").scrollHeight;
      busy(false);
      question.focus();
      return;
    }
    list.textContent = result.length ? "" : "No saved chats yet.";
    for (const item of result) {
      const row = document.createElement("div");
      row.className = "row";
      const open = document.createElement("button");
      open.textContent = item.title;
      const date = document.createElement("small");
      date.textContent = new Date(item.updated).toLocaleString();
      open.append(date);
      open.onclick = () => {
        if ((!question.value && (thread || !turns.length)) || confirm("Replace the current draft and temporary chat?"))
          loadHistory(item.id);
      };
      const del = document.createElement("button");
      del.textContent = "Delete";
      del.setAttribute("aria-label", "Delete saved chat: " + item.title);
      del.onclick = () => {
        if (confirm("Delete this saved conversation from the laptop?")) loadHistory(item.id,true);
      };
      row.append(open,del);
      list.append(row);
    }
  } catch {
    if (active()) list.textContent = "Could not load history. Close and try again.";
  }
}

const mic = $("mic");
function releaseMic(v) {
  clearTimeout(v.timeout);
  clearInterval(v.timer);
  v.stream?.getTracks().forEach(track => track.stop());
  v.node?.disconnect();
  if (v.context && v.context.state !== "closed") v.context.close().catch(() => {});
}
function cancelVoice(notice = "") {
  if (!voice) return;
  const v = voice;
  voice = null;
  releaseMic(v);
  v.controller.abort();
  mic.classList.remove("recording");
  mic.title = "Dictate question";
  mic.setAttribute("aria-label", mic.title);
  $("discard").hidden = true;
  $("history").disabled = $("clear").disabled = $("send").disabled = false;
  $("notice").textContent = notice;
  mic.disabled = false;
  $("wake").disabled = handsButton.disabled = false;
  if (hands && notice) endHands(notice);
}
$("discard").onclick = () => cancelVoice("Recording discarded.");
document.addEventListener("visibilitychange", () => {
  if (document.hidden) cancelVoice("Dictation cancelled.");
});
document.addEventListener("keydown", e => {
  if (e.key === "Escape") cancelVoice("Dictation cancelled.");
});
async function recognize(v, clip) {
  if (voice !== v) return;
  releaseMic(v);
  mic.disabled = true;
  mic.classList.remove("recording");
  const wake = hands?.wake;
  $("notice").textContent = wake ? "Checking wake phrase · Mic off" : "Transcribing on this laptop…";
  try {
    const response = await fetch(wake ? "/api/v1/speech/wake" : "/api/v1/speech", {
      method:"POST", body:clip, signal:v.controller.signal, redirect:"error", cache:"no-store",
      headers:{Authorization:"Bearer " + session.token, "Content-Type":"application/octet-stream"}
    });
    const data = await response.json();
    if (voice !== v) return;
    if (response.status === 401) return disconnect("Session ended. Connect with a fresh token.");
    if (!response.ok) return cancelVoice(response.status === 422 ? "No speech detected. Try again." :
      response.status === 429 ? "Recognizer busy. Try again shortly." :
      "Dictation unavailable. Check Windows English (US) speech recognition.");
    if (wake) {
      cancelVoice();
      if (data.matched === true) {
        hands.wake = false;
        setHandsUI(true);
      }
      return startCapture();
    }
    if (hands) {
      if (/^(?:stop listening|end voice mode|end hands[- ]free)[.!?]*$/i.test(data.text.trim()))
        return endHands();
      if (!data.text.trim() || data.text.length > question.maxLength)
        return endHands("Could not use this transcript.");
      question.value = data.text;
      cancelVoice();
      return submitQuestion();
    }
    const draft = [question.value.trimEnd(), data.text].filter(Boolean).join(" ");
    if (draft.length > question.maxLength) return cancelVoice("Question too long. Shorten your draft and retry.");
    question.value = draft;
    cancelVoice("Review the transcript before sending.");
    question.focus();
  } catch {
    if (voice === v) cancelVoice("Could not transcribe. Try again.");
  }
}
mic.onclick = () => { if (!hands) startCapture(); };
async function startCapture(monitor = null) {
  if (!monitor) stopReading();
  if (!session) return openLogin(false);
  if (voice) {
    mic.disabled = true;
    voice.node.port.postMessage("finish");
    return;
  }
  const v = voice = {controller:new AbortController(), monitor};
  $("wake").disabled = handsButton.disabled = !hands;
  mic.disabled = $("history").disabled = $("clear").disabled = $("send").disabled = true;
  $("discard").hidden = false;
  $("notice").textContent = monitor ? "Turning on interruption mic…" : "Waiting for microphone access…";
  try {
    v.context = new AudioContext({sampleRate:16000});
    await v.context.resume();
    if (v !== voice) return;
    await v.context.audioWorklet.addModule("/capture.js");
    if (v !== voice) return;
    const audio = hands?.wake ? {channelCount:1, echoCancellation:false, noiseSuppression:false,
                                 autoGainControl:false} : {channelCount:1,echoCancellation:true,noiseSuppression:true};
    v.stream = await navigator.mediaDevices.getUserMedia({audio});
    if (v !== voice) return releaseMic(v);
    v.node = new AudioWorkletNode(v.context,"capture",{channelCount:1,channelCountMode:"explicit",
      processorOptions:{automatic:Boolean(hands),wake:Boolean(hands?.wake),monitor:Boolean(monitor)}});
    v.node.port.onmessage = event => {
      if (voice !== v) return;
      if (event.data === "interrupt") {
        if (v.monitor && playback === v.monitor) resumeListening(v.monitor);
        return;
      }
      if (event.data === "silence") return endHands("No speech detected. Hands-free mode ended.");
      if (event.data === "limit") return endHands("30-second limit reached. Recording discarded.");
      recognize(v,event.data);
    };
    v.node.onprocessorerror = v.stream.getAudioTracks()[0].onended = () => {
      if (voice === v) cancelVoice("Recording interrupted.");
    };
    v.context.createMediaStreamSource(v.stream).connect(v.node);
    v.node.connect(v.context.destination);
    mic.disabled = false;
    mic.classList.add("recording");
    if (hands?.wake) {
      $("notice").textContent = "Mic on · Say “Hey Solace” alone, then wait for Listening.";
      return;
    }
    if (!monitor) showListening(v);
  } catch (e) {
    if (v === voice) cancelVoice(e.name === "NotAllowedError" ?
      "Microphone access denied. Check browser permissions." : "Microphone unavailable. Check your input device.");
  }
};

function showListening(v) {
  mic.title = "Stop and transcribe";
  mic.setAttribute("aria-label", mic.title);
  const start = performance.now();
  const update = () => {
    $("notice").textContent = "Listening · " + Math.floor((performance.now()-start)/1000) +
      (hands ? " / 30 s · Pause to send" : " / 30 s · Tap the mic to transcribe");
  };
  update();
  v.timer = setInterval(update, 500);
  v.timeout = setTimeout(() => {
    if (voice === v) cancelVoice("Microphone timed out. Try again.");
  }, 32000);
}

function resumeListening(p) {
  if (!hands || !p || playback !== p) return;
  stopReading();
  if (voice?.monitor === p) {
    voice.monitor = null;
    voice.node.port.postMessage("resume");
    showListening(voice);
  } else {
    $("notice").textContent = "Getting ready to listen…";
    const active = hands;
    active.restart = setTimeout(() => {
      if (hands === active && session && !document.hidden) startCapture();
    }, 450);
  }
}
$("interrupt").onclick = () => resumeListening(playback);

function stopReading() {
  if (!playback) return;
  const p = playback;
  playback = null;
  p.controller.abort();
  p.audio.pause();
  p.audio.removeAttribute("src");
  p.audio.load();
  if (p.url) URL.revokeObjectURL(p.url);
  p.button.textContent = p.preview ? "Preview" : "Read aloud";
  $("stopVoice").hidden = true;
  $("interrupt").hidden = true;
}
$("stopVoice").onclick = stopReading;
$("autoSpeak").onchange = () => { if (!$("autoSpeak").checked) stopReading(); };
document.addEventListener("visibilitychange", () => { if (document.hidden) stopReading(); });
document.addEventListener("keydown", event => { if (event.key === "Escape") stopReading(); });

function speechParts(text) {
  const parts = [];
  let rest = text.trim();
  while (rest.length > 1200) {
    const prefix = rest.slice(0,1200);
    let end = Math.max(prefix.lastIndexOf(". "), prefix.lastIndexOf("\n")) + 1;
    if (end < 500) end = prefix.lastIndexOf(" ");
    if (end < 1) end = /[\uD800-\uDBFF]$/.test(prefix) ? 1199 : 1200;
    parts.push(rest.slice(0,end));
    rest = rest.slice(end).trimStart();
  }
  if (rest) parts.push(rest);
  return parts;
}
function addReader(item, text, auto) {
  if (!text.trim()) return;
  const button = document.createElement("button");
  button.className = "read";
  button.textContent = "Read aloud";
  button.onclick = () => {
    if (playback?.button === button) return stopReading();
    if (voice) {
      $("notice").textContent = "Finish dictation before playback.";
      return;
    }
    if (!session || document.hidden) return;
    stopReading();
    playText(button, text, preferences);
  };
  item.append(button);
  if (auto && (hands || $("autoSpeak").checked)) button.click();
}
function playText(button, text, settings, preview=false) {
  const p = playback = {button, controller:new AbortController(), audio:new Audio(),
                        parts:speechParts(text), ...settings, preview};
  p.audio.volume = settings.volume / 100;
  $("stopVoice").hidden = preview;
  p.audio.onended = () => nextPart(p);
  p.audio.onerror = () => playbackError(p);
  nextPart(p);
}
function playbackError(p, message="Could not play this response. Check the Windows desktop voice and browser audio permissions.") {
  if (playback !== p) return;
  if (hands) return endHands(message);
  stopReading();
  $(p.preview ? "voiceStatus" : "notice").textContent = message;
}
async function nextPart(p) {
  if (playback !== p) return;
  if (!p.parts.length) return hands ? resumeListening(p) : stopReading();
  if (hands) $("notice").textContent = voice ? "Preparing next part · Mic on" : "Preparing spoken reply…";
  p.button.textContent = "Preparing audio…";
  try {
    const response = await request(session, "speech/synthesize",
      {text:p.parts.shift(), rate:p.rate, voice:p.voice}, "POST", p.controller.signal);
    if (playback !== p) return;
    if (response.status === 401) return disconnect("Session ended. Connect with a fresh token.");
    if (response.status === 429) return playbackError(p,"Speech service busy. Try again shortly.");
    if (response.status === 422) return playbackError(p,"Voice unavailable. Choose another voice in Voice settings.");
    if (!response.ok) return playbackError(p);
    const audio = await response.blob();
    if (playback !== p) return;
    if (p.url) URL.revokeObjectURL(p.url);
    p.url = URL.createObjectURL(audio);
    p.audio.src = p.url;
    if (hands?.barge && !voice) await startCapture(p);
    if (playback !== p) return;
    $("interrupt").hidden = !hands;
    await p.audio.play();
    if (playback === p && hands) $("notice").textContent = hands.barge ?
      "Speaking · Mic on · Speak to interrupt" : "Speaking · Microphone off";
    if (playback === p) p.button.textContent = "Stop reading";
  } catch (error) {
    playbackError(p, error.name === "NotAllowedError" ?
      "Browser blocked automatic playback. Select Read aloud to play." : undefined);
  }
}

const voiceDialog = $("voices");
let editor = 0;
function fillVoice(settings) {
  $("speaker").value = settings.voice;
  $("rate").value = String(settings.rate);
  $("volume").value = String(settings.volume);
  $("level").textContent = settings.volume + "%";
}
function selectedVoice() {
  return {voice:$("speaker").value, rate:Number($("rate").value), volume:Number($("volume").value)};
}
$("settings").onclick = async () => {
  if (!session || pending || hands || voice) return;
  stopReading();
  const id = ++editor;
  const s = session;
  $("scopeNote").textContent = s.owner ? "Saved on this laptop for your owner account." :
    "Changes last until you disconnect.";
  $("apply").textContent = s.owner ? "Save settings" : "Apply for session";
  $("voiceStatus").textContent = "Loading Windows voices…";
  $("tuning").disabled = $("apply").disabled = true;
  $("speaker").replaceChildren(new Option("Windows default", ""));
  fillVoice(preferences);
  voiceDialog.showModal();
  try {
    const response = await request(s, "speech/voices");
    if (id !== editor || session !== s) return;
    if (response.status === 401) return disconnect("Session ended.");
    if (!response.ok) throw Error();
    const names = await response.json();
    if (id !== editor || session !== s) return;
    for (const name of names) $("speaker").add(new Option(name,name));
    const missing = preferences.voice && !names.includes(preferences.voice);
    $("speaker").value = missing ? "" : preferences.voice;
    $("voiceStatus").textContent = missing ? "Saved voice unavailable. Select a replacement." : "";
    $("tuning").disabled = $("apply").disabled = false;
  } catch {
    if (id === editor) $("voiceStatus").textContent = "Cannot load voices. Close and retry after speech finishes.";
  }
};
voiceDialog.onclose = () => {
  editor++;
  if (playback?.preview) stopReading();
  $("speaker").replaceChildren();
  fillVoice(defaults);
};
$("dismiss").onclick = () => voiceDialog.close();
$("defaults").onclick = () => {
  stopReading();
  fillVoice(defaults);
  $("voiceStatus").textContent = "";
};
$("volume").oninput = () => {
  $("level").textContent = $("volume").value + "%";
  if (playback?.preview) playback.audio.volume = Number($("volume").value) / 100;
};
$("speaker").onchange = $("rate").onchange = () => stopReading();
$("preview").onclick = () => {
  if (playback) return stopReading();
  $("voiceStatus").textContent = "";
  playText($("preview"), "Hello, I'm Solace. This is how your replies will sound.", selectedVoice(), true);
};
$("apply").onclick = async () => {
  const id = editor, s = session, settings = selectedVoice();
  stopReading();
  if (s.owner) {
    $("tuning").disabled = $("apply").disabled = $("dismiss").disabled = true;
    $("voiceStatus").textContent = "Saving…";
    try {
      const response = await request(s, "speech/preferences", settings);
      if (id !== editor || session !== s) return;
      if (response.status === 401) return disconnect("Session ended.");
      if (!response.ok) throw Error();
    } catch {
      if (id === editor) $("voiceStatus").textContent = "Could not save preferences. Try again.";
      return;
    } finally {
      $("tuning").disabled = $("apply").disabled = $("dismiss").disabled = false;
    }
  }
  preferences = settings;
  voiceDialog.close();
};
voiceDialog.oncancel = event => { if ($("dismiss").disabled) event.preventDefault(); };
