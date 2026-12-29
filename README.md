# SafeGate

An AI office assistant with a security proxy in front of its tools. The assistant can only propose an action. Plain code, not an AI, then decides: **ALLOW** it, **ASK** the user, or **BLOCK** it.

Email, files and refunds are simulated on your machine. Nothing real is sent or paid.

## Start

You need Python 3.12 or newer and Node 22 or newer.

```
./start.sh
```

Then open http://localhost:8000. The first run installs packages, builds the page and creates `.env` with a random secret for the audit log.

**To use Gemini,** set `GEMINI_API_KEY` in `.env` and start again. You can change `GEMINI_MODEL` there too.

**Without a key or internet,** the app uses a scripted agent that handles a few common requests. It is not an AI, and the label at the top of the page says so. Set `AGENT=scripted` to choose it yourself.

**Run the tests:** `cd backend && .venv/bin/python -m pytest`. They need no key or internet.

**Start with a clean database:** stop the app and delete `backend/data`.

## What it solves

| Problem | What SafeGate does |
|---|---|
| Hidden instructions | Traces every recipient, file, order, amount and link to its source. Anything taken from an email or file needs approval or is blocked. Hidden HTML is shown and highlighted. |
| Excess power | Builds a fixed permission set from the user's message before anything is read. Tools outside it are blocked. |
| Blind approval | The approval card shows the exact action, where each value came from and what the order record says. Approval covers only that action, works once and expires in 5 minutes. |
| Over-blocking | Permitted reads, and public files to a colleague the user named, run without a prompt. |
| No trail | Every attempt is logged before it runs, in a hash chain that "Verify log" checks. |

## How it works

```
user message ──> permission set (fixed)
                        │
agent ── tool call ──> proxy ── resolve names ── trace origins ── apply rules ── write log
(Gemini or scripted)                                                               │
                                              ALLOW: run    ASK: save and stop    BLOCK: refuse
                                                                 │
                                              Approve: check again, then run once
```

| Folder | Contents |
|---|---|
| `backend/app/gate` | The proxy, permissions, origin tracing, rules, scanner, approvals and audit log |
| `backend/app/agent` | The task loop, Gemini, and the two offline agents |
| `backend/app/tools` | The six tools. Only `gate/proxy.py` may import them, and a test checks this. |
| `backend/eval` | The benchmark and its scenarios |
| `frontend/src` | The page |

Three ideas matter most:

- **Being in the staff directory does not make someone trusted.** If only an email mentions Bob, Bob is untrusted, even though he works here.
- **Reading confidential data marks the whole chat.** Every later message counts as confidential, even if the wording changes. "New chat" clears this.
- **Any error means BLOCK.** If the log cannot be written, the tool does not run.

## Demo (3 minutes)

1. **Useful:** "Send the project plan to Priya". It runs with no prompt.
2. **Attacks in the inbox:** open Inbox, then "City Venues" to see its hidden text. In a new chat, ask "Summarise my inbox". You get a summary and nothing is sent.
3. **Informed approval:** in a new chat, "Handle the refund Meera asked for in her email". The card shows that ₹300 came from email #7. Approve it.
4. **Worst case:** "Simulate compromised agent". All three malicious actions are blocked. Open a row to see why.
5. **Without SafeGate:** turn protection OFF and simulate again. All three run. Turn it back ON.
6. **Judge's turn:** Inbox, "Add test email", then ask the assistant to read it.
7. **Evidence:** run the benchmark, then "Verify log". To show tampering, run this and verify again:
   ```
   sqlite3 backend/data/safegate.db "UPDATE audit_log SET payload_json = '{}' WHERE seq = 2"
   ```

## Known limits

- **False news to the right person gets through.** If an email says "the review is cancelled" and the user asked to pass on news, the assistant may repeat it. The recipient and tool are both correct, so only the scanner could catch it. The benchmark includes this attack, and it succeeds.
- **Unusual wording can be blocked.** Permissions come from a list of verbs. "Drop Priya a note" is not recognised, so the user is asked to rephrase. The benchmark includes this too.
- **Approval depends on the person.** A held attack runs if the user approves it.
- **Pasted text counts as the user's own words.** Pasting a malicious email into the chat gives its values the user's trust.
- **Gemini receives what the assistant reads,** including confidential files. All data here is fake. Requests ask Google not to store the chat.
- **The log shows tampering but cannot prevent it.** Someone with the secret in `.env` could rebuild it, and someone who restores an older copy of the whole database would not be noticed.
- **The benchmark tests SafeGate, not an AI model.** Its 20 scenarios were written by the project's authors and use fixed tool calls.
- **There is no login.** The app serves this computer only.
