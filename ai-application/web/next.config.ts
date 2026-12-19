import type { NextConfig } from "next";

// Where the FastAPI backend runs (Team 2 API). Default = local dev.
const API_URL = process.env.WRITEOPS_API_URL ?? "http://localhost:8000";

const nextConfig: NextConfig = {
  // Step 15 (Docker / Kubernetes): `next build` also writes .next/standalone, a small server.js
  // with only the files it needs -> small image. NOTE: this file is read at BUILD time, so
  // WRITEOPS_API_URL below is fixed in the image (Docker build arg, default http://writeops-api:8000).
  output: "standalone",
  cacheComponents: true,
  // No gzip from Next.js: gzip HOLDS BACK the live stream (SSE) until the buffer is full,
  // so the draft would not appear word by word. Measured: with gzip, 0 events in 16 s.
  // In production the reverse proxy in front (Team 4) compresses normal pages.
  compress: false,
  // the Next.js dev badge sits bottom-right, away from the sidebar's user box (dev only)
  devIndicators: { position: "bottom-right" },
  partialPrefetching: true,
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
  // The browser calls /api/... on the SAME address as the web app (localhost:3001);
  // Next.js forwards it to FastAPI. Same address = the login cookies just work,
  // and the live stream (EventSource) can use them too. No CORS problems.
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${API_URL}/api/:path*` }];
  },
};

export default nextConfig;
