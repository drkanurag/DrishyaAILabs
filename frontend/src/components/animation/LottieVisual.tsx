"use client";

import { DotLottieReact, setWasmUrl } from "@lottiefiles/dotlottie-react";
import { useReducedMotion } from "motion/react";
import { useCallback, useEffect, useState, type ComponentProps } from "react";
import { LOTTIE_WASM_URL } from "@/generated/dotlottie-runtime";

setWasmUrl(LOTTIE_WASM_URL);

type PlayerRef = Parameters<
  NonNullable<ComponentProps<typeof DotLottieReact>["dotLottieRefCallback"]>
>[0];

export default function LottieVisual({
  kind,
}: {
  kind: "processing" | "completed";
}) {
  const reduced = Boolean(useReducedMotion());
  const [player, setPlayer] = useState<PlayerRef>(null);
  const [failed, setFailed] = useState(false);
  const [loaded, setLoaded] = useState(false);

  const ref = useCallback((instance: PlayerRef) => setPlayer(instance), []);

  useEffect(() => {
    if (!player) return;
    const onError = () => {
      setFailed(true);
      setLoaded(false);
    };
    const onLoad = () => {
      setLoaded(true);
    };
    player.addEventListener("load", onLoad);
    player.addEventListener("loadError", onError);
    player.addEventListener("renderError", onError);
    if (player.isLoaded) onLoad();
    return () => {
      player.removeEventListener("load", onLoad);
      player.removeEventListener("loadError", onError);
      player.removeEventListener("renderError", onError);
    };
  }, [player]);

  const fallback = (
    <span
      aria-hidden="true"
      className="inline-flex h-8 w-8 items-center justify-center"
    >
      {kind === "completed" ? "✓" : "◌"}
    </span>
  );

  if (reduced || failed) return fallback;

  return (
    <span
      aria-hidden="true"
      className="relative inline-block h-8 w-8 shrink-0"
    >
      {!loaded && (
        <span className="absolute inset-0 grid place-items-center">
          {kind === "completed" ? "✓" : "◌"}
        </span>
      )}
      <DotLottieReact
        src={
          kind === "processing"
            ? "/animations/import-processing.json"
            : "/animations/import-completed.json"
        }
        autoplay
        loop={kind === "processing"}
        dotLottieRefCallback={ref}
        renderConfig={{ devicePixelRatio: 1, freezeOnOffscreen: true }}
        style={{ width: "100%", height: "100%", opacity: loaded ? 1 : 0 }}
      />
    </span>
  );
}
