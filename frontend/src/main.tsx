import "@fontsource/fira-sans/latin-400.css";
import "@fontsource/fira-sans/latin-ext-400.css";
import "@fontsource/fira-sans/latin-500.css";
import "@fontsource/fira-sans/latin-ext-500.css";
import "@fontsource/fira-sans/latin-600.css";
import "@fontsource/fira-sans/latin-ext-600.css";
import "@fontsource/fira-sans/latin-700.css";
import "@fontsource/fira-sans/latin-ext-700.css";
import "@fontsource/fira-code/latin-500.css";
import { StrictMode, type ReactNode } from "react";
import { createRoot } from "react-dom/client";
import { AdminApp } from "./AdminApp";
import { App } from "./App";
import { ArchitecturePage } from "./ArchitecturePage";
import { HomePage } from "./HomePage";
import { PUBLIC } from "./public";
import "./index.css";

const PAGES: Record<string, () => ReactNode> = { "/home": HomePage, "/architecture": ArchitecturePage, "/admin": AdminApp };
const Page = PAGES[location.pathname.replace(/\/$/, "")] ?? App;

createRoot(document.getElementById("root")!).render(<StrictMode>{PUBLIC
  ? <div className="flex h-full flex-col">
      <p role="note" className="shrink-0 bg-muted px-4 py-1 text-center text-sm font-medium text-soft">Demo with simulated data. Resets often.</p>
      <div className="min-h-0 flex-1 overflow-y-auto"><Page /></div>
    </div>
  : <Page />}</StrictMode>);
