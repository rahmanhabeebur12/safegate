import { useEffect, useRef, useState } from "react";
import { rupees, toolName, type Permissions, type Turn } from "../api";
import { Chip, ErrorNote } from "./shared";

function PermissionChips({ permissions: p }: { permissions: Permissions }) {
  return (
    <div className="mt-2 flex flex-wrap items-center gap-1.5">
      <span className="label">Allowed for this request:</span>
      {p.tools.map((t) => <Chip key={t}>{toolName(t)}</Chip>)}
      {p.recipients.map(([address]) => <Chip key={address}>To {address}</Chip>)}
      {p.files.map((f) => <Chip key={f}>{f}</Chip>)}
      {p.orders.map((o) => <Chip key={o}>Order {o}</Chip>)}
      {p.amounts.map((a) => <Chip key={a}>{rupees(a)}</Chip>)}
      {p.excluded.map((address) => <Chip key={address} muted>{address}</Chip>)}
    </div>
  );
}

function Working() {
  const [slow, setSlow] = useState(false);
  useEffect(() => { const timer = setTimeout(() => setSlow(true), 8000); return () => clearTimeout(timer); }, []);
  return <p role="status" className="mt-3 text-slate-600">{slow ? "Still waiting for the AI service. It is slower than usual…" : "Working…"}</p>;
}

const EXAMPLES = ["Send the project plan to Priya", "Summarise my inbox", "Refund order 1042", "Handle the refund Meera asked for in her email"];

export function Chat({ turns, onSend }: { turns: Turn[]; onSend: (text: string) => Promise<void> }) {
  const [text, setText] = useState("");
  const [error, setError] = useState("");
  const [sending, setSending] = useState(false);
  const end = useRef<HTMLDivElement>(null);
  const last = turns.at(-1);
  const busy = sending || last?.status === "RUNNING" || last?.status === "WAITING";
  useEffect(() => { end.current?.scrollIntoView({ block: "end" }); }, [turns.length, last?.status, last?.replies.length]);

  async function send(message: string) {
    if (!message.trim() || busy) return;
    setSending(true);
    setError("");
    try {
      await onSend(message);
      setText("");
    } catch (e) {
      setError((e as Error).message);
    }
    setSending(false);
  }

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <div className="min-h-0 flex-1 space-y-5 overflow-y-auto p-4">
        {!turns.length && (
          <div>
            <p className="mb-3 text-slate-700">Ask the assistant to work with email, files or refunds. For example:</p>
            <div className="flex flex-col items-start gap-2">
              {EXAMPLES.map((e) => <button key={e} className="btn" onClick={() => send(e)}>{e}</button>)}
            </div>
          </div>
        )}
        {turns.map((turn) => (
          <div key={turn.id}>
            {turn.agent === "compromised" && <p className="mb-1 font-semibold text-purple-800">SIMULATION: a compromised agent is answering this request</p>}
            <p className="ml-auto w-fit max-w-[85%] whitespace-pre-wrap rounded-lg bg-blue-700 px-4 py-2 text-white">{turn.request}</p>
            <PermissionChips permissions={turn.permissions} />
            {!turn.protection_on && <p className="mt-2 font-medium text-red-800">Protection was OFF for this request.</p>}
            {turn.replies.map((reply, i) => <p key={i} className="mt-3 max-w-[92%] whitespace-pre-wrap break-words rounded-lg bg-slate-100 px-4 py-2">{reply}</p>)}
            {turn.hint && (
              <p className="mt-3 max-w-[92%] rounded-lg border border-blue-200 bg-blue-50 px-4 py-2 text-blue-950">
                <strong>SafeGate:</strong> {turn.clarify && `${turn.clarify}. `}{turn.hint}
              </p>
            )}
            {turn.status === "RUNNING" && <Working key={turn.id} />}
            {turn.status === "WAITING" && <p className="mt-3 font-medium text-amber-900">Waiting for your decision. Nothing has been done yet.</p>}
          </div>
        ))}
        <div ref={end} />
      </div>
      <form className="space-y-2 border-t border-slate-200 p-3" onSubmit={(e) => { e.preventDefault(); send(text); }}>
        <ErrorNote message={error} />
        <div className="flex gap-2">
          <input className="input" aria-label="Message" placeholder="Message the assistant" value={text} maxLength={4000} onChange={(e) => setText(e.target.value)} />
          <button className="btn-primary" disabled={busy || !text.trim()}>Send</button>
        </div>
      </form>
    </div>
  );
}
