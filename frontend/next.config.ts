import type { NextConfig } from "next";

const backend = process.env.BACKEND_URL ?? "http://127.0.0.1:8000";

const nextConfig: NextConfig = {
  // The browser only talks to this app, which passes /api calls on to the backend.
  rewrites: () => [
    { source: "/api/health", destination: `${backend}/health` },
    { source: "/api/operations/:path*", destination: `${backend}/operations/:path*` },
    { source: "/api/ndrs/:path*", destination: `${backend}/ndrs/:path*` },
    { source: "/api/cases/:path*", destination: `${backend}/cases/:path*` },
    { source: "/api/conversations", destination: `${backend}/conversations` },
    { source: "/api/chat/:path*", destination: `${backend}/chat/:path*` },
  ],
  experimental: {
    agentFeedback: true,
  },
  cacheComponents: true,
  partialPrefetching: true,
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
};

export default nextConfig;
