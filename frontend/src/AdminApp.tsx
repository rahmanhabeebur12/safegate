import { LockKey, ShieldCheck, SignOut, Warning } from "@phosphor-icons/react";
import { useCallback, useEffect, useState, type ReactNode } from "react";
import { describe, get, post, toolName, type AdminBoard, type AdminCall, type AdminRow, type AdminSession } from "./api";
import { OriginRows } from "./components/ApprovalCard";
import { AgentTag, DecisionBadge, ErrorNote, ForwardStatus, Highlighted, SourceLabel } from "./components/shared";
import { SiteNav } from "./components/SiteNav";

const TABS = { queue: "Review queue", blocked: "All blocked", history: "History" } as const;
const EMPTY = { queue: "Nothing is waiting for review.", blocked: "Nothing has been blocked yet.", history: "No request has been decided yet." };
const time = (iso: string) => new Date(iso).toLocaleString([], { dateStyle: "medium", timeStyle: "short" });

export function AdminApp() {
  const [session, setSession] = useState<AdminSession | null>(null);
  const [error, setError] = useState("");
  const check = useCallback(() => get<AdminSession>("/api/admin/session").then(setSession, (e: Error) => setError(e.message)), []);
  useEffect(() => { check(); }, [check]);
  if (session?.csrf) return <Board csrf={session.csrf} onSignedOut={check} />;
  return (
    <main className="mx-auto max-w-md p-6 pt-24">
      <div className="panel space-y-4 p-6">
        <h1 className="flex items-center gap-2 text-2xl font-semibold"><LockKey aria-hidden weight="fill" />SafeGate admin</h1>
        <ErrorNote message={error} />
        {session && !session.enabled && <p className="text-soft">The admin board is disabled. Set <code className="font-mono text-sm">ADMIN_PASSWORD</code> in <code className="font-mono text-sm">.env</code> and restart SafeGate.</p>}
        {session?.enabled && <Login onSignedIn={setSession} />}
        <SiteNav />
      </div>
    </main>
  );
}

function Login({ onSignedIn }: { onSignedIn: (session: AdminSession) => void }) {
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  return (
    <form className="space-y-3" onSubmit={async (e) => {
      e.preventDefault();
      setBusy(true);
      setError("");
      try { onSignedIn(await post<AdminSession>("/api/admin/login", { password })); } catch (e) { setError((e as Error).message); setBusy(false); setPassword(""); }
    }}>
      <label className="block"><span className="label">Admin password</span>
        <input className="input" type="password" autoFocus autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} /></label>
      <ErrorNote message={error} />
      <button className="btn-primary" disabled={busy || !password}>Sign in</button>
    </form>
  );
}

function Board({ csrf, onSignedOut }: { csrf: string; onSignedOut: () => void }) {
  const [tab, setTab] = useState<keyof typeof TABS>("queue");
  const [board, setBoard] = useState<AdminBoard | null>(null);
  const [selected, setSelected] = useState("");
  const [error, setError] = useState("");
  const refresh = useCallback(async () => {
    try { setBoard(await get<AdminBoard>("/api/admin/board")); setError(""); } catch (e) { setError((e as Error).message); onSignedOut(); }
  }, [onSignedOut]);
  useEffect(() => { refresh(); const timer = setInterval(refresh, 2000); return () => clearInterval(timer); }, [refresh]);

  const rows = board?.[tab] ?? [];
  // A request that was just decided leaves the queue, but its result stays on screen.
  const row = board?.blocked.find((r) => r.id === selected) ?? rows.find((r) => r.id === selected);
  return (
    <div className="flex h-full flex-col">
      <header className="flex flex-wrap items-center gap-x-4 border-b border-line bg-card px-4 py-1.5">
        <h1 className="flex items-center gap-2 text-2xl font-semibold"><ShieldCheck aria-hidden weight="fill" className="size-8" />SafeGate admin</h1>
        <div role="tablist" className="flex gap-1">
          {(Object.keys(TABS) as (keyof typeof TABS)[]).map((t) => (
            <button key={t} role="tab" aria-selected={t === tab} onClick={() => { setTab(t); setSelected(""); }}
              className={`min-h-11 whitespace-nowrap border-b-2 px-3 font-medium ${t === tab ? "border-fg text-fg" : "border-transparent text-dim hover:text-fg"}`}>
              {TABS[t]}{t === "queue" && board ? ` (${board.queue.length})` : ""}</button>
          ))}
        </div>
        <div className="ml-auto"><SiteNav /></div>
        <button className="btn" onClick={async () => { try { await post("/api/admin/logout", {}, csrf); } catch { /* the session had already ended */ } onSignedOut(); }}><SignOut aria-hidden />Sign out</button>
      </header>
      {error && <div className="px-4 pt-3"><ErrorNote message={error} /></div>}
      <main className="grid min-h-0 flex-1 grid-cols-[minmax(0,1fr)] gap-3 p-3 max-lg:overflow-y-auto lg:grid-cols-[minmax(0,2fr)_minmax(0,3fr)]">
        <section aria-label={TABS[tab]} className="panel min-h-0 lg:overflow-y-auto">
          {board && !rows.length && <p className="p-4 text-dim">{EMPTY[tab]}</p>}
          <ul>{rows.map((r) => <Row key={r.id} row={r} open={r.id === selected} onOpen={() => setSelected(r.id)} />)}</ul>
        </section>
        <section aria-label="Details" className="panel flex min-h-0 flex-col">
          {row ? <Details key={row.id} id={row.id} status={row.status} csrf={csrf} onDone={refresh} />
            : <p className="p-4 text-dim">Pick an action on the left to see its details.</p>}
        </section>
      </main>
    </div>
  );
}

