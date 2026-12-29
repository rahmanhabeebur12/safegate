import { useEffect, useState } from "react";
import { get, toolName, type CallDetails, type CallRow } from "../api";
import { DecisionBadge } from "./shared";

/** The latest call: what the scanner found in everything read before it, and which rules decided. All from the log. */
export function Verdict({ call }: { call: CallRow }) {
  const [details, setDetails] = useState<CallDetails | null>(null);
  useEffect(() => {
    let current = true;
    get<CallDetails>(`/api/calls/${call.id}`).then((d) => { if (current) setDetails(d); }, () => {});
    return () => { current = false; };
  }, [call.id]);
  if (details?.id !== call.id) return null;
  const found = [...new Set(details.content.flatMap((c) => c.findings.map((f) => f.label)))];
  const rules = details.rules.filter((r) => r.decision === call.decision && r.rule !== "band").map((r) => r.rule);
  return (
    <p aria-label="Latest verdict" className="panel flex shrink-0 flex-wrap items-center gap-x-3 px-3 py-1.5 text-sm">
      <span className="font-semibold">{toolName(call.tool)}</span>
      <span>Scanner: <span className={found.length ? "font-semibold text-red-800" : "font-semibold"}>
        {found.length ? found.join("; ") : details.content.length ? "nothing found" : "nothing read yet"}</span></span>
      <span className="flex items-center gap-1.5">Verdict: <DecisionBadge decision={call.decision} /></span>
      <code className="break-all">{rules.join(", ")}</code>
      {!call.protection_on && call.decision !== "ALLOW" && <span className="font-semibold text-red-800">Not enforced: protection was OFF</span>}
      {call.agent === "compromised" && <span className="font-semibold text-purple-800">Simulation</span>}
    </p>
  );
}
