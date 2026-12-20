# Cedric voice agent: build decisions

Dec 20, 2026 · @Wayne

## Context

We are building a prototype voice agent that operates the [EspoCRM public demo](https://demo.us.espocrm.com/) through the browser for one workflow, end to end. It is the take-home for Supercedric's [Software Engineer (Voice AI & Browser Automation)](https://sg.linkedin.com/jobs/view/software-engineer-at-supercedric-4503038879) role and is submitted through their [Typeform](https://form.typeform.com/to/aw1pdlTo). The posting says applications that don't follow the instructions are rejected automatically.

The team will evaluate the agent in three ways:

1. **Guide:** they talk to it and it walks them through the workflow.
2. **Do:** they give it the details, then check the result on screen.
3. **Interrupt:** they cut in, for example to correct a name before saving. They're checking whether it adapts, asks when unsure, and accurately describes what it did.

What the grade depends on: handling interruptions, keeping speech in sync with the screen, and never reporting false success. Breadth of features matters much less.

How to use this doc: each decision lists its options and a recommendation. Type your choice and any notes on the **Your answer** line under it, or leave a comment.

## Decision 1: Workflow

Recommended: **Create Contact.** Their own interruption example (correcting a name before saving) matches it exactly, and form filling is the most reliable thing to automate.

| Option                           | Pros                                                                                                                 | Cons                                                                    |
| -------------------------------- | -------------------------------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------- |
| **Create Contact** (recommended) | Clear fields. Many points where someone can interrupt (name, email, phone, account). Easy to check the saved record. | Less visually striking.                                                 |
| Move Opportunity stage           | Looks good on screen. The other example in the brief.                                                                | Kanban drag is harder to automate. Fewer chances to show interruptions. |
| Create Lead, then convert        | Most impressive end to end.                                                                                          | Longer flow, so more can break live. Better as a stretch goal.          |

**Your answer:**
Create Contact
**Notes:**

## Decision 2: Voice pipeline

Recommended: **cascaded speech-to-text, then LLM, then text-to-speech, using a voice framework** (Pipecat in Python or LiveKit Agents). It has built-in barge-in, and each stage can be logged, which helps trace failures.

| Option                                                            | Pros                                                                                                         | Cons                                                                                          |
| ----------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------ | --------------------------------------------------------------------------------------------- |
| **Cascaded STT → LLM → TTS via Pipecat or LiveKit** (recommended) | Built-in interruption handling. Works with any LLM that does good tool calling. Each stage can be inspected. | More parts to wire up and configure.                                                          |
| Speech-to-speech realtime model (OpenAI Realtime, Gemini Live)    | Lowest latency. Most natural turn-taking.                                                                    | Less control over tool calls. Speech can drift from the screen. Failures are harder to trace. |
| Browser Web Speech API + LLM                                      | Fastest to build. No audio infrastructure.                                                                   | Weak barge-in and lower quality. Reads as a toy.                                              |

If we go cascaded, suggested providers: Deepgram for STT, a fast Claude model (e.g. Haiku 5.5) for tool calling, Cartesia or ElevenLabs for TTS.

**Your answer:**Cascaded STT-> LLM -> TTS

**Notes:** We will assess Pipecat or LiveKit

## Decision 3: Browser control

Recommended: **a hybrid.** Playwright with typed tools for the workflow's main path, each checking the page after it acts, plus an accessibility-tree read as a fallback for questions about the screen.

| Option                                                                                                        | Pros                                                                             | Cons                                          |
| ------------------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------- | --------------------------------------------- |
| **Hybrid: typed tools + accessibility-tree read** (recommended)                                               | Reliable on the main path, and can still answer "what's on screen".              | A little more work than typed tools alone.    |
| Playwright + typed per-workflow tools only (`open_create_contact`, `fill_field`, `click_save`, `read_record`) | Fast and reliable. Each action is checked against the page, so no false success. | Can't handle anything off the planned path.   |
| General DOM/accessibility agent (browser-use, Stagehand)                                                      | Works on any page.                                                               | Slower and less reliable during a timed demo. |
| Vision / computer use                                                                                         | Closest to how a person sees the screen.                                         | Slowest, most expensive, most fragile live.   |

**Your answer:**Hybrid typed tools + accessibility-tree read

**Notes:**

## Decision 4: Where it runs and what we submit

Recommended: **a visible (headed) Chromium window on your machine, a recorded video and a GitHub repo**, unless the Typeform asks for a live link. This option depends on that open question.

| Option                                                                             | Pros                                                                   | Cons                                                |
| ---------------------------------------------------------------------------------- | ---------------------------------------------------------------------- | --------------------------------------------------- |
| **Local headed browser + video + repo** (recommended)                              | Simplest and most reliable. Shown live again in the walkthrough round. | Evaluators can't try it themselves.                 |
| Hosted: remote browser (e.g. Browserbase) streamed to a web page with a mic button | Evaluators can talk to it directly.                                    | Much more infrastructure. Latency and cost to host. |
| Chrome extension that drives the user's own tab                                    | Closest to Cedric's real product.                                      | Too much scope for a prototype.                     |

**Your answer:** a visible (headed) Chromium window on your machine, a recorded video and a GitHub repo

**Notes:**

## Decision 5: Agent control logic

Recommended: **a workflow state machine with the LLM inside it.** The code owns the steps and tracks each field as pending, typed or saved. The LLM runs the conversation and picks the next step. Because the record is kept in code, the agent can say exactly what it has done and redo a field when someone corrects it.

| Option                                | Pros                                                                             | Cons                                                                |
| ------------------------------------- | -------------------------------------------------------------------------------- | ------------------------------------------------------------------- |
| **State machine + LLM** (recommended) | Honest status reports. Corrections are easy to apply. Predictable during a demo. | Specific to this workflow. More upfront design.                     |
| Free LLM tool-calling loop            | Least code. Most flexible.                                                       | Loses track of state. Prone to saying it saved something it didn't. |

Workflow steps under the recommended design: navigate → collect fields → fill → confirm with the user → save → check the saved record.

**Your answer:**State machine + LLM

**Notes:** Now for the loop will we use like a framework like Langchain and Langgraph to also aid in observability etc

## Decision 6: Language and agent behaviours

Recommended: **Python**, because Pipecat and Playwright both have mature Python libraries. TypeScript works too with LiveKit Agents and Playwright.

**Language — your answer:** Python

Behaviours to build in. Tick the ones you want in scope; add notes under any item.

- [Y] **Guide mode:** highlights each control on the page and explains it, while the user clicks. *(Dropped 2026-12-21: demo only, see Final decisions.)*
- [Y] **Do mode:** fills the form itself and narrates each step.
- [Y] **Barge-in:** stops speaking the moment the user talks and pauses any queued browser actions.
- [Y] **Corrections:** applies a change mid-task (e.g. re-types the first name) and confirms it back.
- [Y] **Clarifying questions:** asks when a detail is missing or ambiguous instead of guessing.
- [Y] **Accurate status:** reports what is typed vs. saved, based on what the page shows.
- [Y] **Out-of-scope requests:** says plainly what it can't do and offers to continue the task.
- [Y] **On-page overlay:** a highlight box and short caption over the current control.

**Notes:**

## Open questions

| Question                                                                                | Why it matters                                                                       | Your answer |
| --------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------ | ----------- |
| Which links does the Typeform ask for (video, repo, live URL)?                          | Decides Decision 4. Submitting anything else risks auto-rejection.                   |             |
| How do we handle the shared public demo? Other users' records and resets can interfere. | Proposed: give each test record a unique name and check the exact record we created. |             |
| Which API keys do you already have (Deepgram, Anthropic, Cartesia/ElevenLabs, OpenAI)?  | Affects provider choices in Decision 2.                                              |             |
| What is the deadline? The posting is 3 days old with 200+ applicants.                   | Sets how much scope we take on.                                                      |             |
| Should the agent speak English only?                                                    | Affects STT/TTS configuration.                                                       |             |

## Answers to open questions

1. We mainly need a website, live, so the way it works is the we need a website see "docs\Samples", there are image files there. it shows that the browser view is shown in a pane. So the submission is a website, I assume a git repo as well
2. I have gemini API keys
3. A few days, not essential
4. English only for now

## Final decisions (2026-12-20)

These supersede the recommendations above where they differ.

| Area | Decision |
| --- | --- |
| Workflow | Create Contact in the EspoCRM demo |
| Voice pipeline | Cascaded: Deepgram STT → Gemini (standard API, not Gemini Live) → ElevenLabs TTS |
| Voice framework | Pipecat, with Pipecat Flows for the state machine |
| Agent control | State machine + LLM. No LangChain/LangGraph in the voice loop. |
| Browser control | Playwright over CDP: typed tools + accessibility-tree read, with a check after every action |
| Browser hosting | **Headless Chromium inside the bot container** (option B, decided 2026-12-21), driven by Playwright. Its screen is captured with Chrome's screencast and sent as the **bot's video track** in the Daily call; the page shows that video in the left pane, so the view is read-only by nature and stays in sync with the voice. Replaces Browserbase, whose free plan allows only 1 browser-hour in total. |
| Budget | Pipecat Cloud is pay-per-use (agent-3x: $0.03/min while in a call, about 660 bot-minutes for $20) with a **$20 spending cap** set by the owner. All other services on free tiers. Testing runs locally, so it costs nothing on Pipecat Cloud. |
| WebRTC transport | Daily (handles STUN/TURN; the bot only makes outbound connections) |
| Web page hosting | **Vercel** (free tier, HTTPS for mic access), deployed from the git repo. Room to add one serverless function later if needed. |
| Repository | **Public** GitHub repo. `.env` and any session recordings excluded; screenshots with personal browser chrome (bookmarks bar) cropped or excluded before the first push. |
| Testing | Five layers, cheapest first: (1) unit tests; (2) browser tools against the real EspoCRM demo in local headless Chrome; (3) text-only conversation tests of the full agent brain, including injected interruptions; (4) automated end-to-end voice runs with Chrome using a WAV file as the mic, checked via logs and the Langfuse API; (5) live listening test by the owner. The browser runs the same way locally and deployed (headless Chromium in the bot); layers 1–3 never use ElevenLabs or Pipecat Cloud, to stay within free tiers and the $20 cap. |
| Demo data | Agent proposes a sample contact by default (company must already exist in the EspoCRM demo); the visitor can override any detail at any time, before or during the run. |
| Bot hosting | Pipecat Cloud, **agent-3x profile** (1.5 vCPU, 3 GB) for headroom with Chromium plus video encoding; drop to agent-2x (1 vCPU, 2 GB) only if M5 measurements show 3x is far more than needed, Docker image with Chromium; Pipecat Cloud creates the Daily room per session. Local development runs the bot on this machine with the Daily API key. |
| Submission | Live website styled after Cedric's demo (browser pane left, agent panel right, control bar bottom) + git repo |
| Observability | Langfuse via Pipecat's OpenTelemetry tracing; JSON stdout logs; per-session record (transcript, state events, screenshots); Gemini request logs as a cross-check |
| Language | Python (agent); the web page is a small separate front end |
| Python environment | Project virtual environment managed by **uv**: `.venv` in the repo (git-ignored), Python version pinned in `.python-version`, dependencies in `pyproject.toml` + `uv.lock`. Local setup is `uv sync`; the Pipecat Cloud Docker image installs from the same lockfile (`uv sync --frozen`), so local and deployed environments match. No global Python install required. |
| Secrets | `.env` locally (git-ignored, template in `.env.example`); Pipecat Cloud secrets in deployment. Never committed. |
| Interaction model | **Demo only.** The agent always does the work in the browser; the visitor only talks (or types in the chat box). No guide mode where the visitor clicks. "Guide them through the workflow" is met by the agent explaining each step as it performs it. |
| Behaviours | In scope: do mode with step-by-step explanation, barge-in, corrections, clarifying questions, accurate status, out-of-scope handling, on-page overlay (cursor + highlight). Dropped: guide mode. |
| Spoken language | English only |
| Timeline | A few days; not a hard deadline |

Reference: Cedric's own demo (supercedric.com/d/acme-2) runs on ElevenLabs conversational agents over LiveKit WebRTC and drives a mock app inside a sandboxed iframe. EspoCRM sends `X-Frame-Options: DENY`, so we run a real browser inside the bot and stream its screen as video instead.

## Next steps

1. You fill in the answers above.
2. Claude writes the detailed workflow description: a screen-by-screen map of the chosen EspoCRM workflow, the conversation flows, and the interruption and failure cases.
3. Intent document.
4. Spec.
