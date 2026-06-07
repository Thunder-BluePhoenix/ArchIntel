/** @type {import('next').NextConfig} */
// Default to 127.0.0.1 (not "localhost") so the dev proxy doesn't resolve to ::1 (IPv6)
// while the backend listens on IPv4. NOTE: Next snapshots rewrites at BUILD time, so set
// NEXT_PUBLIC_API_URL before `next build` for production (docs/23 §23.4b).
const API_TARGET = process.env.NEXT_PUBLIC_API_URL ?? "http://127.0.0.1:8000";

const nextConfig = {
  reactStrictMode: true,
  // Proxy /api/* to the FastAPI backend so the browser talks same-origin in dev.
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${API_TARGET}/api/:path*` }];
  },
};

export default nextConfig;
