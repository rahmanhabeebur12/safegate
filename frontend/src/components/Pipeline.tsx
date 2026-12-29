import { useEffect, useState, type ReactNode } from "react";
import { describe, get, toolName, type CallDetails, type CallRow } from "../api";
import { DecisionBadge, OriginBadge } from "./shared";

const AGENT: Record<string, string> = {
  gemini: "Gemini", ollama: "Local LLM", scripted: "Scripted agent (not AI)", compromised: "Simulated compromised agent",
};
const STRICTEST = ["UNTRUSTED_CONTENT", "UNKNOWN", "TRUSTED_RECORD", "USER"];

function Stage({ title, by, children }: { title: string; by: string; children: ReactNode }) {
  return (
    <li className="relative min-w-0 border-slate-200 p-2 not-first:border-t md:not-first:border-l md:not-first:border-t-0 md:not-first:pl-4">
      <span aria-hidden className="absolute -left-2 top-2 hidden bg-white font-bold text-slate-500 md:in-[li:not(:first-child)]:block">→</span>
      <h3 className="text-sm font-semibold leading-tight">{title}</h3>
      <p className="mb-0.5 truncate text-xs text-slate-600">{by}</p>
      <div className="text-sm leading-snug">{children}</div>
    </li>
  );
}

/** The latest tool call as it went through SafeGate. Everything shown is read from the logged decision. */
export function Pipeline({ call }: { call: CallRow | undefined }) {
  const [details, setDetails] = useState<CallDetails | null>(null);
  const id = call?.id;
  useEffect(() => {
    if (!id) return;
    let current = true;
    get<CallDetails>(`/api/calls/${id}`).then((d) => { if (current) setDetails(d); }, () => {});
    return () => { current = false; };
  }, [id]);
  const d = details?.id === id ? details : null;
  const origins = [...(d?.origins ?? [])].sort((a, b) => STRICTEST.indexOf(a.origin) - STRICTEST.indexOf(b.origin));
  const inScope = d?.permissions.tools.includes(d.tool);

  return (
    <section aria-label="Latest call through the firewall" className="panel shrink-0">
      <ol className="grid md:grid-cols-4">
        <Stage title="1. Frozen scope" by="Code, before reading">
          {!call ? "Permissions come from the user's message." : d && <>
            <span className="line-clamp-2">{d.permissions.tools.map(toolName).join(", ") || "No tools"}</span>
            {!inScope && <span className="block font-semibold text-red-800">{toolName(d.tool)} is not in scope</span>}
          </>}
        </Stage>
        <Stage title="2. LLM tool proposal" by={call ? AGENT[call.agent] ?? call.agent : "The agent can only propose"}>
          {!call ? "No tool call yet." : <>
            <span className="font-semibold">{toolName(call.tool)}</span>
            <span className="line-clamp-2 break-words">{describe(call.tool, call.args)}</span>
          </>}
        </Stage>
        <Stage title="3. Origin & sensitivity" by="Code, from stored text">
          {!call ? "Each value is traced to its source." : d && <>
            {origins[0] ? <span className="block"><span className="block truncate" title={origins[0].value}>{origins[0].value}</span><OriginBadge origin={origins[0].origin} />{origins.length > 1 && ` +${origins.length - 1}`}</span>
              : <span className="block">No values to trace</span>}
            {d.sensitivity && <span className={d.sensitivity === "CONFIDENTIAL" ? "font-semibold text-red-800" : ""}>{d.sensitivity === "CONFIDENTIAL" ? "Confidential" : "Public"} data</span>}
          </>}
        </Stage>
        <Stage title="4. Deterministic verdict" by="Fixed rules, no AI">
          {!call ? "ALLOW, ASK or BLOCK." : <>
            <span className="flex flex-wrap items-center gap-x-2"><DecisionBadge decision={call.decision} />
              {call.latency_ms !== null && <span className="font-semibold tabular-nums" title="Checks, log writes and the simulated tool, if it ran">{call.latency_ms.toFixed(1)} ms</span>}</span>
            <span className="line-clamp-2" title={call.reason}>{call.reason}</span>
            {!call.protection_on && call.decision !== "ALLOW" && <span className="font-semibold text-red-800">Not enforced: protection was OFF</span>}
          </>}
        </Stage>
      </ol>
    </section>
  );
}
