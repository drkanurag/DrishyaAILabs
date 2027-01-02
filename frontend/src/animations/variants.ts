import type { Variants } from "motion/react";

export const MOTION_EASE = [0.22, 1, 0.36, 1] as const;

export const staggerContainer: Variants = {
  hidden: { opacity: 0 },
  visible: {
    opacity: 1,
    transition: {
      staggerChildren: 0.04,
      delayChildren: 0.02,
    },
  },
};

export const cardFadeIn: Variants = {
  hidden: { opacity: 0, y: 8 },
  visible: {
    opacity: 1,
    y: 0,
    transition: { duration: 0.24, ease: MOTION_EASE },
  },
};

export const pageTransition: Variants = {
  initial: { opacity: 0, y: 6 },
  animate: {
    opacity: 1,
    y: 0,
    transition: { duration: 0.2, ease: MOTION_EASE },
  },
  exit: {
    opacity: 0,
    y: -4,
    transition: { duration: 0.12, ease: MOTION_EASE },
  },
};

export const drawerSlide: Variants = {
  initial: { x: "100%", opacity: 0.6 },
  animate: {
    x: 0,
    opacity: 1,
    transition: { type: "spring", stiffness: 360, damping: 36, mass: 0.9 },
  },
  exit: {
    x: "100%",
    opacity: 0,
    transition: { duration: 0.16, ease: MOTION_EASE },
  },
};

export const sectionReveal: Variants = {
  hidden: { opacity: 0, y: 10 },
  visible: {
    opacity: 1,
    y: 0,
    transition: { duration: 0.26, ease: MOTION_EASE },
  },
};
