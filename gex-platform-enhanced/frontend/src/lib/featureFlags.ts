// Frontend feature flags. A flag is read at call time (so a test can stub it) and is ON unless set to 'false'.

/** TEA results screen, WP4 additions (brief B3): Month and Week cash-flow views, the three capital-recovery rows, the
 *  over-100 % utilisation note and the CEPCI escalation panel. JML, 18 Dec 2026: on by default. Set
 *  VITE_TEA_RESULTS_NEW_SECTIONS=false to return those parts of the screen to how they were before WP4. */
export const teaResultsNewSections = (): boolean => import.meta.env.VITE_TEA_RESULTS_NEW_SECTIONS !== 'false'
