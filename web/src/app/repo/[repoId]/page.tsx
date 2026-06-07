"use client";

import Link from "next/link";
import { use } from "react";

import { ChatView } from "@/components/chat/ChatView";
import { IndexProgress } from "@/components/IndexProgress";
import { useRepoStatus } from "@/lib/hooks";

export default function RepoWorkspace({
  params,
}: {
  params: Promise<{ repoId: string }>;
}) {
  const { repoId } = use(params);
  const { data: status, isLoading, error } = useRepoStatus(repoId);

  if (isLoading || !status) {
    return <Centered>Loading repository status…</Centered>;
  }

  if (status.state === "failed") {
    return (
      <Centered>
        <div className="text-center">
          <p className="text-red-400">Indexing failed.</p>
          {status.error && <p className="mt-2 text-sm text-neutral-500">{status.error}</p>}
          <HomeLink />
        </div>
      </Centered>
    );
  }

  if (status.state !== "ready") {
    return <IndexProgress status={status} />;
  }

  return <ChatView repoId={repoId} repoLabel={repoId} />;
}

function Centered({ children }: { children: React.ReactNode }) {
  return (
    <main className="flex min-h-screen items-center justify-center px-6 text-neutral-400">
      {children}
    </main>
  );
}

function HomeLink() {
  return (
    <Link href="/" className="mt-4 inline-block text-sm text-neutral-400 underline">
      ← Index another repo
    </Link>
  );
}
