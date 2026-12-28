import path from "node:path";
import type { NextConfig } from "next";

// The monorepo root holds /content (shared with the API's RAG index).
const repoRoot = path.join(__dirname, "../..");

// CodeX Central: the owner's private panel, a separate app mounted inside the portal. It checks the portal session itself.
const CENTRAL = process.env.CENTRAL_URL ?? "https://codex-central.vercel.app";

const nextConfig: NextConfig = {
  cacheComponents: true,
  partialPrefetching: true,
  output: "standalone",
  outputFileTracingRoot: repoRoot,
  poweredByHeader: false,
  images: {
    formats: ["image/avif", "image/webp"],
    qualities: [70, 85],
  },
  turbopack: {
    root: repoRoot,
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
  async redirects() {
    // Leads are worked only in Central, as "Prospectos".
    return [{ source: "/portal/leads", destination: "/portal/central/panel/prospectos", permanent: false }];
  },
  async rewrites() {
    return {
      beforeFiles: [
        { source: "/portal/central", destination: `${CENTRAL}/portal/central` },
        { source: "/portal/central/:path*", destination: `${CENTRAL}/portal/central/:path*` },
        { source: "/api/central/evento", destination: `${CENTRAL}/portal/central/api/evento` },
      ],
      afterFiles: [],
      fallback: [],
    };
  },
  async headers() {
    return [
      {
        source: "/:path*",
        headers: [
          { key: "X-Content-Type-Options", value: "nosniff" },
          { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
          { key: "X-Frame-Options", value: "SAMEORIGIN" },
          { key: "Permissions-Policy", value: "camera=(), microphone=(), geolocation=()" },
        ],
      },
    ];
  },
};

export default nextConfig;
