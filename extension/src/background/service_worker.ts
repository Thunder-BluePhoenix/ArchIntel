// MV3 background service worker (docs/15 §15.5a). Stateless: durable state lives in
// chrome.storage / IndexedDB, so eviction + respawn is transparent. It only configures the
// side panel and brokers an "open side panel" request from the popup.

chrome.runtime.onInstalled.addListener(() => {
  // Action click opens the popup (default_popup); the panel is opened explicitly from there.
  chrome.sidePanel?.setPanelBehavior?.({ openPanelOnActionClick: false }).catch(() => {});
});

chrome.runtime.onMessage.addListener((msg, _sender, sendResponse) => {
  if (msg?.type === "openSidePanel" && typeof msg.tabId === "number") {
    chrome.sidePanel
      .open({ tabId: msg.tabId })
      .then(() => sendResponse({ ok: true }))
      .catch((e) => sendResponse({ ok: false, error: String(e) }));
    return true; // keep the channel open for the async response
  }
  return undefined;
});
