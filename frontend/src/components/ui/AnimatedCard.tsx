"use client";

import { motion, useReducedMotion } from "motion/react";
import type { ReactNode } from "react";

interface AnimatedCardProps {
  children: ReactNode;
  className?: string;
  glow?: boolean;
}

export function AnimatedCard({ children, className = "", glow = false }: AnimatedCardProps) {
  const reduceMotion = useReducedMotion();

  return (
    <motion.div
      initial={reduceMotion ? false : { opacity: 0, y: 12 }}
      animate={{ opacity: 1, y: 0 }}
      whileHover={reduceMotion ? undefined : { y: -2 }}
      transition={{ duration: 0.22, ease: "easeOut" }}
      className={`glass-card rounded-xl p-5 transition-colors ${glow ? "glow-teal" : ""} ${className}`}
    >
      {children}
    </motion.div>
  );
}
