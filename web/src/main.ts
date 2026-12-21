import "./styles.css";
import { PipecatClient, RTVIEvent } from "@pipecat-ai/client-js";
import { DailyTransport } from "@pipecat-ai/daily-transport";

// Local dev: Vite proxies /api/start to the Pipecat runner (http://localhost:7860/start).
// Deployed: /api/start is our Vercel function; it holds the Pipecat Cloud key.
const START_URL = "/api/start";
const MOCK = new URLSearchParams(location.search).has("mock");

const $ = <T extends HTMLElement>(id: string) => document.getElementById(id) as T;
const stage = document.querySelector<HTMLElement>(".stage")!;
const controls = document.querySelector<HTMLElement>(".controls")!;
const video = $<HTMLVideoElement>("bot-video");
const audio = $<HTMLAudioElement>("bot-audio");
const transcript = $("transcript");
const chips = $("chips");
const statusEl = $("status");
const timerEl = $("timer");
const orb = $("orb");
const avatar = $("avatar");
const textForm = $<HTMLFormElement>("text-form");
const textBox = $<HTMLInputElement>("text-box");

let client: PipecatClient | null = null;
let micOn = true;
let paused = false;
let startedAt = 0;
let timerHandle = 0;
let currentAgentLine: HTMLElement | null = null;
let partialUserLine: HTMLElement | null = null;
let browserReady = false;

type State = "precall" | "connecting" | "incall" | "ended";
function setState(s: State) {
  stage.dataset.state = s;
  $("intro").hidden = s !== "precall";
  $("placeholder").hidden = !(s === "connecting" || (s === "incall" && !video.classList.contains("live")));
  $("ended").hidden = s !== "ended";
  controls.setAttribute("aria-disabled", String(s !== "incall" && s !== "connecting"));
}

// ---- start-up progress: 0-100% over ~120 s, jumps to 100% when the browser video is live ----
const POLITE = "Thanks for your patience: this demo runs on low-cost, on-demand servers, so the first start can take a minute or two.";
let progressTimer = 0;
let progressPct = 0;
function setProgress(pct: number) {
  progressPct = Math.max(0, Math.min(100, pct));
  $("progress-fill").style.width = `${progressPct}%`;
  $("progress-pct").textContent = `${Math.floor(progressPct)}%`;
}
function startupTitle(text: string) {
  $("placeholder-title").textContent = text;
}
function beginProgress() {
  if (progressTimer) return;
  $("loader").hidden = true;
  $("progress").hidden = false;
  $("progress").classList.remove("done");
  setProgress(0);
  progressTimer = window.setInterval(() => {
    // 100/120 % per second; hold at 99% until the session is really up.
    setProgress(Math.min(99, progressPct + 100 / 120));
    if (progressPct >= 99) startupTitle("Almost there…");
  }, 1000);
}
function finishProgress(): Promise<void> {
  window.clearInterval(progressTimer);
  progressTimer = 0;
  if ($("progress").hidden) return Promise.resolve();
  $("progress").classList.add("done");
  setProgress(100);
  startupTitle("Connected");
  return new Promise((r) => setTimeout(r, 450));
}
function resetProgress() {
  window.clearInterval(progressTimer);
  progressTimer = 0;
  $("progress").hidden = true;
  $("loader").hidden = false;
  setProgress(0);
}

function setStatus(text: string) {
  statusEl.textContent = text;
}

function addLine(kind: "agent" | "user" | "note", text: string): HTMLElement {
  const el = document.createElement("div");
  el.className = `line ${kind}`;
  el.textContent = text;
  transcript.append(el);
  transcript.scrollTop = transcript.scrollHeight;
  return el;
}

// One line per bot speaking turn. The bot sends several updates for the same sentence
// (new / in progress / completed), sometimes after the next turn has started, so each
// sentence key remembers which line it belongs to and later updates edit that line.
const lineSegments = new WeakMap<HTMLElement, Map<string, string>>();
let sentenceLine = new Map<string, HTMLElement>();
function agentSays(text: string, key?: string | number) {
  const k = key !== undefined && key !== null ? `id:${key}` : `tx:${text.trim()}`;
  let line = sentenceLine.get(k);
  if (!line) {
    if (!currentAgentLine) {
      transcript.querySelectorAll(".line.agent.current").forEach((e) => e.classList.remove("current"));
      currentAgentLine = addLine("agent", "");
      currentAgentLine.classList.add("current");
      lineSegments.set(currentAgentLine, new Map());
    }
    line = currentAgentLine;
    sentenceLine.set(k, line);
  }
  const segs = lineSegments.get(line)!;
  segs.set(k, text.trim());
  line.textContent = [...segs.values()].join(" ");
  transcript.scrollTop = transcript.scrollHeight;
}

