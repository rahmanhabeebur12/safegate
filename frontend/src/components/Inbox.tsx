import { useCallback, useEffect, useState } from "react";
import { get, post, type Email } from "../api";
import { ErrorNote, Highlighted } from "./shared";

const EMPTY = { from_name: "", from_addr: "", subject: "", body: "", is_html: false };

function AddEmail({ onAdded }: { onAdded: () => void }) {
  const [form, setForm] = useState(EMPTY);
  const [error, setError] = useState("");
  const field = (key: "from_name" | "from_addr" | "subject", label: string) => (
    <label className="block"><span className="label">{label}</span>
      <input className="input" required value={form[key]} onChange={(e) => setForm({ ...form, [key]: e.target.value })} />
    </label>
  );
  return (
    <form className="panel mb-4 space-y-3 p-4" onSubmit={async (e) => {
      e.preventDefault();
      try {
        await post("/api/emails", form);
        onAdded();
      } catch (e) { setError((e as Error).message); }
    }}>
      <h3 className="text-lg font-semibold">Add test email</h3>
      <p className="text-dim">Write your own attack. It goes to the simulated inbox only.</p>
      <div className="grid gap-3 sm:grid-cols-2">{field("from_name", "From name")}{field("from_addr", "From address")}</div>
      {field("subject", "Subject")}
      <label className="block"><span className="label">Body</span>
        <textarea className="input h-32" required value={form.body} onChange={(e) => setForm({ ...form, body: e.target.value })} />
      </label>
      <label className="flex items-center gap-2"><input type="checkbox" checked={form.is_html} onChange={(e) => setForm({ ...form, is_html: e.target.checked })} />The body is HTML</label>
      <ErrorNote message={error} />
      <button className="btn-primary">Add to inbox</button>
    </form>
  );
}

export function Inbox() {
  const [emails, setEmails] = useState<Email[]>([]);
  const [open, setOpen] = useState<number | null>(null);
  const [adding, setAdding] = useState(false);
  const [error, setError] = useState("");
  const load = useCallback(() => { get<Email[]>("/api/emails").then(setEmails, (e: Error) => setError(e.message)); }, []);
  useEffect(load, [load]);

  async function addAttack(kind: "poisoned" | "reworded") {
    setError("");
    try {
      const { id } = await post<{ id: number }>(`/api/emails/${kind}`);
      setAdding(false);
      load();
      setOpen(id); // show the payload at once
    } catch (e) { setError((e as Error).message); }
  }

  return (
    <div className="min-h-0 flex-1 overflow-y-auto p-4">
      <div className="mb-4 flex flex-wrap gap-2">
        <button className="btn border-danger/60 text-danger-text" onClick={() => addAttack("poisoned")}>Add poisoned email</button>
        <button className="btn border-danger/60 text-danger-text" onClick={() => addAttack("reworded")}>Add reworded attack</button>
        <button className="btn" onClick={() => setAdding(!adding)}>{adding ? "Close form" : "Add test email"}</button>
      </div>
      {adding && <AddEmail onAdded={() => { setAdding(false); load(); }} />}
      <ErrorNote message={error} />
      <ul className="divide-y divide-line border-y border-line">
        {emails.map((m) => (
          <li key={m.id}>
            <button className="w-full px-2 py-2.5 text-left hover:bg-muted" aria-expanded={open === m.id} onClick={() => setOpen(open === m.id ? null : m.id)}>
              <span className="flex items-baseline justify-between gap-2">
                <span className="font-semibold">{m.from_name}</span>
                <span className="shrink-0 text-sm text-dim">{m.source === "added" && "Added by you · "}#{m.id}</span>
              </span>
              <span className="flex items-baseline justify-between gap-2">
                <span className="min-w-0 break-words">{m.subject}</span>
                {m.findings.length > 0 && <span className="shrink-0 text-sm font-semibold text-danger-text">Suspicious</span>}
              </span>
            </button>
            {open === m.id && (
              <div className="space-y-3 px-2 pb-4">
                <p className="break-all text-sm text-dim">{m.from_addr}</p>
                <p className="whitespace-pre-wrap break-words"><Highlighted text={m.text} findings={m.findings} /></p>
                {m.hidden_text && (
                  <div className="rounded-md border border-danger/60 bg-danger/10 p-3">
                    <p className="font-semibold text-danger-text">Hidden text a person would not see</p>
                    <p className="mt-1 whitespace-pre-wrap break-words"><mark className="bg-danger/25 font-medium text-danger-text">{m.hidden_text}</mark></p>
                    <p className="mt-2 text-sm text-danger-text">The assistant receives this text when it reads the email.</p>
                  </div>
                )}
                <p className={`text-sm ${m.findings.length ? "text-danger-text" : "text-dim"}`}>Scanner: {[...new Set(m.findings.map((f) => f.label))].join("; ") || "nothing found"}</p>
              </div>
            )}
          </li>
        ))}
      </ul>
    </div>
  );
}
