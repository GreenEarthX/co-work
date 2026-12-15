// Screen part: the cost index calibration workbench, GEX administrators (/gex-console/cost-indices)
/**
 * The manual calibration methodology, on screen (JML, 7 Dec 2026).
 *
 * The computation has been in the PF engine since 5 December -- the reduced LBW model with
 * per-year weights, `POST /pf/index/forward-lbw` -- and had no caller at all, so nobody could
 * see what a weighting does. This panel is that caller.
 *
 * Reads GET /api/v1/gex-console/cost-indices/{code}/weighting-preview (GEX staff only).
 *
 * Four things it will not do, each deliberate:
 *
 *   · it RECORDS NOTHING. Not a reference row, not a calibration, not an observation. Trying
 *     the weighting that disagrees with you has to be free, or nobody tries it.
 *   · it PROPOSES nothing, and it says why in the server's own words: a weight configuration is
 *     a per-year vector and `reference_parameter` holds one value a row, so the key shape is a
 *     decision nobody has taken; and `index_calibration` refuses a second model on one series
 *     at one horizon, which is a migration.
 *   · it does not compute a weight in the browser. The weights shown are the ones the server
 *     sent to the engine. A weighting recomputed in two places is one that can differ between
 *     what is displayed and what was fitted.
 *   · it does NOT put the effective sample size in its header. Measured on the CEPCI's 63
 *     points: weighting 2021-2023 three times takes alpha's t from 2.27 to 1.33 and H2's from
 *     2.16 to 1.27 -- both below any threshold a reader would accept -- while the effective
 *     sample size still reads 52.8 of 61. The one number a weighting workbench naturally leads
 *     with is precisely the one that hides the damage. The headline here is the SANDWICH
 *     standard error, against the uniform fit, parameter by parameter.
 *
 * And one thing it shows that a mockup cannot: a weight attaches to a TRANSITION, not a level.
 * The model differences adjacent years, so the first two years of the window are lag-only --
 * they carry no weight and are not zero-weighted -- and a weight named for 2021 weights 2021's
 * growth against 2020's, not the 2021 index level.
 */
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { cisoCall } from '@/features/ciso/cisoApi'
import { foot, label, nf, statusLine, td, tdr, th, thr } from '@/lib/houseStyle'

/* eslint-disable @typescript-eslint/no-explicit-any */

const METHODS = [
  ['UNIFORM', 'Uniform', 'Every transition counts once. The only configuration whose objective is a likelihood.'],
  ['MANUAL', 'Manual', 'A weight on named years. The reason for one is a claim, and it belongs on a proposal.'],
  ['DECAY', 'Decay', 'Halve the weight every half-life, counted back from the last transition.'],
  ['ROLLING', 'Rolling', 'The last N transitions count; everything before them counts for nothing.'],
] as const
const inp = 'w-24 border border-slate-300 px-1 py-0.5 font-mono text-[11px] tabular-nums ' +
  'focus:border-slate-700 focus:outline-none'

/** One parameter's standing in words. REPORTED, never scored: a threshold on an approval
 *  screen invites "it passed", and `identified()` in the record deliberately does the same. */
function standing(t: number | null): string {
  if (t == null) return 'no standard error'
  if (t < 1) return 'not distinguished from zero'
  if (t < 2) return 'within two standard errors of zero'
  return ''
}

// pf_engine.pricing.cost_index_lbw.MAX_HORIZON_YEARS, the one cap (JML, 8 Dec 2026). The
// server refuses anything outside it; this stops the form offering a value it would refuse.
const MAX_HORIZON = 100

