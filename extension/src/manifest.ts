import { defineManifest } from "@crxjs/vite-plugin";

// MV3 manifest (docs/15, Phase 5). Side panel chat bound to github.com; content script
// detects the current repo; the background worker brokers API calls to the backend.
// The backend origin is allowed via host_permissions (CORS is allow-all in dev, docs/14 §14.7).
export default defineManifest({
  manifest_version: 3,
  name: "ArchIntel — Chat with this repo",
  version: "0.0.0",
  description: "Chat with the GitHub repository you're viewing — AST-aware, citation-grounded.",
  action: { default_title: "ArchIntel", default_popup: "src/popup/index.html" },
  background: { service_worker: "src/background/service_worker.ts", type: "module" },
  side_panel: { default_path: "src/sidepanel/index.html" },
  permissions: ["sidePanel", "storage", "tabs"],
  host_permissions: [
    "https://github.com/*",
    "http://localhost/*",
    "http://127.0.0.1/*",
  ],
  content_scripts: [
    {
      matches: ["https://github.com/*"],
      js: ["src/content/github_inject.ts"],
      run_at: "document_idle",
    },
  ],
});
