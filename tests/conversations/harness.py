"""Layer-3 harness: the real Flows graph, claim guard, Gemini and browser, with text turns.

A turn can be scheduled to arrive right after a named browser function completes, which is
how an interruption lands in a real call (the visitor speaks while the agent is mid-task).
"""

from __future__ import annotations

import asyncio
import sys
import time
from dataclasses import dataclass, field

from loguru import logger
from pipecat.flows import FlowManager
from pipecat.frames.frames import (
    EndFrame,
    FunctionCallInProgressFrame,
    FunctionCallResultFrame,
    InterruptionFrame,
    LLMFullResponseEndFrame,
    LLMFullResponseStartFrame,
    LLMMessagesAppendFrame,
    LLMTextFrame,
    TTSSpeakFrame,
)
from pipecat.pipeline.pipeline import Pipeline
from pipecat.pipeline.worker import PipelineWorker
from pipecat.processors.aggregators.llm_context import LLMContext
from pipecat.processors.aggregators.llm_response_universal import LLMContextAggregatorPair
from pipecat.processors.frame_processor import FrameDirection, FrameProcessor
from pipecat.workers.runner import WorkerRunner

from agent.browser.espocrm import EspoCRM
from agent.browser.tools import BrowserTools
from agent.claim_guard import ClaimGuard
from agent.config import Settings
from agent.flows import CedricFlow
from agent.interrupts import InterruptWatcher
from agent.services import make_llm
from agent.state import CallState

logger.remove()
logger.add(sys.stderr, level="WARNING")

TOOL_NAMES = ("fill_form", "open_create_form", "fill_field", "read_form", "save_contact", "verify_record", "cancel_contact", "read_screen")


@dataclass
class Transcript:
    lines: list[tuple[str, str]] = field(default_factory=list)  # (speaker, text)
    calls: list[str] = field(default_factory=list)

    def agent_text(self) -> str:
        return " ".join(t for s, t in self.lines if s in ("agent", "say"))

    def dump(self) -> str:
        return "\n".join(f"{s:>6}: {t}" for s, t in self.lines)


class _Collector(FrameProcessor):
    def __init__(self, transcript: Transcript):
        super().__init__()
        self.t = transcript
        self.buf = ""
        self.pending_llm = 0
        self.pending_fn = 0
        self.last = time.monotonic()

    async def process_frame(self, frame, direction):
        await super().process_frame(frame, direction)
        if direction == FrameDirection.DOWNSTREAM:
            if isinstance(frame, LLMFullResponseStartFrame):
                self.pending_llm += 1
            elif isinstance(frame, LLMFullResponseEndFrame):
                self.pending_llm = max(0, self.pending_llm - 1)
                self.flush()
            elif isinstance(frame, LLMTextFrame):
                self.buf += frame.text
            elif isinstance(frame, TTSSpeakFrame):
                self.flush()
                self.t.lines.append(("say", frame.text))
            elif isinstance(frame, FunctionCallInProgressFrame):
                self.pending_fn += 1
                self.flush()
                self.t.calls.append(frame.function_name)
                self.t.lines.append(("tool", f"{frame.function_name}({frame.arguments})"))
            elif isinstance(frame, FunctionCallResultFrame):
                self.pending_fn = max(0, self.pending_fn - 1)
            elif isinstance(frame, InterruptionFrame):
                self.flush()
                self.pending_llm = 0
            self.last = time.monotonic()
        await self.push_frame(frame, direction)

    def flush(self):
        if self.buf.strip():
            self.t.lines.append(("agent", self.buf.strip()))
        self.buf = ""

    def idle_for(self) -> float:
        if self.pending_llm or self.pending_fn:
            return 0.0
        return time.monotonic() - self.last


class TextCall:
    def __init__(self, settings: Settings, crm: EspoCRM):
        self.settings = settings
        self.crm = crm
        self.state = CallState.with_sample()
        self.transcript = Transcript()
        self._fn_done: dict[str, asyncio.Event] = {}

    async def __aenter__(self):
        self.tools = BrowserTools(self.crm, self.state, speak=self._speak)
        self._wrap_tools()
        self.flow = CedricFlow(self.state, self.tools)
        llm = make_llm(self.settings)
        self.agg = LLMContextAggregatorPair(LLMContext())
        self.guard = ClaimGuard(self.state)
        self.collector = _Collector(self.transcript)
        pipeline = Pipeline([self.agg.user(), InterruptWatcher(self.state), llm, self.guard, self.collector, self.agg.assistant()])
        self.worker = PipelineWorker(pipeline, idle_timeout_secs=None)
        self.fm = FlowManager(llm=llm, context_aggregator=self.agg, worker=self.worker)
        self.runner = WorkerRunner(handle_sigint=False)
        await self.runner.add_workers(self.worker)
        self._task = asyncio.create_task(self.runner.run())
        await asyncio.sleep(0.5)
        await self.fm.initialize(self.flow.greet_node())
        await self.wait_idle()
        return self

    async def __aexit__(self, *exc):
        try:
            await self.worker.queue_frame(EndFrame())
            await asyncio.wait_for(self._task, 10)
        except Exception:
            await self.worker.cancel()
        # Delete records this call created (by ID only), then leave any open form.
        ids = {c["id"] for c in self.state.saved_contacts}
        for h in self.state.history:
            if h.result.get("record_id"):
                ids.add(h.result["record_id"])
        for rid in ids:
            await self.crm.api(f"Contact/{rid}", "DELETE")
        if self.crm.on_create_form():
            await self.crm.cancel()

    async def _speak(self, text: str):
        await self.worker.queue_frame(TTSSpeakFrame(text))

    def _wrap_tools(self):
        def make(orig, fn_name):
            async def wrapped(*a, **kw):
                res = await orig(*a, **kw)
                ev = self._fn_done.get(fn_name)
                if ev:
                    ev.set()
                return res
            return wrapped

        for name in TOOL_NAMES:
            setattr(self.tools, name, make(getattr(self.tools, name), name))
        # "field_typed": fires after each single field lands on screen (mid fill_form).
        setattr(self.tools, "_fill_one", make(self.tools._fill_one, "field_typed"))

    async def wait_idle(self, quiet: float = 2.0, timeout: float = 120.0):
        start = time.monotonic()
        while time.monotonic() - start < timeout:
            await asyncio.sleep(0.25)
            if self.collector.idle_for() >= quiet:
                return
        raise TimeoutError("agent did not settle:\n" + self.transcript.dump())

    async def say(self, text: str, after_function: str | None = None):
        """Send a visitor turn; with after_function, wait for that browser action and barge in."""
        if after_function:
            ev = self._fn_done.setdefault(after_function, asyncio.Event())
            deadline = time.monotonic() + 120
            # Barge in when the action lands; if the agent instead stops and waits for the
            # visitor (e.g. asks a question), the line is simply their reply.
            while not ev.is_set() and self.collector.idle_for() < 3.0 and time.monotonic() < deadline:
                await asyncio.sleep(0.2)
            del self._fn_done[after_function]
            if ev.is_set():
                await self.worker.queue_frame(InterruptionFrame())
            else:
                self.transcript.lines.append(("note", f"{after_function} not called; sent as a reply"))
        self.transcript.lines.append(("user", text))
        await self.worker.queue_frame(LLMMessagesAppendFrame([{"role": "user", "content": text}], run_llm=True))

    def arm(self, function_name: str):
        """Start watching for a function before the turn that triggers it is sent."""
        self._fn_done[function_name] = asyncio.Event()
