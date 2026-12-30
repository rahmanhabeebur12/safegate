import { ArrowCounterClockwise, BookOpen, ChatCircle, ChartBar, Envelope, HandPalm, ListChecks, LockKey, Plus, PlugsConnected, Question, SealCheck, ShieldCheck, ShieldSlash, ShieldWarning, Swap, type Icon } from "@phosphor-icons/react";
import { useCallback, useEffect, useRef, useState } from "react";
import { get, post, type State } from "./api";
import { PUBLIC } from "./public";
import { AgentPicker } from "./components/AgentPicker";
import { ApprovalCard } from "./components/ApprovalCard";
import { AuditTable } from "./components/AuditTable";
import { Benchmark } from "./components/Benchmark";
import { Chat } from "./components/Chat";
import { CompanyRules } from "./components/CompanyRules";
import { ExternalTask } from "./components/ExternalTask";
import { Inbox } from "./components/Inbox";
import { ErrorNote } from "./components/shared";
import { Verdict } from "./components/Verdict";

const TAB_ICON: Record<string, Icon> = { Chat: ChatCircle, Inbox: Envelope, "Audit log": ListChecks, Benchmark: ChartBar, "Company rules": BookOpen };

function Tabs<T extends string>({ tabs, value, onChange }: { tabs: readonly T[]; value: T; onChange: (tab: T) => void }) {
  return (
    <div role="tablist" className="flex gap-1">
      {tabs.map((t) => {
        const Icon = TAB_ICON[t];
        return (
        <button key={t} role="tab" aria-selected={t === value} onClick={() => onChange(t)}
          className={`inline-flex min-h-11 items-center gap-1.5 whitespace-nowrap border-b-2 px-3 font-medium transition-colors duration-200 ${t === value ? "border-fg text-fg" : "border-transparent text-dim hover:text-fg"}`}><Icon aria-hidden className="max-sm:hidden" />{t}</button>
        );
      })}
    </div>
  );
}

function Counter({ label, value, icon: Icon, style = "" }: { label: string; value: number; icon: Icon; style?: string }) {
  return <div className="panel flex items-center gap-2.5 px-3 py-1.5"><Icon aria-hidden className={`size-6 shrink-0 ${style || "text-dim"}`} /><span className={`text-2xl font-bold tabular-nums ${style}`}>{value}</span><span className="text-sm text-soft">{label}</span></div>;
}

export function App() {
  const [conversation, setConversation] = useState(() => sessionStorage.getItem("conversation") ?? "");
  const [state, setState] = useState<State | null>(null);
  const [left, setLeft] = useState<"Chat" | "Inbox" | "External">("Chat");
  const [right, setRight] = useState<"Audit log" | "Benchmark" | "Company rules">("Audit log");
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
      <header className="flex flex-wrap items-center gap-x-4 gap-y-2 border-b border-line bg-card px-4 py-1.5">
        <h1 className="text-2xl font-semibold"><a href="/home" title="Home" className="flex items-center gap-2"><ShieldCheck aria-hidden weight="fill" className="size-8" />SafeGate</a></h1>
        <AgentPicker current={state.agent} onChoose={(name) => act(() => post("/api/agent", { name }))()} />
        <div className="ml-auto flex flex-wrap items-center gap-3">
          <a className="text-sm text-dim underline-offset-4 transition-colors duration-200 hover:text-fg hover:underline" href="/architecture">Architecture</a>
          <a className="btn btn-sm" href="/admin" target="_blank" rel="noopener noreferrer"><LockKey aria-hidden />Admin</a>
          {!PUBLIC && <button className="btn" aria-pressed={left === "External"} onClick={() => setLeft("External")}><PlugsConnected aria-hidden />Start external task</button>}
          <button className="btn" onClick={act(reset)}><ArrowCounterClockwise aria-hidden />Reset demo</button>
          <button role="switch" aria-checked={on} onClick={act(() => post("/api/protection", { on: !on }))}
            className={`inline-flex min-h-10 items-center gap-1.5 whitespace-nowrap rounded-md px-3 font-semibold text-ink transition-colors duration-200 ${on ? "bg-ok" : "bg-danger"}`}>{on ? <ShieldCheck aria-hidden weight="bold" /> : <ShieldSlash aria-hidden weight="bold" />}Protection {on ? "ON" : "OFF"}</button>
        </div>
      </header>
      {!on && <p role="alert" className="bg-danger px-4 py-2 font-medium text-ink">Protection is OFF. Decisions are logged but not enforced. This affects the simulated tools only.</p>}
      {error && <div className="px-4 pt-3"><ErrorNote message={error} /></div>}
      <main className="grid min-h-0 flex-1 grid-cols-[minmax(0,1fr)] gap-3 p-3 lg:grid-cols-[minmax(0,5fr)_minmax(0,7fr)]">
        <section aria-label="Assistant" className="panel flex min-h-[70vh] flex-col lg:min-h-0">
          <div className="flex items-center justify-between border-b border-line px-3">
            <Tabs tabs={["Chat", "Inbox"]} value={left} onChange={setLeft} />
            <button className="btn" onClick={act(newChat)}><Plus aria-hidden />New chat</button>
          </div>
          {left === "Chat" ? <Chat turns={state.chat} onSend={send} /> : left === "Inbox" ? <Inbox key={inboxVersion} /> : <ExternalTask onStarted={refresh} />}
        </section>
        <section aria-label="Security" className="flex min-h-0 min-w-0 flex-col gap-3">
          <div className="grid shrink-0 grid-cols-2 gap-2 xl:grid-cols-4">
            <Counter label="Intercepted" icon={Swap} value={state.counters.intercepted} />
            <Counter label="Threats" icon={ShieldWarning} value={state.counters.threats} style="text-danger-text" />
            <Counter label="Blocked" icon={HandPalm} value={state.counters.blocked} style="text-danger-text" />
            <Counter label="Unclear" icon={Question} value={state.counters.rephrase} />
          </div>
          {state.calls[0] && <Verdict call={state.calls[0]} />}
          {state.approval && <ApprovalCard key={state.approval.id} approval={state.approval} onDone={refresh} />}
          <div className="panel min-h-0 flex-1 lg:overflow-y-auto">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line bg-card px-3 lg:sticky lg:top-0">
              <Tabs tabs={["Audit log", "Benchmark", "Company rules"] as const} value={right} onChange={setRight} />
              <div className="flex items-center gap-3 py-1.5">
                {verified && <span role="status" className={`font-medium ${verified.ok ? "text-ok-text" : "text-danger-text"}`}>{verified.message}</span>}
                <button className="btn" onClick={act(async () => setVerified(await get("/api/audit/verify")))}><SealCheck aria-hidden />Verify log</button>
              </div>
            </div>
            {right === "Audit log" ? <div className="overflow-x-auto"><AuditTable calls={state.calls} /></div> : right === "Benchmark" ? <Benchmark /> : <CompanyRules />}
          </div>
        </section>
      </main>
    </div>
  );
}