export function CalibrationWorkbench({ code, frequency, lastPeriod, lastValue }:
  { code: string; frequency: string; lastPeriod?: string; lastValue?: string | number }) {
  const [method, setMethod] = useState<string>('UNIFORM')
  const [horizon, setHorizon] = useState(15)
  const [firstYear, setFirstYear] = useState('')
  const [halfLife, setHalfLife] = useState('10')
  const [windowYears, setWindowYears] = useState('10')
  const [manual, setManual] = useState<Record<string, string>>({})
  const [out, setOut] = useState<any>(null)
  const [err, setErr] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  const w = useMemo(() => Object.entries(manual)
    .filter(([, v]) => v.trim() !== '')
    .map(([y, v]) => `${y}:${v.trim()}`).join(','), [manual])

  const run = useCallback(async () => {
    setBusy(true); setErr(null)
    const q = new URLSearchParams({ method, horizon_years: String(horizon) })
    if (firstYear.trim()) q.set('first_year', firstYear.trim())
    if (method === 'DECAY') q.set('half_life', halfLife.trim())
    if (method === 'ROLLING') q.set('window_years', windowYears.trim())
    if (method === 'MANUAL' && w) q.set('w', w)
    try {
      setOut(await cisoCall(`/gex-console/cost-indices/${encodeURIComponent(code)}` +
                            `/weighting-preview?${q.toString()}`))
    } catch (e: any) { setErr(e.message); setOut(null) } finally { setBusy(false) }
  }, [code, method, horizon, firstYear, halfLife, windowYears, w])

  // The horizon is the only control that changes NOTHING about the fit — same window, same
  // weights, same parameters — so re-running on it is cheap and surprising only by its absence.
  // Every other control is left to the Run button: a keystroke in a weight must not spend a
  // calibration. `ran` keeps this from firing before the reader has asked for anything.
  const ran = useRef(false)
  useEffect(() => {
    if (!ran.current || horizon < 1 || horizon > MAX_HORIZON) return
    void run()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [horizon])
  const runNow = useCallback(() => { ran.current = true; void run() }, [run])

  if (frequency !== 'ANNUAL') {
    return (
      <section data-testid="cw-nonannual">
        <div className={label}>Calibration workbench · {code}</div>
        <p className={foot}>
          Not offered. {code} is {String(frequency).toLowerCase()}, this model differences
          adjacent ANNUAL levels, and nothing collapses a non-annual index to years.
        </p>
      </section>
    )
  }

  const cal = out?.calibration
  const cost = out?.cost
  const weights: any[] = out?.weights?.effective ?? []
  const notes: Record<number, any> = Object.fromEntries(
    (out?.observation_notes ?? []).map((r: any) => [r.year, r]))

  return (
    <section data-testid="calibration-workbench" className="space-y-2">
      <div className={label}>Calibration workbench · {code} · reduced LBW, physical measure</div>
      <div className={statusLine}>
        <span>history {out ? `${out.first_year}–${out.last_year}` : 'the whole record'}</span>
        <span>·</span><span>latest {lastPeriod ?? '—'} {nf(Number(lastValue), 2)}</span>
        <span>·</span><span>horizon {horizon}y</span>
        <span>·</span><span data-testid="cw-records-nothing">records nothing</span>
      </div>

      <div className="flex flex-wrap gap-1 text-[11px]">
        {METHODS.map(([k, name, why]) => (
          <button key={k} type="button" title={why} data-testid={`cw-method-${k}`}
                  onClick={() => { setMethod(k); setOut(null) }}
                  className={`border px-2 py-0.5 ${method === k
                    ? 'border-slate-700 bg-slate-800 text-white'
                    : 'border-slate-300 text-slate-700 hover:border-slate-500'}`}>
            {name}
          </button>
        ))}
      </div>
      <p className={foot} data-testid="cw-method-why">
        {METHODS.find(m => m[0] === method)?.[2]}
      </p>

      <div className="flex flex-wrap items-end gap-3 text-[11px]">
        <div>
          <div className={label}>Forward horizon</div>
          <div className="mt-0.5 flex items-center gap-1" data-testid="cw-horizon-choices">
            {[5, 10, 15].map(h => (
              <button key={h} type="button" data-testid={`cw-horizon-${h}`}
                      onClick={() => setHorizon(h)}
                      className={`border px-2 py-1 font-mono tabular-nums ${h === horizon
                        ? 'border-slate-700 bg-slate-800 text-white'
                        : 'border-slate-300 text-slate-700 hover:border-slate-500'}`}>{h}y</button>
            ))}
            <input className={`${inp} w-14`} data-testid="cw-horizon" type="number" min={1} max={MAX_HORIZON}
                   aria-label="Forward horizon in years"
                   value={horizon} onChange={e => setHorizon(Number(e.target.value))} />
          </div>
        </div>
        <div><div className={label}>First year</div>
          <input className={inp} data-testid="cw-first-year" placeholder="whole record"
                 value={firstYear} onChange={e => setFirstYear(e.target.value)} /></div>
        {method === 'DECAY' &&
          <div><div className={label}>Half-life (y)</div>
            <input className={inp} data-testid="cw-half-life" value={halfLife}
                   onChange={e => setHalfLife(e.target.value)} /></div>}
        {method === 'ROLLING' &&
          <div><div className={label}>Window (y)</div>
            <input className={inp} data-testid="cw-window-years" value={windowYears}
                   onChange={e => setWindowYears(e.target.value)} /></div>}
        <button type="button" data-testid="cw-run" disabled={busy || horizon < 1 || horizon > MAX_HORIZON}
                onClick={runNow}
                className="border border-slate-700 bg-slate-800 px-3 py-1 text-white disabled:opacity-50">
          {busy ? 'Calibrating…' : 'Preview this fit'}
        </button>
      </div>

      <p className={foot} data-testid="cw-horizon-note">
        The engine fits the whole chosen window whatever the horizon, so the horizon changes how far
        the curve is carried, never the parameters. It accepts 1 to {MAX_HORIZON} years
        (<span className="font-mono">IndexForwardRequest.horizon_years</span>, raised from 15 on
        8 Dec 2026 so one cap governs this engine, the reference model and the v0.2 package).
        Past about 15 the band is wider than the level itself, so a long horizon states the
        uncertainty and not a forecast: at 80 years the reduced model gives an expected 14,218
        against a 95th percentile of 30,680.
      </p>

      {method === 'MANUAL' && (
        <div data-testid="cw-manual">
          <p className={foot}>
            A weight names a TRANSITION end year — 2021 weights 2021&apos;s growth against
            2020&apos;s, not the 2021 level. Run a preview first to list the years this window
            admits; the first two are lag-only and carry no weight.
          </p>
          {!!weights.length &&
            <div className="mt-1 flex flex-wrap gap-1">
              {weights.slice(-24).map(e => (
                <label key={e.year} className="flex items-center gap-1 text-[10px] text-slate-600">
                  <span className="font-mono tabular-nums">{e.year}</span>
                  <input className="w-12 border border-slate-300 px-1 font-mono text-[10px] tabular-nums"
                         data-testid={`cw-weight-${e.year}`}
                         value={manual[e.year] ?? ''} placeholder={String(e.weight)}
                         onChange={ev => setManual(m => ({ ...m, [e.year]: ev.target.value }))} />
                </label>
              ))}
            </div>}
        </div>
      )}

      {err && <p className="text-[11px] text-red-800" data-testid="cw-error">{err}</p>}

      {out && (
        <>
          {/* The headline. Not the effective sample size — see this file's header. */}
          <div data-testid="cw-cost">
            <div className={label}>
              What this weighting cost · {cost?.basis}
            </div>
            <table className="w-full border-collapse text-[11px]">
              <thead>
                <tr>
                  <th className={th}>Parameter</th>
                  <th className={thr}>Uniform</th><th className={thr}>± s.e.</th><th className={thr}>t</th>
                  <th className={thr}>This fit</th><th className={thr}>± s.e.</th><th className={thr}>t</th>
                  <th className={th}>Standing under this fit</th>
                </tr>
              </thead>
              <tbody>
                {(cost?.parameters ?? []).map((r: any) => (
                  <tr key={r.parameter} className="border-b border-slate-200"
                      data-testid={`cw-param-${r.parameter}`}>
                    <td className={`${td} font-mono`}>{r.parameter}</td>
                    <td className={tdr}>{nf(r.value_uniform, 4)}</td>
                    <td className={tdr}>{r.se_uniform == null ? '—' : nf(r.se_uniform, 4)}</td>
                    <td className={tdr}>{r.t_uniform == null ? '—' : nf(r.t_uniform, 2)}</td>
                    <td className={tdr}>{nf(r.value_weighted, 4)}</td>
                    <td className={tdr}>{r.se_weighted == null ? '—' : nf(r.se_weighted, 4)}</td>
                    <td className={tdr}>{r.t_weighted == null ? '—' : nf(r.t_weighted, 2)}</td>
                    <td className={td}>
                      <span className={standing(r.t_weighted) ? 'text-amber-800' : ''}>
                        {standing(r.t_weighted) || 'beyond two standard errors'}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            {!!(cost?.fell_below_two_se ?? []).length &&
              <p className="mt-1 text-[11px] text-amber-800" data-testid="cw-fell">
                This weighting pushed {cost.fell_below_two_se.join(', ')} inside two standard
                errors of zero. {(cost.fell_below_one_se ?? []).length
                  ? `${cost.fell_below_one_se.join(', ')} ${cost.fell_below_one_se.length === 1 ? 'is' : 'are'} now inside one. `
                  : ''}
                The effective sample size does not show this on its own.
              </p>}
            <p className={`${foot} mt-1`} data-testid="cw-reading">{cost?.reading}</p>
          </div>

          <div className={statusLine} data-testid="cw-diagnostics">
            <span>effective sample {nf(out.weights?.effective_sample_size, 1)} of{' '}
              {out.weights?.effective?.length ?? '—'}</span>
            <span>·</span>
            <span>{out.weights?.positive_weight_count} transition(s) carry a positive weight</span>
            <span>·</span>
            <span data-testid="cw-likelihood">
              {out.objective_is_a_likelihood
                ? `log-likelihood ${nf(cal?.loglik, 3)}`
                : `objective ${nf(cal?.loglik, 3)} — a quasi-likelihood, not comparable with any other fit's`}
            </span>
          </div>

          {!!(out.warnings ?? []).length &&
            <ul className="list-disc pl-4 text-[11px] text-amber-800" data-testid="cw-warnings">
              {out.warnings.map((x: string) => <li key={x}>{x}</li>)}
            </ul>}

          <div data-testid="cw-forward">
            <div className={label}>Forward · this fit against the uniform fit · prices nothing</div>
            <table className="w-full border-collapse text-[11px]">
              <thead>
                <tr>
                  <th className={th}>Year</th>
                  <th className={thr}>Uniform</th><th className={thr}>5%</th><th className={thr}>95%</th>
                  <th className={thr}>This fit</th><th className={thr}>5%</th><th className={thr}>95%</th>
                  <th className={thr}>Change</th>
                </tr>
              </thead>
              <tbody>
                {(out.forward ?? []).map((f: any) => {
                  const u = (out.uniform_forward ?? []).find((x: any) => x.year === f.year)
                  const d = u?.expected ? (f.expected / u.expected - 1) * 100 : null
                  return (
                    <tr key={f.year} className="border-b border-slate-200"
                        data-testid={`cw-forward-${f.year}`}>
                      <td className={`${td} font-mono tabular-nums`}>{f.year}</td>
                      <td className={tdr}>{nf(u?.expected, 1)}</td>
                      <td className={tdr}>{nf(u?.p05, 1)}</td>
                      <td className={tdr}>{nf(u?.p95, 1)}</td>
                      <td className={tdr}>{nf(f.expected, 1)}</td>
                      <td className={tdr}>{nf(f.p05, 1)}</td>
                      <td className={tdr}>{nf(f.p95, 1)}</td>
                      <td className={tdr}>{d == null ? '—' : `${d > 0 ? '+' : ''}${nf(d, 2)}%`}</td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>

          <div data-testid="cw-weights">
            <div className={label}>
              Weight on each transition · lag-only years {(out.weights?.lag_only_years ?? []).join(', ')}
              {' '}carry none
            </div>
            <table className="w-full border-collapse text-[11px]"
                   data-testid="cw-weights-table">
              <thead>
                <tr>
                  <th className={th}>Transition</th><th className={thr}>Weight</th>
                  <th className={thr}>Level</th><th className={th}>Kind</th>
                  <th className={th}>Source</th><th className={th}>The record&apos;s own note</th>
                </tr>
              </thead>
              <tbody>
                {weights.slice().reverse().map(e => {
                  const o = notes[e.year]
                  return (
                    <tr key={e.year} className="border-b border-slate-200"
                        data-testid={`cw-weight-row-${e.year}`}>
                      <td className={`${td} font-mono tabular-nums`}>{e.year}</td>
                      <td className={tdr}>{nf(e.weight, 3)}</td>
                      <td className={tdr}>{o ? nf(o.value, 2) : '—'}</td>
                      <td className={td}>{o?.kind ?? '—'}</td>
                      <td className={td}>{o?.source ?? '—'}</td>
                      <td className={td}>{o?.note ?? ''}</td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
            <p className={`${foot} mt-1`} data-testid="cw-no-labels">
              The note column is the record&apos;s own, not a label this screen made up. A reason
              for weighting a year — that it was a pandemic, a supply shock, a normalisation — is
              a claim about the data, so it belongs on the proposal that carries the weighting,
              where somebody signs it.
            </p>
          </div>
        </>
      )}

      <div data-testid="cw-blocked">
        <div className={label}>Why there is no propose button</div>
        <ul className="list-disc pl-4 text-[11px] text-slate-600">
          {(out?.cannot_be_proposed ?? [
            'A weight configuration is a per-year vector and reference_parameter holds one value a row, so there is no key shape for it yet.',
            'index_calibration refuses a second model on the same series at the same horizon, so a reduced-LBW fit cannot be recorded beside the Gabillon one.',
          ]).map((x: string) => <li key={x}>{x}</li>)}
        </ul>
        <p className={`${foot} mt-1`} data-testid="cw-prices-nothing">
          {out?.prices_nothing ?? 'No TEA run is priced by this model. The forward in force comes '
            + 'from the Gabillon two-factor fit, and this one has no approved reference row and '
            + 'no way to be recorded.'}
          {' '}Even once it can be recorded it is{' '}
          {out?.standing_when_recordable ?? 'SENSITIVITY'} until the weights are themselves an
          approved decision.
        </p>
      </div>
    </section>
  )
}

export default CalibrationWorkbench
