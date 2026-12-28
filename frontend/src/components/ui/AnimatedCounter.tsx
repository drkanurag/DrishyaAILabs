"use client";

import { motion, useReducedMotion } from "motion/react";

export function AnimatedCounter({
  value,
  suffix = "",
}: {
  value: number;
  suffix?: string;
}) {
  const reduceMotion = useReducedMotion();
  const known = typeof value === "number" && Number.isFinite(value);

  return (
    <span className="relative inline-flex tabular-nums">
      <motion.span
        aria-hidden="true"
        initial={false}
        animate={{ opacity: reduceMotion ? 0.6 : 1 }}
        transition={{ duration: reduceMotion ? 0 : 0.15 }}
        className="mr-2 inline-block w-0.5 bg-current opacity-60"
      />
      <span>
        {known ? value.toLocaleString() : "Not available"}
        {known ? suffix : ""}
      </span>
    </span>
  );
}
