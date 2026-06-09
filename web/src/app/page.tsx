import { IndexedRepoList } from "@/components/IndexedRepoList";
import { RepoUrlForm } from "@/components/RepoUrlForm";

export default function LandingPage() {
  return (
    <main className="mx-auto flex min-h-screen max-w-2xl flex-col items-center justify-center gap-8 px-6 py-12">
      <div className="text-center">
        <h1 className="text-4xl font-semibold tracking-tight">ArchIntel</h1>
        <p className="mt-3 text-neutral-400">
          Chat with any GitHub repository — AST-aware, citation-grounded.
        </p>
      </div>
      <RepoUrlForm />
      <p className="text-xs text-neutral-600">
        Paste a public repo URL (or a local path) to index it, then ask questions about how it
        works. Index several and chat across them.
      </p>
      <IndexedRepoList />
    </main>
  );
}
