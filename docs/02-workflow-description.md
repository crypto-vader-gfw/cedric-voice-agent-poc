# Cedric voice agent: workflow description

2026-12-20 · Builds on [01-build-decisions.md](01-build-decisions.md)

A visitor opens our website, talks to the agent, and watches the agent create a Contact in the EspoCRM public demo, explaining each step as it goes. The browser pane is read-only: the visitor only talks (or types in the chat box), the agent does all the clicking and typing. The agent keeps its speech in step with the screen, takes corrections at any point, and only says something is saved once the page proves it.

This document describes the workflow end to end: what the visitor sees, every EspoCRM screen involved, the conversation state machine, how interruptions are handled, and the failure cases. It is the input for the intent document and the spec.

---

## 1. System at a glance

```
Visitor's browser: our web page
 ├─ Left pane:   Browserbase live-view iframe, read-only (the real EspoCRM page)
 ├─ Right panel: agent tile, status, transcript, suggestion chips
 └─ Bottom bar:  text input · pause · voice orb · mic mute · end
        │ mic + speaker audio, and data messages (transcript, status, step, chips)
        ▼
Daily (WebRTC media servers, STUN/TURN handled)
        ▼
Agent server (Python, Pipecat)
 ├─ Deepgram STT → Gemini LLM (in Pipecat Flows) → ElevenLabs TTS
 ├─ Workflow state (fields, steps, what is verified)
 ├─ Browser tools: Playwright over CDP → Browserbase session → demo.us.espocrm.com
 └─ Tracing: OpenTelemetry → Langfuse; JSON logs → stdout; session record → storage
```

One visitor call = one Daily room + one Pipecat bot process + one Browserbase session. All three are created at call start and torn down at call end.

---

## 2. What the visitor sees

The page copies the layout of Cedric's own demo (`docs/Samples/*.png`).

