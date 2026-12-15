// Screen: Gabillon parameters, GEX administrators (/gex-console/gabillon)
/**
 * What the Gabillon two-factor model prices, read only (GEX administrators).
 *
 * RULE 1 (JML, 9 December 2026): Gabillon calibrates the CEPCI forward curve and NOTHING ELSE.
 * A renewable fuel's price curve is LBW's subject (rule 2).
 *
 * This screen used to open with a "Parameters by molecule" table -- a Gabillon column per
 * e-fuel, read from the PF engine's SEED_PARAMS. That was Gabillon applied to a fuel, which the
 * rule does not permit, so the table is gone and the server no longer asks the engine for it.
 * In its place the screen STATES the rule and what a fuel curve would need, because a screen
 * that simply drops a table reads as a screen that is broken.
 *
 * It is NOT relabelled "LBW parameters": LBW needs at least ten annual observations and the
 * platform records no price history for any fuel, so there is nothing to show. Printing LBW's
 * three parameters over Gabillon's seeded priors would be a worse misstatement than the one
 * removed.
 *
 * What remains is Gabillon's actual subject: the GEX index forward rows with their calibration,
 * the cost index record, and the CEPCI history.
 * Reads GET /api/v1/gex-console/gabillon (GEX staff only, 403 otherwise).
 */
import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { cisoCall } from '@/features/ciso/cisoApi'
import { CepciHistoryPanel } from './CepciHistoryPanel'
import { foot, label, nf, statusLine, td, tdr, th, thr } from '@/lib/houseStyle'

/* eslint-disable @typescript-eslint/no-explicit-any */

