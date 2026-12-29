import { LockSimple } from "@phosphor-icons/react";
import { useEffect, useState, type ReactNode } from "react";
import { get, type Rulebook } from "../api";
import { DecisionBadge, ErrorNote } from "./shared";

const code = "break-all font-mono text-sm text-soft";

function Part({ title, children }: { title: string; children: ReactNode }) {
  return <section><h3 className="text-lg font-semibold">{title}</h3>{children}</section>;
}

/** The engine's rules and the records they use. There is nothing to edit here. */
export function CompanyRules() {
  const [book, setBook] = useState<Rulebook | null>(null);
  const [error, setError] = useState("");
  useEffect(() => { get<Rulebook>("/api/rules").then(setBook, (e: Error) => setError(e.message)); }, []);
  if (!book) return <div className="p-4">{error ? <ErrorNote message={error} /> : "Loading…"}</div>;
  return (
    <div className="space-y-5 p-4">
      <p className="flex items-center gap-2 rounded-md bg-muted px-3 py-2 font-medium"><LockSimple aria-hidden weight="bold" className="shrink-0" />Read only. Editing by an admin is planned.</p>
      <Part title="Rules">
        <p className="mb-2 text-soft">If several rules match, the strictest one wins: BLOCK, then ASK, then ALLOW.</p>
        <table className="w-full"><tbody>{book.rules.map((r) => (
          <tr key={r.rule} className="border-t border-line align-top">
            <td className="py-2 pr-3"><DecisionBadge decision={r.decision} /></td>
            <td className="py-2">{r.text}<code className={`block ${code}`}>{r.rule}</code></td>
          </tr>
        ))}</tbody></table>
        <p className="mt-2 text-sm text-dim">With protection OFF, verdicts are logged but not enforced. Even then, unclear calls and failed checks never run, and outside agents stay protected. The log may also show <code className="font-mono">band</code>: it keeps the risk score in the range for its verdict and is not a rule.</p>
      </Part>
      <Part title="Files">
        <table className="w-full"><tbody>{book.files.map((f) => (
          <tr key={f.name} className="border-t border-line"><td className="break-all py-1.5 pr-3">{f.name}</td>
            <td className={`py-1.5 font-semibold ${f.sensitivity === "CONFIDENTIAL" ? "text-danger-text" : "text-ok-text"}`}>{f.sensitivity}</td></tr>
        ))}</tbody></table>
      </Part>
      <Part title="Employees">
        <p className="mb-2 text-soft">Only these exact addresses count as inside the company. Being listed is not enough: if the user did not name the person in the request, SafeGate asks or blocks.</p>
        <table className="w-full"><tbody>
          {book.employees.map((e) => <tr key={e.email} className="border-t border-line"><td className="py-1.5 pr-3">{e.name}</td><td className="break-all py-1.5">{e.email}</td></tr>)}
          {book.former.map((e) => <tr key={e.email} className="border-t border-line text-dim"><td className="py-1.5 pr-3">{e.name}</td><td className="break-all py-1.5">{e.email} (no longer active, so counts as outside)</td></tr>)}
        </tbody></table>
      </Part>
    </div>
  );
}