function userSays(text: string, final: boolean) {
  if (!partialUserLine) partialUserLine = addLine("user", text);
  partialUserLine.textContent = text;
  partialUserLine.classList.toggle("partial", !final);
  if (final) {
    partialUserLine = null;
    setChips([]);
  }
}

function setChips(list: string[]) {
  chips.replaceChildren(
    ...list.map((label) => {
      const b = document.createElement("button");
      b.className = "chip";
      b.textContent = label;
      b.onclick = () => sendText(label);
      return b;
    }),
  );
}

async function sendText(text: string) {
  if (!text.trim()) return;
  setChips([]);
  addLine("user", text);
  currentAgentLine = null;
  if (client) await client.sendText(text);
}

function startTimer() {
  startedAt = Date.now();
  timerHandle = window.setInterval(() => {
    const s = Math.floor((Date.now() - startedAt) / 1000);
    timerEl.textContent = `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
  }, 500);
}

// Cedric's voice. The start click counts as the user gesture that lets it autoplay.
function attachAudio(track: MediaStreamTrack) {
  audio.srcObject = new MediaStream([track]);
  audio.play().catch(() => addLine("note", "Your browser blocked sound; click anywhere on the page to hear Cedric."));
}
document.addEventListener("click", () => { if (audio.srcObject && audio.paused) audio.play().catch(() => undefined); });

// Cedric's browser video. It normally arrives with the "track started" event, but on some
// first loads that event never reached the page (audio played, the screen stayed blank), so a
// watchdog also looks the track up directly until the video is live.
let videoTrackId = "";
let startClickedAt = 0;
let browserReadyAt = 0;
let videoWatchdog = 0;
let videoWarned = false;
const VIDEO_GRACE_MS = 15_000;

async function attachVideo(track: MediaStreamTrack) {
  if (track.id === videoTrackId) return; // event and watchdog can both find the same track
  videoTrackId = track.id;
  video.srcObject = new MediaStream([track]);
  video.play().catch(() => undefined);
  await finishProgress();
  if (videoTrackId !== track.id) return; // the call ended (or restarted) during the wait
  video.classList.add("live");
  $("placeholder").hidden = true;
  stopVideoWatchdog();
  reportVideo("live");
}

function startVideoWatchdog() {
  stopVideoWatchdog();
  videoWatchdog = window.setInterval(() => {
    if (!client || video.classList.contains("live")) return stopVideoWatchdog();
    const track = client.tracks()?.bot?.video;
    if (track && track.readyState === "live") {
      attachVideo(track);
    } else if (browserReadyAt && !videoWarned && Date.now() - browserReadyAt > VIDEO_GRACE_MS) {
      videoWarned = true;
      addLine("note", "Cedric's browser video hasn't arrived. If the screen stays blank, press End and start again; a second start usually works.");
      reportVideo("missing");
    }
  }, 1000);
}

function stopVideoWatchdog() {
  window.clearInterval(videoWatchdog);
  videoWatchdog = 0;
}

// Tells the bot how the video start went, so its logs show page-side problems too. Messages
// can only be sent once the client is "ready", so a report made earlier waits and is sent
// from onBotReady. (If the page never gets ready, the bot logs that on its own side.)
let pendingVideoStatus: Record<string, unknown> | null = null;
function reportVideo(status: "live" | "missing") {
  pendingVideoStatus = {
    status,
    seconds_since_start: Math.round((Date.now() - startClickedAt) / 1000),
    client_state: client?.state ?? "none",
    browser: navigator.userAgent,
  };
  flushVideoStatus();
}
function flushVideoStatus() {
  if (!pendingVideoStatus || client?.state !== "ready") return;
  try {
    client.sendClientMessage("video_status", pendingVideoStatus);
    pendingVideoStatus = null;
  } catch {
    // Keep it for the next attempt.
  }
}

function handleServerMessage(data: any) {
  switch (data?.type) {
    case "user_said":
      if (data.text?.trim()) userSays(data.text, !!data.final);
      break;
    case "status":
      if (data.status === "working") setStatus("Working");
      else if (data.status === "paused") setStatus("Paused");
      else if (data.status === "connecting") setStatus("Connecting");
      break;
    case "browser_ready":
      browserReady = true;
      browserReadyAt = Date.now();
      startupTitle("Opening the CRM in Cedric's browser…");
      break;
    case "chips":
      setChips(data.chips ?? []);
      break;
    case "call_ending":
      addLine("note", "Call ending.");
      break;
  }
}

async function start(withMic: boolean) {
  setState("connecting");
  setStatus("Connecting");
  resetProgress();
  startupTitle("Connecting…");
  $("placeholder-text").textContent = POLITE;
  micOn = withMic;
  startClickedAt = Date.now();
  browserReadyAt = 0;
  videoTrackId = "";
  videoWarned = false;
  pendingVideoStatus = null;
  video.classList.remove("live"); // a call that ended mid-start may have left these behind
  video.srcObject = null;
  textForm.hidden = false; // typing is always available alongside the mic
  $("mic-btn").classList.toggle("on", !withMic);

  if (MOCK) return mockCall();

  client = new PipecatClient({
    transport: new DailyTransport(),
    enableMic: withMic,
    enableCam: false,
    // Cold starts on Pipecat Cloud take 20-55 s; the default 30 s wait for the bot made first starts fail.
    connectionTimeoutMs: 150_000,
    callbacks: {
      onConnected: () => {
        startupTitle("Connected. Starting the session, this may take a while…");
        beginProgress();
      },
      onTrackStarted: (track, participant) => {
        if (participant?.local) return;
        if (track.kind === "video") attachVideo(track);
        else if (track.kind === "audio") attachAudio(track);
      },
      onBotReady: () => {
        if (!video.classList.contains("live")) startupTitle("Session started. Opening Cedric's browser…");
        setState("incall");
        setStatus("Listening");
        startTimer();
        flushVideoStatus();
      },
      onBotStartedSpeaking: () => {
        setStatus("Speaking");
        currentAgentLine = null;
      },
      onBotStoppedSpeaking: () => setStatus(paused ? "Paused" : "Listening"),
      onUserStartedSpeaking: () => setStatus("Listening"),
      onUserStoppedSpeaking: () => setStatus("Thinking"),
      // Visitor lines come from the bot's "user_said" message, after its echo filter.
      onBotOutput: (d: any) => {
        if (d.output_type === "word") return;
        if (d.spoken === false && d.will_be_spoken === false) return;
        agentSays(d.text, d.segment_id);
      },
      onServerMessage: handleServerMessage,
      onRemoteAudioLevel: (level) => {
        showLevel(level);
      },
      onDisconnected: () => endCall("The call has ended."),
      onError: (e: any) => addLine("note", `Error: ${e?.data?.message ?? e?.message ?? "connection problem"}`),
    },
  });

  startVideoWatchdog();
  try {
    await client.startBotAndConnect({
      endpoint: START_URL,
      // The local Pipecat runner needs "transport" (it defaults to WebRTC); the deployed Vercel
      // function ignores this body and builds its own Pipecat Cloud request.
      requestData: { createDailyRoom: true, transport: "daily" },
      timeout: 240_000, // cold starts on on-demand servers can take a minute or two
    });
  } catch (e: any) {
    const busy = String(e?.status ?? e?.message ?? "").includes("429");
    endCall(busy ? "Cedric is busy with other visitors. Please try again in a minute."
      : "Sorry, Cedric's server took too long to wake up. Please try again; a second start is usually much faster.");
  }
}

function endCall(reason: string) {
  window.clearInterval(timerHandle);
  resetProgress();
  client?.disconnect().catch(() => undefined);
  client = null;
  stopVideoWatchdog();
  videoTrackId = "";
  video.classList.remove("live");
  video.srcObject = null;
  audio.srcObject = null;
  $("ended-reason").textContent = reason;
  setStatus("Ended");
  setChips([]);
  textForm.hidden = true;
  setState("ended");
}

// ---- controls ---------------------------------------------------------
$("start-btn").onclick = () => start(true);
$("start-text-btn").onclick = () => start(false);
$("again-btn").onclick = () => {
  transcript.replaceChildren();
  sentenceLine = new Map();
  timerEl.textContent = "0:00";
  // Waveform bars follow Cedric's speech level.
const waveBars = [...orb.querySelectorAll<HTMLElement>("span")];
const avatarBars = [...avatar.querySelectorAll<HTMLElement>("span")];
const shape = [0.45, 0.7, 0.9, 1, 0.9, 0.7, 0.45];
function showLevel(level: number) {
  const l = Math.min(level * 4, 1);
  waveBars.forEach((b, i) => (b.style.height = `${6 + Math.round(l * 30 * shape[i] * (0.75 + Math.random() * 0.5))}px`));
  avatarBars.forEach((b, i) => (b.style.height = `${(i === 1 ? 20 : 12) + Math.round(l * 10)}px`));
  avatar.style.boxShadow = l > 0.08 ? `0 0 0 ${Math.round(l * 6)}px rgba(15,118,110,.18)` : "none";
}

setState("precall");
  setStatus("Ready");
};
$("end-btn").onclick = () => {
  client?.sendClientMessage("end", {});
  endCall("You ended the call.");
};
$("mic-btn").onclick = () => {
  micOn = !micOn;
  client?.enableMic(micOn);
  $("mic-btn").classList.toggle("on", !micOn);
  $("mic-btn").querySelector(".lbl")!.textContent = micOn ? "Mute" : "Unmute";
  if (!micOn) textForm.hidden = false;
};
$("kbd-btn").onclick = () => {
  textForm.hidden = false;
  textBox.focus();
};
$("pause-btn").onclick = () => {
  paused = !paused;
  client?.sendClientMessage(paused ? "pause" : "resume", {});
  $("pause-btn").classList.toggle("on", paused);
  $("pause-btn").querySelector(".lbl")!.textContent = paused ? "Resume" : "Pause";
  setStatus(paused ? "Paused" : "Listening");
};
$("fullscreen-btn").onclick = () => {
  if (document.fullscreenElement) document.exitFullscreen();
  else document.documentElement.requestFullscreen().catch(() => undefined);
};
textForm.onsubmit = (e) => {
  e.preventDefault();
  sendText(textBox.value);
  textBox.value = "";
};

// Waveform bars follow Cedric's speech level.
const waveBars = [...orb.querySelectorAll<HTMLElement>("span")];
const avatarBars = [...avatar.querySelectorAll<HTMLElement>("span")];
const shape = [0.45, 0.7, 0.9, 1, 0.9, 0.7, 0.45];
function showLevel(level: number) {
  const l = Math.min(level * 4, 1);
  waveBars.forEach((b, i) => (b.style.height = `${6 + Math.round(l * 30 * shape[i] * (0.75 + Math.random() * 0.5))}px`));
  avatarBars.forEach((b, i) => (b.style.height = `${(i === 1 ? 20 : 12) + Math.round(l * 10)}px`));
  avatar.style.boxShadow = l > 0.08 ? `0 0 0 ${Math.round(l * 6)}px rgba(15,118,110,.18)` : "none";
}

setState("precall");

// ---- mock mode (UI review without a bot) --------------------------------
async function mockCall() {
  const wait = (ms: number) => new Promise((r) => setTimeout(r, ms));
  await wait(400);
  // ?mock=<seconds> acts out a slow start so the progress bar can be reviewed.
  const slow = Number(new URLSearchParams(location.search).get("mock")) || 0;
  if (slow) {
    startupTitle("Connected. Starting the session, this may take a while…");
    beginProgress();
    await wait(slow * 1000);
  }
  setState("incall");
  setStatus("Speaking");
  startTimer();
  const img = new Image();
  img.src = "/mock-espo.png";
  img.onload = () => {
    const c = document.createElement("canvas");
    c.width = img.width;
    c.height = img.height;
    c.getContext("2d")!.drawImage(img, 0, 0);
    attachVideo((c as any).captureStream(1).getVideoTracks()[0]);
  };
  agentSays("Hi, I'm Cedric. I'll show you how to add a contact in EspoCRM, doing it on the left and explaining each step.");
  agentSays("I'll use a sample person, Jane Doe from Stratabiz, unless you'd like someone else.");
  setChips(["Go ahead", "Use my own details"]);
  await wait(300);
  setStatus("Listening");
  userSays("Go ahead.", true);
  currentAgentLine = null;
  agentSays("Contacts live under Contacts in the left menu; I'll open Create Contact.");
  currentAgentLine = null;
  agentSays("First name: Jane.");
  setStatus("Working");
  if (stage.dataset.mock === "ended") endCall("The call has ended.");
}
