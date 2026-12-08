import { defineConfig } from "vite"
import react from "@vitejs/plugin-react"
import tailwindcss from "@tailwindcss/vite"

// Two builds from one codebase:
//  site   -> $HALO_SITE_OUT (default ../../halowalk-site, outside the repository) homepage + RECORDED dashboard for
//            static hosting (GitHub Pages); includes videos and 3D models. Kept out of the tree so the repository's
//            secret scanner never sees minified third-party bundles.
//  router -> ../halo/ui_dist  dashboard only, served by the gateway API at /ui; no media, no three.js
export default defineConfig(({ mode }) => ({
  base: "./",
  plugins: [react(), tailwindcss()],
  publicDir: mode === "router" ? false : "public-site",
  build: {
    outDir: mode === "router" ? "../halo/ui_dist" : process.env.HALO_SITE_OUT ?? "../../halowalk-site",
    emptyOutDir: true,
    chunkSizeWarningLimit: 1200,
    sourcemap: false,
  },
  test: { environment: "node" },
}))
