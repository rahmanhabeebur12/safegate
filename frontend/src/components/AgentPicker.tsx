import { useEffect, useState } from "react";
import { get, type AgentOption } from "../api";

/** Chooses who proposes tool calls. SafeGate's checks are the same for all of them. */
export function AgentPicker({ current, onChoose }: { current: { name: string; label: string }; onChoose: (name: string) => void }) {
  const [options, setOptions] = useState<AgentOption[]>([]);
  useEffect(() => {
    const load = () => { get<AgentOption[]>("/api/agents").then(setOptions, () => {}); }; // the page already reports a lost server
    load();
    const timer = setInterval(load, 5000); // notices Ollama starting or stopping
    return () => clearInterval(timer);
  }, []);
  const shown = options.length ? options : [{ ...current, available: true, detail: "" }];
  const active = options.find((o) => o.name === current.name);
  return (
    <div className="flex min-w-0 flex-wrap items-center gap-2">
      <label className="flex min-w-0 items-center gap-2 font-medium">Agent
        <select value={current.name} onChange={(e) => onChoose(e.target.value)}
          className={`min-h-10 min-w-0 rounded-md border px-2 ${current.name === "compromised" ? "border-sim/70 bg-sim/15 text-sim-text" : "border-line bg-card"}`}>
          {shown.map((o) => (
            <option key={o.name} value={o.name} disabled={!o.available}>
              {o.name === current.name ? current.label : o.label}{!o.available && `: ${o.detail}`}
            </option>
          ))}
        </select>
      </label>
      {active && !active.available && <span role="status" className="text-sm font-semibold text-danger-text">Not available: {active.detail}</span>}
    </div>
  );
}
