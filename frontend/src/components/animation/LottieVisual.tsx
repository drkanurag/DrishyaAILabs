"use client";

import { DotLottieReact, setWasmUrl } from "@lottiefiles/dotlottie-react";
import { useReducedMotion } from "motion/react";
import { LOTTIE_WASM_URL } from "@/generated/dotlottie-runtime";

setWasmUrl(LOTTIE_WASM_URL);

export default function LottieVisual({
  kind,
}: {
  kind: "processing" | "completed";
}) {
  const reduced = Boolean(useReducedMotion());
  if (reduced) return <span aria-hidden="true">{kind === "completed" ? "✓" : "◌"}</span>;
  return (
    <DotLottieReact
      src={
        kind === "processing"
          ? "/animations/import-processing.json"
          : "/animations/import-completed.json"
      }
      autoplay
      loop={kind === "processing"}
      renderConfig={{ devicePixelRatio: 1, freezeOnOffscreen: true }}
      style={{ width: "100%", height: "100%" }}
    />
  );
}
