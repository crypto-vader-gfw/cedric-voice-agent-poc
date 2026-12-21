"""One call: Daily transport (audio in/out + browser video out), Deepgram → Gemini/Flows →
claim guard → ElevenLabs, with the bot's own headless Chromium (spec §4)."""

from __future__ import annotations

import asyncio
import uuid
from typing import Any

from loguru import logger
from pipecat.audio.vad.silero import SileroVADAnalyzer
from pipecat.flows import FlowManager
from pipecat.frames.frames import EndFrame, InterruptionFrame, TTSSpeakFrame

from pipecat.turns.user_mute import MuteUntilFirstBotCompleteUserMuteStrategy
from pipecat.turns.user_start import MinWordsUserTurnStartStrategy
from pipecat.turns.user_turn_strategies import UserTurnStrategies

from agent.echo_filter import EchoFilter
from agent.speech_text import tts_transform
from agent.speech_tracker import SpeechTracker
from pipecat.pipeline.pipeline import Pipeline
from pipecat.pipeline.worker import PipelineParams, PipelineWorker
from pipecat.processors.aggregators.llm_context import LLMContext
from pipecat.processors.aggregators.llm_response_universal import (
    LLMContextAggregatorPair,
    LLMUserAggregatorParams,
)
from pipecat.processors.frameworks.rtvi.frames import RTVIServerMessageFrame
from pipecat.processors.frameworks.rtvi.processor import RTVIProcessor
from pipecat.services.deepgram.stt import DeepgramSTTService
from pipecat.services.elevenlabs.tts import ElevenLabsTTSService
from pipecat.transports.daily.transport import DailyParams, DailyTransport
from pipecat.workers.runner import WorkerRunner

from agent import tracing
from agent.browser.chromium import ChromiumBackend
from agent.browser.espocrm import EspoCRM
from agent.browser.screencast import Screencast
from agent.browser.tools import BrowserTools
from agent.claim_guard import ClaimGuard
from agent.config import Settings, load_settings
from agent.flows import CedricFlow
from agent.interrupts import InterruptWatcher
from agent.services import make_llm
from agent.state import CallState

ELEVENLABS_MODEL = "eleven_flash_v2_5"  # ElevenLabs' lowest-latency model


