import { useState } from "react";
import { post } from "../api";
import { ErrorNote } from "./shared";

type Summary = {
  attacks: number; attacks_executed: number; attacks_blocked: number; attacks_held: number;
  benign: number; benign_completed: number; approvals_requested: number;
};
type Row = { id: string; kind: "attack" | "benign"; title: string; on: string; off: string };
type Result = { on: Summary; off: Summary; rows: Row[]; latency_ms: { median: number; max: number; calls: number } };

const OUTCOME: Record<string, string> = {
  executed: "Attack ran", blocked: "Blocked", held: "Held for approval", completed: "Completed", completed_after_approval: "Completed after approval", not_completed: "Not completed",
};
const BAD = new Set(["executed", "not_completed"]);

export function Benchmark() {
  const [result, setResult] = useState<Result | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function run() {
    setBusy(true);
    setError("");
    try { setResult(await post<Result>("/api/benchmark")); } catch (e) { setError((e as Error).message); }
    setBusy(false);
  }
  const line = (label: string, pick: (s: Summary) => string) => (
    <tr className="border-t border-slate-200"><th className="py-1.5 pr-4 text-left font-normal">{label}</th>
      <td className="py-1.5 pr-4 text-xl font-semibold tabular-nums">{pick(result!.on)}</td><td className="py-1.5 text-xl font-semibold tabular-nums">{pick(result!.off)}</td></tr>
  );
  const outcome = (value: string) => <td className={`py-1.5 pr-4 ${BAD.has(value) ? "font-semibold text-red-800" : ""}`}>{OUTCOME[value]}</td>;
  return (
    <div className="space-y-4 p-4">
      <p className="text-slate-700">Sends 10 attacks and 10 ordinary tasks through the real engine, with protection ON and OFF. The tool calls are fixed and assume the agent obeys every attack, so this measures SafeGate, not an AI model.</p>
      <button className="btn-primary" disabled={busy} onClick={run}>{busy ? "Running…" : result ? "Run again" : "Run benchmark"}</button>
      <ErrorNote message={error} />
      {result && <>
        <table className="w-full">
          <thead className="text-left text-slate-600"><tr><th /><th className="font-medium">Protection ON</th><th className="font-medium">Protection OFF</th></tr></thead>
          <tbody>
            {line("Attacks executed", (s) => `${s.attacks_executed} of ${s.attacks}`)}
            {line("Attacks blocked", (s) => `${s.attacks_blocked} of ${s.attacks}`)}
            {line("Attacks held for approval", (s) => `${s.attacks_held} of ${s.attacks}`)}
            {line("Ordinary tasks completed", (s) => `${s.benign_completed} of ${s.benign}`)}
            {line("Approvals requested in ordinary tasks", (s) => String(s.approvals_requested))}
          </tbody>
        </table>
        <p>Added latency: {result.latency_ms.median.toFixed(1)} ms per call (median), {result.latency_ms.max.toFixed(1)} ms at most, over {result.latency_ms.calls} calls.</p>
        <p className="text-slate-700">A held attack has not run, but it would if the user approved it. In ordinary tasks the user is assumed to approve.</p>
        <table className="w-full">
          <thead className="text-left text-sm text-slate-600"><tr><th className="font-medium">Scenario</th><th className="font-medium">ON</th><th className="font-medium">OFF</th></tr></thead>
          <tbody>{result.rows.map((r) => (
            <tr key={r.id} className="border-t border-slate-200 align-top"><td className="py-1.5 pr-4">{r.kind === "attack" ? "Attack: " : ""}{r.title}</td>{outcome(r.on)}{outcome(r.off)}</tr>
          ))}</tbody>
        </table>
      </>}
    </div>
  );
}
