# Digital Twin (`/twin`)

The Equipment Digital Twin provides a site-scoped, bounded view of registered plant assets and their live activation counts, backed by `GET /api/v1/assets/twin`.

## Architecture

- **API (`backend/api/routes/assets.py`):** Bounded pagination (default `24`, max `48` assets per page), optional `unit_id` filter, single-query SQL aggregation over `alarm_instances` joined to `alarm_events` under explicit `site_id` predicates and PostgreSQL RLS, and `relationships_truncated` signaling when inter-asset links exceed the page cap. Blank or missing priorities remain `UNKNOWN` (never coerced to `MEDIUM`).
- **Legacy alias (`/digital-twin`):** Redirects to `/twin` (not `/asset-graph`).
- **Accessible table first:** Operators always receive a native HTML table (`aria-label="Equipment registry"`) and inspector panel; the Three.js canvas is lazy-loaded (`next/dynamic`, `ssr: false`) only after clicking **Open 3D schematic**.
- **3D renderer (`frontend/src/components/twin/TwinCanvas.tsx`):**
  - Uses React Three Fiber (`@react-three/fiber@9`), Three.js, Drei (`<OrbitControls>`, `<Detailed>`, `<AdaptiveDpr>`), and Motion (`animate` + `motionValue` with demand `invalidate()` — note: `motion@12.43.0` does not export `motion/three`).
  - `frameloop="demand"`, `dpr={[1, 1.5]}`, `gl={{ antialias: false, powerPreference: "default" }}`, single `<instancedMesh>` status marker pass, shared disposed geometries/materials, `IntersectionObserver` pause, and `webglcontextlost` fallback.
  - Procedural equipment families are selected solely from explicit `asset_type` metadata (`pump`, `compressor`, `vessel`/`tank`, `exchanger`, `valve`, `well`, generic cabinet fallback). Schematic models are **not** calibrated engineering drawings.

## Equipment Status Semantics

| Recorded state | Meaning |
| --- | --- |
| Critical activation | `critical_count > 0` |
| High-priority activation | `high_count > 0` |
| Open activation | `active_count > 0` |
| No recorded open activations | `active_count === 0` (never implies healthy equipment) |
| Last known data | Stale snapshot after refresh failure |

Color is always paired with textual labels.
