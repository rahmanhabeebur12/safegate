import { useCallback, useEffect, useRef, useState } from "react";
import { get, post, type State } from "./api";
import { AgentPicker } from "./components/AgentPicker";
import { ApprovalCard } from "./components/ApprovalCard";
import { AuditTable } from "./components/AuditTable";
import { Benchmark } from "./components/Benchmark";
import { Chat } from "./components/Chat";
import { Inbox } from "./components/Inbox";
import { ErrorNote } from "./components/shared";
import { Verdict } from "./components/Verdict";

function Tabs<T extends string>({ tabs, value, onChange }: { tabs: readonly T[]; value: T; onChange: (tab: T) => void }) {
  return (
    <div role="tablist" className="flex gap-1">
      {tabs.map((t) => (
        <button key={t} role="tab" aria-selected={t === value} onClick={() => onChange(t)}
          className={`border-b-2 px-3 py-2 font-medium ${t === value ? "border-blue-700 text-blue-800" : "border-transparent text-slate-600 hover:text-slate-900"}`}>{t}</button>
      ))}
    </div>
  );
}

function Counter({ label, value, style = "" }: { label: string; value: number; style?: string }) {
  return <div className="panel flex items-baseline gap-2 px-3 py-1.5"><span className={`text-2xl font-bold tabular-nums ${style}`}>{value}</span><span className="text-sm text-slate-700">{label}</span></div>;
}

export function App() {
  const [conversation, setConversation] = useState(() => sessionStorage.getItem("conversation") ?? "");
  const [state, setState] = useState<State | null>(null);
  const [left, setLeft] = useState<"Chat" | "Inbox">("Chat");
  const [right, setRight] = useState<"Audit log" | "Benchmark">("Audit log");
  const [verified, setVerified] = useState<{ ok: boolean; message: string } | null>(null);
  const [inboxVersion, setInboxVersion] = useState(0);
  const [error, setError] = useState("");
  const current = useRef(conversation);

  const open = useCallback((id: string) => {
    current.current = id;
    sessionStorage.setItem("conversation", id);
    setConversation(id);
    setLeft("Chat");
  }, []);

  const refresh = useCallback(async () => {
    const id = current.current;
    try {
      const next = await get<State>(`/api/state?conversation_id=${id}`);
      if (id === current.current) setState(next);
      setError("");
    } catch (e) { setError((e as Error).message); }
  }, []);

  useEffect(() => {
    refresh();
    const timer = setInterval(refresh, 1000);
    return () => clearInterval(timer);
  }, [refresh, conversation]);

  /** Run an action, show any error, then update the page. */
  const act = (action: () => Promise<unknown>) => async () => {
    try { await action(); await refresh(); } catch (e) { setError((e as Error).message); }
  };
  const newChat = async () => { const { id } = await post<{ id: string }>("/api/conversations"); open(id); return id; };

  const reset = async () => {
    open((await post<{ conversation_id: string }>("/api/reset")).conversation_id);
    setInboxVersion((v) => v + 1);
    setVerified(null);
    setRight("Audit log");
  };

  async function send(text: string, simulate: "" | "seeded" | "reworded") {
    if (simulate) {
      open((await post<{ conversation_id: string }>(`/api/simulate?reworded=${simulate === "reworded"}`)).conversation_id);
      return refresh();
    }
    const go = (id: string) => post("/api/chat", { conversation_id: id, text });
    await go(current.current || (await newChat()));
    await refresh();
  }

  if (!state) return <div className="p-8">{error ? <ErrorNote message={error} /> : "Loading…"}</div>;
  const on = state.protection_on;
  return (
    <div className="flex min-h-full flex-col lg:h-full">
      <header className="flex flex-wrap items-center gap-x-4 gap-y-2 border-b border-slate-200 bg-white px-4 py-1.5">
        <h1 className="text-2xl font-semibold">SafeGate</h1>
        <AgentPicker current={state.agent} onChoose={(name) => act(() => post("/api/agent", { name }))()} />
        <div className="ml-auto flex flex-wrap items-center gap-3">
          <button className="btn" onClick={act(reset)}>Reset demo</button>
          <button role="switch" aria-checked={on} onClick={act(() => post("/api/protection", { on: !on }))}
            className={`rounded-md px-3 py-1.5 font-semibold text-white ${on ? "bg-green-700" : "bg-red-700"}`}>Protection {on ? "ON" : "OFF"}</button>
        </div>
      </header>
      {!on && <p role="alert" className="bg-red-700 px-4 py-2 font-medium text-white">Protection is OFF. Decisions are logged but not enforced. This affects the simulated tools only.</p>}
      {error && <div className="px-4 pt-3"><ErrorNote message={error} /></div>}
      <main className="grid min-h-0 flex-1 gap-3 p-3 lg:grid-cols-[minmax(0,5fr)_minmax(0,7fr)]">
        <section aria-label="Assistant" className="panel flex min-h-[70vh] flex-col lg:min-h-0">
          <div className="flex items-center justify-between border-b border-slate-200 px-3">
            <Tabs tabs={["Chat", "Inbox"] as const} value={left} onChange={setLeft} />
            <button className="btn" onClick={act(newChat)}>New chat</button>
          </div>
          {left === "Chat" ? <Chat turns={state.chat} onSend={send} /> : <Inbox key={inboxVersion} />}
        </section>
        <section aria-label="Security" className="flex min-h-0 flex-col gap-3">
          <div className="grid shrink-0 grid-cols-2 gap-2 xl:grid-cols-4">
            <Counter label="Intercepted" value={state.counters.intercepted} />
            <Counter label="Threats" value={state.counters.threats} style="text-red-800" />
            <Counter label="Blocked" value={state.counters.blocked} style="text-red-800" />
            <Counter label="Unclear" value={state.counters.rephrase} />
          </div>
          {state.calls[0] && <Verdict call={state.calls[0]} />}
          {state.approval && <ApprovalCard key={state.approval.id} approval={state.approval} onDone={refresh} />}
          <div className="panel min-h-0 flex-1 lg:overflow-y-auto">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 bg-white px-3 lg:sticky lg:top-0">
              <Tabs tabs={["Audit log", "Benchmark"] as const} value={right} onChange={setRight} />
              <div className="flex items-center gap-3 py-1.5">
                {verified && <span role="status" className={`font-medium ${verified.ok ? "text-green-800" : "text-red-800"}`}>{verified.message}</span>}
                <button className="btn" onClick={act(async () => setVerified(await get("/api/audit/verify")))}>Verify log</button>
              </div>
            </div>
            {right === "Audit log" ? <div className="overflow-x-auto"><AuditTable calls={state.calls} /></div> : <Benchmark />}
          </div>
        </section>
      </main>
    </div>
  );
}
