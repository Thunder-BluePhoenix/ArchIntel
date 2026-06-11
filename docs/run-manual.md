Run ArchIntel manually
You need two terminals, both from the project root:


cd /Users/bluephoenix/ml_projs/ArchIntel
Terminal 1 — Backend (FastAPI on :8010)

cd /Users/bluephoenix/ml_projs/ArchIntel
.venv/bin/uvicorn archintel.main:app --port 8010 --app-dir backend
Check it: curl -s localhost:8010/api/v1/healthz

Terminal 2 — Web (Next.js on :3000, proxying to the backend)

cd /Users/bluephoenix/ml_projs/ArchIntel/web
NEXT_PUBLIC_API_URL=http://127.0.0.1:8010 npm run dev
Then open http://localhost:3000.

Notes
Why port 8010 (not the default 8000): you have another process still running on :8000. If you free it, you can drop --port 8010 (and the NEXT_PUBLIC_API_URL, since the web proxy defaults to 127.0.0.1:8000).
NEXT_PUBLIC_API_URL must match the backend port — it tells the Next dev proxy where to send /api/*. It's read at npm run dev start, so set it on the same line.
.env is already configured (LLM_PROVIDER=groq + key, EMBEDDING_PROVIDER=local, BACKEND_PORT=8010) and is gitignored.
Stop a server: Ctrl-C in its terminal (or lsof -ti:8010 | xargs kill / lsof -ti:3000 | xargs kill).
State lives in ./.archintel/ (your indexed repos persist across restarts). rm -rf .archintel for a full reset.
If the web dev server ever throws Cannot find module './…js', it's a stale Next cache — rm -rf web/.next and restart npm run dev.
There's also a one-shot convenience: make backend runs the backend, but it uses port 8000 by default — pass make backend BACKEND_PORT=8010 to match the above.