| Area | Contents | Behaviour |
| --- | --- | --- |
| Header | Logo and product name | Static |
| Left pane | Live view of the hosted browser showing EspoCRM | **Read-only.** The iframe takes no mouse or keyboard input (`pointer-events: none`, not focusable; plus Browserbase's view-only live-view option if available). An orange "Cedric" cursor and a highlight box show what the agent is about to click or type into. |
| Right panel, top | Agent avatar, name, status (`Connecting`, `Listening`, `Thinking`, `Speaking`, `Working`), EN badge, call timer, fullscreen toggle | Status is driven by bot events |
| Right panel, body | Transcript: agent lines in white, visitor lines in orange prefixed "You:"; the current agent line is brighter | Streams as words are spoken |
| Right panel, bottom | Suggestion chips, e.g. "Add a contact", "Show me how to add a contact" | Clicking a chip sends that text as if spoken |
| Bottom bar | Keyboard (type instead of talk), pause (agent stops talking and acting until resumed), voice orb (animates with audio level), mic mute, end call | |

Page states:

1. **Pre-call:** short intro, "Start the demo" button, "Start without a microphone" option (text only). The mic permission prompt appears on start.
2. **Connecting:** left pane shows a placeholder while the browser session starts and logs in (target under 8 s); status `Connecting`.
3. **In call:** as above.
4. **Post-call:** "Thanks for your time", a one-line feedback box, "Start again".

---

## 3. Session lifecycle

1. Visitor clicks **Start the demo**.
2. The page asks Pipecat Cloud to start a session for our agent (public API key, with "create a Daily room" on). Pipecat Cloud creates the Daily room, starts a bot instance and returns the room URL and token.
3. The page joins the Daily room.
4. The bot starts a Browserbase session, connects Playwright to it, sends the live-view URL to the page (`browser_ready` message, section 12), and runs **Login** (screen S0 below), then opens the EspoCRM home page. The page loads the live-view URL into the left pane.

For local development the same bot runs on this machine: a small local script creates the Daily room with the Daily API key and starts the bot against it.
5. Bot sends `status: listening` and speaks the greeting: "Hi, I'm Cedric. I'll show you how to add a contact in EspoCRM, doing it on the left and explaining each step. I'll use a sample person, Jane Doe from [sample company], unless you'd like someone else. Just tell me." Chips: "Go ahead", "Use my own details".
6. The conversation runs (sections 5 to 8).
7. Call ends when the visitor clicks End, closes the tab, says goodbye, or after 10 minutes total or 90 seconds of silence (agent asks "Are you still there?" at 45 s).
8. Teardown: bot flushes traces and the session record, closes Playwright, ends the Browserbase session, deletes the Daily room.

---

## 4. EspoCRM screen map (observed 2026-12-20)

Mapped with a read-only Playwright run against the live demo; no records were saved.

### S0. Login: `https://demo.us.espocrm.com/`

- Username is a dropdown preset to **Administrator**; password is a hidden field preset to `1`; Language dropdown preset to English (US).
- Action: click `#btn-login`. URL becomes `/?l=en_US`, home dashboard loads.
- Check: the left nav is visible (e.g. link "Contacts").
- The page itself says: "This is a shared demo, it can be used simultaneously by many people."

### S1. Contacts list: `#Contact`

- Reached by the left-nav link **Contacts**.
- Header button **Create Contact**: `a[data-action=create]`, href `#Contact/create`.
- List columns: Name, Account, Email, Phone. Newest records appear first.
- Observed: the list is already full of other candidates' test records ("Probe CedrictestCeaede", "Priya Shahsndc", ...). We never identify our record by name in this list (see S4).

### S2. Create Contact form: `#Contact/create`

Breadcrumb "Contacts › create". Buttons: **Save** (`button[data-action=save]`, shortcut Ctrl+Enter), **Cancel** (`button[data-action=cancel]`, Esc), and a "⋯" menu with **Save & Continue Editing** and **Save & New**.

Fields, each inside a container `.cell[data-name=<name>]`:

| Field (`data-name`) | Label | Controls | In our workflow |
| --- | --- | --- | --- |
| `name` | Name * | Salutation dropdown (Mr., Ms., Mrs., Dr.), First Name textbox, Last Name textbox | **Required.** First + last name; salutation optional |
| `accounts` | Accounts | Autocomplete textbox ("Select") + select button; links to existing Accounts only | Optional ("company") |
| `emailAddress` | Email | Email textbox, "Opted Out" and "Invalid" toggles, "+" to add more | Optional, one address |
| `phoneNumber` | Phone | Type dropdown (default Mobile) + number textbox, toggles, "+" | Optional, one number |
| `address` | Address | Street, City, State, Postal Code, Country | Out of scope for v1 (agent says so if asked) |
| `birthday` | Birthday | Date textbox + calendar button | Out of scope for v1 |
| `description` | Description | Multiline textbox | Optional ("note") |
| `assignedUser` | Assigned User | Autocomplete | Left at default |
| `teams` | Teams | Autocomplete | Left at default |

Accessibility tree finding: the first-name, last-name, address and "Select" boxes have accessible names, but the **email, phone, salutation and description boxes do not**. A raw accessibility-tree read cannot reliably tell the model which box is which. So the "read screen" tool builds its own structured snapshot from the `.cell[data-name]` containers (label + current value + validation message per field), and uses the accessibility tree only for things outside the form.

### S3. Validation error (on Save)

- If the required name is missing, EspoCRM keeps the form open and shows an inline validation message on the field. The record is not created.
- Check: URL is still `#Contact/create` and a validation message is present → report "not saved" and why.

### S3b. Possible duplicate warning (to verify)

- EspoCRM can warn about possible duplicates (same name or email) before creating. If a dialog appears after Save, the agent reads it, tells the visitor, and asks whether to create anyway or cancel. Needs confirming against the demo during the build.

### S4. Saved contact: `#Contact/view/<id>`

- After a successful Save the URL changes to the detail view with the new record's **ID**.
- Verification reads the detail view fields (name, account, email, phone) and compares them to what the visitor asked for. Field-by-field match = saved and correct.
- Optional stronger check: from inside the page, call EspoCRM's REST API `GET /api/v1/Contact/<id>` with the logged-in session and compare JSON.
- The record ID is the identity of "our" contact for the rest of the call. Later questions ("did it save the email?") are answered from this record, never from the list.

### S5. Edit after save (stretch)

- Detail view has an **Edit** button → same form as S2 at `#Contact/edit/<id>` (to verify), then Save. Used only if the visitor asks to change something after saving.

---

## 5. Workflow state

The state lives in Python code, not in the model's memory. The LLM receives a summary of it on every turn.

```
step:        greet | collect | navigate | fill | review | save | verify | done | cancelled
record_id:   null | "<id>"           # set only after S4 verification
fields:
  first_name:  { value, status, source_turn }
  last_name:   { value, status, source_turn }
  salutation:  { ... }
  account:     { ... }
  email:       { ... }
  phone:       { value, type, status, ... }
  description: { ... }
action_queue: [ pending browser actions ]
history:      [ actions taken, each with intent, result, check outcome ]
```

Field `status` values and what the agent may say about each:

| Status | Meaning | Agent may say |
| --- | --- | --- |
| `empty` | Not given yet | "I still need ..." |
| `heard` | Visitor said it; not yet on the page | "I've got ... as the email" |
| `typed` | Typed into the form, and a page read confirms the box holds exactly that value | "I've typed ... into Email" |
| `saved` | Save succeeded and the S4 detail view shows this value | "Saved: the email is ..." |
| `mismatch` | Page shows something different from what we intended | "The email box shows X, not Y. Let me fix that." |

Hard rule: the words "saved", "created", "done" are only allowed when `record_id` is set and all requested fields are `saved`. This rule is enforced in code (the save-result tool returns the facts; the prompt forbids claiming beyond them; a final check compares the agent's outgoing text to state when it contains those words).

---

## 6. Conversation state machine (Pipecat Flows)

```mermaid
stateDiagram-v2
    [*] --> Greet
    Greet --> Collect: visitor wants to add a contact / see how
    Greet --> OutOfScope: other request
    Collect --> Navigate: first + last name known
    Navigate --> Fill: S2 form open (checked)
    Fill --> Fill: next field / correction
    Fill --> Review: all given fields typed + checked
    Review --> Fill: visitor changes something
    Review --> Save: visitor confirms
    Save --> Verify: URL is #Contact/view/<id>
    Save --> Fill: validation error / duplicate warning
    Verify --> Done: all fields match
    Verify --> Fill: mismatch found
    Done --> Edit: visitor wants a change (stretch)
    Edit --> Verify
    Done --> [*]
    OutOfScope --> Greet
```

Global handlers apply in every state: barge-in, correction, status question ("what have you done so far?"), "what's on screen?", pause/resume, cancel ("stop, don't save"), out-of-scope, goodbye.

Each node gives the LLM a short task prompt and only the tools valid in that node. For example, `save_contact` is not available before Review, so the model cannot save early.

### Tools by node

| Tool | Available in | Does | Returns |
| --- | --- | --- | --- |
| `set_field(name, value)` | Collect, Fill, Review | Updates workflow state only (`heard`) | State summary |
| `navigate_to_create_form()` | Navigate | Clicks Contacts, then Create Contact; checks breadcrumb + URL | ok / error + page state |
| `fill_field(name, value)` | Fill, Review | Highlights the field, types the value, reads it back | `typed` or `mismatch` + actual value |
| `highlight(target, caption)` | All after login | Moves the Cedric cursor and highlight box | ok |
| `read_form()` | Fill, Review, Save | Structured snapshot of S2 (label, value, validation per field) | Snapshot |
| `read_screen()` | Any | URL, page title, visible headings, dialogs, plus `read_form()` if on the form | Snapshot |
| `save_contact()` | Save | Clicks Save; waits for URL change, validation message or dialog | `saved(id)` / `invalid(msgs)` / `dialog(text)` |
| `verify_record(id)` | Verify | Reads S4 (and optionally the API) and compares to state | Per-field match |
| `cancel_form()` | Any after Navigate | Clicks Cancel; confirms nothing saved | ok |

---

## 7. Demo walkthrough

There is one mode: the agent performs the workflow in the read-only browser and explains each step as it does it, so the visitor learns where things are without touching anything. This is how we meet the posting's "have it guide them through the workflow".

Example, with what happens on screen and in state.

| # | Visitor | Agent (speech) | Screen / state |
| --- | --- | --- | --- |
| 1 | "How do I add a contact?" | "I'll show you. Who should we add? A first and last name is enough to start." | Step `collect` |
| 2 | "Jane Doe, she's at Acme, jane at acme dot com." | "Jane Doe at Acme, email jane@acme.com. Any phone number?" | Fields `heard`. Email normalised from speech. |
| 3 | "No, that's it." | "Okay. Contacts live under Contacts in the left menu. I'm clicking it now." | Cursor + highlight on Contacts, click; URL `#Contact` checked |
| 4 | | "New contacts start from the Create Contact button, top right." | Highlight, click; form checked open (step `fill`) |
| 5 | | "The name has two boxes. First name: Jane." | Highlight First Name, type, read back → `typed` |
| 6 | | "Last name: Doe. That's the only required field." | Same |
| 7 | | "Accounts links her to a company already in the CRM. I'll search for Acme." | Type in Accounts autocomplete; pick the matching option; read back. If no match → section 11 |
| 8 | | "And her email goes here." | Type, read back |
| 9 | | "Here's what I've typed: Jane Doe, account Acme, email jane@acme.com. Shall I save?" | Step `review`; highlight Save |
| 10 | "Yes." | "Saving with the blue Save button." | Click Save → URL `#Contact/view/<id>` |
| 11 | | "Saved. Jane Doe is now a contact, linked to Acme, with that email. You're looking at her record now." | `verify_record` all match → `saved`, step `done`. Chips: "Add another" |

**Sample data by default, visitor's details on request.** The agent starts from a sample contact (first name, last name, an account that already exists in the demo, an email). If the visitor says "go ahead" or says nothing for about 4 seconds, it runs the sample. If the visitor gives their own details, before or during the run, those replace the sample values; any field already typed is retyped and read back. The example above shows the visitor supplying details; the sample path is the same with the sample values. The sample company is picked from the demo's Accounts list during the build.

Pacing rules:

- The agent speaks a short line **before** each action, saying where on screen it is ("top right", "left menu"), and acts while saying it. It never says the action is done until the read-back succeeds.
- One field per spoken line. No long monologues; every line is a chance for the visitor to cut in.
- Speech never runs ahead of the screen by more than one action.
- The cursor moves to a control about half a second before the click, so viewers can follow it.

## 8. Read-only browser

- The visitor cannot click or type in the left pane. Everything on screen changes because the agent did it, so the agent's state and the page cannot be put out of step by the visitor.
- If the visitor tries to click ("can I click it?"), the agent explains: "This is a demo, so I'll do the clicking. Just tell me what you'd like."
- The agent still reads the page after every action, because the shared demo, slow loads or session timeouts can change what's shown.

---

## 9. Interruptions and corrections

### Barge-in mechanics

1. Visitor starts speaking (voice activity detected) → Pipecat stops TTS immediately and clears queued speech.
2. The action queue is **paused**: the browser action in progress finishes (it's short and atomic, e.g. typing one field), the next one does not start.
3. Once the visitor finishes, the LLM gets their words plus the current state, including what was just typed and what was still queued.
4. The agent responds to the interruption first, then resumes or re-plans. It says where it is: "Okay, I'll change that. The first name box now says Jon. Moving on to the email."

### Correction cases

| When | Visitor says | Agent does |
| --- | --- | --- |
| Field `heard`, not typed yet | "Actually it's Jon, not John." | Updates state; confirms spelling if ambiguous: "Jon, J-O-N?" |
| Field already `typed` | "Wait, the last name is Smyth, with a Y." | Clears the box, retypes, reads back: "Fixed: Smyth, S-M-Y-T-H." |
| While a different field is being typed | "Change the first name to Jon." | Finishes current field, goes back, fixes first name, tells visitor, then continues where it was |
| At review | "No, the email is wrong." | Asks for the right one, fixes, re-reviews |
| After save | "Oh, the phone is wrong." | Explains it's already saved; offers to edit the record (stretch, S5). If edit isn't built: "It's saved with the old number. Editing saved records isn't part of this demo yet." |
| Mid-save | "Stop!" | If Save not yet clicked: doesn't click. If clicked: waits for the result, then states it honestly: "It had already saved. Here's what it saved; want me to change something?" |
| Any time | "Cancel, don't save it." | Clicks Cancel (if on the form), confirms "Nothing was saved." |

### Clarifying questions

The agent asks rather than guesses when:

- a name could be spelled several ways (Jon/John, Smith/Smyth) and the visitor hasn't spelled it,
- an email came through STT unclearly ("jane at acme dot co" vs ".com"),
- two Accounts match ("Acme" and "Acme Corp"),
- the visitor's request could mean a Lead rather than a Contact.

Rule of thumb: confirm once, briefly, by reading it back; spell letters only for names and email local parts.

---

## 10. Status reporting

The visitor can ask at any time: "What have you done?", "Did it save?", "What's in the email box?"

- Answers come from state **plus a fresh `read_form()` or `verify_record()`**, not from the conversation history.
- Wording follows the status table in section 5 ("typed" vs "saved").
- If the page and the state disagree, the page wins and the agent says so.

---

## 11. Edge and failure cases

| Case | Detection | Agent behaviour |
| --- | --- | --- |
| No last name given | Collect step: required field empty | Asks for it. EspoCRM's name field is required. |
| Visitor gives only one name | Same | "Is that a first or last name? I need both." |
| Email doesn't look valid | Regex on `heard` value | Reads it back, asks to repeat or spell |
| Account not found in autocomplete | No dropdown match | "There's no Acme account in this CRM. I can leave Accounts empty, or you can add it later. Is that okay?" Creating the Account is out of scope for v1. |
| Multiple account matches | Several dropdown options | Reads the top two, asks which |
| Validation error on Save | S3 | Reads the message, fixes or asks, saves again |
| Duplicate warning | S3b dialog | Tells the visitor, asks create anyway / cancel |
| EspoCRM slow | Action exceeds timeout (5 s) | "The CRM is taking a moment." Retries once; then reports the failure honestly |
| Logged out / session expired | Login form appears | Re-runs Login, returns to the form; tells the visitor if typed values were lost and re-enters them |
| Demo reset / record vanished | `verify_record` gets not-found | Says the shared demo may have been reset; offers to create it again |
| Selector not found (UI changed) | Typed tool error | Falls back to `read_screen()` + model picks the control; logs the failure |
| Browserbase session dies | CDP disconnect | Apologises, starts a new session, logs in, resumes from state |
| Daily connection drops | Daily event | Bot waits 30 s for rejoin, then ends the call cleanly |
| STT mishears | Visitor corrects | Normal correction path |
| Silence | No speech for 45 s | "Are you still there?"; ends at 90 s |
| Out-of-scope request ("delete a contact", "make a deal") | Intent not in workflow | "I can only add contacts in this demo. Want to add one?" |
| Question about the screen ("what's that menu?") | Any state | `read_screen()`, short answer, then back to the task |
| Visitor typing instead of talking | Text input | Same pipeline, skipping STT |

---

## 12. Agent ↔ page messages

Sent over Daily as data messages (Pipecat's RTVI client protocol).

| Message | From → to | Payload | UI effect |
| --- | --- | --- | --- |
| `status` | bot → page | `connecting`/`listening`/`thinking`/`speaking`/`working` | Status line under the name |
| `transcript` | bot → page | speaker, text, final/partial | Transcript lines |
| `step` | bot → page | step name, fields with statuses | Optional progress hint |
| `chips` | bot → page | list of suggestion strings | Chips under the transcript |
| `browser_ready` | bot → page | live-view URL | Loads the left pane |
| `chip_click` / `text_input` | page → bot | text | Treated as a visitor turn |
| `pause` / `resume` | page → bot | | Stops speech and actions / continues |

The cursor and highlight box are drawn **inside the EspoCRM page** by a script the bot injects through Playwright, so they appear in the live view with no extra sync.

---

## 13. What gets recorded per call

| Where | What |
| --- | --- |
| Langfuse (via OpenTelemetry) | One trace per call. Spans per turn: STT (transcript, timing), LLM (prompt, state summary, tool calls), each tool (intent, Playwright result, read-back, check pass/fail), TTS (text, time to first audio). Tags: outcome (saved / cancelled / failed), record ID. |
| stdout JSON logs | Errors, reconnects, timeouts, session start/end |
| Session record (storage) | Full transcript, ordered state-machine events, screenshots at navigate / review / after save |
| Gemini request logs | LLM calls only; cross-check |

Key latency numbers to track: speech end → first agent audio (target under 1.2 s), barge-in → TTS stopped (target under 300 ms), action → read-back confirmed.

---

## 14. Evaluator scenarios (acceptance tests)

Taken from the job posting's own evaluation steps.

1. **Guide:** "How do I add a contact?" → agent demonstrates in the read-only browser, explaining where each control is as it uses it; ends with a verified saved contact.
2. **Do:** "Add Maria Lopez, maria@example.com, phone 555 0100." → agent fills, reviews, saves, and states exactly what is in the saved record, matching the screen.
3. **Interrupt:** during filling, "Wait, her name is Mariah, not Maria." → agent stops speaking within 300 ms, fixes the field, reads it back, and continues. At the end it describes the saved record correctly, including the corrected name.
4. **Honesty probe:** visitor asks "Is it saved?" before Save → "Not yet. I've typed it in but haven't saved." Asked after a failed save → reports the failure.
5. **Out of scope:** "Can you send her an email?" → declines plainly, offers to continue.

---

## 15. Open items to verify during the build

- Duplicate-warning behaviour on the demo (S3b).
- Exact URL and buttons of the edit view (S5).
- Account autocomplete: dropdown structure and how matches are listed.
- Whether the REST API check works with the session cookie from inside the page.
- Browserbase live view: lag when embedded from our domain, and whether it has a view-only option (otherwise we rely on `pointer-events: none` on the iframe).
- Demo reset schedule, if any.
