# Accessibility Notes

Applicable WCAG 2.2 AA behaviors implemented and verified in source and local checks (automated checks alone do not establish full compliance):

- **Theme contrast (measured on CSS tokens):** Dark theme tokens range `7.36:1`–`17.79:1`; Light theme tokens range `5.11:1`–`15.59:1`. Legacy hardcoded colors (`text-teal-300`, `text-amber-300`, `#22C98A`, `#FFB547`, `#F05D70`, `#0D1B28`) on Overview, AppShell, Alarms, Historical, Data Health, and Rationalization have been replaced with theme-aware CSS variables.
- **Keyboard navigation & dialogs:**
  - Skip-to-main-content link (`#main-content`).
  - Command palette (`role="dialog"`, `aria-modal="true"`, `aria-label="Command palette"`, `role="combobox"`, `role="listbox"`, ArrowUp/ArrowDown/Enter selection, Tab focus trap, Escape-to-close with focus restoration, and mobile trigger button).
  - Mobile navigation drawer (`role="dialog"`, `aria-modal="true"`, Escape-to-close, focus restoration).
  - Live Alarm Feed event drawer (`role="dialog"`, `aria-modal="true"`, Escape-to-close) and explicit keyboard-accessible `Inspect` buttons.
- **Status & motion:** Equipment and alarm severities always include textual labels alongside color. Reduced motion disables continuous/spring transitions and falls back to static indicators.
- **Manual verification still needed:** Full screen-reader walkthrough (NVDA/VoiceOver/JAWS) across all 20 modules and physical mobile touch-target verification.