export function GabillonParametersPage() {
  const [d, setD] = useState<any>(null)
  const [err, setErr] = useState<string | null>(null)
  useEffect(() => { cisoCall('/gex-console/gabillon').then(setD).catch(e => setErr(e.message)) }, [])
  if (err) return <div className="p-6 text-sm text-red-800" data-testid="gabillon-error">{err}</div>
  if (!d) return <div className="p-6 text-xs text-slate-500">Reading the PF engine…</div>
  return (
    <div className="mx-auto max-w-[1400px] space-y-4 p-6" data-testid="gabillon-parameters">
      <div>
        <h1 className="text-base font-semibold text-slate-900">Gabillon — the CEPCI forward curve</h1>
        <div className={statusLine}>
          <span>Gabillon's subject: the CEPCI forward</span><span>·</span>
          <span>{(d.cepci_forward ?? []).filter((r: any) => r.state === 'approved').length} index forward rows approved</span><span>·</span>
          <span>no fuel curve · LBW's subject, no price history recorded</span><span>·</span>
          <span>read only</span>
          <span className="ml-auto font-sans"><Link className="underline" to="/gex-console">GEX console</Link> · <Link className="underline" to="/gex-console/cost-indices">Cost index record</Link> · <a className="underline" href="#cepci-history">CEPCI history</a></span>
        </div>
      </div>
      {/* Rule 1: no fuel curve is shown, and the screen says why rather than going quiet. */}
      <section data-testid="fuel-curves-not-gabillon" className="rounded border border-slate-300 bg-slate-50 p-3">
        <div className={label}>Price curve per fuel</div>
        <p className="text-xs text-slate-800">{d.fuel_curves?.reason}</p>
        <p className="mt-1 text-xs text-slate-700">{d.fuel_curves?.why_nothing_is_shown}</p>
        <p className="mt-1 text-xs text-slate-700">{d.fuel_curves?.action}</p>
      </section>
      <section>
        <div className={label}>
          Cost indices GEX holds (migration 136) · a forward's key names its index and period
        </div>
        <table className="w-full text-xs" data-testid="cost-indices">
          <thead><tr><th className={th}>Code</th><th className={th}>Index</th><th className={th}>Publisher</th>
            <th className={th}>Basis</th><th className={th}>Region</th><th className={th}>Frequency</th>
            <th className={thr}>Observations</th><th className={th}>Covers</th><th className={th}>State</th>
            <th className={th}>Licence</th></tr></thead>
          <tbody>{(d.cost_indices ?? []).map((r: any) => <tr key={r.index_code}>
            <td className={`${td} font-mono`}>{r.index_code}</td><td className={td}>{r.label}</td>
            <td className={td}>{r.publisher}</td><td className={td}>{r.basis}</td>
            <td className={td}>{r.region}</td><td className={td}>{r.frequency}</td>
            <td className={tdr}>{nf(r.observations, 0)}</td>
            <td className={td}>{r.first_period && r.last_period ? `${r.first_period}–${r.last_period}` : '—'}</td>
            <td className={`${td} font-mono text-[10px] uppercase`}>{r.state}</td>
            <td className={`${td} text-[10px]`}>{r.licence}</td></tr>)}</tbody>
        </table>
        {(d.cost_indices ?? []).length === 0 && (
          <p className="text-xs text-slate-500">No cost index is registered.</p>
        )}
      </section>
      <section>
        <div className={label}>GEX index forward · Gabillon P-forward of the cost index (reference registry; measured years keep the CEPCI name)</div>
        <table className="w-full text-xs" data-testid="cepci-forward-rows">
          <thead><tr><th className={th}>Key</th><th className={thr}>5%</th><th className={thr}>Expected</th><th className={thr}>95%</th>
            <th className={th}>State</th><th className={th}>Calibration</th>
            <th className={th}>Proposed</th><th className={th}>Approved</th><th className={th}>Source</th><th className={th}>Row</th></tr></thead>
          <tbody>{(d.cepci_forward ?? []).map((r: any) => <tr key={r.ref_id}>
            <td className={td}>{r.parameter_key}</td><td className={tdr}>{nf(r.value_low, 1)}</td><td className={tdr}>{nf(r.value_base, 1)}</td><td className={tdr}>{nf(r.value_high, 1)}</td>
            <td className={`${td} font-mono text-[10px] uppercase`}>{r.state}</td>
            {/* R6: what the row's numbers were fitted on. Null for a row proposed before the
                record existed, which states its fit in prose in Source and is said to. */}
            <td className={td} data-testid={`fwd-cal-${r.parameter_key}`}>
              {r.calibration ? (
                <>
                  <div className="font-mono tabular-nums">
                    {r.calibration.window_first}–{r.calibration.window_last} · n={r.calibration.observations}
                    {' '}· log L {nf(r.calibration.loglik, 2)}
                  </div>
                  <div className={`${foot} font-mono`} title={r.calibration.series_sha256}>
                    series {String(r.calibration.series_sha256).slice(0, 10)} · {r.calibration.standing}
                    {r.calibration.found_by === 'PRODUCED_KEYS' && ' · not cited by this row'}
                  </div>
                  {!!(r.calibration.identified?.drivers_unidentified ?? []).length && (
                    <div className={`${foot} text-amber-800`}>
                      not estimated from the data: {r.calibration.identified.drivers_unidentified.join(', ')}
                    </div>
                  )}
                </>
              ) : <span className={foot}>none on record · fit stated in Source only</span>}
            </td>
            <td className={td}>{r.proposed_by} {String(r.proposed_at ?? '').slice(0, 10)}</td>
            <td className={td}>{r.approved_by ? `${r.approved_by} ${String(r.approved_at ?? '').slice(0, 10)}` : '—'}</td>
            <td className={`${td} max-w-[420px] text-[10px]`}>{r.source_name}</td><td className={`${td} font-mono`}>{String(r.ref_id).slice(0, 8)}</td></tr>)}</tbody>
        </table>
      </section>
      <div id="cepci-history"><CepciHistoryPanel /></div>
      <ul className={`${foot} list-disc pl-4`}>{(d.notes ?? []).map((n: string) => <li key={n}>{n}</li>)}</ul>
    </div>
  )
}

export default GabillonParametersPage
