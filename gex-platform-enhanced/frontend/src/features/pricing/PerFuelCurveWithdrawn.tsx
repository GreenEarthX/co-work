// Component: the one notice shown where a per-fuel Gabillon curve used to be.
/**
 * RULE 1 (JML, 9 December 2026): the Gabillon two-factor model calibrates the CEPCI forward
 * curve and NOTHING ELSE. A renewable fuel's price curve is LBW's subject (rule 2).
 *
 * Three screens priced a fuel with Gabillon and are withdrawn: /ciso-pricing (calibrate and
 * "publish" a curve per molecule), /pricing-lineage (decompose a fuel's forward into cost
 * drivers) and /pricing-curves (a molecule's term structure). All three called engine routes
 * that run on SEED_PARAMS, and all three now refuse at the server.
 *
 * WHY A NOTICE AND NOT A DELETED ROUTE: a bookmark that 404s teaches nobody. The route stays
 * and says which model applies, why no figure is shown, and what would produce one.
 *
 * WHY NOT RELABELLED "LBW": LBW needs at least ten annual observations and the platform records
 * no price history for any fuel -- there is no price-series table. Printing LBW's three
 * parameters over Gabillon's seeded priors would be a worse misstatement than the one removed.
 *
 * WHAT WAS LOST, measured before withdrawing: nothing governed. /ciso-pricing's Calibrate fell
 * back to a SEED curve whenever the call failed and showed it as the fit, and its Publish button
 * wrote the result to the browser's localStorage -- no server route records a published fuel
 * curve. So the screen never produced a figure anything downstream could read.
 */
// Deliberately no <Link>: this notice replaces an embeddable card, so it must
// render outside a Router too. A withdrawal that crashes a page is worse than the
// curve it withdrew.

export function PerFuelCurveWithdrawn({ screen }: { screen: string }) {
  return (
    <div className="mx-auto max-w-[900px] space-y-3 p-6" data-testid="per-fuel-curve-withdrawn">
      <h1 className="text-base font-semibold text-slate-900">{screen}</h1>
      <p className="text-sm text-slate-800">
        The Gabillon two-factor model calibrates the CEPCI forward curve and nothing else, so it
        is not the model for a renewable fuel&apos;s price curve. LBW is.
      </p>
      <p className="text-sm text-slate-700">
        No LBW curve is shown in its place: LBW needs at least ten annual observations and this
        platform records no price history for any fuel. The figures this screen used to show came
        from the engine&apos;s seed parameters &mdash; expert priors with no market observations
        at all &mdash; and were never measured prices.
      </p>
      <p className="text-sm text-slate-700">
        To price a fuel today, use a stated assumption or an approved reference value. A market
        reference value is approved on the GEX staff console and is read by the plant builder and
        the Marketplace; it carries its own provenance and its own caveat.
      </p>
      <p className="text-xs text-slate-600">
        Gabillon&apos;s actual subject &mdash; the CEPCI forward curve, its calibrations and the
        cost index record &mdash; is on{' '}
        <a className="underline" href="/gex-console/gabillon">the CEPCI forward screen</a>
        {' '}and{' '}
        <a className="underline" href="/gex-console/cost-indices">the cost index record</a>.
      </p>
    </div>
  )
}
