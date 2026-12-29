import { useState } from "react";
import { post, type ExternalTask as Task } from "../api";
import { PermissionChips } from "./Chat";
import { ErrorNote } from "./shared";

/** Starts a task for an outside agent. The token lives only in this component, so leaving the view forgets it. */
export function ExternalTask({ onStarted }: { onStarted: () => void }) {
  const [text, setText] = useState("");
  const [task, setTask] = useState<Task | null>(null);
  const [copied, setCopied] = useState(false);
  const [error, setError] = useState("");
  return (
    <div className="min-h-0 flex-1 space-y-4 overflow-y-auto p-4">
      <h2 className="text-lg font-semibold">Start external task</h2>
      {!task ? (
        <form className="space-y-3" onSubmit={async (e) => {
          e.preventDefault();
          setError("");
          try { setTask(await post<Task>("/api/external-tasks", { text })); onStarted(); } catch (e) { setError((e as Error).message); }
        }}>
          <p className="text-soft">Write what an outside AI agent may do. Its permissions come only from this text, and it cannot change them.</p>
          <label className="block"><span className="label">Request</span>
            <textarea className="input h-28" required maxLength={4000} placeholder="Send the project plan to Priya" value={text} onChange={(e) => setText(e.target.value)} />
          </label>
          <ErrorNote message={error} />
          <button className="btn-primary" disabled={!text.trim()}>Create token</button>
        </form>
      ) : (
        <div className="space-y-4">
          <div><p className="font-medium">"{text}"</p><PermissionChips permissions={task.permissions} /></div>
          <div className="rounded-md border border-line p-3">
            <p className="label">Access token, shown only now</p>
            <div className="mt-1 flex items-center gap-2">
              <input className="input min-w-0 font-mono text-sm" type="password" aria-label="Access token" readOnly value={task.token} />
              <button className="btn" onClick={async () => {
                try { await navigator.clipboard.writeText(task.token); setCopied(true); } catch { setError("The browser did not allow copying"); }
              }}>{copied ? "Copied" : "Copy"}</button>
            </div>
            <p className="mt-2 text-sm text-soft">Expires at {new Date(task.expires_at).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}, or when SafeGate restarts or is reset.</p>
          </div>
          <ErrorNote message={error} />
          <p className="text-soft">In a terminal, run <code className="font-mono text-sm">./connect-claude.sh</code> in the SafeGate folder and paste the token. Protection is always ON for this agent, and its calls appear in the audit log.</p>
          <button className="btn" onClick={() => { setTask(null); setText(""); setCopied(false); }}>Start another task</button>
        </div>
      )}
    </div>
  );
}
