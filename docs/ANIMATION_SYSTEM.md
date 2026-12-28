# Animation System

Motion is restrained to preserve alarm salience, fast operator interaction, and readability in both dark and light themes.

## Core Design

- **Global reduced motion:** `<MotionConfig reducedMotion="user">` wraps `AppShell`, paired with a `prefers-reduced-motion: reduce` CSS rule (`0.01ms` durations, no transform hover lifts).
- **Exact operational metrics:** `AnimatedCounter` renders exact server numbers immediately (`"Not available"` for non-finite values). Intermediate `requestAnimationFrame` interpolation is not used on alarm counts.
- **Login hero (`PlantTopologyScene.tsx`):** Pure CSS/SVG isometric stack with zero WebGL and zero external assets. Pointer tilt writes CSS custom properties directly on a DOM ref instead of triggering React re-renders per pointer event.
- **3D Twin transitions:** Selected equipment scale animates via `motion` `animate()` / `motionValue` calling R3F `invalidate()` on demand, snapping immediately under reduced motion.
- **dotLottie status feedback (`frontend/src/components/animation/`):**
  - Uses `@lottiefiles/dotlottie-react` with a same-origin content-hashed WASM binary (`player-*.wasm`, built by `scripts/prepare_lottie_runtime.mjs` — zero external CDN dependency).
  - `ImportJobIndicator` mounts at most one active player (`animate={true}`), stays static for `animate={false}`, reduced motion, hidden tabs, or load/render failures, and never treats animation completion as server job completion.
  - No looping animations appear on critical alarm queues.
