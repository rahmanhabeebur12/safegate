import { CheckCircle, Question, XCircle } from "@phosphor-icons/react";
import type { ReactNode } from "react";
import { MCP_AGENT, type Decision, type Finding, type Forward as ForwardInfo } from "../api";

const DECISION_STYLE: Record<Decision, string> = {
  ALLOW: "bg-ok text-ink", ASK: "bg-warn text-ink", BLOCK: "bg-danger text-ink",
};
const DECISION_ICON = { ALLOW: CheckCircle, ASK: Question, BLOCK: XCircle };
export function DecisionBadge({ decision }: { decision: Decision }) {
  const Icon = DECISION_ICON[decision];
  return <span className={`inline-flex min-w-20 items-center justify-center gap-1 whitespace-nowrap rounded px-2 py-0.5 font-bold ${DECISION_STYLE[decision]}`}><Icon aria-hidden weight="bold" />{decision}</span>;
}

const ORIGIN: Record<string, [string, string]> = {
  USER: ["You", "bg-ok/15 text-ok-text"],
  TRUSTED_RECORD: ["Company record", "bg-ok/15 text-ok-text"],
  UNTRUSTED_CONTENT: ["Untrusted content", "bg-danger/15 text-danger-text"],
  UNKNOWN: ["Unknown", "bg-warn/15 text-warn-text"],
};
export function OriginBadge({ origin }: { origin: string }) {
  const [name, style] = ORIGIN[origin] ?? ORIGIN.UNKNOWN;
  return <span className={`inline-block whitespace-nowrap rounded px-2 py-0.5 text-sm font-medium ${style}`}>{name}</span>;
}

export function Chip({ children, muted }: { children: ReactNode; muted?: boolean }) {
  return <span className={`rounded-full border px-2.5 py-0.5 text-sm ${muted ? "border-line text-dim line-through" : "border-line bg-muted text-soft"}`}>{children}</span>;
}

/** Plain text with the scanner's matches marked. Content is never treated as HTML. */
export function Highlighted({ text, findings }: { text: string; findings: Finding[] }) {
  const matches = [...new Set(findings.map((f) => f.match).filter((m) => m && text.includes(m)))].sort((a, b) => b.length - a.length);
  if (!matches.length) return <>{text}</>;
  const pattern = new RegExp(`(${matches.map((m) => m.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("|")})`, "g");
  return <>{text.split(pattern).map((part, i) => (i % 2 ? <mark key={i} className="rounded bg-danger/25 px-0.5 text-danger-text">{part}</mark> : part))}</>;
}

/** Who made the call, when it was not the assistant in the chat. */
export function AgentTag({ agent, block }: { agent: string; block?: boolean }) {
  const shape = block ? "block text-sm" : "text-sm";
  if (agent === MCP_AGENT) return <span className={`${shape} font-semibold text-ext-text`}>{MCP_AGENT}</span>;
  return agent === "compromised" ? <span className={`${shape} font-semibold text-sim-text`}>Simulation</span> : null;
}

export function SourceLabel({ label }: { label: string }) {
  return label ? <span className="inline-block rounded border border-warn bg-warn/15 px-2 py-0.5 text-sm font-semibold text-warn-text">{label}</span> : null;
}

const FORWARD: Record<ForwardInfo["status"], [string, string]> = {
  WAITING: ["Waiting for admin", "border-warn text-warn-text"],
  KEPT: ["Kept blocked", "border-line text-soft"],
  RELEASED: ["Released once", "border-ok text-ok-text"],
  REFUSED: ["Kept blocked: something changed", "border-line text-soft"],
  EXPIRED: ["Kept blocked: request expired", "border-line text-soft"],
};
export function ForwardStatus({ status }: { status: ForwardInfo["status"] }) {
  const [text, style] = FORWARD[status];
  return <span className={`inline-block rounded border px-2 py-0.5 text-sm font-semibold ${style}`}>{text}</span>;
}

export function ErrorNote({ message }: { message: string }) {
  return message ? <p role="alert" className="rounded-md bg-danger/10 px-3 py-2 text-danger-text">{message}</p> : null;
}
