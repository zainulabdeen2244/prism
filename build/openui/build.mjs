// Builds web/vendor/openui/prism-openui.{js,css} (+ font files) from entry.tsx.
// Run once after updating upstream/: `npm install && npm run build`.
import { build } from "esbuild";
import { fileURLToPath } from "node:url";
import { dirname, resolve } from "node:path";
import { copyFileSync, readFileSync, writeFileSync } from "node:fs";

const here = dirname(fileURLToPath(import.meta.url));
const out = resolve(here, "../../web/vendor/openui");

const result = await build({
  entryPoints: { "prism-openui": resolve(here, "entry.tsx") },
  outdir: out,
  bundle: true,
  format: "iife",
  platform: "browser",
  target: ["es2020"],
  minify: true,
  jsx: "automatic",
  legalComments: "linked",
  metafile: true,
  loader: { ".woff2": "file", ".woff": "file", ".ttf": "file", ".svg": "dataurl", ".png": "dataurl" },
  assetNames: "assets/[name]-[hash]",
  alias: { "@": resolve(here, "upstream/src") },
  define: {
    "process.env.NEXT_PUBLIC_BASE_PATH": '""',
    "process.env.NODE_ENV": '"production"',
  },
  logLevel: "info",
});

// The theme tokens are declared on :root, so their var() fallbacks resolve there. Declare them
// on .openui-block too, where PRISM sets the --openui-* colours of its own theme.
const cssFile = resolve(out, "prism-openui.css");
const css = readFileSync(cssFile, "utf8")
  .replace(":root,[data-theme=light]{", ":root,[data-theme=light],.openui-block,.iui-layer{")
  .replace("[data-theme=dark]{", "[data-theme=dark],[data-theme=dark] .openui-block,[data-theme=dark] .iui-layer{");
writeFileSync(cssFile, css);
copyFileSync(resolve(here, "node_modules/maplibre-gl/dist/maplibre-gl-worker.mjs"), resolve(out, "maplibre-gl-worker.mjs"));

const sizes = Object.entries(result.metafile.outputs)
  .filter(([f]) => /\.(js|css)$/.test(f))
  .map(([f, o]) => `${f.split("/").pop()}: ${(o.bytes / 1024).toFixed(0)} KB`);
console.log(sizes.join("\n"));