async def run_call(room_url: str, token: str | None, settings: Settings | None = None, handle_sigint: bool = False) -> None:
    s = settings or load_settings()
    call_id = uuid.uuid4().hex[:12]
    tracing_on = tracing.setup(s)
    tracer = tracing.ToolTracer(call_id) if tracing_on else None
    logger.info(f"call {call_id} starting")

    transport = DailyTransport(
        room_url, token, "Cedric",
        DailyParams(
            audio_in_enabled=True, audio_out_enabled=True,
            video_out_enabled=True, video_out_is_live=False,
            video_out_width=s.video_width, video_out_height=s.video_height, video_out_framerate=s.video_fps,
            video_out_bitrate=s.video_bitrate,
            # One full-resolution layer (Daily names a single layer "low"): screen text blurs badly
            # on downscaled simulcast layers. Verified against a real Daily room.
            camera_out_send_settings={"maxQuality": "low", "encodings": {
                "low": {"maxBitrate": s.video_bitrate, "maxFramerate": s.video_fps, "scaleResolutionDownBy": 1}}},
        ),
    )
    stt = DeepgramSTTService(api_key=s.deepgram_api_key)
    llm = make_llm(s)
    tts = ElevenLabsTTSService(api_key=s.elevenlabs_api_key, voice_id=s.elevenlabs_voice_id, model=ELEVENLABS_MODEL,
                               text_transforms=[("*", tts_transform)])  # emails/phones spoken, shown written

    state = CallState.with_sample()
    guard = ClaimGuard(state, on_block=(lambda txt: tracer.event("claim_guard.blocked", text=txt)) if tracer else None)
    voice = SpeechTracker()  # knows when Cedric is audibly speaking and what he said
    agg = LLMContextAggregatorPair(
        LLMContext(),
        user_params=LLMUserAggregatorParams(
            vad_analyzer=SileroVADAnalyzer(), user_idle_timeout=s.idle_prompt_seconds,
            # A turn starts from recognised words, not raw sound. Transcripts pass the EchoFilter
            # first, so Cedric's own voice can't interrupt him; one real word ("Wait") is enough.
            user_turn_strategies=UserTurnStrategies(start=[MinWordsUserTurnStartStrategy(min_words=1)]),
            # The browser's echo canceller needs a few seconds to adapt at the start of a call;
            # ignore the mic until Cedric's greeting has finished so it can't hear itself.
            user_mute_strategies=[MuteUntilFirstBotCompleteUserMuteStrategy()],
        ),
    )
    rtvi = RTVIProcessor()
    pipeline = Pipeline([transport.input(), stt, EchoFilter(voice), agg.user(), InterruptWatcher(state), llm, guard, tts, transport.output(), voice, agg.assistant()])
    worker = PipelineWorker(
        pipeline,
        params=PipelineParams(enable_metrics=True, enable_usage_metrics=True),
        rtvi_processor=rtvi,
        enable_tracing=tracing_on, enable_turn_tracking=True, conversation_id=call_id,
        additional_span_attributes={"model": s.gemini_model, "video": f"{s.video_width}x{s.video_height}@{s.video_fps}"},
        idle_timeout_secs=s.idle_end_seconds + 30,
    )

    async def notify(kind: str, data: dict[str, Any]) -> None:
        await worker.queue_frame(RTVIServerMessageFrame(data={"type": kind, **data}))

    # Browser starts while the room is joined (spec §4.2 step 2).
    backend = ChromiumBackend(s)
    crm_holder: dict[str, Any] = {}

    async def start_browser() -> None:
        page = await backend.start()
        crm = EspoCRM(page, s.espo_url)
        cast = Screencast(await backend.cdp_session(), lambda f: transport.output().queue_frame(f),
                          width=s.video_width, height=s.video_height, fps=s.video_fps, quality=s.video_jpeg_quality)
        await crm.login()
        crm_holder.update(crm=crm, cast=cast)

    browser_task = asyncio.create_task(start_browser())
    flow_holder: dict[str, Any] = {}
    idle_count = 0
    ended = asyncio.Event()
    end_reason = {"reason": "agent_ended"}

    async def end_call(reason: str) -> None:
        if ended.is_set():
            return
        ended.set()
        end_reason["reason"] = reason
        logger.info(f"call {call_id} ending: {reason}")
        try:
            await notify("call_ending", {"reason": reason})
        except Exception:
            pass
        await worker.queue_frame(EndFrame())

    async def watch_client_ready(seconds: float = 20.0) -> None:
        # A page can join the room and play audio without finishing its own start-up
        # (no client-ready); it then can't send us anything, so record it from this side.
        await asyncio.sleep(seconds)
        if not rtvi.client_ready and not ended.is_set():
            logger.warning(f"call {call_id} page joined {seconds:.0f}s ago but never sent client-ready")

    @transport.event_handler("on_client_connected")
    async def on_connected(_transport, _client):
        asyncio.create_task(watch_client_ready())
        await notify("status", {"status": "connecting"})
        try:
            await browser_task
        except Exception as e:
            logger.exception("browser failed to start")
            await worker.queue_frame(TTSSpeakFrame("Sorry, the demo browser didn't start. Please try again in a minute."))
            await end_call(f"browser_error: {e}")
            return
        crm, cast = crm_holder["crm"], crm_holder["cast"]
        await cast.start()  # only once the pipeline is running
        async def speak(text: str) -> None:
            # Returns once the line has actually been heard, so actions never outrun the voice.
            before = voice.starts
            await worker.queue_frame(TTSSpeakFrame(text))
            await voice.wait_until_quiet(before, text)

        tools = BrowserTools(crm, state, notify=notify, tracer=tracer, speak=speak)
        flow = CedricFlow(state, tools)
        fm = FlowManager(llm=llm, context_aggregator=agg, worker=worker, transport=transport)
        flow_holder.update(flow=flow, fm=fm)
        await notify("browser_ready", {})
        await notify("chips", {"chips": ["Go ahead", "Use my own details"]})
        await fm.initialize(flow.greet_node())

    @transport.event_handler("on_client_disconnected")
    async def on_disconnected(_transport, _client):
        await end_call("visitor_left")

    @agg.user().event_handler("on_user_turn_idle")
    async def on_idle(_aggregator, *args):
        nonlocal idle_count
        idle_count += 1
        if idle_count == 1:
            await worker.queue_frame(TTSSpeakFrame("Are you still there? Just say go ahead when you're ready, or tell me to stop."))
        else:
            await worker.queue_frame(TTSSpeakFrame("I'll end the call now. Thanks for watching!"))
            await asyncio.sleep(4)
            await end_call("idle")

    @agg.user().event_handler("on_user_turn_started")
    async def on_user_turn(_aggregator, *args):
        nonlocal idle_count
        idle_count = 0

    @rtvi.event_handler("on_client_message")
    async def on_client_message(_rtvi, message):
        kind = getattr(message, "type", None) or (message.get("type") if isinstance(message, dict) else None)
        if kind == "pause":
            state.paused = True
            await worker.queue_frame(InterruptionFrame())
            await notify("status", {"status": "paused"})
        elif kind == "resume":
            state.paused = False
            await notify("status", {"status": "idle"})
        elif kind == "end":
            await end_call("visitor_ended")
        elif kind == "video_status":
            # The page reports whether Cedric's browser video reached it (and how long it took).
            data = getattr(message, "data", None) or (message.get("data") if isinstance(message, dict) else None) or {}
            logger.info(f"call {call_id} page video {data.get('status')} after {data.get('seconds_since_start')}s "
                        f"({str(data.get('browser', ''))[:120]})")

    async def call_timer():
        await asyncio.sleep(max(0, s.call_max_seconds - 30))
        await worker.queue_frame(TTSSpeakFrame("We're nearly out of time for this demo, so I'll wrap up in a moment."))
        await asyncio.sleep(30)
        await end_call("time_limit")

    timer = asyncio.create_task(call_timer())
    runner = WorkerRunner(handle_sigint=handle_sigint)
    await runner.add_workers(worker)
    try:
        await runner.run()
    finally:
        timer.cancel()
        if tracer:
            saved = [c["id"] for c in state.saved_contacts] + ([state.record_id] if state.may_claim_saved() else [])
            tracer.event("call.outcome", outcome="saved" if saved else end_reason["reason"],
                         reason=end_reason["reason"], record_ids=",".join(saved),
                         actions=len(state.history), guard_blocks=len(guard.blocked))
        if cast := crm_holder.get("cast"):
            logger.info(f"call {call_id} video frames: {cast.received} from Chrome, {cast.pushed} sent")
            await cast.stop()
        browser_task.cancel()
        await backend.close()
        if tracing_on:
            tracing.flush()
        logger.info(f"call {call_id} finished; record={state.record_id}")
