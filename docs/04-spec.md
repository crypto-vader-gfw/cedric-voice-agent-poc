# Cedric voice agent: spec

2026-12-21 · Builds on [01-build-decisions.md](01-build-decisions.md), [02-workflow-description.md](02-workflow-description.md), [03-intent.md](03-intent.md) and the [architecture page](architecture.html)

This spec turns the workflow and intent into buildable parts, in build order. The submission target is today, so section 1 orders the work to get a working end-to-end demo first and layer the rest on top; section 16 lists what gets cut if time runs out.

Library facts below were checked against the Pipecat, Browserbase and Gemini docs on 2026-12-21 (sources in section 18). Anything not confirmed there is marked **(verify)**.

---

## 0. Decision needed first: the 1-hour Browserbase allowance

Browserbase's free plan includes **1 browser-hour in total**, sessions of at most **15 minutes**, and **3 concurrent** sessions ([plans](https://docs.browserbase.com/account/billing/plans.md)). With calls capped at 10 minutes, that is roughly 6 to 10 evaluator calls before the demo stops working, and none of our own testing can use it.

| Option | What it is | For | Against |
| --- | --- | --- | --- |
| **A. Browserbase, rationed (recommended for today)** | As designed. All our testing uses local Chrome (`BROWSER_MODE=local`); Browserbase is used only by the deployed site. Calls capped at 10 min, browser session closed the moment a call ends, 2 concurrent calls max. | Fastest path to a working demo; least new code. | Hard ceiling of about 1 hour of evaluator use. |
| **B. Chromium inside the bot, streamed as Daily video** | The bot container runs headless Chromium with Playwright. Screenshots from Chrome's screencast are sent as the bot's video track in the Daily room; the page shows that track in the left pane. | No browser quota. Read-only by nature. Screen and voice travel together, so they stay in sync. Same path locally and deployed. | More new code (frame streaming), bigger Docker image, more memory per bot. Pipecat Cloud's resource limits need checking. |

The browser layer is built behind one interface (section 6.1) so B can replace A without touching the agent. **Recommendation:** build A for today's submission, with B as the first thing after if the demo is live longer than a day or the quota runs low. **[Owner]** Confirm A, or choose B now.

---

## 1. Build order

Each milestone ends in something that runs and is tested. Times are estimates for focused work.

| # | Milestone | Done when | Test layer | Est. |
| --- | --- | --- | --- | --- |
| M0 | Project skeleton | `uv sync` works; `pytest` runs; config loads `.env` | 1 | 20 min |
| M1 | Browser layer against the real demo (local Chrome) | Script logs in, opens the form, fills, reads back, saves, verifies by record ID | 2 | 1.5 h |
| M2 | Agent brain in text mode | A typed conversation creates a verified contact; §14 scenarios 2–5 pass as scripted tests | 3 | 2 h |
| M3 | Voice locally | Talking to the bot through the runner's built-in client works end to end | 4 | 1 h |
| M4 | Our web page, local | Cedric-style layout; transcript, status, chips; browser pane shows the live view | 4–5 | 1.5 h |
| M5 | Deploy | Bot on Pipecat Cloud, page on Vercel, Browserbase in use; one full call from a phone works | 5 | 1.5 h |
| M6 | Hardening | Interruption and failure cases from workflow §11; latency targets checked in Langfuse | 3–5 | rest |

Tracing (section 12) is wired in M2, so every later test leaves a trace. **First milestone that could be submitted: M5** (about 8 hours in). Section 16 lists cuts.

---

## 2. Repository layout

