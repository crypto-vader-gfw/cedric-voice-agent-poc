# Build log

## M0 Skeleton — passed 2026-12-21
- uv project, Python 3.12.15, Pipecat 1.19.0, Playwright 1.66.1, google-genai 3.12.0.
- All service modules import on Windows, including the Daily transport.
- Verified from source: `OutputImageRawFrame(image, size, format)`; Daily video params include `video_out_is_live`, `video_out_framerate`, `video_out_destinations`, `camera_out_send_settings`; runner uses `DailyRunnerArguments`; Smart Turn v3 at `pipecat.audio.turn.smart_turn.local_smart_turn_v3`.
- Gate: `uv run pytest` → 3 passed (config defaults, typing, all voice keys present in `.env`).
