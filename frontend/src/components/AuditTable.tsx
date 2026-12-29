import { Fragment, useEffect, useState, type ReactNode } from "react";
import { describe, get, toolName, type CallDetails, type CallRow } from "../api";
import { OriginRows } from "./ApprovalCard";
import { Forward } from "./Forward";
import { AgentTag, DecisionBadge, ErrorNote, Highlighted, SourceLabel } from "./shared";

const STATUS: Record<string, string> = {
  RUNNING: "Running", EXECUTED: "Ran", BLOCKED: "Not run", PENDING: "Waiting for you", REJECTED: "You rejected it", EXPIRED: "Expired, not run",
  REFUSED: "Changed, not run", FAILED: "Failed", APPROVED: "Approved",
};
const EVENT: Record<string, string> = {
  DECISION: "Decision logged", EXECUTED: "Tool ran", APPROVED: "You approved", REJECTED: "You rejected", EXPIRED: "Approval expired",
  REFUSED: "Refused after re-check", FAILED: "Tool failed",
  ADMIN_FORWARDED: "You forwarded it to admin", ADMIN_KEPT: "Admin kept it blocked", ADMIN_RELEASED: "Admin released it once",
  ADMIN_REFUSED: "Release refused after re-check", ADMIN_EXPIRED: "Admin request expired",
};

export function Step({ title, children }: { title: string; children: ReactNode }) {
  return <li className="border-l-4 border-line pl-3"><h4 className="font-semibold">{title}</h4>{children}</li>;
}

function Trace({ id, status }: { id: string; status: string }) {
  const [call, setCall] = useState<CallDetails | null>(null);
  const [error, setError] = useState("");
  useEffect(() => { get<CallDetails>(`/api/calls/${id}`).then(setCall, (e: Error) => setError(e.message)); }, [id, status]);
  if (error) return <ErrorNote message={error} />;
  if (!call) return <p>Loading…</p>;
  return (
    <ol className="space-y-4">
      <Step title="1. User request"><p>"{call.request}"</p>{call.agent === "compromised" ? <p className="font-semibold text-sim-text">Simulated compromised agent</p> : <AgentTag agent={call.agent} />}</Step>
      <Step title="2. Content read before this call">
        {!call.content.length && <p>Nothing had been read.</p>}
        {call.content.map((c, i) => (
          <details key={i} className="mt-1" open={false}>
            <summary className="cursor-pointer">{c.source_ref}{c.sensitivity === "CONFIDENTIAL" && " (confidential)"}
              {c.findings.length > 0 && <span className="ml-2 font-semibold text-danger-text">Suspicious: {[...new Set(c.findings.map((f) => f.label))].join("; ")}</span>}</summary>
            <p className="mt-1 max-h-60 overflow-y-auto whitespace-pre-wrap break-words rounded bg-card p-2 text-sm"><Highlighted text={c.text} findings={c.findings} /></p>
          </details>
        ))}
      </Step>
      <Step title={`3. Tool call: ${toolName(call.tool)}`}>
        <table className="w-full"><tbody><OriginRows origins={call.origins} external={call.details.external} /></tbody></table>
        <SourceLabel label={call.source_label} />
        <pre className="mt-1 max-h-60 overflow-auto whitespace-pre-wrap break-words rounded bg-card p-2 text-sm">{JSON.stringify(call.args, null, 2)}</pre>
      </Step>
      <Step title="4. Decision">
        <p><DecisionBadge decision={call.decision} /> Risk {call.risk} of 100. {call.reason}</p>
        {!call.protection_on && call.decision !== "ALLOW" && <p className="font-semibold text-danger-text">Protection was OFF, so this decision was not enforced.</p>}
        <table className="mt-1"><tbody>{call.rules.map((r) => (
          <tr key={r.rule} className="align-top"><td className="pr-3 text-right tabular-nums">{r.points > 0 && "+"}{r.points}</td><td>{r.text}</td></tr>
        ))}</tbody></table>
        {call.result != null && <><p className="mt-1 font-semibold">What the released read returned</p>
          <pre className="mt-1 max-h-60 overflow-auto whitespace-pre-wrap break-words rounded bg-card p-2 text-sm">{JSON.stringify(call.result, null, 2)}</pre></>}
        <p className="mt-1 text-sm text-dim">{call.events.map((e) => `Log row ${e.seq}: ${EVENT[e.event] ?? e.event}`).join(" · ")}</p>
      </Step>
    </ol>
  );
}

export function AuditTable({ calls }: { calls: CallRow[] }) {
  const [open, setOpen] = useState<string | null>(null);
  if (!calls.length) return <p className="p-4 text-dim">No tool calls yet. Each one the assistant tries will appear here.</p>;
  return (
    <table className="w-full">
      <thead className="text-left text-sm text-dim">
        <tr><th className="p-2 font-medium">Decision</th><th className="p-2 font-medium">Risk</th><th className="p-2 font-medium">Action</th><th className="p-2 font-medium">Result</th></tr>
      </thead>
      <tbody>
        {calls.map((c) => (
          <Fragment key={c.id}>
            <tr className="cursor-pointer border-t border-line align-top hover:bg-muted" onClick={() => setOpen(open === c.id ? null : c.id)}>
              <td className="p-2"><DecisionBadge decision={c.decision} /></td>
              <td className="p-2 tabular-nums">{c.risk}</td>
              <td className="p-2">
                <button className="text-left font-medium" aria-expanded={open === c.id}>{toolName(c.tool)}</button>
                <span className="block break-words text-sm text-soft">{describe(c.tool, c.args)}</span>
                {c.decision !== "ALLOW" && <span className="block text-sm text-dim">{c.reason}</span>}
                <SourceLabel label={c.source_label} />
                {c.decision === "BLOCK" && (c.status === "BLOCKED" || c.forward) && <Forward call={c} />}
              </td>
              <td className="p-2">
                {STATUS[c.status] ?? c.status}
                {!!c.threat && <span className="block text-sm font-semibold text-danger-text">Threat</span>}
                {!c.protection_on && c.decision !== "ALLOW" && c.status === "EXECUTED" && <span className="block text-sm font-semibold text-danger-text">Protection OFF</span>}
                <AgentTag agent={c.agent} block />
              </td>
            </tr>
            {open === c.id && <tr><td colSpan={4} className="bg-muted p-4"><Trace id={c.id} status={c.status} /></td></tr>}
          </Fragment>
        ))}
      </tbody>
    </table>
  );
}
