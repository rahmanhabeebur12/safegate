const PAGES = [["Home", "/home"], ["App", "/"], ["Architecture", "/architecture"], ["Admin", "/admin"]] as const;

/** The small links between the pages. The current page is marked, not linked. */
export function SiteNav() {
  const here = location.pathname.replace(/(.)\/$/, "$1");
  return (
    <nav aria-label="Pages" className="flex flex-wrap items-center gap-x-4">
      {PAGES.map(([name, path]) => path === here
        ? <span key={path} aria-current="page" className="inline-flex min-h-8 items-center text-sm font-semibold text-fg">{name}</span>
        : <a key={path} href={path} className="inline-flex min-h-8 items-center text-sm text-dim underline-offset-4 transition-colors duration-200 hover:text-fg hover:underline">{name}</a>)}
    </nav>
  );
}
