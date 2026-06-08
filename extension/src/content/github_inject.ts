// Content script (docs/15 §F4): detect the repo on the current github.com page and publish
// it to chrome.storage so the side panel/popup can react. GitHub is a SPA (pushState nav),
// so we re-detect when the URL changes.

import { detectRepo } from "@/lib/repo";

function publish(): void {
  const repo = detectRepo(location.href);
  chrome.storage.local.set({ currentRepo: repo, currentUrl: location.href }).catch(() => {});
}

publish();

let last = location.href;
setInterval(() => {
  if (location.href !== last) {
    last = location.href;
    publish();
  }
}, 1000);
