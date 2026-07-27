import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";
import { resolve } from "node:path";

const host = process.env.TAURI_DEV_HOST || "127.0.0.1";
const port = Number(process.env.TAURI_DEV_PORT || "1420");
const backendTarget = process.env.FLUXIO_WEB_BACKEND_URL || "http://127.0.0.1:47880";
const repoRoot = process.cwd();
const webRoot = resolve(repoRoot, "web");
const webSrc = resolve(webRoot, "src");

function manualChunks(id) {
  const normalizedId = id.replaceAll("\\", "/");

  // Both shells are lazy entries. Keep their stable support modules in
  // separately cacheable chunks without changing when either shell renders.
  if (
    normalizedId.endsWith("/desktop-ui/fixtures.js") ||
    normalizedId.endsWith("/desktop-ui/missionControlModel.js")
  ) {
    return "fluxio-legacy-models";
  }
  if (
    normalizedId.endsWith("/web/src/fluxio/RuntimeOperationsPanel.jsx") ||
    normalizedId.endsWith("/web/src/fluxio/HarnessesSurface.jsx") ||
    normalizedId.endsWith("/web/src/fluxio/NeyviaUpdatePanel.jsx")
  ) {
    return "fluxio-reference-operations";
  }
  if (!normalizedId.includes("node_modules")) {
    return undefined;
  }
  if (
    normalizedId.includes("node_modules/react") ||
    normalizedId.includes("node_modules/scheduler")
  ) {
    return "vendor-react";
  }
  if (normalizedId.includes("node_modules/react-dom")) {
    return "vendor-react-dom";
  }
  if (normalizedId.includes("node_modules/@tauri-apps")) {
    return "vendor-tauri";
  }
  if (
    normalizedId.includes("node_modules/lucide-react") ||
    normalizedId.includes("node_modules/@phosphor-icons")
  ) {
    return "vendor-icons";
  }
  if (
    normalizedId.includes("node_modules/effect") ||
    normalizedId.includes("node_modules/class-variance-authority") ||
    normalizedId.includes("node_modules/tailwind-merge")
  ) {
    return "vendor-utils";
  }
  return "vendor";
}

export default defineConfig(({ command }) => ({
  // Packaged Tauri builds need relative asset URLs instead of /assets/... .
  base: command === "serve" ? "/" : "./",
  plugins: [react(), tailwindcss()],
  root: webRoot,
  resolve: {
    alias: {
      "~": webSrc,
    },
  },
  server: {
    host,
    port,
    strictPort: true,
    fs: {
      allow: [repoRoot],
    },
    hmr: {
      protocol: "ws",
      host,
      port,
    },
    proxy: {
      "/api": backendTarget,
      "/health": backendTarget,
    },
  },
  preview: {
    host,
    port,
    strictPort: true,
  },
  build: {
    outDir: resolve(webRoot, "dist"),
    emptyOutDir: true,
    // Makes the release performance gate account for entry imports precisely.
    manifest: true,
    rollupOptions: {
      output: {
        manualChunks,
      },
    },
  },
}));
