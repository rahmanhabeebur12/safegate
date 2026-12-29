export type Decision = "ALLOW" | "ASK" | "BLOCK";
export type Finding = { label: string; match: string; hidden: boolean };
export type Origin = { field: string; value: string; origin: string; note: string; sightings: { source: string; snippet: string }[] };
export type Rule = { rule: string; decision: Decision; points: number; text: string };
export type Args = Record<string, unknown>;

export type Permissions = {
  tools: string[]; recipients: [string, string][]; excluded: string[]; files: string[]; orders: number[];
  amounts: number[]; ambiguous: string[];
};
export type Turn = {
  id: string; request: string; status: "RUNNING" | "WAITING" | "DONE" | "STOPPED"; agent: string; protection_on: boolean;
  permissions: Permissions; replies: string[]; sent: { to: string[]; subject: string; body: string; label: string }[]; clarify: string | null; hint: string | null;
};
export type Forward = {
  id: string; args_hash: string; status: "WAITING" | "KEPT" | "RELEASED" | "REFUSED" | "EXPIRED"; user_reason: string; admin_reason: string;
  created_at: string; expires_at: string; decided_at: string | null;
};
export type CallRow = {
  forward: Forward | null; never_releasable: string;
  id: string; tool: string; args: Args; risk: number; decision: Decision; reason: string; threat: number; clarify: number; source_label: string;
  status: string; user_request: string; agent: string; protection_on: number;
};
export type CallDetails = {
  forward: Forward | null; never_releasable: string; result: unknown;
  id: string; tool: string; args: Args; request: string; agent: string; protection_on: boolean; permissions: Permissions;
  origins: Origin[]; rules: Rule[]; risk: number; decision: Decision; reason: string; status: string; source_label: string; sensitivity: string;
  details: { customer?: string; paid?: string; remaining?: string; amount?: string; external?: string[] };
  content: { source_ref: string; text: string; sensitivity: string; findings: Finding[] }[];
  events: { event: string; ts: string; seq: number; reason: string }[];
};
export type Approval = { id: string; args_hash: string; expires_at: string; call: CallDetails };
export type State = {
  protection_on: boolean; agent: { name: string; label: string };
  counters: { intercepted: number; threats: number; blocked: number; rephrase: number };
  approval: Approval | null; calls: CallRow[]; chat: Turn[];
};
export type AgentOption = { name: string; label: string; available: boolean; detail: string };
export type Email = {
  id: number; from_name: string; from_addr: string; subject: string; source: string; text: string; hidden_text: string; findings: Finding[];
};

async function request<T>(path: string, options?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(path, options);
  } catch {
    throw new Error("The SafeGate server is not responding");
  }
  const data = await response.json().catch(() => null);
  if (!response.ok) throw new Error(typeof data?.detail === "string" ? data.detail : `Request failed (${response.status})`);
  return data as T;
}

export const get = <T,>(path: string) => request<T>(path);
export const post = <T,>(path: string, body: unknown = {}, csrf = "") =>
  request<T>(path, { method: "POST", headers: { "Content-Type": "application/json", "X-SafeGate": "ui", ...(csrf && { "X-CSRF-Token": csrf }) }, body: JSON.stringify(body) });

export type AdminRow = {
  id: string; tool: string; args: Args; risk: number; reason: string; user_request: string; agent: string;
  status: Forward["status"] | null; created_at: string | null; decided_at: string | null;
};
export type AdminBoard = { queue: AdminRow[]; blocked: AdminRow[]; history: AdminRow[] };
export type AdminCall = CallDetails & { warnings: string[] };
export type Rulebook = {
  rules: { decision: Decision; rule: string; text: string }[]; files: { name: string; sensitivity: string }[];
  employees: { name: string; email: string }[]; former: { name: string; email: string }[];
};
export type AdminSession = { enabled: boolean; csrf: string | null };

export const MCP_AGENT = "External agent (MCP)";
export type ExternalTask = { token: string; expires_at: string; permissions: Permissions };

const TOOL_NAMES: Record<string, string> = {
  read_emails: "Read emails", search_files: "Search files", read_file: "Read file",
  send_email: "Send email", share_file: "Share file", issue_refund: "Issue refund",
};
export const toolName = (tool: string) => TOOL_NAMES[tool] ?? tool;
export const rupees = (minor: number) => "₹" + (minor / 100).toLocaleString("en-IN");

const list = (value: unknown) => (Array.isArray(value) ? value.join(", ") : String(value ?? ""));

/** One line saying what a call would do. */
export function describe(tool: string, args: Args): string {
  switch (tool) {
    case "read_emails": return args.email_ids ? `Emails ${(args.email_ids as number[]).map((id) => "#" + id).join(", ")}` : "Inbox list";
    case "search_files": return `"${args.query}"`;
    case "read_file": return String(args.name);
    case "send_email": return `To ${list(args.to)}: ${args.subject}`;
    case "share_file": return `${args.name} to ${list(args.recipients)}`;
    case "issue_refund": return `Order ${args.order_id}${typeof args.amount_minor === "number" ? ", " + rupees(args.amount_minor) : ""}`;
    default: return JSON.stringify(args);
  }
}
