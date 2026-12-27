import type { NextConfig } from "next";

const backend = "http://127.0.0.1:8000"; // for `npm run dev`

// `npm run build:static` writes plain files to out/ for Firebase Hosting, which runs no server.
// There the browser calls NEXT_PUBLIC_BACKEND_URL itself, and firebase.json sets the headers.
const isStatic = process.env.STATIC_SITE === "1";

// The browser only talks to this app, which passes /api calls on to the backend.
const rewrites = () => [
  { source: "/api/health", destination: `${backend}/health` },
  { source: "/api/operations/:path*", destination: `${backend}/operations/:path*` },
  { source: "/api/ndrs/:path*", destination: `${backend}/ndrs/:path*` },
  { source: "/api/cases/:path*", destination: `${backend}/cases/:path*` },
  { source: "/api/brands", destination: `${backend}/brands` },
  { source: "/api/conversations", destination: `${backend}/conversations` },
  { source: "/api/chat/:path*", destination: `${backend}/chat/:path*` },
];

const headers = () => [
  {
    source: "/:path*",
    headers: [
      { key: "X-Frame-Options", value: "DENY" },
      { key: "X-Content-Type-Options", value: "nosniff" },
      { key: "Referrer-Policy", value: "no-referrer" },
      { key: "X-Robots-Tag", value: "noindex, nofollow" },
    ],
  },
];

const nextConfig: NextConfig = {
  ...(isStatic ? { output: "export" as const } : { rewrites, headers }),
  experimental: {
    agentFeedback: true,
  },
  cacheComponents: !isStatic,
  partialPrefetching: !isStatic,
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
