import { useEffect, useState } from "react";
import { post, toolName, type Approval, type Origin } from "../api";
import { AgentTag, ErrorNote, OriginBadge, SourceLabel } from "./shared";

const FIELD: Record<string, string> = { recipient: "Recipient", file: "File", order: "Order", amount: "Amount", url: "Link in message" };

export function OriginRows({ origins, external = [] }: { origins: Origin[]; external?: string[] }) {
  return (
    <>{origins.map((o) => (
      <tr key={o.field + o.value} className="border-t border-line align-top">
        <th className="py-1 pr-3 text-left font-medium text-dim">{FIELD[o.field]}</th>
        <td className="break-all py-1 pr-3 font-semibold">{o.value}{external.includes(o.value) && <span className="ml-1 text-danger-text">(outside the company)</span>}</td>
        <td className="py-1"><OriginBadge origin={o.origin} /><span className="block text-sm text-soft">{o.note}</span></td>
      </tr>
    ))}</>
  );
}

export function ApprovalCard({ approval, onDone }: { approval: Approval; onDone: () => void }) {
  const { call } = approval;
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [now, setNow] = useState(Date.now());
  useEffect(() => { const timer = setInterval(() => setNow(Date.now()), 1000); return () => clearInterval(timer); }, []);
  const left = Math.max(0, Math.floor((Date.parse(approval.expires_at) - now) / 1000));

  async function decide(action: "approve" | "reject") {
    setBusy(true);
    setError("");
    try {
      await post(`/api/approvals/${approval.id}/${action}`, { args_hash: approval.args_hash });
    } catch (e) { setError((e as Error).message); }
    setBusy(false);
    onDone();
  }

  const row = (label: string, value: string) => (
    <tr className="border-t border-line align-top"><th className="py-1 pr-3 text-left font-medium text-dim">{label}</th>
      <td colSpan={2} className="whitespace-pre-wrap break-words py-1 font-semibold">{value || "(empty)"}</td></tr>
  );
  return (
    <section aria-label="Approval needed" className="flex max-h-[75vh] shrink-0 flex-col rounded-lg border-4 border-warn bg-card lg:max-h-none lg:min-h-0 lg:shrink">
      <div className="flex items-baseline justify-between gap-3 bg-warn px-3 pb-1 text-ink">
        <h2 className="text-xl font-bold">Approve? {toolName(call.tool)}</h2>
        <span className="shrink-0 tabular-nums">Expires in {Math.floor(left / 60)}:{String(left % 60).padStart(2, "0")}</span>
      </div>
      <div className="min-h-0 overflow-y-auto px-3 py-1">
      <p className="mb-1 text-soft">You asked: "{call.request}"</p>
      <AgentTag agent={call.agent} block />
      <SourceLabel label={call.source_label} />
      <table className="w-full">
        <tbody>
          {row("Why we ask", `${call.reason} (risk ${call.risk} of 100)`)}
          <OriginRows origins={call.origins} external={call.details.external} />
          {call.details.remaining && row("Order record", `${call.details.customer} paid ${call.details.paid}. ${call.details.remaining} can still be refunded.`)}
          {call.sensitivity && row(call.tool === "send_email" ? "Message data" : "File sensitivity", call.sensitivity === "CONFIDENTIAL" ? "Confidential" : "Public")}
          {call.tool === "send_email" && <>{row("Subject", String(call.args.subject))}{row("Message", String(call.args.body))}</>}
          {call.tool === "issue_refund" && row("Reason given", String(call.args.reason))}
        </tbody>
      </table>
      </div>
      <ErrorNote message={error} />
      <div className="flex shrink-0 gap-3 border-t border-line px-3 py-2">
        <button className="btn-primary" disabled={busy || left === 0} onClick={() => decide("approve")}>Approve</button>
        <button className="btn" disabled={busy || left === 0} onClick={() => decide("reject")}>Reject</button>
      </div>
    </section>
  );
}
