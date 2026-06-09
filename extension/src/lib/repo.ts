// Detect the GitHub repo (owner/name + ref + PR flag) from a github.com URL.

import type { RepoRef } from "@/lib/types";

// Paths under github.com that are NOT repos.
const RESERVED = new Set([
  "", "features", "marketplace", "explore", "topics", "trending", "collections",
  "events", "sponsors", "settings", "notifications", "pulls", "issues", "codespaces",
  "new", "login", "join", "about", "pricing", "team", "enterprise", "apps", "orgs",
]);

export function detectRepo(rawUrl: string): RepoRef | null {
  let u: URL;
  try {
    u = new URL(rawUrl);
  } catch {
    return null;
  }
  if (u.hostname !== "github.com") return null;

  const parts = u.pathname.split("/").filter(Boolean);
  if (parts.length < 2) return null;
  const [owner, name, kind, ...rest] = parts;
  if (RESERVED.has(owner) || !name) return null;

  // ref from /tree/<branch>/... or /blob/<branch>/... ; PR from /pull/<n>
  let ref: string | null = null;
  let isPr = false;
  let prUrl: string | null = null;
  if ((kind === "tree" || kind === "blob") && rest.length > 0) {
    ref = rest[0];
  } else if (kind === "pull" && rest.length > 0) {
    isPr = true;
    prUrl = `https://github.com/${owner}/${name}/pull/${rest[0]}`;
  }
  const cleanName = name.replace(/\.git$/, "");
  return {
    owner,
    name: cleanName,
    ref,
    isPr,
    prUrl,
    url: `https://github.com/${owner}/${cleanName}`,
  };
}
