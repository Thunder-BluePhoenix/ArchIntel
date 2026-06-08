// IndexedDB cache for offline/degraded mode (docs/15 §15.2). Stores the last N chat
// answers and the last repo status per repo so the panel shows *something* when the
// backend is unreachable, clearly marked stale rather than blank.

import type { Citation, RepoStatus } from "@/lib/types";

const DB_NAME = "archintel-ext";
const VERSION = 1;
const ANSWERS = "chat_answers";
const STATUS = "repo_status";
const MAX_ANSWERS_PER_REPO = 20;

export interface CachedAnswer {
  id: string; // `${repoId}:${seq}`
  repoId: string;
  question: string;
  answer: string;
  citations: Citation[];
  fetchedAt: number;
}

export interface CachedStatus {
  repoId: string;
  status: RepoStatus;
  fetchedAt: number;
}

function open(): Promise<IDBDatabase> {
  return new Promise((resolve, reject) => {
    const req = indexedDB.open(DB_NAME, VERSION);
    req.onupgradeneeded = () => {
      const db = req.result;
      if (!db.objectStoreNames.contains(ANSWERS)) {
        const s = db.createObjectStore(ANSWERS, { keyPath: "id" });
        s.createIndex("repoId", "repoId");
      }
      if (!db.objectStoreNames.contains(STATUS)) {
        db.createObjectStore(STATUS, { keyPath: "repoId" });
      }
    };
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => reject(req.error);
  });
}

function tx<T>(store: string, mode: IDBTransactionMode, fn: (s: IDBObjectStore) => IDBRequest): Promise<T> {
  return open().then(
    (db) =>
      new Promise<T>((resolve, reject) => {
        const t = db.transaction(store, mode);
        const req = fn(t.objectStore(store));
        req.onsuccess = () => resolve(req.result as T);
        req.onerror = () => reject(req.error);
      }),
  );
}

export async function putStatus(repoId: string, status: RepoStatus): Promise<void> {
  await tx(STATUS, "readwrite", (s) =>
    s.put({ repoId, status, fetchedAt: Date.now() } satisfies CachedStatus),
  );
}

export async function getStatus(repoId: string): Promise<CachedStatus | null> {
  return (await tx<CachedStatus | undefined>(STATUS, "readonly", (s) => s.get(repoId))) ?? null;
}

export async function putAnswer(a: Omit<CachedAnswer, "id" | "fetchedAt">): Promise<void> {
  const id = `${a.repoId}:${Date.now()}`;
  await tx(ANSWERS, "readwrite", (s) => s.put({ ...a, id, fetchedAt: Date.now() }));
  await trim(a.repoId);
}

export async function getAnswers(repoId: string): Promise<CachedAnswer[]> {
  const all = await tx<CachedAnswer[]>(ANSWERS, "readonly", (s) =>
    s.index("repoId").getAll(repoId),
  );
  return (all ?? []).sort((a, b) => a.fetchedAt - b.fetchedAt);
}

async function trim(repoId: string): Promise<void> {
  const all = await getAnswers(repoId);
  if (all.length <= MAX_ANSWERS_PER_REPO) return;
  const drop = all.slice(0, all.length - MAX_ANSWERS_PER_REPO);
  await Promise.all(drop.map((a) => tx(ANSWERS, "readwrite", (s) => s.delete(a.id))));
}
