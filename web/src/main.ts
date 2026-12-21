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

function attachVideo(track: MediaStreamTrack) {
  video.srcObject = new MediaStream([track]);
  video.classList.add("live");
  video.play().catch(() => undefined);
  $("placeholder").hidden = true;
}

function handleServerMessage(data: any) {
  switch (data?.type) {
    case "status":
      if (data.status === "working") setStatus("Working");
      else if (data.status === "paused") setStatus("Paused");
      else if (data.status === "connecting") setStatus("Connecting");
      break;
    case "browser_ready":
      browserReady = true;
      $("placeholder-text").textContent = "Starting the browser…";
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
  $("placeholder-text").textContent =
    "This demo runs on low-cost, on-demand servers, so starting Cedric and its browser can take a minute or two. Thanks for waiting.";
  micOn = withMic;
  textForm.hidden = withMic;
  $("mic-btn").classList.toggle("on", !withMic);

  if (MOCK) return mockCall();

  client = new PipecatClient({
    transport: new DailyTransport(),
    enableMic: withMic,
    enableCam: false,
    callbacks: {
      onTrackStarted: (track, participant) => {
        if (participant?.local) return;
        if (track.kind === "video") attachVideo(track);
        else if (track.kind === "audio") attachAudio(track);
      },
      onBotReady: () => {
        setState("incall");
        setStatus("Listening");
        startTimer();
      },
      onBotStartedSpeaking: () => {
        setStatus("Speaking");
        currentAgentLine = null;
      },
      onBotStoppedSpeaking: () => setStatus(paused ? "Paused" : "Listening"),
      onUserStartedSpeaking: () => setStatus("Listening"),
      onUserStoppedSpeaking: () => setStatus("Thinking"),
      onUserTranscript: (d) => userSays(d.text, d.final),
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

  try {
    await client.startBotAndConnect({
      endpoint: START_URL,
      requestData: { createDailyRoom: true },
      timeout: 240_000, // cold starts on on-demand servers can take a minute or two
    });
  } catch (e: any) {
    const busy = String(e?.status ?? e?.message ?? "").includes("429");
    endCall(busy ? "Cedric is busy with other visitors. Please try again in a minute."
      : "Cedric's server took too long to wake up. Please try again; the second start is usually much faster.");
  }
}

function endCall(reason: string) {
  window.clearInterval(timerHandle);
  client?.disconnect().catch(() => undefined);
  client = null;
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
  textForm.hidden = !textForm.hidden;
  if (!textForm.hidden) textBox.focus();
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
