"""Entry point for Pipecat Cloud and the local dev runner (`uv run bot.py -t daily`)."""

from pipecat.runner.types import RunnerArguments

from agent.pipeline import run_call


async def bot(runner_args: RunnerArguments):
    room_url = getattr(runner_args, "room_url", None)
    token = getattr(runner_args, "token", None)
    if not room_url:
        raise RuntimeError(f"Cedric needs a Daily room; got {type(runner_args).__name__}")
    await run_call(room_url, token, handle_sigint=getattr(runner_args, "handle_sigint", False))


if __name__ == "__main__":
    from pipecat.runner.run import main

    main()
