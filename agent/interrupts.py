"""Marks CallState.interrupted when the visitor barges in, so multi-step browser actions
stop after the step they are on (the running step itself always completes)."""

from pipecat.frames.frames import Frame, InterruptionFrame, UserStartedSpeakingFrame
from pipecat.processors.frame_processor import FrameDirection, FrameProcessor

from agent.state import CallState


class InterruptWatcher(FrameProcessor):
    def __init__(self, state: CallState):
        super().__init__()
        self.state = state

    async def process_frame(self, frame: Frame, direction: FrameDirection):
        await super().process_frame(frame, direction)
        if isinstance(frame, (InterruptionFrame, UserStartedSpeakingFrame)):
            self.state.interrupted = True
        await self.push_frame(frame, direction)
