import styles from "./case-story.module.css";
export function CaseStory() {
  return (
    <section className={styles.hero} aria-labelledby="case-story-title">
      <div className={styles.copy}>
        <p className={styles.eyebrow}>Alarm intelligence / Case study</p>
        <h2 id="case-story-title">From alarm records to evidence</h2>
        <p className={styles.lede}>
          Explore historical frequency, repetition and next-alarm patterns. This
          is workbook evidence, not live telemetry or a validated forecast.
        </p>
        <nav className={styles.links} aria-label="Case study sections">
          <a href="#case-evidence">
            Explore the evidence <span aria-hidden="true">→</span>
          </a>
          <a href="#case-context">
            Read the context <span aria-hidden="true">↓</span>
          </a>
        </nav>
      </div>
      <div className={styles.scene} aria-hidden="true">
        <div className={styles.stack}>
          <div className={`${styles.disc} ${styles.lower}`} />
          <div className={`${styles.disc} ${styles.middle}`} />
          <div className={`${styles.disc} ${styles.upper}`} />
        </div>
      </div>
    </section>
  );
}
