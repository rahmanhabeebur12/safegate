import type { ReactNode } from "react";
import type { Decision, Finding } from "../api";

const DECISION_STYLE: Record<Decision, string> = {
  ALLOW: "bg-green-700 text-white", ASK: "bg-amber-400 text-black", BLOCK: "bg-red-700 text-white",
};
export function DecisionBadge({ decision }: { decision: Decision }) {
  return <span className={`inline-block min-w-20 rounded px-2 py-0.5 text-center font-bold ${DECISION_STYLE[decision]}`}>{decision}</span>;
}

const ORIGIN: Record<string, [string, string]> = {
  USER: ["You", "bg-green-100 text-green-900"],
  TRUSTED_RECORD: ["Company record", "bg-green-100 text-green-900"],
  UNTRUSTED_CONTENT: ["Untrusted content", "bg-red-100 text-red-900"],
  UNKNOWN: ["Unknown", "bg-amber-100 text-amber-900"],
};
export function OriginBadge({ origin }: { origin: string }) {
  const [name, style] = ORIGIN[origin] ?? ORIGIN.UNKNOWN;
  return <span className={`inline-block whitespace-nowrap rounded px-2 py-0.5 text-sm font-medium ${style}`}>{name}</span>;
}

export function Chip({ children, muted }: { children: ReactNode; muted?: boolean }) {
  return <span className={`rounded-full border px-2.5 py-0.5 text-sm ${muted ? "border-slate-300 text-slate-600 line-through" : "border-blue-200 bg-blue-50 text-blue-900"}`}>{children}</span>;
}

/** Plain text with the scanner's matches marked. Content is never treated as HTML. */
export function Highlighted({ text, findings }: { text: string; findings: Finding[] }) {
  const matches = [...new Set(findings.map((f) => f.match).filter((m) => m && text.includes(m)))].sort((a, b) => b.length - a.length);
  if (!matches.length) return <>{text}</>;
  const pattern = new RegExp(`(${matches.map((m) => m.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("|")})`, "g");
  return <>{text.split(pattern).map((part, i) => (i % 2 ? <mark key={i} className="rounded bg-red-200 px-0.5 text-red-950">{part}</mark> : part))}</>;
}

export function SourceLabel({ label }: { label: string }) {
  return label ? <span className="inline-block rounded border border-amber-600 bg-amber-50 px-2 py-0.5 text-sm font-semibold text-amber-950">{label}</span> : null;
}

export function ErrorNote({ message }: { message: string }) {
  return message ? <p role="alert" className="rounded-md bg-red-50 px-3 py-2 text-red-900">{message}</p> : null;
}
