# Cedric voice agent: intent

2026-12-21 · Builds on [01-build-decisions.md](01-build-decisions.md) and [02-workflow-description.md](02-workflow-description.md)

We are building a live, voice-driven demo that adds a Contact in the real EspoCRM public demo, explaining each step as it works. The demo exists to win a founding-engineer role at Supercedric. It has to convince their team that the candidate can build an agent that keeps speech and screen in step, adapts when interrupted, and never claims success it can't prove.

This document says **why** we are building it and **what good looks like**. The spec says how.

Items marked **[Owner]** need your answer; everything else is drafted from our decisions so far.

---

## 1. Purpose

Supercedric builds live AI agents that teach people to use software by operating it in front of them. Their take-home asks for a small voice agent that operates the EspoCRM demo through the browser for one workflow, end to end.

Our demo is a miniature of their product, built on real third-party software rather than a mock. It should feel like a credible early version of what they sell.

## 2. Who it is for

| Audience | What they do with it | What they need to conclude |
| --- | --- | --- |
| Cedric's hiring team (primary) | Open the website, talk to the agent, try to break it | "This works, it's honest about what it did, and this person understands our problem." |
| Cedric's team in the live walkthrough round | Ask about technical choices and edge cases | "The design choices were deliberate, and failures can be traced to a cause." |
| The candidate (you) | Present it, extend it, reuse it as a portfolio piece | A system you can explain end to end and debug live |

## 3. Goals, in priority order

When goals conflict, the higher one wins.

1. **Honest.** The agent never says something is typed, saved or done unless the page shows it. When it fails, it says what failed.
2. **Adapts to interruptions.** The visitor can cut in at any moment, correct a detail, change their mind or ask a question, and the agent responds to that first, then carries on from the right place.
3. **Speech in step with the screen.** What the agent says matches what the visitor sees, within one action.
4. **Teaches while doing.** Each step is explained in plain words, including where the control is on screen, so a first-time user would learn the workflow by watching.
5. **Reliable live.** It works the first time an evaluator opens it, from an ordinary network, without setup.
6. **Traceable.** Every call leaves a trace that shows, turn by turn, what was heard, decided, done and checked.
7. **Fast enough to feel like a conversation.** Short pauses, quick to stop talking when interrupted.

## 4. Success criteria

The demo is done when all of these hold:

| # | Criterion | How we check |
| --- | --- | --- |
| 1 | The five evaluator scenarios in workflow §14 pass (guide by explanation, do, interrupt, honesty probe, out of scope) | Scripted run-through, recorded |
| 2 | Zero false success claims across 20 test calls | Langfuse traces: every "saved" statement has a verified record ID |
| 3 | Corrections applied correctly before save in 9 of 10 tries | Test calls with scripted corrections |
| 4 | Agent stops speaking within 300 ms of the visitor starting to talk (median) | Trace timings |
| 5 | Speech end → first agent audio under 1.2 s (median) | Trace timings |
| 6 | A first-time visitor on an ordinary network can start a call and finish a contact without help | Test from at least two networks and devices, one of them on mobile data |
| 7 | Any failed call can be explained from its Langfuse trace alone | Pick 3 failed calls; explain each from the trace |
| 8 | A fresh clone runs locally with `uv sync` plus a filled `.env` | Clean-machine check |

## 5. Scope

**In scope**

- One workflow: Create Contact (name, plus optional account, email, phone, note), ending in a verified saved record.
- Voice in and out, plus a typed chat fallback.
- Read-only live browser view with an agent cursor and highlight.
- Corrections, clarifying questions, status questions, out-of-scope replies, pause and cancel.
- Hosted website (Vercel page; bot with its own headless browser on Pipecat Cloud; Daily for audio and video), git repo, tracing in Langfuse.

**Not in scope** (the agent says so plainly if asked)

- Visitors clicking or typing in the browser pane (no guide mode).
- Any workflow other than Create Contact; creating Accounts; address and birthday fields.
- Editing a contact after saving (stretch goal only, if time allows).
- Languages other than English.
- Logins, user accounts, or storing visitor data beyond the call record.
- Production hardening: scaling beyond a handful of simultaneous calls, abuse protection beyond basic limits.

## 6. Constraints

- **Shared public demo.** Other people use demo.us.espocrm.com at the same time, and it may reset. We identify our record by its ID, never by name.
- **EspoCRM can't be embedded or scripted from our page** (`X-Frame-Options: DENY`), so the browser runs inside the bot and its screen is streamed to the page as video.
- **Third-party services:** Deepgram, Gemini, ElevenLabs, Daily and Langfuse are on free tiers; Pipecat Cloud is paid per minute under the $20 cap.
- **Timeline:** target submission **Monday 21 December 2026**, which is the day this intent was written. Build time is therefore hours, not days: the spec must order work so that a working end-to-end demo exists early and the rest is layered on.
- **Budget:** Pipecat Cloud is pay-per-use with a **$20 cap** (about 660 bot-minutes on agent-3x). Everything else stays on free tiers. Testing runs locally so it doesn't touch the cap.
- **Submission rules:** the posting auto-rejects applications that don't follow instructions. Submit only the links the Typeform asks for.

## 7. Design principles

These settle trade-offs during the build without a meeting.

1. **The page is the source of truth.** State in code, not in the model's memory; every claim checked against a fresh page read.
2. **Reliability beats generality.** Typed tools for the known path; general screen reading only as a fallback.
3. **Short turns.** One action, one sentence. Every pause is a place the visitor can cut in.
4. **Ask, don't guess,** for spellings, unclear emails and ambiguous matches. Confirm once, briefly.
5. **Fail out loud.** A clear "that didn't work, here's why" is a better demo than a hidden retry loop.
6. **Swappable providers.** STT, LLM and TTS can each be replaced with a one-line change.
7. **Same environment everywhere.** One uv lockfile for local and deployed; secrets only in `.env` or the host's secret store.

## 8. Risks

| Risk | Impact | Mitigation |
| --- | --- | --- |
| EspoCRM demo is down, reset or changed during evaluation | Demo fails through no fault of ours | Agent detects it and says so; recorded backup video |
| Free-tier quota or the $20 cap runs out during evaluation | Calls fail | Check every limit before submitting; test locally; cap call length (10 min) and end idle calls; agent explains clearly if a service refuses |
| Chromium and video encoding starve the audio of CPU | Choppy voice, slow replies | agent-3x profile (1.5 vCPU); 1024×640 at about 10 fps; frames only sent when the page changes; measure CPU locally before deploying |
| Cold start of the larger image makes the first call slow | Evaluator waits or the session is dropped | Measure in M5; keep one instance warm during the evaluation window if needed (reserved rate, about $2.16/day on agent-3x) |
| STT mishears names and emails | Wrong data saved | Read back and spell names and emails before saving |
| Evaluator on a network that blocks UDP | Can't connect | Daily's TURN over TLS on 443 |
| Several evaluators at once | Sessions collide | One bot, one browser session and one room per call; no shared state |

## 9. Deliverables

1. **Live website URL: the only thing submitted through the Typeform.**
2. Git repository (code, docs, setup instructions), kept for the walkthrough round, not submitted.
3. Short README section: how it works, key decisions, known limits.
4. A recorded demo video as a personal backup, not submitted.
5. A visual architecture diagram (published artifact) for review and for the walkthrough round.

## 10. Owner answers (2026-12-21)

- Submission target: Monday 21 December 2026. Budget: none (free tiers only).
- Typeform asks only for the hosted site URL.
- Nothing specific to show off in the walkthrough beyond a reviewable visual architecture diagram.
