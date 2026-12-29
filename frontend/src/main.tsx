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
import "./index.css";

const PAGES: Record<string, () => ReactNode> = { "/home": HomePage, "/architecture": ArchitecturePage, "/admin": AdminApp };
const Page = PAGES[location.pathname.replace(/\/$/, "")] ?? App;

createRoot(document.getElementById("root")!).render(<StrictMode><Page /></StrictMode>);