```
cedric-voice-agent-poc/
  pyproject.toml            # uv project, Python pinned in .python-version
  uv.lock
  .python-version           # 3.12
  Dockerfile                # Pipecat Cloud image
  pcc-deploy.toml           # Pipecat Cloud agent config
  bot.py                    # Pipecat Cloud entry point: async def bot(runner_args)
  agent/
    config.py               # env loading, settings
    state.py                # workflow state, field statuses, claim rules
    speech_normalise.py     # "jane at acme dot com" → jane@acme.com
    flows.py                # Pipecat Flows nodes and function handlers
    prompts.py              # role and task prompts
    pipeline.py             # builds the Pipecat pipeline
    claim_guard.py          # frame processor that blocks false "saved" claims
    messages.py             # RTVI server messages to the page
    tracing.py              # OpenTelemetry → Langfuse setup, tool spans
    browser/
      backend.py            # BrowserBackend interface
      local.py              # local Chrome backend (dev + tests)
      browserbase.py        # Browserbase backend (deployed)
      espocrm.py            # EspoCRM page object: selectors, read-back
      overlay.js            # injected cursor + highlight
      tools.py              # the tool functions the flows call
  web/                      # Vite + vanilla TypeScript page, deployed to Vercel
    index.html
    src/main.ts
    src/ui.ts
    src/styles.css
    api/start.ts            # Vercel serverless function: starts a Pipecat Cloud session
    vercel.json
  tests/
    unit/                   # layer 1
    browser/                # layer 2 (real demo, local Chrome)
    conversations/          # layer 3 (text scenarios, YAML)
    e2e/                    # layer 4 (fake-mic Chrome runs)
      audio/                # generated WAV lines, committed
  docs/
```

---

## 3. Environment and tooling

