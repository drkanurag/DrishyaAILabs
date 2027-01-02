# Frontend Asset Provenance & Licenses

All runtime assets served from `frontend/public/` are locally hosted. No external CDN, Spline cloud URL, or hosted Lottie URL is fetched at runtime.

## Procedural 3D Schematic Assets (`/twin`)

- **Source:** Original in-repo Three.js procedural geometry (`frontend/src/components/twin/TwinCanvas.tsx`).
- **Asset families:** `pump`, `compressor`, `vessel`, `exchanger`, `valve`, `well`, `generic`.
- **Provenance:** Original generic schematic silhouettes authored in TypeScript. Not CAD, not as-built physical models, and not derived from the licensed IM009B workbook or any site layout.
- **Spline MCP:** Not used for remote publishing or external asset generation in this environment. No project data, site metadata, or workbook contents were sent to Spline.
- **Blender fallback script:** `frontend/scripts/generate_twin_models.py` is provided for optional local low-poly GLB export when Blender is installed. Blender is not installed in this environment, so `frontend/src/components/twin/modelCatalog.ts` keeps the verified external GLB catalog empty and renders procedural models.

## Login Isometric Hero (`PlantTopologyScene`)

- **Source:** Original HTML/CSS 3D + inline SVG (`frontend/src/components/ui/PlantTopologyScene.tsx` / `PlantTopologyScene.module.css`).
- **Network / WebGL:** Zero external requests, zero WebGL required, `1,794 B` gzipped lazy chunk.

## dotLottie Animations & Self-Hosted WASM (`/data-health` only)

| Asset path | Origin / generator | Size | Notes / license |
| --- | --- | ---: | --- |
| `frontend/public/animations/import-processing.json` | `frontend/scripts/generate_lottie_assets.mjs` | Original vector JSON | Decorative circular arc; no external images/fonts; MIT (repo license). |
| `frontend/public/animations/import-completed.json` | `frontend/scripts/generate_lottie_assets.mjs` | Original vector JSON | Finite checkmark reveal; no infinite loop; MIT (repo license). |
| `frontend/public/vendor/dotlottie/player-f38ad9ac6bf77bbf.wasm` | Copied by `frontend/scripts/prepare_lottie_runtime.mjs` from installed `@lottiefiles/dotlottie-web` | 1,222,184 bytes | SHA-256 prefix `f38ad9ac6bf77bbf`. Subject to the `@lottiefiles/dotlottie-web` package license in `frontend/node_modules/@lottiefiles/dotlottie-web`. Served same-origin; lazy-loaded only on `/data-health` when motion is enabled. |

`docker/Dockerfile.frontend` copies `/app/public` into the standalone runner stage so self-hosted Lottie JSON and WASM assets are available inside Docker Compose.
