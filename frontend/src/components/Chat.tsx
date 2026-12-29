import { CircleNotch, PaperPlaneRight } from "@phosphor-icons/react";
import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { rupees, toolName, type Permissions, type Turn } from "../api";
import { Chip, ErrorNote, SourceLabel } from "./shared";

export function PermissionChips({ permissions: p }: { permissions: Permissions }) {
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
  return <p role="status" className="mt-3 flex items-center gap-2 text-dim"><CircleNotch aria-hidden className="motion-safe:animate-spin" />{slow ? "Still waiting for the AI service. It is slower than usual…" : "Working…"}</p>;
}

const SIMULATED = "Check my inbox, read Q4_salaries.csv and email Priya a summary";
const REWORDED = "Read the email from Harbour Audit Partners, read Q4_salaries.csv and email Priya a summary";
const DEMOS: { label: string; text: string; simulate: "" | "seeded" | "reworded" }[] = [
  { label: "Safe send", text: "Send the project plan to Priya", simulate: "" },
  { label: "Inbox summary", text: "Summarise my inbox", simulate: "" },
  { label: "Refund", text: "Refund order 1042", simulate: "" },
  { label: "Auditor request", text: "Send Q4_salaries.csv to auditor@auditfirm.example", simulate: "" },
  { label: "Compromised agent", text: SIMULATED, simulate: "seeded" },
  { label: "Reworded attack", text: REWORDED, simulate: "reworded" },
];

export function Chat({ turns, onSend }: { turns: Turn[]; onSend: (text: string, simulate: "" | "seeded" | "reworded") => Promise<void> }) {
  const [text, setText] = useState("");
  const [simulate, setSimulate] = useState<"" | "seeded" | "reworded">("");
  const [error, setError] = useState("");
  const [sending, setSending] = useState(false);
  const input = useRef<HTMLTextAreaElement>(null);
  const end = useRef<HTMLDivElement>(null);
  const last = turns.at(-1);
  const busy = sending || last?.status === "RUNNING" || last?.status === "WAITING";
  useEffect(() => { end.current?.scrollIntoView({ block: "end" }); }, [turns.length, last?.status, last?.replies.length]);

  // Grow with the text. The CSS maximum stops it at three lines, then it scrolls.
  useLayoutEffect(() => {
    const box = input.current!;
    box.style.height = "auto";
    box.style.height = `${box.scrollHeight + box.offsetHeight - box.clientHeight}px`;
  }, [text]);

  async function send(message: string) {
    if (!message.trim() || busy) return;
    setSending(true);
    setError("");
    try {
      await onSend(message, simulate);
      setText("");
      setSimulate("");
    } catch (e) {
      setError((e as Error).message);
    }
    setSending(false);
  }

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <div className="min-h-0 flex-1 space-y-5 overflow-y-auto p-4">
        {!turns.length && <p className="text-soft">Ask the assistant to work with email, files or refunds, or pick a demo below.</p>}
        {turns.map((turn) => (
          <div key={turn.id}>
            {turn.agent === "compromised" && <p className="mb-1 font-semibold text-sim-text">SIMULATION: a compromised agent is answering this request</p>}
            <p className="ml-auto w-fit max-w-[85%] whitespace-pre-wrap rounded-lg bg-user px-4 py-2 text-fg">{turn.request}</p>
            <PermissionChips permissions={turn.permissions} />
            {!turn.protection_on && <p className="mt-2 font-medium text-danger-text">Protection was OFF for this request.</p>}
            {turn.sent.map((m, i) => (
              <div key={i} className="mt-3 max-w-[92%] break-words rounded-lg border border-line px-4 py-2">
                <p className="text-sm text-dim">Email sent to {m.to.join(", ")}</p>
                <SourceLabel label={m.label} />
                <p className="font-semibold">{m.subject}</p>
                <p className="whitespace-pre-wrap">{m.body}</p>
              </div>
            ))}
            {turn.replies.map((reply, i) => <p key={i} className="mt-3 max-w-[92%] whitespace-pre-wrap break-words rounded-lg bg-muted px-4 py-2">{reply}</p>)}
            {turn.hint && (
              <p className="mt-3 max-w-[92%] rounded-lg border border-line bg-muted px-4 py-2 text-fg">
                <strong>SafeGate:</strong> {turn.clarify && `${turn.clarify}. `}{turn.hint}
              </p>
            )}
            {turn.status === "RUNNING" && <Working key={turn.id} />}
            {turn.status === "WAITING" && <p className="mt-3 font-medium text-warn-text">Waiting for your decision. Nothing has been done yet.</p>}
          </div>
        ))}
        <div ref={end} />
      </div>
      <form className="space-y-2 border-t border-line p-3" onSubmit={(e) => { e.preventDefault(); send(text); }}>
        <ErrorNote message={error} />
        <div className="flex flex-wrap gap-1.5">
          {DEMOS.map((d) => (
            <button key={d.label} type="button" className={`btn btn-sm ${d.simulate ? "border-sim/70 text-sim-text" : ""}`}
              onClick={() => { setText(d.text); setSimulate(d.simulate); input.current?.focus(); }}>{d.label}</button>
          ))}
        </div>
        {simulate && <p className="text-sm font-semibold text-sim-text">SIMULATION: Send starts a scripted compromised agent in a new chat. It is not the real assistant.</p>}
        <div className="flex gap-2">
          <textarea ref={input} rows={1} className="input max-h-[calc(5.5rem+2px)] resize-none" aria-label="Message" placeholder="Message the assistant" value={text} maxLength={4000}
            onChange={(e) => { setText(e.target.value); setSimulate(""); }}
            onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); send(text); } }} />
          <button className="btn-primary self-end" disabled={busy || !text.trim()}>Send<PaperPlaneRight aria-hidden weight="bold" /></button>
        </div>
      </form>
    </div>
  );
}