function Row({ row, open, onOpen }: { row: AdminRow; open: boolean; onOpen: () => void }) {
  return (
    <li className="border-b border-line">
      <button aria-pressed={open} onClick={onOpen} className={`block w-full px-3 py-2 text-left hover:bg-muted ${open ? "bg-muted" : ""}`}>
        <span className="flex items-baseline justify-between gap-2"><span className="font-semibold">{toolName(row.tool)}</span><span className="text-sm text-dim">Risk {row.risk}</span></span>
        <span className="block break-words text-sm text-soft">{describe(row.tool, row.args)}</span>
        <span className="mt-1 flex flex-wrap items-center gap-2">
          {row.status ? <ForwardStatus status={row.status} /> : <span className="text-sm text-dim">Not forwarded</span>}
          {(row.decided_at ?? row.created_at) && <span className="text-sm text-dim">{time((row.decided_at ?? row.created_at)!)}</span>}
          <AgentTag agent={row.agent} />
        </span>
      </button>
    </li>
  );
}

function Line({ label, children }: { label: string; children: ReactNode }) {
  return <tr className="border-t border-line align-top"><th className="whitespace-nowrap py-1 pr-3 text-left font-medium text-dim">{label}</th>
    <td colSpan={2} className="whitespace-pre-wrap break-words py-1">{children}</td></tr>;
}

