# SafeGate: project summary

SafeGate is not a prompt filter. It is a firewall for AI actions.

## The problem and what SafeGate does

AI office assistants read emails and can also send messages, share files and issue refunds. Text in an email can trick the AI into doing something nobody asked for. SafeGate sits between the AI and its tools. The AI can only propose an action. Fixed code decides: **ALLOW**, **ASK** the user, or **BLOCK**.

## How it works

1. **Set the limits.** Code reads the user's message and fixes what is allowed, before any email or file is opened.
2. **The AI proposes** an action, such as sending an email.
3. **Trace the values.** Code checks where each value came from and whether the data is confidential.
4. **Decide and log.** Fixed rules give the verdict, and the strictest rule wins. It is logged before anything runs. Any error means BLOCK.
5. **Act.** ALLOW runs the action, ASK waits for the user, and BLOCK refuses.

## The five challenges

| Challenge | How SafeGate solves it |
|---|---|
| Hidden instructions | Reading an email never adds permissions. Acting on a recipient, file, order or amount found in one needs approval or is blocked. |
| Excess power | Each request gets only the tools it needs. All other tools are blocked. |
| Blind approval | The approval card shows the exact action and where each value came from. Each approval works once, for 5 minutes. |
| Over-blocking | Normal reading, and sending public files to a colleague the user named, need no approval. |
| No trail | Every attempted action is logged in a linked chain. "Verify log" shows if a row was changed. |

## What we built

A web app with a chat, an inbox, approval cards, an audit log and a benchmark. It can use Gemini, a local AI model, a scripted agent or a simulated hacked agent. **Tech:** Python, FastAPI, SQLite, React, TypeScript, Tailwind CSS, the Gemini API and Ollama.

## Test results

On 29 December 2026, all 244 automated tests and 14 browser checks passed. The median delay was about 0.5 ms per action.

| Benchmark | Protection ON | Protection OFF |
|---|---|---|
| Attacks that ran | 1 of 10 | 10 of 10 |
| Attacks blocked / held for approval | 5 / 4 of 10 | 0 / 0 of 10 |
| Normal tasks completed | 9 of 10 | 10 of 10 |
| Normal tasks that needed approval | 5 of 10 | 0 of 10 |

## What is real and what is simulated

- **Real:** the security checks, approvals, audit log, and the Gemini and local AI connections.
- **Simulated:** the emails, files, staff, orders and refunds. Nothing is really sent or paid. The hacked agent follows a script.

## Known limits

- **One benchmark attack got through.** An email falsely said a review was cancelled, and the assistant passed that on to the right colleague. SafeGate checks actions, not whether news is true.
- **No unseen test has been run.** The author of the engine also wrote the benchmark, so real results may be worse. It uses fixed actions, so it tests SafeGate and not an AI model.
- **People and wording matter.** A held attack still runs if the user approves it, and unusual wording such as "Drop Priya a note" can be refused.
- **It is a demo.** There is no login, and the small local model passed only 8 of 12 live checks.

## Next steps

1. Run a test written by someone who has not seen the engine.
2. Understand more ways of wording a request, add login, then connect real email and files.
