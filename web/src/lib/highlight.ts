// Lazy shiki highlighter (docs/25 §2). A single highlighter instance is created on first
// use and reused; grammars are limited to the languages ArchIntel chunks.

import type { Highlighter } from "shiki";

const LANGS = ["python", "typescript", "javascript", "tsx", "jsx", "markdown"] as const;
const THEME = "github-dark";

let highlighterPromise: Promise<Highlighter> | null = null;

function getHighlighter(): Promise<Highlighter> {
  if (!highlighterPromise) {
    highlighterPromise = import("shiki").then((shiki) =>
      shiki.createHighlighter({ themes: [THEME], langs: [...LANGS] }),
    );
  }
  return highlighterPromise;
}

function normalizeLang(language: string): string {
  return (LANGS as readonly string[]).includes(language) ? language : "text";
}

/** Highlight code to themed HTML. Falls back to a plain <pre> on any error. */
export async function highlightCode(code: string, language: string): Promise<string> {
  try {
    const hl = await getHighlighter();
    return hl.codeToHtml(code, { lang: normalizeLang(language), theme: THEME });
  } catch {
    const escaped = code
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;");
    return `<pre class="shiki"><code>${escaped}</code></pre>`;
  }
}
