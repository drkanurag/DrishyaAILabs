"use client";

import { motion, useReducedMotion } from "motion/react";
import type { ReactNode } from "react";
import { MOTION_EASE, cardFadeIn } from "@/animations/variants";

interface AnimatedCardProps {
  children: ReactNode;
  className?: string;
  glow?: boolean;
  /** Enable subtle hover lift for compact KPI or action cards only. */
  interactive?: boolean;
  /** Participate in a parent `staggerContainer` cascade instead of animating standalone. */
  staggerItem?: boolean;
}

export function AnimatedCard({
  children,
  className = "",
  glow = false,
  interactive = false,
  staggerItem = false,
}: AnimatedCardProps) {
  const reduceMotion = useReducedMotion();
  const hoverMotion =
    interactive && !reduceMotion ? { y: -2 } : undefined;
  const tapMotion =
    interactive && !reduceMotion ? { scale: 0.992 } : undefined;

  return (
    <motion.div
      variants={staggerItem ? cardFadeIn : undefined}
      initial={staggerItem ? undefined : reduceMotion ? false : { opacity: 0, y: 8 }}
      animate={staggerItem ? undefined : { opacity: 1, y: 0 }}
      whileHover={hoverMotion}
      whileTap={tapMotion}
      transition={{ duration: reduceMotion ? 0 : 0.24, ease: MOTION_EASE }}
      className={`glass-card card-surface min-w-0 rounded-xl p-5 ${interactive ? "card-interactive" : ""} ${glow ? "glow-teal" : ""} ${className}`}
    >
      {children}
    </motion.div>
  );
}