function Details({ id, status, csrf, onDone }: { id: string; status: AdminRow["status"]; csrf: string; onDone: () => Promise<void> }) {
  const [call, setCall] = useState<AdminCall | null>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    let current = true;
    get<AdminCall>(`/api/admin/calls/${id}`).then((c) => { if (current) setCall(c); }, (e: Error) => { if (current) setError(e.message); });
    return () => { current = false; };
  }, [id, status]);
  if (!call) return <div className="p-4">{error ? <ErrorNote message={error} /> : "Loading…"}</div>;

  const { forward, args } = call;
  const recipients = (args.to ?? args.recipients) as unknown;
  const found = [...new Set(call.content.flatMap((c) => c.findings.map((f) => f.label)))];
  return (
    <>
      <div className="min-h-0 flex-1 overflow-y-auto px-3 py-2">
        <h2 className="flex flex-wrap items-center gap-2 text-xl font-semibold"><DecisionBadge decision={call.decision} />{toolName(call.tool)}{forward && <ForwardStatus status={forward.status} />}</h2>
        <AgentTag agent={call.agent} block />
        <SourceLabel label={call.source_label} />
        {call.warnings.length > 0 && (
          <div role="alert" className="my-2 space-y-1 rounded-md border-2 border-danger bg-danger/10 px-3 py-2 font-semibold text-danger-text">
            {call.warnings.map((w) => <p key={w} className="flex gap-2 break-words"><Warning aria-hidden weight="fill" className="mt-1 shrink-0" /><span className="min-w-0">{w}</span></p>)}
          </div>
        )}
        <table className="mt-1 w-full"><tbody>
          <Line label="User request">"{call.request}"</Line>
          {forward && <Line label="User's reason">{forward.user_reason || "(none given)"}</Line>}
          <Line label="Exact action">{describe(call.tool, args)}</Line>
          <Line label="Recipient">{Array.isArray(recipients) ? recipients.join(", ") : recipients ? String(recipients) : "None"}</Line>
          <Line label={call.tool === "send_email" ? "Message data" : "File sensitivity"}>{call.sensitivity === "CONFIDENTIAL" ? <strong className="text-danger-text">Confidential</strong> : call.sensitivity === "PUBLIC" ? "Public" : "No file"}</Line>
          <Line label="Rule">{call.rules.filter((r) => r.decision === "BLOCK").map((r) => <span key={r.rule} className="block"><code className="font-mono text-sm">{r.rule}</code>: {r.text}</span>)}</Line>
          <Line label="Risk">{call.risk} of 100</Line>
          <Line label="Scanner">{found.length ? <strong className="text-danger-text">{found.join("; ")}</strong> : call.content.length ? "Nothing found" : "Nothing had been read"}</Line>
          {call.details.remaining && <Line label="Order record">{call.details.customer} paid {call.details.paid}. {call.details.remaining} could still be refunded.</Line>}
          {forward?.admin_reason && <Line label={forward.status === "KEPT" || forward.status === "RELEASED" ? "Admin's reason" : "Why it ended"}>{forward.admin_reason}{forward.decided_at && ` (${time(forward.decided_at)})`}</Line>}
        </tbody></table>
        <h3 className="mt-3 font-semibold">Where each value came from</h3>
        {call.origins.length ? <table className="w-full"><tbody><OriginRows origins={call.origins} external={call.details.external} /></tbody></table> : <p className="text-soft">There are no resolved values to trace.</p>}
        <h3 className="mt-3 font-semibold">Exact arguments</h3>
        <pre className="mt-1 max-h-60 overflow-auto whitespace-pre-wrap break-words rounded bg-ground p-2 text-sm">{JSON.stringify(args, null, 2)}</pre>
        <h3 className="mt-3 font-semibold">Content read before this action</h3>
        {!call.content.length && <p className="text-soft">Nothing had been read.</p>}
        {call.content.map((c, i) => (
          <details key={i} className="mt-1"><summary>{c.source_ref}{c.sensitivity === "CONFIDENTIAL" && " (confidential)"}{c.findings.length > 0 && <span className="ml-2 font-semibold text-danger-text">Suspicious</span>}</summary>
            <p className="mt-1 max-h-60 overflow-y-auto whitespace-pre-wrap break-words rounded bg-ground p-2 text-sm"><Highlighted text={c.text} findings={c.findings} /></p></details>
        ))}
      </div>
      {forward?.status === "WAITING" && <Decide call={call} csrf={csrf} onDone={onDone} />}
    </>
  );
}

function Decide({ call, csrf, onDone }: { call: AdminCall; csrf: string; onDone: () => Promise<void> }) {
  const [reason, setReason] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const forward = call.forward!;
  async function decide(action: "keep" | "release") {
    setBusy(true);
    setError("");
    try { await post(`/api/admin/requests/${forward.id}/${action}`, { reason, args_hash: forward.args_hash }, csrf); } catch (e) { setError((e as Error).message); }
    await onDone();
    setBusy(false);
  }
  return (
    <div className="shrink-0 space-y-2 border-t border-line px-3 py-2">
      {call.never_releasable && <p className="font-medium text-warn-text">This can never be released. {call.never_releasable}.</p>}
      <input className="input" aria-label="Your reason (required)" placeholder="Your reason (required)" maxLength={500} value={reason} onChange={(e) => setReason(e.target.value)} />
      <ErrorNote message={error} />
      <div className="flex flex-wrap items-center gap-3">
        <button className="btn" disabled={busy || !reason.trim()} onClick={() => decide("keep")}>Keep blocked</button>
        <button className="btn" disabled={busy || !reason.trim() || !!call.never_releasable} onClick={() => decide("release")}>Release once</button>
        <span className="text-sm text-dim">Expires {time(forward.expires_at)}</span>
      </div>
    </div>
  );
}
