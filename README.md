# Cedric: a voice agent that operates a real CRM

Talk to Cedric and watch him add a Contact in the public [EspoCRM demo](https://demo.us.espocrm.com). He clicks and types in a real browser, explains each step as he goes, and takes corrections mid-sentence ("wait, make it Janet"). He only says "saved" after reading the new record back by its ID and checking every field.

- **Live demo:** https://cedric-voice-agent.vercel.app. Allow microphone access. The first start can take up to a minute because the servers scale to zero.
- **Technical notes (PDF):** https://cedric-voice-agent.vercel.app/technical-notes.pdf. Covers the stack, a system map, the call start-up sequence, and how the agent reads and operates the interface.

## What it does

1. Cedric greets the visitor and offers a sample person (Jane Doe from Stratabiz) or the visitor's own details.
2. He opens **Contacts**, clicks **Create Contact** and fills the form one field at a time, saying each value as he types it. The browser is streamed to the visitor as live video.
3. The visitor can interrupt at any time to change a value, ask "what have you done so far?" or "what fields are there?", cancel, or type instead of speaking.
4. He reads back the key details and asks before saving.
5. He saves, verifies the record through EspoCRM's API, and opens the new contact's page.

**Fields Cedric can fill:**
- title, first and last name, and company (picked from existing accounts);
- email, plus a second email;
- phone and phone type (Mobile, Office, Home, Fax, Other), plus a second phone and its type;
- street, city, state, postal code and country;
- birthday and description.

Assigned User and Teams are pointed out and explained, but not changed.

## Stack

| Layer | Choice |
|---|---|
| Voice pipeline | [Pipecat](https://github.com/pipecat-ai/pipecat) 1.19 with Pipecat Flows (Python 3.12) |
| Transport | Daily WebRTC: visitor audio in, bot audio out, and the browser as the bot's video track |
| Speech to text | Deepgram (streaming) |
| LLM | Google Gemini 3.5 Flash, thinking off (about 1 s to first token) |
| Text to speech | ElevenLabs `eleven_flash_v2_5` |
| Browser | Playwright driving headless Chromium, streamed with Chrome's DevTools screencast |
| Bot hosting | Pipecat Cloud (`agent-3x`, scales to zero, at most 3 concurrent calls) |
| Web page | Vite + TypeScript with `@pipecat-ai/client-js`, hosted on Vercel |
| Observability | OpenTelemetry → Langfuse, one trace per call |

```
Visitor's browser ──POST /api/start──▶ Vercel function ──▶ Pipecat Cloud (creates a Daily room, starts the bot)
       ▲  │
       │  └── Daily WebRTC room ──▶ Deepgram ─▶ echo filter ─▶ Gemini + Flows ─▶ claim guard ─▶ ElevenLabs ──┐
       │                                                     │ tool calls                                │
       └──── bot audio + video ◀── CDP screencast ◀── headless Chromium (Playwright) ──▶ EspoCRM demo ◀─────┘
```

## How it works, briefly

- **The LLM never touches the page.** It calls tools such as `set_field`, `fill_form`, `read_form`, `save_contact` and `cancel_contact`. Python code behind each tool does the browser work and returns short, factual results.
- **Acting:** Cedric types into fields character by character, picks options in the dropdowns, clicks "+" to add a second email or phone, chooses the company from EspoCRM's suggestion list, and handles duplicate warnings and validation errors. An injected overlay shows his cursor and a caption for each action.
- **Reading:** after typing, he reads each value back from the page. After saving, he reads the record through EspoCRM's REST API, inside the same logged-in session, and checks it field by field.
- **Safety rails:**
  - **Claim guard:** blocks any "saved" claim until the read-back has passed, and stops tool output from being spoken.
  - **Echo filter:** stops Cedric from hearing his own voice through the visitor's microphone.
  - **No double fills:** a second request to fill the form while one is running is ignored.
- **Conversation states (Pipecat Flows):** greet → collect → fill → review → done. Each state exposes only the tools that make sense in it, so the model can't save before the review step.

## Repository layout

```
bot.py                  Pipecat Cloud / local entry point
agent/
  pipeline.py           one call: transport, STT, echo filter, LLM + Flows, claim guard, TTS, video
  flows.py, prompts.py  conversation states, tools and instructions
  state.py              call state: field values, typed/verified status, may_claim_saved()
  browser/              Chromium launch, EspoCRM page actions, screencast, on-page overlay, tools
  echo_filter.py, claim_guard.py, speech_*.py, dates.py, tracing.py
web/                    visitor page (Vite + TS) and the Vercel function api/start.ts
tests/                  unit, browser, conversation and end-to-end layers
docs/                   build decisions, workflow, spec, build log, technical notes
```

## Running locally

You need Python 3.12 with [uv](https://docs.astral.sh/uv/), Node 20+, and Google Chrome (used locally through Playwright's `channel="chrome"`).

```bash
uv sync
# create .env with the keys listed below (never commit it)
uv run bot.py -t daily  # starts the bot against a Daily room
cd web && npm install && npm run dev
```

This is the fast development loop: no deploy and no cold start. The local bot joins its room in about 4 seconds, and its logs stream live in the first terminal. Video quality is lower locally: it is encoded on your machine and sent over your own upload, so judge video quality on the deployed site.

1. **Terminal 1:** `uv run bot.py -t daily` starts the Pipecat runner on `localhost:7860`.
2. **Terminal 2:** `cd web && npm run dev`, then open `http://localhost:5173` and press Start.
3. Vite proxies the page's `/api/start` to the runner. The runner creates a Daily room, starts the bot in it, and the page joins.
4. Restart terminal 1 after a bot change; the page reloads by itself.
5. Deploy only once a change works locally, then run one live check against the deployed site.

The bot reads these variables from `.env`. Only the names are listed here:

- **Required:** `GOOGLE_API_KEY`, `DEEPGRAM_API_KEY`, `ELEVENLABS_API_KEY`, `ELEVENLABS_VOICE_ID`, `DAILY_API_KEY`.
- **Optional:** `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY` and `LANGFUSE_BASE_URL`, for tracing.
- **Tuning:** `GEMINI_MODEL`, the `VIDEO_*` settings and the `CALL_*`/`IDLE_*` limits are optional. See `agent/config.py`.

The Vercel function needs `PIPECAT_CLOUD_API_KEY`, and optionally `PIPECAT_AGENT_NAME`.

## Tests

| Layer | Command | What it covers |
|---|---|---|
| 1 · Unit | `uv run pytest tests/unit` | Normalising spoken values, dates, call state, claim guard, echo filter (built from real echoed calls), tracing filter |
| 2 · Browser | `uv run pytest tests/browser` | The real EspoCRM demo in local headless Chrome: every field, extra rows, phone types, save, read-back by ID |
| 3 · Conversations | `uv run pytest tests/conversations` | Gemini + Flows with scripted visitor turns and no audio: corrections, cancel, questions, title, address, second email and phone, phone types |
| 4 · End to end | `uv run python tests/e2e/run.py happy --url https://cedric-voice-agent.vercel.app/` | Chrome with a fake microphone plays recorded phrases into the deployed site; checks audio, video and the saved record. Other scenarios: `correction`, `status` |

Layers 1–3 never call ElevenLabs or Pipecat Cloud. Test contacts are verified by record ID, because the shared demo is full of other people's records.

## Deploying

- **Bot:** `pipecat cloud deploy`, configured in `pcc-deploy.toml`. Secrets live in the Pipecat Cloud secret set `cedric-secrets`.
- **Page:** `cd web && npx vercel deploy --prod`

## Cost and limits

- **Cost:** about $0.03 per call-minute on Pipecat Cloud, plus speech-to-text, LLM and text-to-speech usage. Spend is capped at $20.
- **Cold starts:** the bot scales to zero when idle, so a cold start takes 20–55 s. The page shows a progress bar and waits up to 150 s.
- **Call limits:** each call is capped at 10 minutes, an idle call ends itself, and at most 3 calls run at once.

## Known limitations

- There is one workflow, Create Contact, by design. The page selectors follow EspoCRM's current markup; the browser test layer exists to catch changes.
- The echo filter works on top of the browser's own echo cancellation. A correction repeated almost word for word within a few seconds of Cedric saying it could be mistaken for echo.
- `/api/start` is open because this is a public demo. Abuse is bounded by the concurrency, call-length and spend caps rather than by authentication.
- Email flags (Primary, Opted Out, Invalid), Assigned User and Teams are explained but not changed.

---

© 2026 · Developed by Wayne C
