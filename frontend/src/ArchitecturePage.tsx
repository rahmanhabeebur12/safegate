import { Briefcase, CheckCircle, Crosshair, Key, ListChecks, LockKey, Question, Robot, Scales, ShieldCheck, User, XCircle, type Icon } from "@phosphor-icons/react";
import { useState } from "react";
import { SiteNav } from "./components/SiteNav";

/** x, y, width and height are in the diagram's own pixels, which the arrows below use too. */
type Part = { name: string; icon: Icon; box: [number, number, number, number]; text: string; safegate?: boolean; style?: string };

const PARTS: Part[] = [
  { name: "User", icon: User, box: [0, 62, 112, 76], text: "You type a request in your own words, such as \"Send the project plan to Priya\"." },
  { name: "Permissions", icon: Key, box: [148, 62, 134, 76], safegate: true, text: "Code turns your words into a fixed list of what is allowed, before the AI reads any email or file." },
  { name: "AI agent", icon: Robot, box: [318, 62, 118, 76], text: "The AI suggests actions, but it cannot run a tool itself." },
  { name: "Origin tracer", icon: Crosshair, box: [490, 62, 138, 76], safegate: true, text: "Code works out whether each recipient, file, amount or link came from you, a company record or untrusted content." },
  { name: "Rules", icon: Scales, box: [664, 62, 104, 76], safegate: true, text: "Fixed rules check the action, and the strictest matching rule decides." },
  { name: "ALLOW", icon: CheckCircle, box: [820, 26, 112, 40], style: "border-ok bg-ok font-bold text-ink", text: "The action runs straight away." },
  { name: "ASK", icon: Question, box: [820, 80, 112, 40], style: "border-warn bg-warn font-bold text-ink", text: "The action waits for you, and if you approve, SafeGate checks it again and runs it once." },
  { name: "BLOCK", icon: XCircle, box: [820, 134, 112, 40], style: "border-danger bg-danger font-bold text-ink", text: "The action does not run, but you can forward it to an admin." },
  { name: "Release check", icon: ShieldCheck, box: [968, 134, 138, 76], safegate: true, text: "SafeGate runs the rules again on an admin release, and refuses it if anything has changed since the block." },
  { name: "Office tools", icon: Briefcase, box: [1160, 26, 120, 184], text: "The simulated email, files and refunds, which only SafeGate can run." },
  { name: "Admin board", icon: LockKey, box: [968, 274, 138, 66], text: "An admin keeps the action blocked or releases it once, and a release goes back through SafeGate." },
  { name: "Audit log", icon: ListChecks, box: [490, 274, 138, 66], safegate: true, text: "Every request, decision and result is saved in a linked log, so later changes to it can be detected." },
];

const ARROWS = [
  "M112 100H146", "M282 100H316", "M436 100H488", "M628 100H662",
  "M768 100H794V46H818", "M768 100H818", "M768 100H794V154H818", // rules to each verdict
  "M932 46H1158", "M932 100H1158",
  "M876 174V307H966", "M1037 274V212", "M1106 172H1158",          // block, admin board, release check, tools
  "M559 232V272",
];
const LABELS: [number, number, string][] = [[1040, 90, "you approve"], [920, 297, "forward"], [1080, 254, "release"], [606, 256, "every step"]];

const STACK: [string, string][] = [
  ["Page", "React, TypeScript, Vite, Tailwind CSS"],
  ["Server", "Python, FastAPI, Pydantic"],
  ["Data", "SQLite, with a hash-linked audit log"],
  ["AI agents", "Gemini, Ollama (local), or scripted (not AI)"],
  ["Outside agents", "MCP (Model Context Protocol)"],
  ["Tests", "pytest"],
];

export function ArchitecturePage() {
  const [selected, setSelected] = useState("");
  const part = PARTS.find((p) => p.name === selected);
  return (
    <div className="min-h-full">
      <header className="mx-auto flex max-w-[1316px] flex-wrap items-center justify-between gap-x-6 px-4 py-3">
        <span className="flex items-center gap-2 text-2xl font-semibold"><ShieldCheck aria-hidden weight="fill" className="size-8" />SafeGate</span>
        <SiteNav />
      </header>
      <main className="mx-auto max-w-[1316px] space-y-5 px-4 pb-6">
        <div>
          <h1 className="text-2xl font-semibold">How SafeGate works</h1>
          <p className="text-soft">The AI only suggests actions. The parts with a bright edge are SafeGate: plain code, not AI.</p>
        </div>
        <div className="relative">
          <div className="-mx-2 overflow-x-auto px-2 pb-2">
            <div className="relative h-[342px] w-[1280px]">
              <svg aria-hidden viewBox="0 0 1280 342" className="absolute inset-0 size-full text-dim">
                <defs><marker id="tip" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="8" markerHeight="8" markerUnits="userSpaceOnUse" orient="auto"><path d="M0 0L8 4L0 8Z" fill="currentColor" /></marker></defs>
                <rect x="462" y="1" width="664" height="231" rx="10" className="fill-card/60 stroke-control" strokeDasharray="6 5" />
                <text x="478" y="24" className="fill-soft text-sm font-semibold">SafeGate checks every action</text>
                {ARROWS.map((d) => <path key={d} d={d} fill="none" stroke="currentColor" strokeWidth="2" markerEnd="url(#tip)" />)}
                {LABELS.map(([x, y, text]) => <text key={text} x={x} y={y} textAnchor="middle" className="fill-soft text-sm">{text}</text>)}
              </svg>
              {PARTS.map(({ name, icon: PartIcon, box: [left, top, width, height], safegate, style }) => (
                <button key={name} aria-pressed={name === selected} onClick={() => setSelected(name)} style={{ left, top, width, height }}
                  className={`absolute flex items-center justify-center whitespace-nowrap rounded-lg transition-colors duration-200 ${style ? `gap-1 border ${style}` : `flex-col gap-1 border bg-card font-medium hover:bg-muted ${safegate ? "border-soft" : "border-line"}`} ${name === selected ? "outline-2 outline-offset-2 outline-fg" : ""}`}>
                  <PartIcon aria-hidden weight={style ? "bold" : "regular"} className={style ? "" : "size-6"} />{name}</button>
              ))}
            </div>
          </div>
          <div role="status" className="panel mt-3 p-4 xl:absolute xl:left-0 xl:top-[186px] xl:mt-0 xl:h-[154px] xl:w-[436px]">
            {part ? <><h2 className="font-semibold">{part.name}</h2><p className="mt-1 text-soft">{part.text}</p></> : <p className="text-soft">Click any part to see what it does.</p>}
          </div>
        </div>
        <section>
          <h2 className="text-lg font-semibold">Technology</h2>
          <dl className="mt-1 grid gap-x-8 sm:grid-cols-2 lg:grid-cols-3">
            {STACK.map(([name, items]) => <div key={name} className="border-t border-line py-2"><dt className="label">{name}</dt><dd>{items}</dd></div>)}
          </dl>
        </section>
      </main>
    </div>
  );
}
