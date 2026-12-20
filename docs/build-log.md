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
