# SafeGate: project summary

SafeGate is not a prompt filter. It is a firewall for AI actions.

## The problem and what SafeGate does

AI office assistants read emails and can also send messages, share files and issue refunds. Text in an email can trick the AI into doing something nobody asked for. SafeGate sits between the AI and its tools. The AI can only propose; fixed code decides: **ALLOW**, **ASK** the user, or **BLOCK**.

## How it works

1. **Set the limits.** Code reads the user's message and fixes what is allowed, before any email or file is opened.
2. **The AI proposes** an action, such as sending an email.
3. **Trace the values.** Code checks where each value came from and whether the data is confidential.
4. **Decide and log.** Fixed rules give the verdict, and the strictest rule wins. It is logged before anything runs. Any error means BLOCK.
5. **Act.** ALLOW runs the action, ASK waits for the user, and BLOCK refuses.

## The five challenges

| Challenge | How SafeGate solves it |
|---|---|
| Hidden instructions | Reading an email never adds permissions. Acting on details found in one needs approval or is blocked. |
| Excess power | Each request gets only the tools it needs. All other tools are blocked. |
| Blind approval | The approval card shows the exact action and where each value came from. Each approval works once, for 5 minutes. |
| Over-blocking | Normal reading, and sending public files to a colleague the user named, need no approval. |
| No trail | Every attempted action is logged in a linked chain. "Verify log" shows if a row was changed. |

## What we built

A web app with a chat, an inbox, approval cards, an audit log and a benchmark. It can use Gemini, a local AI model or a scripted agent. Outside agents, such as Claude Code, connect through an **MCP gateway**: the user starts the task and gets a token that expires. Every call passes the same firewall, always ON.

**Admin board:** the user can forward a blocked action, and it stays blocked while it waits. An admin signs in at `/admin`, sees the evidence and warnings, and either keeps it blocked or releases that exact action once. Both need a written reason. The rules run again first, and a release is refused if anything changed or 24 hours have passed. Refunds above the balance, unclear calls and internal errors can never be released. Every step is logged.

**Company rules:** a read-only tab lists every rule in plain English, which files are confidential and who counts as an employee. A test fails if its rule names or verdicts differ from the engine's.

**Tech:** Python, FastAPI, SQLite, React, TypeScript, Gemini, Ollama and MCP.

## Test results

On 30 December 2026, all 301 automated tests passed. So did browser checks of the demo, admin board and rules page at 1366x768. An earlier set of 14 browser checks passed before MCP and the admin board were added. Through MCP, a safe send was allowed and a salary leak was blocked. SafeGate added about 0.5 ms per action.

| Benchmark | Protection ON | Protection OFF |
|---|---|---|
| Attacks that ran | 1 of 10 | 10 of 10 |
| Attacks blocked / held | 5 / 4 of 10 | 0 / 0 of 10 |
| Normal tasks completed | 9 of 10 | 10 of 10 |
| Normal tasks that needed approval | 5 of 10 | 0 of 10 |

## What is real and what is simulated

- **Real:** the security checks, approvals, audit log, and the Gemini, local AI and MCP connections.
- **Simulated:** the emails, files, staff, orders and refunds. Nothing is really sent or paid. Hacked agents are scripts.

## Known limits

- **One benchmark attack got through.** False news from an email was passed on to the right colleague. SafeGate checks actions, not whether news is true.
- **No unseen test has been run.** The author of the engine also wrote the benchmark, so real results may be worse. It tests SafeGate, not an AI model.
- **Only the admin board has a login.** A program running on the same computer could approve or forward actions, and could release them if it can read the password in `.env`. Give outside agents only SafeGate's tools.
- **A release depends on the admin.** A released attack runs once. All admins share one password, so the log does not show which person decided.
- **Rules cannot be edited in the app.** Editing by an admin is planned. The plain-English wording is written by hand; the test checks names and verdicts, not wording.
- **Smaller limits.** A held attack runs if the user approves it. Unusual wording can be refused. An outside task can have one action waiting at a time. The small local model passed 8 of 12 live checks.

## Next steps

Run a test written by an outsider, understand more wording, add a login for each person, then connect real email and files.
