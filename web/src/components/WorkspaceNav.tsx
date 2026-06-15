"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

// Tabs across the repo workspace (chat ↔ gaps). Phase 4 adds a Graph tab.
export function WorkspaceNav({ repoId }: { repoId: string }) {
  const pathname = usePathname();
  const base = `/repo/${repoId}`;
  const tabs = [
    { href: base, label: "Chat" },
    { href: `${base}/health`, label: "Health" },
    { href: `${base}/graph`, label: "Graph" },
    { href: `${base}/gaps`, label: "Gaps" },
    { href: `${base}/history`, label: "History" },
    { href: `${base}/settings`, label: "Settings" },
  ];
  return (
    <nav className="flex items-center gap-1 border-b border-neutral-800 px-6 py-2 text-sm">
      <Link
        href="/"
        className="mr-2 rounded-md px-2 py-1 text-neutral-400 hover:bg-neutral-800 hover:text-neutral-200"
        title="Back to home"
      >
        ← Home
      </Link>
      <span className="mr-3 font-mono text-xs text-neutral-500">{repoId}</span>
      {tabs.map((t) => {
        const active = pathname === t.href;
        return (
          <Link
            key={t.href}
            href={t.href}
            className={
              active
                ? "rounded-md bg-neutral-800 px-3 py-1 text-neutral-100"
                : "rounded-md px-3 py-1 text-neutral-400 hover:text-neutral-200"
            }
          >
            {t.label}
          </Link>
        );
      })}
    </nav>
  );
}
