# Build log

## M0 Skeleton — passed 2026-12-21
- uv project, Python 3.12.15, Pipecat 1.19.0, Playwright 1.66.1, google-genai 3.12.0.
- All service modules import on Windows, including the Daily transport.
- Verified from source: `OutputImageRawFrame(image, size, format)`; Daily video params include `video_out_is_live`, `video_out_framerate`, `video_out_destinations`, `camera_out_send_settings`; runner uses `DailyRunnerArguments`; Smart Turn v3 at `pipecat.audio.turn.smart_turn.local_smart_turn_v3`.
- Gate: `uv run pytest` → 3 passed (config defaults, typing, all voice keys present in `.env`).

## M1 Browser layer — passed 2026-12-21
- `agent/browser/`: `chromium.py` (headless Chrome, viewport = video size, overlay init script), `espocrm.py` (page object, every action reads back), `overlay.js` (orange "Cedric" cursor, highlight, caption; `pointer-events:none`).
- Gate: `uv run pytest tests/browser` → 14 passed, twice in a row (~31 s each); no leftover test records.
- Observed on the live demo and handled:
  - Input selectors: `input[data-name=firstName|lastName]`, `input.email-address`, `input.phone-number`, `textarea[data-name=description]`, `.cell[data-name=accounts] input.main-element`.
  - Accounts autocomplete: `.autocomplete-suggestion`; exact match wins ("Irving's Sport Goods" vs "… Branch"); "Irving" → ambiguous; unknown → not_found.
  - Duplicate warning modal "The record you are creating might already exist" with buttons `save` (Create) / `cancel`.
  - Missing last name: cell `has-error` + popover "Last Name is required".
  - Leaving a dirty form: modal "Are you sure you want to leave the form?" (`confirm` / `cancel`).
  - **Escape in a form = Cancel**; never press Escape to close dropdowns (blur instead).
  - URL jump to `#Contact/create` right after a save can fail to render; navigate via the UI.
  - REST works from inside the page with the session cookie: `api/v1/Contact/<id>` for verification, DELETE for test cleanup. Phone type defaults to Mobile.
- Sample company: **Stratabiz** (12 accounts in the demo).

## M2 Agent brain — code done, gate blocked (2026-12-21)
- `agent/state.py`, `speech_normalise.py`, `claim_guard.py`, `browser/tools.py`, `prompts.py`, `flows.py`, `services.py`.
- Text harness `tests/conversations/harness.py` runs the real Flows graph, claim guard, Gemini and browser in an in-process Pipecat pipeline; scripted barge-ins fire the moment a named browser action completes. 7 YAML scenarios.
- Deviation from spec §7.1: `save_contact` saves and verifies by record ID in one call; duplicate warning is answered "Create" automatically and explained.
- Unit tests: 34 passed (state, normalisation, claim guard).
- **Blocked:** Gemini returns 402 "prepayment credits are depleted" for the project behind `GOOGLE_API_KEY`.

## M3 Voice + video — code done, gate blocked
- `browser/screencast.py`: CDP screencast → `OutputImageRawFrame`; newest-frame-only, decode in a thread, fps cap. Layer-2 test: 131 Chrome frames → 25 pushed in 3.4 s (7 fps), 27 ms decode/frame, bot process 21% CPU on this PC.
- `agent/pipeline.py` + `bot.py`: Daily transport with video out, Deepgram → Gemini/Flows → claim guard → ElevenLabs (`eleven_flash_v2_5`), RTVI messages, idle prompts, 10-min limit, pause/resume/end.
- Keys checked: Deepgram OK, Langfuse OK, ElevenLabs TTS OK (key lacks voices_read; not needed), Gemini key valid but no credit, **Daily key rejected (401)** so local rooms can't be created.
- Visitor WAVs generated (ElevenLabs) and checked with Deepgram: transcripts exact.

## M4 Web page — built
- `web/`: Vite + TypeScript, PipecatClient + DailyTransport; layout per Samples; states pre-call / connecting / in call / ended; chips, typed input, pause, mic, end, fullscreen; `?mock` mode for UI review. `npm run build` clean (strict TS).
- Screenshots reviewed at 1440×860 and 390×844; fixed: hidden text box showing, stale chips, transcript clipping on mobile.
- `web/api/start.ts`: Vercel function holding the Pipecat Cloud key; 429 → "busy".

## M5 Deploy — files ready
- `Dockerfile` (pipecat-base py3.12 + Playwright Chromium), `pcc-deploy.toml` (agent-3x, max 3, 660 s backstop, build excludes `.env`), `web/vercel.json`. Pipecat CLI installed as a uv tool (`~/.local/bin/pipecat`), cloud builds so no local Docker needed.
