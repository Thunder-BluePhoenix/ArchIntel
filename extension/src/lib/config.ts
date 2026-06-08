// Backend origin the extension calls directly (CORS is allow-all in dev; docs/14 §14.7).
// Configurable via chrome.storage so a user can point at a remote backend.

export const DEFAULT_BACKEND_URL = "http://127.0.0.1:8000";

export async function getBackendUrl(): Promise<string> {
  try {
    const { backendUrl } = await chrome.storage.local.get("backendUrl");
    return (backendUrl as string) || DEFAULT_BACKEND_URL;
  } catch {
    return DEFAULT_BACKEND_URL;
  }
}

export async function setBackendUrl(url: string): Promise<void> {
  await chrome.storage.local.set({ backendUrl: url });
}

export async function apiBase(): Promise<string> {
  return `${await getBackendUrl()}/api/v1`;
}
