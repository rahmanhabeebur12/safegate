import { ArrowRight, ShieldCheck } from "@phosphor-icons/react";
import { DecisionBadge } from "./components/shared";
import { SiteNav } from "./components/SiteNav";

const CARDS = [
  { decision: "ALLOW", text: "You asked for it and it breaks no rule. It runs straight away." },
  { decision: "ASK", text: "It needs your decision. You see the exact action, and it runs only if you approve." },
  { decision: "BLOCK", text: "It breaks a rule, so it does not run. Only an admin can release it, and some actions never can be." },
] as const;

export function HomePage() {
  return (
    <div className="flex min-h-full flex-col">
      <header className="flex justify-end px-6 py-3"><SiteNav /></header>
      <main className="mx-auto flex w-full max-w-5xl flex-1 flex-col items-center justify-center gap-10 px-6 pb-16">
        <div className="text-center">
          <h1 className="flex items-center justify-center gap-3 text-5xl font-semibold"><ShieldCheck aria-hidden weight="fill" className="size-14" />SafeGate</h1>
          <p className="mt-5 text-2xl text-soft">Your AI can act. We check every action first.</p>
        </div>
        <ul className="grid w-full gap-4 md:grid-cols-3">
          {CARDS.map((c) => <li key={c.decision} className="panel p-5"><DecisionBadge decision={c.decision} /><p className="mt-3 text-soft">{c.text}</p></li>)}
        </ul>
        <a href="/" className="btn-primary min-h-12 px-6 text-lg">Launch demo<ArrowRight aria-hidden weight="bold" /></a>
      </main>
    </div>
  );
}
