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
    <div className="flex flex-wrap items-center gap-2">
      <label className="flex items-center gap-2 font-medium">Agent
        <select value={current.name} onChange={(e) => onChoose(e.target.value)}
          className={`rounded-md border px-2 py-1.5 ${current.name === "compromised" ? "border-purple-400 bg-purple-100 text-purple-950" : "border-slate-300 bg-white"}`}>
          {shown.map((o) => (
            <option key={o.name} value={o.name} disabled={!o.available}>
              {o.name === current.name ? current.label : o.label}{!o.available && `: ${o.detail}`}
            </option>
          ))}
        </select>
      </label>
      {active && !active.available && <span role="status" className="text-sm font-semibold text-red-800">Not available: {active.detail}</span>}
    </div>
  );
}
