"use client";

import { useReducedMotion } from "motion/react";
import { useEffect, useRef, useState, type PointerEvent } from "react";
import styles from "./PlantTopologyScene.module.css";

const LAYERS = [
  { id: "01", label: "Field tags" },
  { id: "02", label: "Stream ingest" },
  { id: "03", label: "Lifecycle & evidence" },
  { id: "04", label: "Operator review" },
] as const;

export default function PlantTopologyScene() {
  const reduceMotion = useReducedMotion();
  const [settled, setSettled] = useState(false);
  const stackRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (reduceMotion) {
      setSettled(true);
      return;
    }
    const frame = requestAnimationFrame(() => setSettled(true));
    return () => cancelAnimationFrame(frame);
  }, [reduceMotion]);

  const handlePointerMove = (e: PointerEvent<HTMLDivElement>) => {
    if (reduceMotion || e.pointerType !== "mouse" || !stackRef.current) return;
    const rect = e.currentTarget.getBoundingClientRect();
    const nx = (e.clientX - rect.left) / rect.width - 0.5;
    const ny = (e.clientY - rect.top) / rect.height - 0.5;
    stackRef.current.style.setProperty("--tilt-x", `${(nx * 6).toFixed(2)}deg`);
    stackRef.current.style.setProperty("--tilt-y", `${(-ny * 5).toFixed(2)}deg`);
  };

  const resetTilt = () => {
    if (!stackRef.current) return;
    stackRef.current.style.setProperty("--tilt-x", "0deg");
    stackRef.current.style.setProperty("--tilt-y", "0deg");
  };

  return (
    <aside
      className={styles.root}
      aria-hidden="true"
      onPointerMove={handlePointerMove}
      onPointerLeave={resetTilt}
    >
      <div className={styles.caption}>
        <p className={styles.eyebrow}>Drishya AI Labs · Architecture</p>
        <h2 className={styles.headline}>
          Calm signal clarity for industrial alarm rooms
        </h2>
        <p className={styles.note}>
          Site-isolated telemetry, activation-instance lifecycles, and
          evidence-backed investigations without autonomous plant control.
        </p>
      </div>

      <div className={styles.viewport}>
        <div className={styles.backdrop} />
        <div
          ref={stackRef}
          className={`${styles.stack} ${!settled && !reduceMotion ? styles.entering : ""}`}
        >
          {LAYERS.map((layer, index) => (
            <div
              key={layer.id}
              className={`${styles.layer} ${styles[`layer${index}`]}`}
              style={
                reduceMotion ? undefined : { transitionDelay: `${index * 70}ms` }
              }
            >
              <svg
                className={styles.layerSvg}
                viewBox="0 0 260 226"
                fill="none"
                xmlns="http://www.w3.org/2000/svg"
              >
                <path
                  d="M28 60 H232 M28 112 H232 M28 164 H232 M78 28 V192 M130 28 V192 M182 28 V192"
                  stroke="var(--border)"
                  strokeWidth="0.75"
                  strokeDasharray={index === 0 ? "3 5" : undefined}
                />
                {index === 0 && (
                  <>
                    <circle cx="78" cy="60" r="4" fill="var(--secondary)" fillOpacity="0.6" />
                    <circle cx="130" cy="112" r="4" fill="var(--primary)" fillOpacity="0.7" />
                    <circle cx="182" cy="60" r="3.5" fill="var(--secondary)" fillOpacity="0.55" />
                    <circle cx="182" cy="164" r="4" fill="var(--primary)" fillOpacity="0.65" />
                  </>
                )}
                {index === 1 && (
                  <path
                    d="M42 150 C88 150, 96 76, 136 86 C172 95, 184 62, 220 56"
                    stroke="var(--secondary)"
                    strokeWidth="1.6"
                    strokeOpacity="0.7"
                    strokeLinecap="round"
                  />
                )}
                {index === 2 && (
                  <>
                    <rect
                      x="54"
                      y="46"
                      width="66"
                      height="32"
                      rx="6"
                      stroke="var(--primary)"
                      strokeWidth="1.2"
                      strokeOpacity="0.6"
                    />
                    <rect
                      x="140"
                      y="96"
                      width="68"
                      height="32"
                      rx="6"
                      stroke="var(--secondary)"
                      strokeWidth="1.2"
                      strokeOpacity="0.6"
                    />
                    <path
                      d="M120 62 H174 V96"
                      stroke="var(--primary)"
                      strokeWidth="1.2"
                      strokeOpacity="0.55"
                    />
                  </>
                )}
                {index === 3 && (
                  <>
                    <path
                      d="M48 134 L88 106 L128 118 L174 68 L212 80"
                      stroke="var(--primary)"
                      strokeWidth="2"
                      strokeLinecap="round"
                      strokeLinejoin="round"
                    />
                    <circle cx="174" cy="68" r="4.5" fill="var(--primary)" />
                  </>
                )}
              </svg>
              <span className={styles.layerLabel}>{layer.label}</span>
              <span className={styles.layerIndex}>{layer.id}</span>
            </div>
          ))}
        </div>
      </div>

      <div className={styles.legend}>
        <span className={styles.legendItem}>
          <span className={styles.legendDot} />
          No WebGL required
        </span>
        <span className={styles.legendItem}>
          <span className={`${styles.legendDot} ${styles.legendDotSecondary}`} />
          Zero external assets
        </span>
      </div>
    </aside>
  );
}
