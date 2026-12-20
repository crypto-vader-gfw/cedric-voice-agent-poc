# Pipecat Cloud image: the bot plus its own headless Chromium (spec §14).
FROM dailyco/pipecat-base:latest-py3.12

# Playwright's Chromium in a fixed path readable at runtime.
ENV PLAYWRIGHT_BROWSERS_PATH=/ms-playwright \
    BROWSER_CHANNEL=chromium \
    BROWSER_HEADLESS=true

# Dependencies from the lock file (same versions as local development).
COPY ./pyproject.toml ./uv.lock ./.python-version ./
RUN uv sync --locked --no-install-project --no-dev

# Chromium and its system libraries (apt runs inside this step).
RUN uv run --no-sync playwright install --with-deps chromium

COPY ./bot.py ./bot.py
COPY ./agent ./agent
