# Cedric voice agent (take-home demo)

Voice agent that creates a Contact in the public EspoCRM demo (https://demo.us.espocrm.com) through a headless browser, streamed to the visitor as the bot's Daily video. Deadline: Monday 21 December 2026.

Read first: `docs/04-spec.md` (the build spec), `docs/02-workflow-description.md` (behaviour), `docs/build-log.md` (progress and measurements).

## Commands
- Setup: `uv sync` (Python 3.12 venv in `.venv`)
- Layer 1 unit: `uv run pytest tests/unit`
- Layer 2 browser (real demo, local headless Chrome): `uv run pytest tests/browser`
- Layer 3 conversations (Gemini, no STT/TTS): `uv run pytest tests/conversations`
- Layer 4 e2e (Daily + fake-mic Chrome): `uv run python tests/e2e/run.py <scenario>`
- Local bot: `uv run bot.py -t daily`

## Rules
- Never print or commit `.env` values; check keys by name only. `.env`, `.env.example`, `docs/Samples/` stay out of git (public repo).
- Commits as the repo-local author `waynec`; one commit per passing milestone gate.
- Cost guards: layers 1–3 never call ElevenLabs or Pipecat Cloud. Pipecat Cloud has a $20 cap (agent-3x, $0.03/min); deployed runs only at M5/M6.
- One headless Chrome at a time (low-memory machine); use installed Chrome (`channel="chrome"`) locally, never download Chromium here.
- Test contacts are named `Testcedric <random>`; the shared demo is full of other people's records, so verify by record ID, never by name.
- The agent may say "saved" only after the record ID is read back and fields verified (`CallState.may_claim_saved()`).
- Pipecat 1.19: import Flows from `pipecat.flows`; runner args are `DailyRunnerArguments`; `OutputImageRawFrame(image, size, format)`.