- **Python 3.12**, managed by uv. `.venv` in the repo (git-ignored). `uv sync` sets everything up; `uv sync --frozen` in Docker.
- Dependencies (extras confirmed in Pipecat docs unless marked):
  - `pipecat-ai[runner,deepgram,google,elevenlabs,tracing]`, plus the Daily transport extra `daily` **(verify name)**
  - `opentelemetry-exporter-otlp`
  - `browserbase`, `playwright`
  - `pipecatcloud` (session start in tests and the Vercel function's reference implementation) **(verify package name)**
  - dev: `pytest`, `pytest-asyncio`, `pyyaml`
- **Pipecat Flows** is now part of Pipecat: import from `pipecat.flows` (the old `pipecat-ai-flows` package is deprecated).
- **Web**: Node 24 (installed), Vite, TypeScript, `@pipecat-ai/client-js`, `@pipecat-ai/daily-transport`.
- Local Chrome: Playwright uses the installed Google Chrome (`channel="chrome"`); no Chromium download (it failed earlier for lack of memory).

### Configuration (`agent/config.py`)

| Variable | Purpose | Default |
| --- | --- | --- |
| `GOOGLE_API_KEY`, `DEEPGRAM_API_KEY`, `ELEVENLABS_API_KEY`, `ELEVENLABS_VOICE_ID` | Services | required |
| `BROWSERBASE_API_KEY`, `BROWSERBASE_PROJECT_ID` | Hosted browser | required when `BROWSER_MODE=browserbase` |
| `DAILY_API_KEY` | Local Daily rooms | required locally |
| `PIPECAT_CLOUD_API_KEY` | Starting sessions (Vercel function only, never in the page) | required for deploy |
| `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`, `LANGFUSE_BASE_URL` | Tracing | tracing off if missing |
| `BROWSER_MODE` | `local` or `browserbase` | `local` |
| `BROWSER_HEADLESS` | Local backend headless or visible | `true` |
| `GEMINI_MODEL` | LLM model ID | `gemini-3.5-flash-lite` |
| `CALL_MAX_SECONDS` | Hard call limit | `600` |
| `IDLE_PROMPT_SECONDS` / `IDLE_END_SECONDS` | Silence handling | `45` / `90` |
| `ESPO_URL` | Demo base URL | `https://demo.us.espocrm.com` |

Model choice: `gemini-3.5-flash-lite` is described as the fastest 3.5 model, supports function calling and is free on the free tier. If its tool choices are poor in M2 tests, switch `GEMINI_MODEL` to `gemini-3.6-flash` (Pipecat's default for this service, also free). Free-tier **rate limits** (requests per minute) are not confirmed **(verify)**; they matter for test runs.

---

## 4. The bot process

### 4.1 Entry point (`bot.py`)

```python
from pipecat.runner.types import RunnerArguments, DailyRunnerArguments

async def bot(runner_args: RunnerArguments):
    # Pipecat Cloud and the local dev runner both call this.
    # runner_args.room_url / .token / .body come from the session start.
    await run_call(runner_args)   # agent/pipeline.py

if __name__ == "__main__":
    from pipecat.runner.run import main
    main()                         # local: `uv run bot.py -t daily`
```

### 4.2 Call lifecycle (`run_call`)

1. Start a trace for the call (`call` span) with a call ID.
2. Start the browser backend (section 6.1) **in parallel** with joining the Daily room.
3. When the browser is ready: inject the overlay, log in (S0), open Home, send `browser_ready` with the live-view URL.
4. Build and run the pipeline (4.3). The Flows manager starts at node `greet`.
5. Enforce `CALL_MAX_SECONDS`: at limit − 30 s the agent says it has to wrap up; at the limit it ends the call.
6. On end (participant left, End pressed, limit, error): close the browser session **first** (stops Browserbase billing), then flush traces, then leave the room.

### 4.3 Pipeline

```
transport.input()
 → user context aggregator (Silero VAD + Smart Turn v3 turn detection, interruptions on)
 → DeepgramSTTService
 → GoogleLLMService (model from GEMINI_MODEL), driven by FlowManager
 → ClaimGuard (section 9)
 → ElevenLabsTTSService (WebSocket)
 → transport.output()
 → assistant context aggregator
```

- `DailyTransport` with `DailyParams(audio_in_enabled=True, audio_out_enabled=True)`; video out only for option B.
- Turn detection: Smart Turn v3 is Pipecat's default user-turn stop strategy; keep the defaults first, tune in M6.
- `enable_tracing=True`, `enable_turn_tracking=True`, `enable_metrics=True` on the pipeline worker (section 12).
- RTVI processor on so the page gets transcripts, speaking events and our custom messages.

### 4.4 Services

| Service | Class | Settings |
| --- | --- | --- |
| STT | `DeepgramSTTService` (`pipecat.services.deepgram.stt`) | English, interim results on, smart formatting on (helps emails and numbers) |
| LLM | `GoogleLLMService` (`pipecat.services.google.llm`) | `GEMINI_MODEL`, temperature low (0.3), one tool call per response **(verify setting)** |
| TTS | `ElevenLabsTTSService` (`pipecat.services.elevenlabs.tts`) | `ELEVENLABS_VOICE_ID`, ElevenLabs' lowest-latency model **(verify ID)** |
| VAD | `SileroVADAnalyzer` (`pipecat.audio.vad.silero`) | defaults |

---

## 5. Workflow state (`agent/state.py`)

Plain Python, owned by the call, passed to every tool and summarised into the prompt.

```python
class FieldStatus(Enum): EMPTY, HEARD, TYPED, SAVED, MISMATCH

@dataclass
class Field:
    value: str | None
    status: FieldStatus
    source: Literal["sample", "visitor"]
    page_value: str | None        # last read-back

@dataclass
class CallState:
    step: str                      # current Flows node name
    fields: dict[str, Field]       # first_name, last_name, account, email, phone, phone_type, description
    record_id: str | None          # set only by verify_record
    history: list[ActionRecord]    # intent, result, read-back, pass/fail, timestamp
    def summary(self) -> str: ...  # short text for the prompt, e.g. "first_name=Jane (typed) …"
    def may_claim_saved(self) -> bool:
        return self.record_id is not None and all(
            f.status == FieldStatus.SAVED for f in self.fields.values() if f.value)
```

**Sample contact.** On call start, `fields` is filled with a sample contact (`source="sample"`, status `HEARD`): first and last name, an account picked in M1 from accounts that **already exist** in the demo, and an email built from the name. Visitor-supplied values replace sample values and set `source="visitor"`.

`speech_normalise.py` converts spoken forms ("at", "dot", "underscore", spelled letters) into emails and phone numbers, and flags anything that doesn't then look valid so the agent asks.

---

## 6. Browser layer

### 6.1 Backend interface (`browser/backend.py`)

```python
class BrowserBackend(Protocol):
    async def start(self) -> Page            # Playwright page, logged-out
    def live_view_url(self) -> str | None    # None for local
    async def close(self) -> None
```

- **LocalBackend**: `chromium.launch(channel="chrome", headless=BROWSER_HEADLESS)`, viewport 1280×800.
- **BrowserbaseBackend**: `Browserbase().sessions.create(project_id=…, api_timeout=CALL_MAX_SECONDS + 60)`; Playwright `connect_over_cdp(session.connect_url)`; page = `browser.contexts[0].pages[0]`. Live view from `sessions.debug(id).debuggerFullscreenUrl` + `&navbar=false`. Close = end the session via the API **(verify end-session call)**.
- **Option B later**: `ContainerBackend` = LocalBackend + CDP screencast frames pushed to the Daily video track.

### 6.2 EspoCRM page object (`browser/espocrm.py`)

Selectors come from the screen map in workflow §4 (observed 2026-12-20).

| Action | How | Read-back / check |
| --- | --- | --- |
| `login()` | goto `ESPO_URL`; click `#btn-login` | left-nav link "Contacts" visible |
| `open_contacts()` | click nav link "Contacts" | URL hash `#Contact`; header "Contacts" |
| `open_create_form()` | click `a[data-action=create]` | URL hash `#Contact/create`; breadcrumb "create" |
| `set_text(field, value)` | inside `.cell[data-name=<cell>]`: target input, select all, type | input value == value |
| `set_account(name)` | type into the Accounts autocomplete; wait for the dropdown; pick the exact match | chosen value shown in the field; else return `not_found` or `ambiguous(options)` |
| `set_phone_type(type)` | select in the phone cell's dropdown | selected option |
| `read_form()` | for each `.cell[data-name]`: label, current value(s), any validation message | structured dict |
| `save()` | click `button[data-action=save]`; wait for one of: URL `#Contact/view/<id>`, validation message, modal dialog (5 s) | `saved(id)` / `invalid(messages)` / `dialog(text)` |
| `read_record(id)` | on the detail view, read name, account, email, phone | dict; optional `fetch('/api/v1/Contact/<id>')` from inside the page **(verify cookie auth)** |
| `cancel()` | click `button[data-action=cancel]` | URL leaves `/create` |
| `read_screen()` | URL, title, visible headings, open dialogs, plus `read_form()` on the form | structured dict |

Field cells: `name` (first: `input[data-name=firstName]`, last: `input[data-name=lastName]` **(verify exact input selectors in M1)**), `accounts`, `emailAddress`, `phoneNumber`, `description`.

Every action has a 5 s timeout. On timeout: re-read the screen; if the login form is showing, log in again and re-enter typed fields from state.

### 6.3 Overlay (`browser/overlay.js`)

Injected with `page.add_init_script` (survives navigation) and exposed as `window.__cedric`:

- `pointAt(selector, caption)`: moves an orange cursor labelled "Cedric" to the element over 400 ms, draws a highlight box, shows a short caption.
- `clear()`.
- `pointer-events: none` on all overlay elements so they never block clicks.

Tools call `pointAt` about 0.5 s before acting so viewers can follow.

### 6.4 Read-only pane

- Option A: the page embeds the live-view URL in an `<iframe>` with `style="pointer-events:none"`, `tabindex="-1"` and `sandbox="allow-same-origin allow-scripts"`. That is the Browserbase docs' own read-only pattern; there is no API flag for it.
- The page listens for the `browserbase-disconnected` message from the iframe and shows "Browser disconnected".

---

## 7. Conversation flow (`agent/flows.py`)

Pipecat Flows, programmatic style: handlers return `(result, next_node)`. Flows functions are **not cancelled by interruptions by default**, which is what we want: one browser action always completes, and the interruption cancels only the model's next step.

### 7.1 Nodes

| Node | Task for the model (summary) | Functions available | Exit |
| --- | --- | --- | --- |
| `greet` | Introduce yourself in one sentence. Offer the sample contact by name and company, and invite changes. | `use_sample`, `set_field`, `out_of_scope` | `use_sample` or any `set_field` → `collect` |
| `collect` | Make sure first and last name exist. Confirm only spellings that are ambiguous. | `set_field`, `start_demo` | `start_demo` (name present) → `navigate` |
| `navigate` | Say where Contacts and Create Contact are, then go there. | `open_create_form` | success → `fill` |
| `fill` | For each field with a value and not yet typed: say one short line about the field, then call `fill_field`. Apply corrections. | `fill_field`, `set_field`, `read_form` | all set fields `TYPED` → `review` |
| `review` | Read back what is typed (from `read_form`). Ask to save. | `read_form`, `set_field`, `fill_field`, `save_contact` | `save_contact` → `verify` or back to `fill` |
| `verify` | Report the saved record field by field. | `verify_record` | all match → `done`; mismatch → `fill` (edit is a stretch goal) |
| `done` | Say it's saved and where they're looking. Offer to add another. | `start_over` | `start_over` → `collect` with a new sample |

**Global functions** (available in every node): `get_status`, `read_screen`, `cancel_contact`, `out_of_scope`, `end_call`.

### 7.2 Function contracts

Every function returns a dict with `ok`, the facts, and `state` (`CallState.summary()`), so the model always sees fresh state after acting.

| Function | Args | Does | Returns |
| --- | --- | --- | --- |
| `use_sample` | – | Keep the sample values | state |
| `set_field` | `field`, `value` | Normalise; update state (`HEARD`, `source=visitor`). If that field was `TYPED`, mark it for retyping | normalised value, `needs_confirmation` flag |
| `start_demo` | – | Check name present | ok / missing fields |
| `open_create_form` | – | `pointAt` → open Contacts → `pointAt` → Create Contact | ok / error + screen |
| `fill_field` | `field` | `pointAt`, type, read back. Retry once on mismatch | `typed` / `mismatch(page_value)` / `not_found` / `ambiguous(options)` |
| `read_form` | – | Fresh page read | per-field page values |
| `save_contact` | – | Refused unless node is `review` and the visitor confirmed. Click Save | `saved(id)` / `invalid(msgs)` / `dialog(text)` |
| `verify_record` | – | Read detail view; compare with state; set `record_id` and `SAVED` on match | per-field match |
| `get_status` | – | Fresh `read_form` or `verify_record` + state | facts for "what have you done?" |
| `read_screen` | – | `read_screen()` | screen facts |
| `cancel_contact` | – | `cancel()`; confirm nothing saved | ok |
| `out_of_scope` | `request` | Nothing; logs it | guidance text |

### 7.3 Prompt rules (`agent/prompts.py`)

Role prompt, applied in every node:

1. You are Cedric, demonstrating EspoCRM by doing it on screen. The visitor cannot click.
2. One short sentence per turn, said **before** the action it describes; name where on screen things are.
3. Never say a field is typed, or the contact saved or done, unless the last function result says so.
4. If the visitor changes a detail, call `set_field` first, then fix it.
5. Ask rather than guess when a spelling, email or company is unclear.
6. If asked to do something other than add a contact, say plainly you can only add contacts in this demo.

Speak-then-act: the model emits a short text line and a function call in the same response. TTS speaks the line while the function runs; the next line comes only after the function result.

---

## 8. Interruptions

Relies on Pipecat's built-in behaviour ([interruptions](https://docs.pipecat.ai/pipecat/fundamentals/interruptions.md)): when the visitor starts a turn, an `InterruptionFrame` is broadcast; the LLM stops generating, TTS clears its buffer and the transport flushes audio.

Our additions:

- **No separate action queue.** Each browser action is one function call. A running function finishes (not cancelled); the model's next call never happens, because its generation was cancelled. That is the "pause the queue" behaviour from the workflow doc, with no extra code.
- **One action per response.** Parallel tool calls are disabled or, if the model emits several, executed one at a time with a check for an interruption between them.
- **After an interruption**, the next model turn sees the visitor's words plus `state.summary()`, so it knows exactly what was typed.
- **Pause button**: the page sends `pause`; the bot interrupts, stops speaking, and sets a flag that makes browser functions return `paused` until `resume`.

---

## 9. Claim guard (`agent/claim_guard.py`)

A frame processor between the LLM and TTS. For each sentence of agent text:

- if it matches `\b(saved|created|done|added)\b` in the sense of the contact (simple pattern list, tested in unit tests) and `state.may_claim_saved()` is false → replace the sentence with "It isn't saved yet." and record a `claim_guard.blocked` event in the trace;
- otherwise pass it through.

It is a backstop: the prompt and the function results should already prevent false claims. Any block in a trace is a bug to fix.

---

## 10. Page ↔ bot messages

Built-in RTVI events cover transcripts (user and bot), speaking started/stopped and connection state. Custom messages use `RTVIServerMessageFrame(data={...})` from the bot and `client.sendClientMessage(type, data)` from the page.

| Type | Direction | Data |
| --- | --- | --- |
| `browser_ready` | bot → page | `{ live_view_url }` (null locally) |
| `status` | bot → page | `connecting` / `working` (during a browser action; listening/speaking come from RTVI) |
| `step` | bot → page | `{ node, fields: {name: status} }` |
| `chips` | bot → page | `[ "Go ahead", "Use my own details" ]` |
| `call_ending` | bot → page | `{ reason }` |
| `text_input` | page → bot | `{ text }` (typed message or chip) → injected as a user turn |
| `pause` / `resume` | page → bot | – |

---

## 11. Web page (`web/`)

- **Stack**: Vite + vanilla TypeScript, no framework. `PipecatClient` with `DailyTransport`.
- **Start**: `client.startBotAndConnect({ endpoint: START_URL })`.
  - Local: `START_URL = http://localhost:7860/start`, with `requestData: { transport: "daily", createDailyRoom: true }` (local runner).
  - Deployed: `START_URL = /api/start`, a Vercel serverless function that calls `POST https://api.pipecat.daily.co/v1/public/{agent}/start` with `Authorization: Bearer PIPECAT_CLOUD_API_KEY` and `{ createDailyRoom: true }`, and returns the room URL and token. The key never reaches the browser. The function also refuses new calls when 2 are already running (protects the Browserbase quota) **(verify how to count active sessions; fallback: a simple in-memory limit is not reliable on serverless, so use Pipecat Cloud's max-agents setting)**.
- **Layout**: matches `docs/Samples` (workflow §2): logo header; left pane (iframe, or a placeholder locally that says the browser is running headless); right panel (avatar, name, status, EN badge, timer, fullscreen, transcript, chips); bottom bar (keyboard, pause, voice orb, mic mute, end).
- **States**: pre-call, connecting, in call, post-call. "Start without a microphone" joins with mic off and shows the text box.
- **Transcript**: agent lines white, visitor lines orange with "You:"; partial transcripts shown dim and replaced when final.
- **Voice orb**: animates with bot audio level (from the client's audio level events **(verify)**).
- Mobile: panes stack (browser on top, panel below, bar fixed at the bottom).

---

## 12. Observability

- `setup_tracing(service_name="cedric-voice-agent", exporter=OTLPSpanExporter(...))` with the HTTP OTLP exporter pointed at Langfuse: endpoint `{LANGFUSE_BASE_URL}/api/public/otel`, header `Authorization: Basic base64(public:secret)` **(verify against Langfuse docs)**.
- Pipeline worker: `enable_tracing=True`, `enable_turn_tracking=True`, `conversation_id=<call id>`, `additional_span_attributes={"browser_mode": …, "model": …}`.
- Our own spans (`agent/tracing.py`): `tool.<name>` with attributes intent, args, result, read-back value, pass/fail, duration; `claim_guard.blocked`; `call.outcome` (saved / cancelled / failed / timeout) and `record_id` on the call span.
- **Session record for v1 = the Langfuse trace** (transcript, tool spans, outcome) plus Browserbase's own session recording when deployed. Separate storage and screenshots are cut from v1 (was an open item).
- stdout: JSON log lines for errors, reconnects and timeouts (Pipecat Cloud collects stdout).

Latency checks in M6 read from the traces: visitor turn end → first bot audio (target < 1.2 s median), interruption → bot silent (< 300 ms median).

---

## 13. Testing

| Layer | Location | Command | Uses |
| --- | --- | --- | --- |
| 1 Unit | `tests/unit` | `uv run pytest tests/unit` | nothing external |
| 2 Browser | `tests/browser` | `uv run pytest tests/browser` | real demo, local Chrome |
| 3 Conversations | `tests/conversations/*.yaml` | `uv run pytest tests/conversations` | Gemini + local Chrome; no STT/TTS |
| 4 End to end | `tests/e2e` | `uv run python tests/e2e/run.py <scenario>` | Daily, Deepgram, ElevenLabs, local Chrome, Chrome with fake mic |
| 5 Live | – | `uv run bot.py -t daily` + `npm run dev` in `web/` | everything; the owner talks |

**Unit tests** cover: state transitions and `may_claim_saved`; speech normalisation (emails, phones, spelled names); claim-guard patterns.

**Browser tests** (each creates a uniquely named contact, e.g. "Testcedric Xk4q", so our records are easy to spot in the shared demo): login; open form; fill and read back every field; account found / not found / ambiguous; save → `saved(id)`; verify by ID; save with missing last name → `invalid`; cancel.

**Conversation scenarios** (YAML): a list of visitor turns, optionally `interrupt_after: <function name>` to inject a turn right after a given function completes, and assertions on the final state, the page (read by ID) and the agent's text (for example, no "saved" before `verify_record`). Scenarios: the five from workflow §14, plus "visitor gives own details up front", "correction after typing", "cancel before save", "company not found".

**End-to-end runs**: visitor lines generated once with ElevenLabs into `tests/e2e/audio/*.wav` and committed. Chrome launched with `--use-fake-ui-for-media-stream --use-fake-device-for-media-stream --use-file-for-fake-audio-capture=<wav>` opens the local page, starts a call and joins. Barge-in: the WAV has silence, then speech timed to land while the agent is speaking. Pass/fail from the Langfuse trace (via its API) and the saved record.

---

## 14. Deployment

### Bot → Pipecat Cloud

```dockerfile
FROM dailyco/pipecat-base:latest-py3.12
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv
COPY pyproject.toml uv.lock .python-version ./
RUN uv sync --frozen --no-dev        # (verify: install into the image's Python, not a separate venv)
COPY bot.py ./
COPY agent ./agent
```

- Option A needs no browser in the image (Browserbase). Option B would add Chromium and its system libraries.
- Secrets: `pipecat cloud secrets set cedric-secrets --file .env` (only the keys the bot needs).
- `pcc-deploy.toml`: agent name `cedric-voice-agent`, `secret_set = "cedric-secrets"`, image settings, and a max-agents cap of 2 **(verify field name)**.
- Deploy: `pipecat cloud deploy`. One-time `pipecat cloud auth login` by the owner (browser sign-in).
- Set `BROWSER_MODE=browserbase` in the secret set.

### Page → Vercel

- Project root `web/`; build `npm run build`; output `dist/`; function `api/start.ts`.
- Vercel env vars: `PIPECAT_CLOUD_API_KEY`, `PIPECAT_AGENT_NAME=cedric-voice-agent`.
- One-time `vercel login` and `vercel link` by the owner; then `vercel --prod`. The production URL is what goes in the Typeform.

---

## 15. Free-tier limits

| Service | Limit that matters | How we stay inside it |
| --- | --- | --- |
| Browserbase | 1 browser-hour total; 15 min per session; 3 concurrent; 5 sessions/min | Local Chrome for all testing; 10 min call cap; close on call end; 2 concurrent calls max (section 0) |
| Gemini | Free-tier requests per minute **(verify)** | Conversation tests run one at a time; low token use per turn |
| ElevenLabs | Monthly character allowance on free plan **(verify amount)** | No TTS in layers 1–3; e2e visitor audio generated once |
| Deepgram | Free signup credit | Plenty for this |
| Daily / Pipecat Cloud | Free minutes / agent hours **(verify)** | Short calls; idle hang-up at 90 s |
| Vercel | Hobby plan | One small function |
| Langfuse | Free cloud tier event limit **(verify)** | Fine at this volume |

Check each **(verify)** item on the dashboards before submitting.

---

## 16. If time runs short: cut order

Cut from the bottom up; everything above the line is the minimum credible demo.

1. Voice, read-only browser view, the sample-or-your-details flow, verified save, honest status.
2. Corrections before save, clarifying questions, out-of-scope reply.
3. Our custom page styling (the runner's prebuilt client works for a first submission only if pressed).

---

4. Overlay cursor and captions (the highlight box alone is enough).
5. Pause button and typed input.
6. End-to-end fake-mic tests (rely on live tests instead).
7. Account autocomplete (skip Accounts; name and email only).
8. Edit after save (already a stretch goal).

---

## 17. Open items

| Item | Where it's settled |
| --- | --- |
| Browser option A or B | Owner, now (section 0) |
| Sample contact's company (must exist in the demo) | M1 |
| Exact first/last name input selectors; duplicate-warning dialog; edit-view URL | M1 |
| Cookie-authenticated REST check of the saved record | M1 |
| Gemini rate limits, ElevenLabs allowance, Pipecat Cloud/Daily free minutes, Langfuse limits | Before M5 |
| Langfuse OTLP endpoint and auth header | M2 |
| Pipecat Cloud max-agents setting; Dockerfile uv install pattern | M5 |

---

## 18. Sources (read 2026-12-21)

- Pipecat Cloud: [Daily WebRTC sessions](https://docs.pipecat.ai/pipecat-cloud/guides/daily-webrtc.md), [agent images](https://docs.pipecat.ai/pipecat-cloud/fundamentals/agent-images.md), [deploy](https://docs.pipecat.ai/pipecat-cloud/fundamentals/deploy.md), [secrets](https://docs.pipecat.ai/pipecat-cloud/fundamentals/secrets.md)
- Pipecat: [running bots locally](https://docs.pipecat.ai/pipecat/deployment/running-bots-locally.md), [development runner](https://docs.pipecat.ai/api-reference/server/utilities/runner/guide.md), [Flows functions](https://docs.pipecat.ai/pipecat/flows/functions.md), [interruptions](https://docs.pipecat.ai/pipecat/fundamentals/interruptions.md), [OpenTelemetry](https://docs.pipecat.ai/api-reference/server/utilities/opentelemetry.md), [Smart Turn](https://docs.pipecat.ai/api-reference/server/utilities/turn-detection/smart-turn-overview.md), [Deepgram STT](https://docs.pipecat.ai/api-reference/server/services/stt/deepgram.md), [Google LLM](https://docs.pipecat.ai/api-reference/server/services/llm/google.md), [ElevenLabs TTS](https://docs.pipecat.ai/api-reference/server/services/tts/elevenlabs.md), [Silero VAD](https://docs.pipecat.ai/api-reference/server/services/vad/silero-vad-analyzer.md), [custom messaging](https://docs.pipecat.ai/client/guides/custom-messaging.md), [JS Daily transport](https://docs.pipecat.ai/api-reference/client/js/transports/daily.md)
- Browserbase: [Python SDK](https://docs.browserbase.com/reference/sdk/python.md), [live view](https://docs.browserbase.com/platform/browser/observability/session-live-view.md), [live URLs API](https://docs.browserbase.com/reference/api/session-live-urls.md), [timeouts](https://docs.browserbase.com/platform/browser/long-sessions/timeouts.md), [plans](https://docs.browserbase.com/account/billing/plans.md)
- Gemini: [models](https://aistudio.google.com/docs/models), [Gemini 3.5 Flash-Lite](https://aistudio.google.com/docs/models/gemini-3.5-flash-lite), [pricing](https://aistudio.google.com/docs/pricing)
