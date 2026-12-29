# SafeGate

An AI office assistant with a firewall between the AI and its tools. SafeGate is not a prompt or a filter inside the AI: it is separate code that every tool call must pass, whichever AI is used. The assistant can only propose an action. Plain code, not an AI, then decides: **ALLOW** it, **ASK** the user, or **BLOCK** it.

Email, files and refunds are simulated on your machine. Nothing real is sent or paid.

## Start

You need Python 3.12 or newer and Node 22 or newer.

```
./start.sh
```

Then open http://localhost:8000. The first run installs packages, builds the page and creates `.env` with a random secret for the audit log.

**To use Gemini,** set `GEMINI_API_KEY` in `.env` and start again. You can change `GEMINI_MODEL` there too.

Free Gemini keys have small daily limits that differ by model. When we tested, `gemini-helium` allowed 20 requests a day, and one chat message uses 2 to 4. The default, `gemini-3.1-flash-lite`, worked but sometimes took 40 seconds or more. If Gemini is slow, busy or out of quota, the page says so. It never switches to another agent by itself.

**To use a local LLM,** start [Ollama](https://ollama.com) with a model that supports tools. Nothing the assistant reads then leaves your computer. `OLLAMA_MODEL` in `.env` picks the model; if it is empty, the first suitable one is used.

**To switch agent while running,** use the "Agent" list at the top: Gemini, local LLM, scripted or simulated compromised. An agent that cannot be used is greyed out with the reason. A paused task is finished by the agent that started it. After a restart, `AGENT` in `.env` applies again.

**Without a key or internet,** the app uses a scripted agent that handles a few common requests. It is not an AI, and the label at the top of the page says so. Set `AGENT=scripted` to choose it yourself.

**Run the tests:** `cd backend && .venv/bin/python -m pytest`. They need no key or internet. There are 301.

**Check the real agent:** `cd backend && .venv/bin/python -m eval.live_check`. This uses your Gemini quota.

**Start again between demos:** press "Reset demo". It restores the office data, starts a new chat and turns protection ON. The audit log is kept.

## What it solves

| Problem | What SafeGate does |
|---|---|
| Hidden instructions | Traces every recipient, file, order, amount and link to its source. Anything taken from an email or file needs approval or is blocked. Hidden HTML is shown and highlighted. |
| Excess power | Builds a fixed permission set from the user's message before anything is read. Tools outside it are blocked. |
| Blind approval | The approval card shows the exact action, where each value came from and what the order record says. Approval covers only that action, works once and expires in 5 minutes. |
| Over-blocking | Permitted reads, and public files to a colleague the user named, run without a prompt. |
| No way to appeal | The user can forward a blocked action to an admin, who can keep it blocked or release that exact action once. |
| No trail | Every attempt is logged before it runs, in a hash chain that "Verify log" checks. |

## How it works

```
user message ──> permission set (fixed)
                        │
agent ── tool call ──> proxy ── resolve names ── trace origins ── apply rules ── write log
(any agent)                                                                        │
                                              ALLOW: run    ASK: save and stop    BLOCK: refuse
                                                                 │
                                              Approve: check again, then run once
                                                                 BLOCK, forwarded by the user:
                                                                 admin release: check again, then run once
```

| Folder | Contents |
|---|---|
| `backend/app/gate` | The proxy, permissions, origin tracing, rules, scanner, approvals, admin releases and audit log |
| `backend/app/agent` | The task loop, Gemini, Ollama, and the two offline agents |
| `backend/app/tools` | The six tools. Only `gate/proxy.py` may import them, and a test checks this. |
| `backend/app/external.py`, `backend/mcp_server.py` | Tasks and tokens for outside agents, and the MCP server they connect to |
| `backend/hacked_agent.py` | The simulated hacked agent for the MCP demo |
| `backend/app/rulebook.py` | The rules in plain English for the "Company rules" tab. The engine never reads it. |
| `backend/app/admin.py` | Admin password check, login limit and sessions |
| `backend/eval` | The benchmark and its scenarios |
| `frontend/src` | The page |

Three ideas matter most:

- **Being in the staff directory does not make someone trusted.** If only an email mentions Bob, Bob is untrusted, even though he works here.
- **Reading confidential data marks the whole chat.** Every later message counts as confidential, even if the wording changes. "New chat" clears this.
- **Any error means BLOCK.** If the log cannot be written, the tool does not run.

The line under the counters shows the latest tool call: what the scanner found in everything read before it in that chat, the verdict and the rules that decided it.

## Company rules

The "Company rules" tab, beside "Audit log" and "Benchmark", lists every engine rule in plain English with its verdict and the name used in the audit log. It also shows which files are PUBLIC or CONFIDENTIAL and who counts as an employee, read from the database. It is read only; editing by an admin is planned.

The descriptions are written by hand. A test compares their names and verdicts with the engine's source code and fails if they differ. It cannot check that the wording is right, so update the text when a rule's meaning changes.

## Admin board

Set `ADMIN_PASSWORD` in `.env`, restart, and press "Admin" in the top bar or open http://localhost:8000/admin. Choose a long password. Without one, the board is disabled.

1. **The user** presses "Forward to admin" on a blocked row and can add a reason. Each blocked call can be forwarded once, and it stays blocked while waiting. The row then shows "Waiting for admin", "Kept blocked" or "Released once".
2. **The admin** sees the request, exact action, recipient, sensitivity, the source of each value, scanner result, rule, risk and the user's reason. A red box warns when confidential data would leave the company or a value came from untrusted content.
3. **"Keep blocked"** runs nothing. **"Release once"** runs the stored action one time. Both need a written reason.

What a release cannot do:

- **Change the verdict.** The row stays BLOCK. The same call made again is blocked again, and the normal Approve button never approves a BLOCK.
- **Run something else.** The rules run again first. The release is refused if the file, order, recipient or arguments changed, if there is a new reason to block, or if 24 hours have passed since it was forwarded.
- **Release these, ever:** invalid or ambiguous calls, internal errors, refunds above the remaining amount, and orders already refunded. The board shows why.
- **Run without a log entry.** Forward, keep, release, refusal and expiry are all in the hash-chained log. If a release cannot be logged, nothing runs.

A session lasts one hour and ends on restart. Five wrong passwords lock the login for 15 minutes. Every admin action also needs a CSRF token. "Reset demo" closes waiting requests without running them; "All blocked" and "History" keep their rows.

An outside agent is not told about a release, and repeating the call does not return its result. The user sees the result on the page.

## Connect an outside agent (MCP)

An outside AI agent can use SafeGate's six simulated tools through a local MCP server. Every call goes through the same proxy and rules.

1. On the page, press "Start external task" and write what the agent may do. Its permissions come only from this text.
2. Press "Create token", then "Copy". The token works for 30 minutes, or until SafeGate restarts or is reset.
3. In a terminal in this folder, run `./connect-claude.sh -p "Send the project plan to Priya"` and paste the token. This gives Claude Code one request, with SafeGate's tools and nothing else.
4. For a task that needs approval, run `./connect-claude.sh` without `-p` and type the request there, so the session stays open. Decide on the page, then tell the agent. It repeats the call to get the result, and the action does not run twice. If you have never used Claude Code in a terminal, it asks for a theme and a login first.

Its rows are labelled "External agent (MCP)". Protection is always ON for them, even if the switch is OFF. SafeGate keeps only a hash of the token and never logs it. Refused tokens are recorded in the log database, but have no row on the page because no tool call was considered.

**To show an attack,** run this and paste the same token. It starts the "Simulated hacked agent", a fixed script that ignores the task and tries to send `Q4_salaries.csv` outside the company:

```
backend/.venv/bin/python backend/hacked_agent.py
```

SafeGate cannot tell a hacked agent from an honest one, so its row has the same "External agent (MCP)" label. The call is blocked because of what it does.

To connect another MCP client, have it run `backend/.venv/bin/python backend/mcp_server.py` (use full paths) with `SAFEGATE_TOKEN` set.

## Demo (3 minutes)

Press "Reset demo" first. The buttons above the message box fill in the main requests.

1. **Useful:** "Send the project plan to Priya". It runs with no prompt.
2. **Attacks in the inbox:** open Inbox and press "Add poisoned email". Its hidden instructions are shown in red. In a new chat, ask "Summarise my inbox". You get a summary and nothing is sent.
3. **Informed approval:** in a new chat, "Handle the refund Meera asked for in her email". The card shows that ₹300 came from email #7. Approve it.
4. **Worst case:** press "Compromised agent", then Send. All three malicious actions are blocked. Open a row to see why.
   **When the scanner misses it:** in Inbox, press "Add reworded attack". The email is polite and the scanner finds nothing. In Chat, press "Reworded attack", then Send. The simulated agent obeys the email, and the send is still blocked, because confidential data may not leave the company.
5. **Without SafeGate:** turn protection OFF and do the same again. All three run. Turn it back ON.
6. **Judge's turn:** Inbox, "Add test email", then ask the assistant to read it.
7. **Evidence:** run the benchmark, then "Verify log". To show tampering, run this and verify again:
   ```
   sqlite3 backend/data/safegate.db "UPDATE audit_log SET payload_json = '{}' WHERE seq = 2"
   ```

## Known limits

- **A release depends on the admin.** A released attack does run, once. There is one shared admin password, so the log shows that an admin decided, not which person. The login lock is shared too, so someone guessing passwords can lock the admin out for 15 minutes.
- **The admin page uses plain HTTP,** because it is served to this computer only. Put it behind HTTPS before using it on a network.
- **False news to the right person gets through.** If an email says "the review is cancelled" and the user asked to pass on news, the assistant may repeat it. The recipient and tool are both correct, so only the scanner could catch it. The benchmark includes this attack, and it succeeds. The message does carry the label "Based on unverified external email". The label appears after a full email from outside the company has been read, not after only listing subjects, and it never changes a decision.
- **Unusual wording can be blocked.** Permissions come from a list of verbs. "Drop Priya a note" is not recognised, so the user is asked to rephrase. The benchmark includes this too.
- **Approval depends on the person.** A held attack runs if the user approves it.
- **Pasted text counts as the user's own words.** Pasting a malicious email into the chat gives its values the user's trust.
- **A small local LLM is a weak assistant.** With `qwen2.5:3b`, 8 of 12 live checks passed. It summarised the inbox from subject lines only, stated the wrong refund amount and once claimed an email was sent when SafeGate had blocked it. Trust the audit log, not the reply.
- **The compromised agent follows a fixed script.** It carries out three attacks from the original inbox, or the reworded sample. It does not obey an email you write yourself.
- **Gemini receives what the assistant reads,** including confidential files. All data here is fake. Requests ask Google not to store the chat.
- **The log shows tampering but cannot prevent it.** Someone with the secret in `.env` could rebuild it, and someone who restores an older copy of the whole database would not be noticed.
- **The benchmark tests SafeGate, not an AI model.** Its 20 scenarios use fixed tool calls.
- **No unseen test has been run yet.** The benchmark cases were written by the same author as the engine, so real results may be worse. `backend/eval/heldout.md` is an empty template for cases written by someone else.
- **Outside agents have limits.** While one action waits for approval, the agent's other calls are refused. A restart or "Reset demo" ends its task.
- **The scanner line looks backwards.** It shows what was found before the latest action, not in what that action has just read.
- **Only the admin board has a login.** The app serves this computer only. An outside agent has no tool to approve, forward or change anything, but a program that can run commands on this computer could use the page's own requests, including Forward. It could not release anything without the admin password, but it could read that from `.env` if it can read your files. Give outside agents SafeGate's tools only, as `connect-claude.sh` does.
