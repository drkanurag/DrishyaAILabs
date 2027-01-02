# Performance Benchmarks (Local Measurements)

Measurements below were collected locally at revision `5d1a092` on Windows 11 with a production Next.js build (`next start`), isolated SQLite simulation backend, and headless Chromium (SwiftShader WebGL2) — **not** field telemetry or production hardware.

| Measurement | Observed result | Notes |
| --- | --- | --- |
| Next.js static build | `24/24` routes; shared First Load JS `103 kB`; `/twin` `117 kB` | Prior to 3D chunk lazy load |
| Lazy 3D chunk (Three.js/R3F/Drei) | `977,420 B` raw / `258,088 B` (`252.0 kB`) gz | Downloaded only when opening 3D schematic |
| Lazy dotLottie JS chunk | `173,408 B` raw / `34,987 B` (`34.2 kB`) gz | Downloaded only on active import job |
| dotLottie self-hosted WASM | `1,222,184 B` (`player-f38ad9ac6bf77bbf.wasm`) | Same-origin asset |
| Login hero (`PlantTopologyScene`) | `1,794 B` gz | CSS/SVG only, no WebGL |
| Core route heavy payload check | `coreHeavyRequests: []`, `twinBefore3dHeavy: []` | Verified in headless Chromium |
| `GET /api/v1/assets/twin` (local SQLite) | median `38.3 ms`, p95 `43.0 ms`, max `43.3 ms` | Small synthetic fixture |

## Unverified Targets

Real-device desktop/mobile 3D frame rates, production PostgreSQL `EXPLAIN (ANALYZE, BUFFERS)` query plans under realistic plant volumes, and field Core Web Vitals (LCP/INP/CLS at p75) have **not** yet been measured in staging or production.
