"""The screencast keeps producing correctly sized frames while the agent works, across navigation."""

import time

import pytest

from agent.browser.screencast import Screencast

pytestmark = [pytest.mark.browser, pytest.mark.asyncio(loop_scope="session")]


async def test_screencast_frames_during_form_fill(espo):
    w, h = 1024, 640
    frames = []

    async def sink(frame):
        frames.append(frame)

    cdp = await espo.page.context.new_cdp_session(espo.page)
    cast = Screencast(cdp, sink, width=w, height=h, fps=10, quality=60)
    cpu0, t0 = time.process_time(), time.monotonic()
    await cast.start()
    await espo.open_contacts()          # navigation
    await espo.open_create_form()       # navigation
    await espo.set_text("firstName", "Screencast")
    await espo.set_text("lastName", "Check")
    await espo.cancel()
    elapsed = time.monotonic() - t0
    cpu = time.process_time() - cpu0
    await cast.stop()
    await cdp.detach()

    fps = cast.pushed / elapsed
    print(f"\nreceived={cast.received} pushed={cast.pushed} over {elapsed:.1f}s -> {fps:.1f} fps pushed; "
          f"decode {1000 * cast.decode_seconds / max(1, cast.pushed):.1f} ms/frame; bot-process CPU {100 * cpu / elapsed:.0f}%")
    assert cast.pushed >= 5, "too few frames"
    assert fps <= 10.5, "frame cap not respected"
    f = frames[-1]
    assert f.size == (w, h) and f.format == "RGB" and len(f.image) == w * h * 3
