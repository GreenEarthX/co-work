// Screen: Cost index record, GEX administrators (/gex-console/cost-indices)
/**
 * The one record of every cost index GEX holds (migration 136), the one place a new data point is
 * entered, and the inputs a calibration of a curve takes. R2/R3, 3 Dec 2026.
 *
 * Reads  GET  /api/v1/gex-console/cost-indices[?code=]   (GEX staff only, 403 otherwise)
 * Writes POST /api/v1/cost-index/{code}/observations     (the only write; staff only)
 *
 * Three things this screen will not do, each deliberately:
 *   · it does not edit or delete an observation. The series is append-only; a publisher's
 *     restatement is a new row citing the one it revises.
 *   · it does not run a calibration. The fit is the PF engine's, and its output is PROPOSED as
 *     index_forward_<CODE>_<PERIOD> rows for a person to approve on the GEX console.
 *   · it does not approve anything. No screen and no script approves a reference value.
 *
 * The window is shown as an INPUT, not a default, because it is the one unforced choice in the
 * calibration and it moves the answer: on the CEPCI, 1963 against 1990 moves the 2030 forward by
 * about 8.5%. The field reports how many points the chosen window actually holds against the
 * engine's minimum of 10.
 */
import { useCallback, useEffect, useMemo, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { cisoCall } from '@/features/ciso/cisoApi'
import { CalibrationWorkbench } from './CalibrationWorkbench'
import { nf, statusLine } from '@/lib/houseStyle'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'

// Local console hierarchy.
const label = 'mb-3 text-sm font-semibold text-slate-800'
const foot = 'text-xs leading-relaxed text-slate-500'
const th = 'border-b border-slate-200 bg-slate-50 px-3 py-3 text-left text-xs font-medium text-slate-500'
const thr = `${th} text-right`
const td = 'border-b border-slate-100 px-3 py-3 align-top'
const tdr = `${td} text-right font-mono tabular-nums`
const panel = 'rounded-xl border border-slate-200 bg-white p-5 shadow-sm'
const tabPanel = 'space-y-5 data-[state=inactive]:hidden'

/* eslint-disable @typescript-eslint/no-explicit-any */

const PERIOD_HINT: Record<string, string> = {
  ANNUAL: 'YYYY', QUARTERLY: 'YYYY-Qn', MONTHLY: 'YYYY-MM',
}
const inp = 'w-full border border-slate-300 rounded-md bg-white px-3 py-2 font-mono text-[13px] tabular-nums ' +
  'focus:border-teal-700 focus:outline-none focus:ring-2 focus:ring-teal-700/20 disabled:bg-slate-100 disabled:text-slate-400'
const cell = 'px-3 py-2 align-top'

type Acceptance = { ref_id: string; state: string; value_base: string | number
                   proposed_by: string; approved_by: string | null; approved_at: string | null }
type Obs = { period: string; value: string; kind: string; source: string; published_at: string | null
             revision_of: string | null; note: string | null; recorded_by: string; recorded_at: string
             acceptance?: Acceptance | null }

const blank = { period: '', value: '', kind: 'PUBLISHED', source: '', published_at: '',
                revision_of: '', note: '' }

/** Whether this observation reaches the deflator today (4 Dec 2026).
 *
 * A PUBLISHED level always does. A DERIVED one -- GEX's arithmetic on a publisher-reported change
 * -- does only where a person approved its `index_level_<CODE>_<YEAR>` row, and approving that
 * authorises USE; it never makes the level published. The kind column alone cannot say this,
 * which is why the column exists. */
function pricesARun(o: Obs): string {
  if (o.kind === 'PUBLISHED') return 'yes · published'
  const a = o.acceptance
  if (!a) return 'no · nobody has proposed accepting it'
  if (a.state === 'approved') return `yes · accepted by ${a.approved_by ?? '—'}`
  return 'no · acceptance awaits approval'
}

export function CostIndexConsolePage() {
  const [d, setD] = useState<any>(null)
  const [err, setErr] = useState<string | null>(null)
  // `?code=CEPCI` opens straight on that index. Without it the window panel -- and the
  // withdrawal it carries -- exist only after clicking an index row, so a link to this screen
  // landed on the index list and the control looked absent (4-5 Dec 2026).
  const [params, setParams] = useSearchParams()
  const [code, setCode] = useState<string | null>(params.get('code'))
  const pick = useCallback((c: string | null) => {
    setCode(c)
    setParams(q => { const n = new URLSearchParams(q); c ? n.set('code', c) : n.delete('code'); return n },
             { replace: true })
  }, [setParams])
  const [form, setForm] = useState({ ...blank })
  const [saving, setSaving] = useState(false)
  const [saveErr, setSaveErr] = useState<string | null>(null)
  const [saved, setSaved] = useState<string | null>(null)
  const [open, setOpen] = useState(false)
  const [win, setWin] = useState<{ first: string; last: string; horizon: number } | null>(null)

  const load = useCallback((c: string | null) => {
    cisoCall(`/gex-console/cost-indices${c ? `?code=${encodeURIComponent(c)}` : ''}`)
      .then(r => { setD(r); setErr(null) }).catch(e => setErr(e.message))
  }, [])
  useEffect(() => { load(code) }, [code, load])

  const indices: any[] = d?.indices ?? []
  const selected = useMemo(() => indices.find(i => i.index_code === d?.selected) ?? null,
    [indices, d?.selected])
  const cal: any = d?.calibration ?? null
  const obs: Obs[] = d?.observations ?? []
  const byCode: Record<string, any> = useMemo(
    () => Object.fromEntries(indices.map(i => [i.index_code, i])), [indices])
  // Grouped by role, with one group holding everything when the server sends no families, so a
  // payload from an older build still renders every index rather than an empty registry.
  // MUST stay above the `if (!d) return` guards below: a hook that runs on some renders and
  // not others crashes React with "Rendered more hooks than during the previous render".
  const families: any[] = useMemo(() => (
    d?.families?.length ? d.families
      : indices.length ? [{ key: 'ALL', title: 'Index registry', why: '',
                            codes: indices.map(i => i.index_code) }]
      : []), [d?.families, indices])

  // The window defaults to the whole published span, then the user moves it.
  const opts: string[] = useMemo(() => {
    const f = cal?.fields?.find((x: any) => x.name === 'window_first')
    return f?.options ?? []
  }, [cal])
  useEffect(() => {
    if (opts.length) setWin({ first: opts[0], last: opts[opts.length - 1], horizon: 5 })
    else setWin(null)
  }, [opts])
  const inWindow = useMemo(() => !win ? 0
    : opts.filter(p => p >= win.first && p <= win.last).length, [opts, win])

  const record = async () => {
    if (!selected) return
    setSaving(true); setSaveErr(null); setSaved(null)
    const body: any = { period: form.period.trim(), value: Number(form.value),
                        kind: form.kind, source: form.source.trim() }
    for (const k of ['published_at', 'revision_of', 'note'] as const) {
      const v = (form as any)[k].trim(); if (v) body[k] = v
    }
    try {
      const r = await cisoCall(`/cost-index/${encodeURIComponent(selected.index_code)}/observations`,
        undefined, { method: 'POST', body: JSON.stringify(body) })
      setSaved(`${r.period} recorded — ${r.obs_id}`)
      setForm({ ...blank }); load(selected.index_code)
    } catch (e: any) { setSaveErr(e.message) } finally { setSaving(false) }
  }

  if (err) return <div className="p-6 text-sm text-red-800" data-testid="cost-index-error">{err}</div>
  if (!d) return <div className="p-6 text-xs text-slate-500">Reading the cost index record…</div>

  const freqs = indices.reduce((a: Record<string, number>, i) => (
    { ...a, [i.frequency]: (a[i.frequency] ?? 0) + 1 }), {})
  const total = indices.reduce((a, i) => a + Number(i.observations ?? 0), 0)
  const ready = !!selected && !!form.period.trim() && !!form.value.trim() && !!form.source.trim()
    && Number(form.value) > 0 && (form.kind !== 'DERIVED' || !!form.note.trim())

  return (
    <div className="mx-auto max-w-[1400px] space-y-6 bg-slate-50/60 p-4 text-sm text-slate-700 sm:p-8" data-testid="cost-index-console">
      <div>
        <p className="mb-2 text-xs font-semibold uppercase tracking-widest text-teal-700">GEX / Reference data</p>
        <h1 className="mb-2 text-3xl font-semibold tracking-tight text-slate-900">Cost index record</h1>
        <p className="mb-5 text-sm text-slate-500">Explore cost trends, examine forward curves and maintain the observation record.</p>
        <div className={statusLine}>
          <span>{indices.length} indices</span><span>·</span>
          <span>{nf(total)} observations</span><span>·</span>
          <span>{Object.entries(freqs).map(([f, n]) => `${n} ${f.toLowerCase()}`).join(', ')}</span>
          <span>·</span><span>append-only</span>
          <span className="ml-auto font-sans">
            <Link className="underline" to="/gex-console">GEX console</Link>
            {' · '}<Link className="underline" to="/gex-console/gabillon">Gabillon parameters</Link>
          </span>
        </div>
      </div>

      <section className={panel}>
        <h2 className={label}>Index registry</h2>
        <p className="mb-4 text-sm text-slate-500">Select an index to explore its series and calibration.</p>
        <div className="overflow-x-auto">
        <table className="w-full border-collapse text-[13px]">
          <thead><tr>
            <th className={th}>Code</th><th className={th}>Label</th><th className={th}>Region</th>
            <th className={th}>Frequency</th><th className={thr}>Obs</th>
            <th className={th}>Span</th><th className={thr}>Last</th><th className={th}>Kind</th>
            <th className={th}>State</th><th className={th}>Prices a run</th>
          </tr></thead>
          {/* Grouped by what each series is FOR, not flat. Eleven rows in one list read as
              eleven alternatives, and only one of them prices anything — which is the
              confusion the estimation-window conflict grew out of. The groups and their
              reasons come from the server; it decides roles from the record. */}
          {families.map(g => (
          <tbody key={g.key} data-testid={`ci-family-${g.key}`}>
            <tr className="bg-slate-100/70">
              <th colSpan={10} className="px-3 py-2 text-left align-top">
                <span className="text-[13px] font-semibold text-slate-800">{g.title}</span>
                <span className="ml-2 font-mono text-[11px] text-slate-500">{g.codes.length}</span>
                <p className="mt-1 max-w-[110ch] text-xs font-normal text-slate-600">{g.why}</p>
              </th>
            </tr>
            {g.codes.map((code: string) => {
              const i = byCode[code]
              if (!i) return null
              const on = i.index_code === d.selected
              return (
                <tr key={i.index_code} onClick={() => pick(on ? null : i.index_code)}
                    data-testid={`ci-row-${i.index_code}`}
                    className={`cursor-pointer ${on ? 'bg-teal-50 text-teal-950 ring-1 ring-inset ring-teal-600/30' : 'hover:bg-slate-50'}`}>
                  <td className={`${td} font-mono font-semibold`}><button type="button" className="rounded text-teal-800 underline-offset-4 hover:underline focus-visible:outline focus-visible:outline-2 focus-visible:outline-teal-700" aria-pressed={on} onClick={e => { e.stopPropagation(); pick(on ? null : i.index_code) }}>{i.index_code}</button></td>
                  <td className={td}>{i.label}</td>
                  <td className={`${td} font-mono`}>{i.region}</td>
                  <td className={`${td} font-mono`}>{i.frequency}</td>

                  <td className={tdr}>{nf(Number(i.observations))}</td>
                  <td className={`${td} font-mono`}>
                    {i.first_period ? `${i.first_period}–${i.last_period}` : '—'}</td>
                  <td className={tdr}>{i.last ? nf(Number(i.last.value), 1) : '—'}</td>
                  <td className={`${td} font-mono`}>{i.last?.kind ?? '—'}</td>
                  <td className={`${td} font-mono`}>{i.state}</td>
                  {/* Never a blank: a blank in this column reads as "not checked". */}
                  <td className={td} data-testid={`ci-prices-${i.index_code}`}>
                    {i.prices_runs
                      ? <span className="font-medium text-teal-800">yes · {i.model}</span>
                      : <span className="text-slate-500">no</span>}
                  </td>
                </tr>
              )
            })}
          </tbody>))}
        </table>
        </div>
        <details className="mt-4 border-t border-slate-100 pt-4">
          <summary className="cursor-pointer text-sm font-medium text-slate-600">Publisher, basis and licensing</summary>
          <dl className="mt-4 grid gap-4 sm:grid-cols-2">
            {indices.map(i => <div key={i.index_code} className="rounded-lg bg-slate-50 p-4">
              <dt className="font-semibold text-slate-800">{i.index_code} · {i.publisher}</dt>
              <dd className="mt-1 text-sm">Basis: {i.basis}</dd>
              <dd className="mt-1 text-xs text-slate-500">{i.licence}</dd>
            </div>)}
          </dl>
        </details>
      </section>

      {selected && <section className="rounded-xl border border-teal-200 bg-teal-50/60 p-6" data-testid="ci-summary">
        <div className="flex flex-wrap items-start justify-between gap-6">
          <div>
            <p className="text-xs font-semibold uppercase tracking-widest text-teal-700">Selected index · {selected.index_code}</p>
            <h2 className="mt-2 text-xl font-semibold text-slate-900">{selected.label}</h2>
            <p className="mt-2 text-sm text-slate-600">{selected.region} · {selected.frequency} · Basis {selected.basis}</p>
            <p className="mt-3 text-xs text-slate-600">Registry state: <strong>{selected.state}</strong> · {nf(Number(selected.observations))} observations</p>
          </div>
          <div className="sm:text-right">
            <p className="text-xs font-medium text-slate-500">Latest recorded level · {selected.last?.period ?? '—'}</p>
            <p className="mt-1 font-mono text-4xl font-semibold tracking-tight text-slate-900">{selected.last ? nf(Number(selected.last.value), 1) : '—'}</p>
            <p className="mt-2 text-xs font-medium text-slate-600">{selected.last?.kind ?? 'No observation'} · Index points</p>
          </div>
        </div>
        <details className="mt-5 border-t border-teal-200 pt-4">
          <summary className="w-fit cursor-pointer rounded-md bg-teal-800 px-4 py-2 text-sm font-semibold text-white focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-teal-700">Add observation</summary>
          <section className="mt-5" data-testid="ci-new-observation">
            <div className={label}>New data point · {selected.index_code}</div>
            <table className="w-full border-collapse text-[13px]">
              <tbody>
                {([
                  ['Period', 'period', PERIOD_HINT[selected.frequency] ?? '', false],
                  ['Value', 'value', selected.basis, false],
                  ['Kind', 'kind', '', false],
                  ['Source', 'source', 'publication, table, retrieval date', false],
                  ['Published', 'published_at', 'YYYY-MM-DD, optional', false],
                  ['Revises', 'revision_of', 'obs_id of the row this restates', false],
                  ['Note', 'note', form.kind === 'DERIVED' ? 'required: how it was derived' : 'optional', false],
                ] as [string, keyof typeof blank, string, boolean][]).map(([lbl, k, hint]) => (
                  <tr key={k}>
                    <td className={`${cell} w-[88px] border-b border-slate-200 ${label}`}>{lbl}</td>
                    <td className={`${cell} border-b border-slate-200`}>
                      {k === 'kind' ? (
                        <select aria-label={lbl} className={inp} value={form.kind} data-testid="ci-kind"
                                onChange={e => setForm({ ...form, kind: e.target.value })}>
                          <option value="PUBLISHED">PUBLISHED — the publisher stated this level</option>
                          <option value="DERIVED">DERIVED — GEX computed it from a stated change</option>
                        </select>
                      ) : (
                        <input aria-label={lbl} className={inp} value={form[k]} data-testid={`ci-${k}`}
                               placeholder={hint}
                               onChange={e => setForm({ ...form, [k]: e.target.value })} />
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            <div className="mt-2 flex items-baseline gap-3">
              <button className="border border-slate-700 px-2 py-0.5 text-[13px] font-semibold
                                 disabled:border-slate-300 disabled:text-slate-400"
                      disabled={!ready || saving} onClick={record} data-testid="ci-record">
                {saving ? 'Recording…' : 'Record'}
              </button>
              {saved && <span className="text-[13px] text-slate-700" data-testid="ci-saved">{saved}</span>}
              {saveErr && <span className="text-[13px] text-red-800" data-testid="ci-save-error">{saveErr}</span>}
            </div>
            <p className={`${foot} mt-1`}>
              A DERIVED level must say how it was derived, and it does not reach a TEA run: its year
              still needs an approved forward. Nothing here edits an existing row.
            </p>
          </section>
        </details>
      </section>}

      {selected && <WindowPolicy policy={d?.window_policy} callerId={d?.caller_user_id}
                                 onDone={() => load(selected.index_code)} />}

      {/* Not inside `selected`: the admissible region belongs to the MODEL, not to one index. */}
      <BoundsPolicy policy={d?.bounds_policy} />

      {selected && <Tabs defaultValue="overview">
        <TabsList aria-label="Index workspace" className="mb-4 h-auto flex-wrap justify-start gap-1 bg-slate-100 p-1">
          <TabsTrigger value="overview">Overview</TabsTrigger>
          <TabsTrigger value="calibration">Calibration</TabsTrigger>
          <TabsTrigger value="history">Observation history</TabsTrigger>
        </TabsList>
        <TabsContent value="overview" forceMount className={tabPanel}>
          <div className={`${panel} overflow-x-auto`}>
            <ForwardCurve code={selected.index_code} frequency={selected.frequency}
                          rows={d?.calibrations ?? []} inForce={d?.forward_in_force} obs={obs} />
          </div>
        </TabsContent>
        <TabsContent value="calibration" forceMount className={tabPanel}>
          <section className={panel} data-testid="ci-calibration">
            <div className={label}>Calibration inputs</div>
            {cal?.blocked
              ? <p className="text-[13px] text-amber-800" data-testid="ci-cal-blocked">{cal.blocked}</p>
              : (
                <table className="w-full border-collapse text-[13px]">
                  <tbody>
                    <tr>
                      <td className={`${cell} w-[88px] border-b border-slate-200 ${label}`}>Window</td>
                      <td className={`${cell} border-b border-slate-200`}>
                        <div className="flex items-center gap-1">
                          <select className={inp} value={win?.first ?? ''} data-testid="ci-window-first"
                                  onChange={e => win && setWin({ ...win, first: e.target.value })}>
                            {opts.map(p => <option key={p} value={p}>{p}</option>)}
                          </select>
                          <span className="text-slate-400">→</span>
                          <select className={inp} value={win?.last ?? ''} data-testid="ci-window-last"
                                  onChange={e => win && setWin({ ...win, last: e.target.value })}>
                            {opts.map(p => <option key={p} value={p}>{p}</option>)}
                          </select>
                        </div>
                      </td>
                    </tr>
                    <tr>
                      <td className={`${cell} border-b border-slate-200 ${label}`}>Points</td>
                      <td className={`${cell} border-b border-slate-200 font-mono tabular-nums`}
                          data-testid="ci-points">
                        {inWindow} in window · {cal.derived.minimum_points} minimum
                        {inWindow < cal.derived.minimum_points &&
                          <span className="ml-2 font-sans text-red-800">the engine refuses fewer than
                            {' '}{cal.derived.minimum_points}</span>}
                      </td>
                    </tr>
                    <tr>
                      <td className={`${cell} border-b border-slate-200 ${label}`}>Horizon</td>
                      <td className={`${cell} border-b border-slate-200`}>
                        <input className={inp} type="number" min={1} max={15} value={win?.horizon ?? 5}
                               data-testid="ci-horizon"
                               onChange={e => win && setWin({ ...win, horizon: Number(e.target.value) })} />
                      </td>
                    </tr>
                    <tr>
                      <td className={`${cell} border-b border-slate-200 ${label}`}>λS</td>
                      <td className={`${cell} border-b border-slate-200`}>
                        <input className={inp} value="0" disabled data-testid="ci-lambda" />
                      </td>
                    </tr>
                  </tbody>
                </table>
              )}
            <ul className={`${foot} mt-2 space-y-1`}>
              {(cal?.fields ?? []).filter((f: any) => f.note).map((f: any) => (
                <li key={f.name}><span className="font-mono">{f.name}</span> — {f.note}</li>
              ))}
              <li data-testid="ci-proposal-note">{cal?.result_is_a_proposal}</li>
            </ul>
          </section>
          <div className={`${panel} space-y-6 overflow-x-auto`}>
      {selected && selected.frequency === 'ANNUAL' &&
        <WindowChoice code={selected.index_code} policy={d?.window_policy}
                      onProposed={() => load(selected.index_code)} />}

      {selected && <CalibrationWorkbench code={selected.index_code}
                                         frequency={selected.frequency}
                                         lastPeriod={selected.last?.period}
                                         lastValue={selected.last?.value} />}

      {selected && <Calibrations rows={d?.calibrations ?? []} />}


          </div>
        </TabsContent>
        <TabsContent value="history" forceMount className={tabPanel}>
      {selected && (
        <section className={`${panel} overflow-x-auto`} data-testid="ci-observations">
          <div className={label}>
            {selected.index_code} · {obs.length} observations, newest first
            <button className="ml-2 font-sans underline" onClick={() => setOpen(!open)}>
              {open ? 'show the latest 12' : 'show all'}
            </button>
          </div>
          <table className="w-full border-collapse text-[13px]">
            <thead><tr>
              <th className={th}>Period</th><th className={thr}>Value</th><th className={th}>Kind</th>
              <th className={th}>Source</th><th className={th}>Published</th>
              <th className={th}>Revises</th><th className={th}>Prices a run</th>
              <th className={th}>Recorded by</th><th className={th}>Note</th>
            </tr></thead>
            <tbody>
              {(open ? obs : obs.slice(0, 12)).map(o => (
                <tr key={`${o.period}-${o.recorded_at}`}>
                  <td className={`${td} font-mono`}>{o.period}</td>
                  <td className={tdr}>{nf(Number(o.value), 1)}</td>
                  <td className={`${td} font-mono ${o.kind === 'DERIVED' ? 'text-amber-800' : ''}`}>
                    {o.kind}</td>
                  <td className={`${td} max-w-[360px] truncate`} title={o.source}>{o.source}</td>
                  <td className={`${td} font-mono`}>{o.published_at ?? '—'}</td>
                  <td className={`${td} font-mono`}>{o.revision_of ? String(o.revision_of).slice(0, 8) : '—'}</td>
                  <td className={td} data-testid={`ci-obs-prices-${o.period}`}>{pricesARun(o)}</td>
                  <td className={td}>{o.recorded_by}</td>
                  <td className={`${td} max-w-[280px] truncate`} title={o.note ?? ''}>{o.note ?? '—'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      )}


        </TabsContent>
      </Tabs>}

      <details className={panel}>
        <summary className="cursor-pointer font-semibold text-slate-700">Methodology · what this record does and does not price</summary>
        <ul className={`${foot} space-y-1`} data-testid="ci-notes">
          {(d.notes ?? []).map((n: string, i: number) => <li key={i}>· {n}</li>)}
        </ul>
      </details>
    </div>
  )
}

/** The calibration runs recorded for this index (R6, migration 137).
 *
 * Read only, and append-only underneath: a re-calibration is a new row. The point of the panel
 * is that the forward's five numbers are not the answer to "why this number?" — the window, n,
 * the log-likelihood, each parameter with its standard error, which sat on a bound, and the hash
 * of the series fitted are. A run marked SENSITIVITY informed the choice of window and was never
 * proposed from; it is shown because the window is the decision.
 *
 * Nothing is computed here, the on-bound and standard-error reading included: it comes from
 * `index_calibration.identified` on the server.
 */
/**
 * The estimation window, as a decision on record (R4, 4 Dec 2026).
 *
 * A Gabillon fit takes no window parameter — the window IS which points are sent — and it moves
 * the answer: on the CEPCI, 1963 against 1990 moves the 2030 forward by about 8.5%. So it is an
 * approved reference row, and this panel reports which, or that none is approved yet. It does not
 * approve: the approval control is the reference-values screen, as for every other row.
 *
 * The four states come from the server (`index_calibration.window_policy`) and are shown as they
 * are. CONFLICT is two rows approved at once, which is not a choice — nothing here picks one.
 */
function WindowPolicy({ policy, callerId, onDone }:
  { policy: any; callerId?: string | null; onDone: () => void }) {
  const [busy, setBusy] = useState<string | null>(null)
  const [why, setWhy] = useState<Record<string, string>>({})
  const [wErr, setWErr] = useState<string | null>(null)
  const [wOk, setWOk] = useState<string | null>(null)
  if (!policy) return null
  const w = policy.window
  const tone = policy.state === 'APPROVED' ? '' : 'text-amber-800'
  const approved: any[] = policy.approved ?? (w ? [w] : [])

  // Withdrawing is NOT done on this console: it posts to the reference router, like approving,
  // because this console is GET-only and a test pins that. Migration 139 and the server both
  // refuse anyone but the approver; the button is simply not offered where it would be refused.
  const withdraw = async (ref: string) => {
    const reason = (why[ref] ?? '').trim()
    if (!reason) { setWErr('Say why: a withdrawal with no reason records nothing.'); return }
    setBusy(ref); setWErr(null); setWOk(null)
    try {
      // Say what the SERVER recorded, not that the click happened. Two attempts on 4-5 Dec
      // reported as done left the rows approved and wrote no reference_version, and with a
      // silent success there was no way to tell a refusal from a click that never fired.
      const r: any = await cisoCall(`/reference/parameters/${ref}/withdraw`, undefined,
        { method: 'POST', body: JSON.stringify({ reason }) })
      const row = r?.parameter ?? {}
      if (row.state !== 'withdrawn') {
        setWErr(`The server answered but the row is ${row.state ?? 'unchanged'}, not withdrawn.`)
      } else {
        setWOk(`${row.parameter_key} withdrawn by ${row.withdrawn_by}`
               + `${r?.version?.version_number ? ` — reference version ${r.version.version_number}` : ''}`)
      }
      setWhy(q => ({ ...q, [ref]: '' })); onDone()
    } catch (e: any) { setWErr(e.message) } finally { setBusy(null) }
  }

  return (
    <section className={`${panel} border-l-4 border-l-teal-700 overflow-x-auto`} data-testid="ci-window-policy">
      <div className={label}>Estimation window · the decision behind every forward</div>
      <div className={`text-[13px] ${tone}`} data-testid="ci-window-state">
        {policy.state === 'APPROVED'
          ? <>
              <span className="font-mono">{w.parameter_key}</span> — {w.terms}
              {w.deflator_code && <> against <span className="font-mono">{w.deflator_code}</span></>}
              , window from <span className="font-mono tabular-nums">{w.window_first}</span>
              {' '}to the last observation on record. Examined{' '}
              <span className="font-mono tabular-nums">
                {w.windows_examined?.[0]}–{w.windows_examined?.[1]}
              </span>
              . Approved by {w.decided_by ?? 'unrecorded'}{w.decided_at ? ` on ${w.decided_at}` : ''}.
            </>
          : <>{policy.state}: {policy.message}</>}
      </div>
      {approved.length > 1 && (
        <p className="mt-1 text-[13px] text-amber-800" data-testid="ci-window-conflict-help">
          Two windows in force is not a choice and nothing picks between them. Withdraw all but
          the one you meant — each row can only be withdrawn by the person who approved it.
        </p>
      )}
      {!!approved.length && (
        <table className="mt-2 w-full border-collapse text-[13px]" data-testid="ci-window-in-force">
          <thead><tr>
            <th className={th}>In force</th><th className={th}>Terms</th>
            <th className={thr}>Window from</th><th className={th}>Approved by</th>
            <th className={th}>{approved.length > 1 ? 'Withdraw' : ''}</th>
          </tr></thead>
          <tbody>
            {approved.map((a: any) => (
              <tr key={a.ref_id} className="border-b border-slate-200 align-top"
                  data-testid="ci-window-approved">
                <td className={`${td} font-mono`}>{a.parameter_key}</td>
                <td className={td}>
                  {a.terms}
                  {a.deflator_code && <div className={`${foot} font-mono`}>÷ {a.deflator_code}</div>}
                </td>
                <td className={`${tdr} tabular-nums`}>{a.window_first}</td>
                <td className={td}>{a.decided_by ?? 'unrecorded'}</td>
                <td className={td}>
                  {a.decided_by && callerId && a.decided_by === callerId ? (
                    <div className="flex gap-1">
                      <input className={inp} placeholder="Reason" value={why[a.ref_id] ?? ''}
                             data-testid={`ci-window-why-${a.ref_id}`}
                             onChange={e => setWhy(q => ({ ...q, [a.ref_id]: e.target.value }))} />
                      <button type="button" disabled={busy === a.ref_id}
                              data-testid={`ci-window-withdraw-${a.ref_id}`}
                              className="whitespace-nowrap border border-slate-300 px-2 py-0.5
                                         text-[13px] hover:bg-slate-100 disabled:text-slate-400"
                              onClick={() => withdraw(a.ref_id)}>Withdraw</button>
                    </div>
                  ) : a.decided_by ? (
                    <span className={foot}>only {a.decided_by} may withdraw it</span>
                  ) : null}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {wErr && <p className="mt-1 text-[13px] text-red-800" data-testid="ci-window-withdraw-error">{wErr}</p>}
      {wOk && <p className="mt-1 text-[13px] text-green-800" data-testid="ci-window-withdraw-ok">{wOk}</p>}
      {!!(policy.proposed ?? []).length && (
        <table className="mt-2 w-full border-collapse text-[13px]">
          <thead><tr>
            <th className={th}>Candidate</th><th className={th}>Terms</th>
            <th className={thr}>Window from</th><th className={th}>Examined</th>
            <th className={th}>Proposed by</th>
          </tr></thead>
          <tbody>
            {policy.proposed.map((c: any) => (
              <tr key={c.ref_id} className="border-b border-slate-200 align-top"
                  data-testid="ci-window-candidate">
                <td className={`${td} font-mono`}>{c.parameter_key}</td>
                <td className={td}>
                  {c.terms}
                  {c.deflator_code && <div className={`${foot} font-mono`}>÷ {c.deflator_code}</div>}
                </td>
                <td className={`${tdr} tabular-nums`}>{c.window_first}</td>
                <td className={`${td} font-mono tabular-nums`}>
                  {c.windows_examined?.[0]}–{c.windows_examined?.[1]}
                </td>
                <td className={td}>{c.proposed_by}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      <p className={`${foot} mt-2`}>
        The candidates are mutually exclusive: approving one chooses the terms as well as the
        window. Approve exactly one — two approved at once is a conflict, and every script that
        would fit refuses rather than choose between them.
      </p>
    </section>
  )
}

/**
 * The admissible region a calibration may return a parameter in (141, 6 Dec 2026).
 *
 * Shown here and not only on the reference-values screen because this is where somebody reads a
 * fit and sees "on a bound" beside a parameter. Until these rows are approved that phrase means
 * "sitting on a number nobody approved", and the band's width — which funding.index_exposure
 * prices construction at the top of — depends on it.
 *
 * It approves nothing: approval and withdrawal are the reference router's, as for every other
 * row. PARTIAL is shown as its own state, not rounded up to APPROVED: a half-approved region is
 * not used at all.
 */
function BoundsPolicy({ policy }: { policy: any }) {
  if (!policy) return null
  const approved: any[] = policy.approved ?? []
  const pairs = new Map<string, { min?: any; max?: any }>()
  for (const r of [...approved, ...(policy.proposed ?? [])]) {
    const e = pairs.get(r.parameter) ?? {}
    pairs.set(r.parameter, { ...e, [r.side]: r })
  }
  const tone = policy.state === 'APPROVED' ? '' : 'text-amber-800'
  return (
    <section className={`${panel} overflow-x-auto`} data-testid="ci-bounds-policy">
      <div className={label}>
        Calibration bounds · {policy.model} · the region a fit may return a parameter in
      </div>
      <div className={`text-[13px] ${tone}`} data-testid="ci-bounds-state">
        {policy.state === 'APPROVED'
          ? <>All {approved.length} endpoints approved. Every calibration is fitted in this region
              and records that it was (<span className="font-mono">bounds_basis: APPROVED</span>).</>
          : <>{policy.state}: {policy.message}</>}
      </div>
      {!!pairs.size && (
        <table className="mt-2 w-full border-collapse text-[13px]" data-testid="ci-bounds-table">
          <thead><tr>
            <th className={th}>Parameter</th><th className={thr}>Lowest</th>
            <th className={thr}>Highest</th><th className={th}>State</th>
            <th className={th}>Decided by</th>
          </tr></thead>
          <tbody>
            {[...pairs.entries()].map(([param, e]) => {
              const row = e.min ?? e.max
              const states = [e.min?.state, e.max?.state].filter(Boolean)
              const state = states.length === 2 && states[0] === states[1]
                ? states[0] : states.join(' / ') || '—'
              return (
                <tr key={param}>
                  <td className={`${td} font-mono`}>{param}</td>
                  <td className={tdr}>{e.min ? e.min.value : '—'}</td>
                  <td className={tdr}>{e.max ? e.max.value : '—'}</td>
                  <td className={td}>{state}</td>
                  <td className={td}>
                    {e.min?.decided_by ?? e.max?.decided_by
                      ?? `proposed by ${row?.proposed_by ?? 'unrecorded'}`}
                  </td>
                </tr>
              )
            })}
          </tbody>
        </table>
      )}
      <p className={`${foot} mt-2`} data-testid="ci-bounds-note">
        These are not only a guard against a degenerate optimum. On the CEPCI record both edges of
        the widened 2030 band are produced by vectors sitting on three of them at once, so the
        band's width is set by these endpoints and not by the series — and construction is priced
        at the top of that band. A parameter a fit leaves ON a bound is not an estimate from the
        data. Approving them records the status quo so that changing it has a before and an after;
        until the whole set is approved the engine's own declared defaults apply and each
        calibration says so.
      </p>
    </section>
  )
}


function Calibrations({ rows }: { rows: any[] }) {
  if (!rows.length) {
    return (
      <section data-testid="ci-calibrations-none">
        <div className={label}>Calibrations on record</div>
        <p className={foot}>
          None. A forward of this index proposed before 4 December 2026 states its fit in prose in
          the proposal's source, not as a record.
        </p>
      </section>
    )
  }
  return (
    <section data-testid="ci-calibrations">
      <div className={label}>Calibrations on record · newest first · append-only</div>
      <table className="w-full border-collapse text-[13px]">
        <thead>
          <tr>
            <th className={th}>Standing</th><th className={th}>Terms</th>
            <th className={th}>Window</th><th className={thr}>n</th>
            <th className={thr}>log L</th><th className={thr}>Horizon</th>
            <th className={th}>Parameters · value ± standard error</th>
            <th className={th}>Series sha256</th><th className={th}>Engine</th>
            <th className={th}>Run</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((c: any) => {
            const id = c.identified ?? {}
            const ps = Object.entries(id.parameters ?? {})
            return (
              <tr key={c.calibration_id} className="border-b border-slate-200 align-top"
                  data-testid={`ci-cal-${c.standing}`}>
                <td className={td}>
                  {c.standing}
                  {c.standing === 'SENSITIVITY' &&
                    <div className={foot}>never proposed from</div>}
                </td>
                <td className={td} data-testid={`ci-cal-terms-${c.standing}`}>
                  {c.terms ?? 'NOMINAL'}
                  {c.deflator_code &&
                    <div className={`${foot} font-mono`} title={c.deflator_sha256}>
                      ÷ {c.deflator_code} · {String(c.deflator_sha256 ?? '').slice(0, 12)}
                    </div>}
                  {c.terms === 'REAL' &&
                    <div className={foot}>constant money · needs an inflation view</div>}
                </td>
                <td className={`${td} font-mono tabular-nums`}>
                  {c.window_first}–{c.window_last}
                </td>
                <td className={tdr}>{c.observations}</td>
                <td className={tdr}>{nf(c.loglik, 2)}</td>
                <td className={tdr}>{c.horizon_years}y</td>
                <td className={td}>
                  <div className="font-mono tabular-nums leading-5">
                    {ps.map(([k, p]: [string, any]) => (
                      <div key={k} data-testid={`ci-param-${c.standing}-${k}`}>
                        {k} {nf(p.value, 4)}
                        {p.on_a_bound
                          ? <span className="ml-1 font-sans text-amber-800">on bound · not estimated</span>
                          : p.standard_error == null
                            ? <span className="ml-1 font-sans text-amber-800">no standard error</span>
                            : <> ± {nf(p.standard_error, 4)}
                                {p.distinguishable_from_zero === false &&
                                  <span className="ml-1 font-sans text-amber-800">
                                    standard error ≥ estimate</span>}
                              </>}
                      </div>
                    ))}
                  </div>
                  {!!(id.drivers_unidentified ?? []).length &&
                    <div className={`${foot} mt-1 text-amber-800`}
                         data-testid={`ci-drivers-${c.standing}`}>
                      Forward drivers not estimated from the data:{' '}
                      {id.drivers_unidentified.join(', ')}. {id.note}
                    </div>}
                  {c.filtered_level != null &&
                    <div className={`${foot} mt-1`}>
                      Filtered long-term level {nf(c.filtered_level, 1)} against a last observation
                      {' '}of {nf(c.last_observed, 1)}.
                    </div>}
                </td>
                <td className={`${td} font-mono`} title={c.series_sha256}>
                  {String(c.series_sha256).slice(0, 12)}
                </td>
                <td className={td}>{c.engine}</td>
                <td className={td}>
                  <div>{c.calibrated_at}</div>
                  <div className={foot}>{c.recorded_by}</div>
                  <div className={`${foot} font-mono`} title={c.calibration_id}>
                    {String(c.calibration_id).slice(0, 8)}
                  </div>
                </td>
              </tr>
            )
          })}
        </tbody>
      </table>
      <p className={`${foot} mt-2`}>
        The window is an input, not a default: it is chosen by choosing which points are sent, and
        the series hash is what pins it — a restated level inside the window changes the fit while
        leaving both years identical.
      </p>
    </section>
  )
}

/* ── The curve (7 Dec 2026) ───────────────────────────────────────────────────────────────────
 *
 * Until today the console held the forward as five numbers in a table and the fit as five more.
 * Nobody could see the shape of either, and nothing on any screen put the curve a calibration
 * PRODUCED beside the rows actually IN FORCE -- which on the CEPCI are two different curves: the
 * approved rows come from the 1990-2024 fit (2030 = 914.8) and the 63-point BASIS calibration says
 * 964.7, a 5.45% gap that flows straight into `funding.index_exposure`.
 *
 * So both are drawn, and the one that prices runs is named. Three rules:
 *   · a calibration's curve is never drawn as though it priced anything. It is labelled PROPOSED
 *     or NOT IN FORCE, and the in-force line is a different colour and carries its own band.
 *   · a REAL-terms fit is NOT PLOTTED on this axis at all. Its forward is in constant money, so
 *     its level is not the index's level; drawing the two together would be a lie in a picture
 *     that no caption undoes. Its figures are listed, labelled, and not compared.
 *   · the band is the one the calibration recorded, with its basis stated. Where `band_basis` is
 *     PARAMETER_ENVELOPE the wider envelope is drawn outside the conditional band; where it is
 *     null -- which it is for every calibration recorded before 6 Dec 2026 -- the screen says the
 *     band is conditional on the fitted parameters and that nothing wider was recorded, rather
 *     than showing the narrow band as if it were the whole uncertainty.
 *
 * Nothing is computed here but pixels: every value is read from the record.
 */
const CINK = '#0f172a', CMUTED = '#64748b', CRULE = '#cbd5e1', CFORCE = '#2f6690', CACC = '#b45309'
const CFONT = { fontFamily: 'ui-monospace, SFMono-Regular, Menlo, monospace', fontSize: 10 }
const RECENT_YEARS = 20
const HORIZONS = [1, 3, 5, 10, 15]

type Hist = { year: number; value: number; kind: string }
type Fwd = { year: number; expected: number; p05: number; p95: number
             p05_envelope?: number; p95_envelope?: number }

function ForwardCurve({ code, frequency, rows, inForce, obs }:
  { code: string; frequency: string; rows: any[]; inForce: any; obs: Obs[] }) {
  // BASIS first: it is the only standing a forward is ever proposed from.
  const cals = useMemo(() => [...rows].sort((a, b) =>
    (a.standing === 'BASIS' ? 0 : 1) - (b.standing === 'BASIS' ? 0 : 1)), [rows])
  const [pickId, setPickId] = useState<string | null>(null)
  const [whole, setWhole] = useState(false)
  // The horizon is the reader's, over the ENGINE's whole range (1-15). Up to the horizon the
  // calibration recorded, the curve is the record. Beyond it the record simply has no answer, so
  // rather than cap the reader we RE-RUN the same model on the same window through
  // /window-preview (which records nothing) and say, on the screen, that those years were
  // computed now and are not on record. Capping was the wrong call: it refused a reasonable
  // question instead of answering it with its provenance attached.
  const [horizon, setHorizon] = useState<number | null>(null)
  const [extra, setExtra] = useState<any>(null)
  const [extraErr, setExtraErr] = useState<string | null>(null)
  const [extraBusy, setExtraBusy] = useState(false)
  const cal = useMemo(() => cals.find(c => c.calibration_id === pickId) ?? cals[0] ?? null,
    [cals, pickId])

  const hist: Hist[] = useMemo(() => obs
    .filter(o => /^\d{4}$/.test(o.period) && !o.revision_of)
    .map(o => ({ year: Number(o.period), value: Number(o.value), kind: o.kind }))
    .sort((a, b) => a.year - b.year), [obs])

  const fwd: Fwd[] = useMemo(() => {
    const f: any[] = cal?.forward ?? []
    const env: any[] = cal?.forward_envelope?.forward ?? []
    return f.map(r => ({ ...r, ...(env.find(e => e.year === r.year) ?? {}) }))
      .sort((a, b) => a.year - b.year)
  }, [cal])

  const recordedHorizon = Math.max(fwd.length, 0)
  const shown = horizon ?? recordedHorizon ?? 5
  const beyond = shown > recordedHorizon

  const wantFirst = cal?.window_first, wantDefl = cal?.deflator_code
  useEffect(() => {
    if (!beyond || !wantFirst) { setExtra(null); setExtraErr(null); return }
    let dead = false
    setExtraBusy(true); setExtraErr(null)
    const q = new URLSearchParams({ first_year: String(wantFirst), horizon_years: String(shown) })
    if (wantDefl) q.set('deflator', String(wantDefl))
    cisoCall(`/gex-console/cost-indices/${encodeURIComponent(code)}/window-preview?${q}`)
      .then((r: any) => { if (!dead) setExtra(r) })
      .catch((e: any) => { if (!dead) { setExtra(null); setExtraErr(e.message) } })
      .finally(() => { if (!dead) setExtraBusy(false) })
    return () => { dead = true }
  }, [code, beyond, shown, wantFirst, wantDefl])

  // Over the years the record also holds, the re-run must REPRODUCE it: same series, same
  // window, same bounds, same model. If it does not, the two are not the same fit and the
  // screen says so rather than drawing the longer one as if it were the record extended.
  const reruns: Fwd[] = useMemo(() => (extra?.forward ?? []).map((r: any) => ({ ...r })), [extra])
  const drift = useMemo(() => {
    if (!reruns.length || !fwd.length) return null
    let worst = 0
    for (const a of fwd) {
      const b = reruns.find(r => r.year === a.year)
      if (b?.expected && a.expected) worst = Math.max(worst, Math.abs(b.expected / a.expected - 1))
    }
    return worst * 100
  }, [reruns, fwd])

  const fwdShown = useMemo(
    () => (beyond && reruns.length ? reruns : fwd).slice(0, shown), [beyond, reruns, fwd, shown])
  const lastShownYear = fwdShown.length ? fwdShown[fwdShown.length - 1].year : null
  const force: any[] = useMemo(() => (inForce?.rows ?? [])
    .filter((r: any) => lastShownYear == null || Number(r.year) <= lastShownYear),
    [inForce, lastShownYear])

  if (frequency !== 'ANNUAL') {
    return (
      <section data-testid="ci-forward-nonannual">
        <div className={label}>Calibrated forward curve · {code}</div>
        <p className={foot}>
          Not drawn. {code} is {String(frequency).toLowerCase()} and nothing collapses a non-annual
          index to years, so it has no forward to draw (`cost_index.annual_series` refuses to guess).
        </p>
      </section>
    )
  }
  if (!cal) {
    return (
      <section data-testid="ci-forward-none">
        <div className={label}>Calibrated forward curve · {code}</div>
        <p className={foot}>
          No calibration is on record for {code}, so there is no curve to draw.
          {force.length
            ? ` ${force.length} forward row${force.length === 1 ? '' : 's'} are nevertheless IN FORCE
                and price runs today; their fit is stated in prose in each proposal's source, not as
                a record.`
            : ' No forward row is in force either.'}
        </p>
      </section>
    )
  }

  const real = cal.terms === 'REAL'
  const plot = real ? [] : fwdShown                  // a constant-money curve is not on this axis
  const span = whole ? hist : hist.slice(-RECENT_YEARS)
  const xs = [...span.map(p => p.year), ...plot.map(p => p.year), ...force.map(r => r.year)]
  const vals = [
    ...span.map(p => p.value),
    ...plot.flatMap(p => [p.p05, p.p95, p.expected, p.p05_envelope, p.p95_envelope]),
    ...force.flatMap(r => [r.value, r.low, r.high]),
  ].filter((v): v is number => v != null && Number.isFinite(Number(v))).map(Number)
  if (!xs.length || vals.length < 2) {
    return (
      <section data-testid="ci-forward-empty">
        <div className={label}>Calibrated forward curve · {code}</div>
        <p className={foot}>Nothing to draw: the record holds no annual level in this span.</p>
      </section>
    )
  }
  const y0 = Math.min(...xs), y1 = Math.max(...xs)
  const lo = Math.floor(Math.min(...vals) / 50) * 50, hi = Math.ceil(Math.max(...vals) / 50) * 50
  const W = 720, H = 300, L = 46, R = 104, T = 16, B = 32
  const pw = W - L - R, ph = H - T - B
  const xv = (y: number) => L + ((y - y0) / Math.max(y1 - y0, 1)) * pw
  const yv = (v: number) => T + ph - ((v - lo) / Math.max(hi - lo, 1)) * ph
  const line = (ps: { year: number; v: number }[]) =>
    ps.map((p, i) => `${i ? 'L' : 'M'}${xv(p.year)} ${yv(p.v)}`).join(' ')
  const area = (ps: Fwd[], loK: keyof Fwd, hiK: keyof Fwd) => {
    const ok = ps.filter(p => p[loK] != null && p[hiK] != null)
    if (ok.length < 2) return ''
    return `M${ok.map(p => `${xv(p.year)} ${yv(Number(p[hiK]))}`).join(' L')} ` +
           `L${[...ok].reverse().map(p => `${xv(p.year)} ${yv(Number(p[loK]))}`).join(' L')} Z`
  }
  const lastHist = span[span.length - 1]
  // The forward starts at the last recorded level, not in mid-air.
  const stem = lastHist ? [{ year: lastHist.year, v: lastHist.value }] : []
  const ticks = [0, 1, 2, 3, 4].map(i => Math.round(lo + ((hi - lo) * i) / 4))
  const lastF = plot[plot.length - 1], lastInForce = force[force.length - 1]
  const gap = lastF && lastInForce && lastInForce.value
    ? (lastF.expected / Number(lastInForce.value) - 1) * 100 : null

  return (
    <section data-testid="ci-forward-curve" className="space-y-2">
      <div className={label}>Calibrated forward curve · {code}</div>
      <div className={statusLine}>
        <span>{cal.standing} · {cal.window_first}–{cal.window_last} · n={cal.observations}</span>
        <span>·</span><span>{cal.terms ?? 'NOMINAL'}</span>
        <span>·</span>
        <span data-testid="ci-forward-horizon-state">
          {shown === recordedHorizon
            ? `horizon ${recordedHorizon}y as recorded`
            : shown < recordedHorizon
              ? `showing ${shown}y of the ${recordedHorizon}y recorded`
              : `${shown}y · ${recordedHorizon}y recorded, the rest computed now`}
        </span>
        <span>·</span>
        <span data-testid="ci-forward-in-force-state">
          {force.length ? `${force.length} row${force.length === 1 ? '' : 's'} in force` : 'nothing in force'}
        </span>
        {inForce?.deprecated_key &&
          <><span>·</span><span className="text-amber-800">in force under the deprecated
            cepci_forward_ key</span></>}
      </div>

      <div className="flex flex-wrap items-center gap-2 text-[13px]">
        {cals.map(c => (
          <button key={c.calibration_id} type="button"
                  data-testid={`ci-forward-pick-${String(c.calibration_id).slice(0, 8)}`}
                  onClick={() => setPickId(c.calibration_id)}
                  className={`border px-2 py-0.5 font-mono tabular-nums ${
                    c.calibration_id === cal.calibration_id
                      ? 'border-slate-700 bg-slate-800 text-white'
                      : 'border-slate-300 text-slate-700 hover:border-slate-500'}`}>
            {c.standing === 'BASIS' ? 'BASIS' : 'sens.'} {c.window_first}–{c.window_last}
            {' '}n={c.observations} {c.terms === 'REAL' ? `÷${c.deflator_code}` : 'nom'}
          </button>
        ))}
        <button type="button" data-testid="ci-forward-span" onClick={() => setWhole(w => !w)}
                className="border border-slate-300 px-2 py-0.5 text-slate-700 hover:border-slate-500">
          {whole ? `last ${RECENT_YEARS} years` : `whole record (${hist.length} points)`}
        </button>
      </div>

      {recordedHorizon > 0 && (
        <div className="flex flex-wrap items-center gap-2 text-[13px]" data-testid="ci-forward-horizon">
          <span className={label}>Forward horizon</span>
          {HORIZONS.concat(HORIZONS.includes(recordedHorizon) ? [] : [recordedHorizon])
                   .sort((a, b) => a - b).map(h => (
            <button key={h} type="button" data-testid={`ci-forward-horizon-${h}`}
                    onClick={() => setHorizon(h)}
                    className={`border px-2 py-0.5 font-mono tabular-nums ${h === shown
                      ? 'border-slate-700 bg-slate-800 text-white'
                      : h <= recordedHorizon
                        ? 'border-slate-300 text-slate-700 hover:border-slate-500'
                        : 'border-dashed border-slate-400 text-slate-600 hover:border-slate-600'}`}>
              {h}y{h === recordedHorizon ? ' · recorded' : ''}
            </button>
          ))}
          <span className={foot} data-testid="ci-forward-horizon-cap">
            Solid to {recordedHorizon}y: that is what this calibration recorded. Dashed beyond it:
            the same model on the same window, re-run now through the engine and recorded nowhere.
            The engine accepts 1 to 15 years.
          </span>
        </div>
      )}

      {beyond && (
        <p className={`${foot} ${extraErr ? 'text-red-800' : 'text-amber-800'}`}
           data-testid="ci-forward-beyond">
          {extraErr
            ? `Beyond ${recordedHorizon}y nothing is drawn: the engine could not re-run this
               window — ${extraErr}. An empty curve would read as "no forecast"; this is "no
               answer was obtained".`
            : extraBusy
              ? `Re-running the ${cal.window_first}–${cal.window_last} fit to ${shown} years…`
              : reruns.length
                ? `Years ${recordedHorizon + 1}–${shown} are COMPUTED NOW, not on record: the same
                   model on the same ${cal.observations}-point window, through
                   /pf/index/forward, recording nothing. Only an approved
                   index_forward_${code}_<YEAR> row prices a run, and none exists past
                   ${recordedHorizon === 0 ? '—' : fwd[fwd.length - 1]?.year}.`
                : 'No longer fit was returned.'}
          {drift != null && (
            <span data-testid="ci-forward-drift">
              {' '}Over the years the record also holds it reproduces it to {nf(drift, 4)}%
              {drift < 0.01
                ? ' — the same fit, carried further.'
                : ' — NOT the same fit: read the two as different calibrations.'}
            </span>
          )}
        </p>
      )}

      {real && (
        <p className={`${foot} text-amber-800`} data-testid="ci-forward-real">
          This fit is in REAL terms, deflated by {cal.deflator_code}. Its forward is in constant
          money, so its level is not {code}&apos;s level and it is NOT plotted on this axis and NOT
          compared with the rows in force. Turning it into a nominal index needs an inflation view,
          and nothing in the platform carries one.
        </p>
      )}

      <figure className="m-0" style={{ maxWidth: 860 }}>
        <svg viewBox={`0 0 ${W} ${H}`} width="100%" role="img" data-testid="ci-forward-svg"
             aria-label={`${code}: recorded levels, the ${cal.standing} calibration's forward and its band, and the forward rows in force`}
             style={CFONT}>
          {ticks.map(t => (
            <g key={t}>
              <line x1={L} x2={L + pw} y1={yv(t)} y2={yv(t)} stroke={CRULE} strokeWidth={0.5}
                    strokeDasharray={t === ticks[0] || t === ticks[ticks.length - 1] ? undefined : '2 3'} />
              <text x={L - 4} y={yv(t) + 3} textAnchor="end" fill={CMUTED}>{nf(t, 0)}</text>
            </g>
          ))}
          {/* Where the record stops and every curve becomes a forecast. Without it the dashed
              line and the solid one read as one series measured throughout. */}
          {lastHist && (
            <g data-testid="ci-forward-boundary">
              <line x1={xv(lastHist.year)} x2={xv(lastHist.year)} y1={T} y2={T + ph}
                    stroke={CMUTED} strokeWidth={0.75} strokeDasharray="2 2" />
              <text x={xv(lastHist.year) - 4} y={T + 8} textAnchor="end" fill={CMUTED}>RECORDED</text>
              <text x={xv(lastHist.year) + 4} y={T + 8} textAnchor="start" fill={CMUTED}>FORECAST</text>
            </g>
          )}
          {/* The envelope sits OUTSIDE the conditional band, so it is drawn first and lighter. */}
          {area(plot, 'p05_envelope', 'p95_envelope') &&
            <path data-testid="ci-forward-envelope-area" d={area(plot, 'p05_envelope', 'p95_envelope')}
                  fill={CMUTED} opacity={0.14} />}
          {area(plot, 'p05', 'p95') &&
            <path data-testid="ci-forward-band-area" d={area(plot, 'p05', 'p95')}
                  fill={CMUTED} opacity={0.28} />}
          {/* Recorded levels. A DERIVED one is hollow: it is history, and it prices nothing until
              its index_level_<CODE>_<YEAR> row is approved. */}
          <path d={line(span.map(p => ({ year: p.year, v: p.value })))} fill="none"
                stroke={CINK} strokeWidth={1.5} />
          {span.filter(p => p.kind === 'DERIVED').map(p => (
            <circle key={`d-${p.year}`} data-testid="ci-forward-derived-point"
                    cx={xv(p.year)} cy={yv(p.value)} r={2.6} fill="#ffffff" stroke={CACC} strokeWidth={1.2} />
          ))}
          {plot.length > 0 && (
            <>
              <path data-testid="ci-forward-expected" strokeDasharray="4 3" fill="none"
                    stroke={CINK} strokeWidth={1.5}
                    d={line([...stem, ...plot.slice(0, recordedHorizon)
                                           .map(p => ({ year: p.year, v: p.expected }))])} />
              {plot.length > recordedHorizon &&
                <path data-testid="ci-forward-computed-now" strokeDasharray="1 3" fill="none"
                      stroke={CINK} strokeWidth={1.5}
                      d={line(plot.slice(Math.max(recordedHorizon - 1, 0))
                                  .map(p => ({ year: p.year, v: p.expected })))} />}
            </>
          )}
          {force.length > 0 && (
            <>
              <path data-testid="ci-forward-in-force-line" fill="none" stroke={CFORCE} strokeWidth={1.75}
                    d={line([...stem, ...force.map(r => ({ year: r.year, v: Number(r.value) }))])} />
              {force.filter(r => r.low != null && r.high != null).map(r => (
                <g key={`f-${r.year}`} data-testid="ci-forward-in-force-whisker">
                  <line x1={xv(r.year)} x2={xv(r.year)} y1={yv(Number(r.low))} y2={yv(Number(r.high))}
                        stroke={CFORCE} strokeWidth={0.75} />
                  <line x1={xv(r.year) - 3} x2={xv(r.year) + 3} y1={yv(Number(r.low))} y2={yv(Number(r.low))} stroke={CFORCE} />
                  <line x1={xv(r.year) - 3} x2={xv(r.year) + 3} y1={yv(Number(r.high))} y2={yv(Number(r.high))} stroke={CFORCE} />
                </g>
              ))}
            </>
          )}
          {endLabels([
            ...(lastF ? [[`${cal.standing === 'BASIS' ? 'proposed' : 'sensitivity'} ${nf(lastF.expected, 0)}`,
                          yv(lastF.expected), CINK] as [string, number, string]] : []),
            ...(lastInForce ? [[`in force ${nf(Number(lastInForce.value), 0)}`,
                                yv(Number(lastInForce.value)), CFORCE] as [string, number, string]] : []),
          ], L + pw + 6, T + 4, T + ph + 3)}
          {span.filter((_, i, a) => i % Math.max(Math.ceil(a.length / 8), 1) === 0)
               .concat(plot.length ? [{ year: plot[plot.length - 1].year, value: 0, kind: '' }] : [])
               .map(p => (
            <text key={`x-${p.year}`} x={xv(p.year)} y={H - B + 12} textAnchor="middle" fill={CMUTED}>
              {p.year}
            </text>
          ))}
          <text x={L} y={H - 2} fill={CMUTED}>
            year · index points · recorded levels solid (a DERIVED one ringed); this calibration&apos;s
            forward dashed with its band shaded (dotted where it was computed now rather than
            recorded); the rows IN FORCE in blue with their own band
          </text>
        </svg>
      </figure>

      <table className="w-full border-collapse text-[13px]" data-testid="ci-forward-table">
        <thead>
          <tr>
            <th className={th}>Year</th>
            <th className={thr}>In force</th><th className={thr}>Its 5%</th><th className={thr}>Its 95%</th>
            <th className={thr}>This fit</th><th className={thr}>5%</th><th className={thr}>95%</th>
            <th className={thr}>Difference</th><th className={th}>Key in force</th>
            <th className={th}>This fit from</th>
          </tr>
        </thead>
        <tbody>
          {fwdShown.map(f => {
            const inf = force.find(r => r.year === f.year)
            const d = !real && inf && Number(inf.value)
              ? (f.expected / Number(inf.value) - 1) * 100 : null
            return (
              <tr key={f.year} className="border-b border-slate-200" data-testid={`ci-forward-row-${f.year}`}>
                <td className={`${td} font-mono tabular-nums`}>{f.year}</td>
                <td className={tdr}>{inf ? nf(Number(inf.value), 1) : '—'}</td>
                <td className={tdr}>{inf?.low != null ? nf(Number(inf.low), 1) : '—'}</td>
                <td className={tdr}>{inf?.high != null ? nf(Number(inf.high), 1) : '—'}</td>
                <td className={tdr}>{nf(f.expected, 1)}</td>
                <td className={tdr}>{nf(f.p05, 1)}
                  {f.p05_envelope != null &&
                    <div className={foot} data-testid={`ci-forward-env-low-${f.year}`}>
                      env. {nf(f.p05_envelope, 1)}</div>}
                </td>
                <td className={tdr}>{nf(f.p95, 1)}
                  {f.p95_envelope != null &&
                    <div className={foot} data-testid={`ci-forward-env-high-${f.year}`}>
                      env. {nf(f.p95_envelope, 1)}</div>}
                </td>
                <td className={tdr} data-testid={`ci-forward-diff-${f.year}`}>
                  {d == null
                    ? <span className="font-sans text-slate-500">
                        {real ? 'not comparable · constant money' : 'nothing in force'}</span>
                    : `${d > 0 ? '+' : ''}${nf(d, 2)}%`}
                </td>
                <td className={`${td} font-mono`}>{inf?.parameter_key ?? '—'}</td>
                <td className={`${td} font-sans text-slate-500`}
                    data-testid={`ci-forward-source-${f.year}`}>
                  {fwd.some(r => r.year === f.year) ? 'on record' : 'computed now'}
                </td>
              </tr>
            )
          })}
        </tbody>
      </table>

      <p className={foot} data-testid="ci-forward-reading">
        {force.length
          ? <>The blue line is what prices a TEA run today. The dashed line is this calibration&apos;s
              own answer and prices nothing until a person approves its
              {' '}<span className="font-mono">index_forward_{code}_&lt;YEAR&gt;</span> rows.</>
          : <>No forward row is in force, so every year here still needs one before a TEA run in that
              cost base can be priced at all.</>}
        {gap != null && Math.abs(gap) >= 0.05 &&
          <span data-testid="ci-forward-gap"> At {lastF.year} the two differ by {gap > 0 ? '+' : ''}
            {nf(gap, 2)}% ({nf(lastF.expected, 1)} against {nf(Number(lastInForce.value), 1)}), and
            it is the figure in force that `funding.index_exposure` prices construction at.</span>}
      </p>
      <p className={foot} data-testid="ci-forward-band-basis">
        {cal.band_basis === 'PARAMETER_ENVELOPE'
          ? <>Band basis PARAMETER_ENVELOPE: the outer shade is the widest 5%–95% over every
              parameter vector inside the 95% profile-likelihood region.
              {(cal.forward_envelope?.edges_on_declared_bounds ?? []).length
                ? ` Its edges rest on declared bounds (${cal.forward_envelope.edges_on_declared_bounds.join(', ')}),
                    so the width is set by the bounds and not by the series.`
                : ''}</>
          : <>Band basis not recorded, so the shaded band is the one the fit produced CONDITIONAL on
              its own parameters — it does not carry how little the 63 points pin those parameters
              down. Measured on this record the parameter envelope is about 16.5% lower and 11%
              higher at 2030; nothing wider was recorded for this run.</>}
      </p>
    </section>
  )
}

/** Right-hand labels at their line's height, pushed apart so none overlaps (12 units apart). */
function endLabels(items: [string, number, string][], x: number, top: number, bottom: number) {
  const sorted = [...items].sort((a, b) => a[1] - b[1]).map(([t, y, c]) => ({ t, y: y + 3, c }))
  for (let i = 1; i < sorted.length; i++) sorted[i].y = Math.max(sorted[i].y, sorted[i - 1].y + 12)
  const over = sorted.length ? sorted[sorted.length - 1].y - bottom : 0
  if (over > 0) sorted.forEach(l => { l.y = Math.max(l.y - over, top) })
  return sorted.map(l => <text key={l.t} x={x} y={l.y} fill={l.c}>{l.t}</text>)
}

/**
 * Choosing the window, on screen (5 Dec 2026).
 *
 * `WindowPolicy` above reports which window is in force. This panel is how a different one gets
 * proposed: pick a first year, see what the fit costs in precision, propose that one. Before it,
 * the only way to put a window forward was to run a script that fitted four hardcoded starts, so
 * the administrator could not try the window they actually wanted.
 *
 * Two things it will not do:
 *   · a preview RECORDS NOTHING — no reference row, no calibration, no observation. Trying the
 *     window that disagrees with you has to be free, or nobody tries it. The server answers
 *     `records_nothing`, and it is shown, because a screen that silently writes is worse than one
 *     that refuses.
 *   · it does not approve. `reference_registry.approve` refuses the proposer, so whoever proposes
 *     here needs a second administrator — and a window already in force must be WITHDRAWN first
 *     (migration 139), which is the panel above.
 *
 * The last year is never offered. It is whatever the record holds, so a year added to the record
 * widens the window by one without anybody re-approving it — but it does NOT re-fit the forward
 * already approved, which is why the panel states both years.
 *
 * Nothing here is computed in the browser. The points, the refusals, the standard errors and the
 * reading of which parameters the data supports all come from the server.
 */
function WindowChoice({ code, policy, onProposed }:
  { code: string; policy: any; onProposed: () => void }) {
  const [cands, setCands] = useState<any>(null)
  const [cErr, setCErr] = useState<string | null>(null)
  const [first, setFirst] = useState<string>('')
  const [horizon, setHorizon] = useState(5)
  const [prev, setPrev] = useState<any>(null)
  const [pErr, setPErr] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  // Every first year this administrator actually looked at. Recorded with the proposal: a window
  // chosen out of five is a different claim from one chosen out of one.
  const [examined, setExamined] = useState<number[]>([])
  const [note, setNote] = useState('')
  const [pxErr, setPxErr] = useState<string | null>(null)
  const [ok, setOk] = useState<string | null>(null)

  useEffect(() => {
    setCands(null); setCErr(null); setPrev(null); setExamined([]); setOk(null)
    cisoCall(`/gex-console/cost-indices/${encodeURIComponent(code)}/window-candidates`)
      .then(r => {
        setCands(r)
        const adm: any[] = (r.candidates ?? []).filter((c: any) => c.admissible)
        setFirst(String(adm[0]?.first_year ?? ''))
      })
      .catch(e => setCErr(e.message))
  }, [code])

  const rows: any[] = cands?.candidates ?? []
  const chosen = rows.find(r => String(r.first_year) === first)

  const preview = async () => {
    if (!first) return
    setBusy(true); setPErr(null); setOk(null)
    try {
      const r: any = await cisoCall(
        `/gex-console/cost-indices/${encodeURIComponent(code)}/window-preview`
        + `?first_year=${encodeURIComponent(first)}&horizon_years=${horizon}`)
      setPrev(r)
      setExamined(e => e.includes(Number(first)) ? e : [...e, Number(first)].sort((a, b) => a - b))
    } catch (e: any) { setPErr(e.message); setPrev(null) } finally { setBusy(false) }
  }

  const propose = async () => {
    setBusy(true); setPxErr(null); setOk(null)
    try {
      const r: any = await cisoCall('/reference/index-window', undefined, {
        method: 'POST',
        body: JSON.stringify({ index_code: code, first_year: Number(first),
                               examined, ...(note.trim() ? { note: note.trim() } : {}) }),
      })
      // Say what the server recorded, never that the click happened.
      setOk(`${r.parameter_key} proposed from ${Number(r.value_base)} — state ${r.state}`
            + `, ref ${String(r.ref_id).slice(0, 8)}. A second administrator must approve it.`)
      setNote(''); onProposed()
    } catch (e: any) { setPxErr(e.message) } finally { setBusy(false) }
  }

  const inForce: any[] = policy?.approved ?? (policy?.window ? [policy.window] : [])
  const cal = prev?.calibration
  const idp = prev?.identification?.parameters ?? {}

  return (
    <section data-testid="ci-window-choice">
      <div className={label}>Choose the window · {code} · a preview records nothing</div>
      {cErr && <p className="text-[13px] text-red-800" data-testid="ci-wc-error">{cErr}</p>}
      {!cands && !cErr && <p className={foot}>Reading the years the record admits…</p>}

      {cands && (
        <div className="grid gap-4 lg:grid-cols-[320px_1fr]">
          <div>
            <table className="w-full border-collapse text-[13px]">
              <tbody>
                <tr>
                  <td className={`${cell} w-[96px] border-b border-slate-200 ${label}`}>First year</td>
                  <td className={`${cell} border-b border-slate-200`}>
                    <select className={inp} value={first} data-testid="ci-wc-first"
                            onChange={e => { setFirst(e.target.value); setPrev(null) }}>
                      {rows.map(r => (
                        <option key={r.first_year} value={r.first_year} disabled={!r.admissible}>
                          {r.first_year} · {r.points} point{r.points === 1 ? '' : 's'}
                          {r.admissible ? '' : ' · below the floor'}
                        </option>
                      ))}
                    </select>
                  </td>
                </tr>
                <tr>
                  <td className={`${cell} border-b border-slate-200 ${label}`}>Last year</td>
                  <td className={`${cell} border-b border-slate-200 font-mono tabular-nums`}
                      data-testid="ci-wc-last">
                    {cands.last_year} · not a choice: the record's latest
                  </td>
                </tr>
                <tr>
                  <td className={`${cell} border-b border-slate-200 ${label}`}>Points</td>
                  <td className={`${cell} border-b border-slate-200 font-mono tabular-nums`}
                      data-testid="ci-wc-points">
                    {chosen?.points ?? '—'} of {cands.total_points} · {cands.minimum_points} minimum
                    {chosen && !chosen.admissible &&
                      <span className="ml-2 font-sans text-red-800">below the engine's floor</span>}
                  </td>
                </tr>
                <tr>
                  <td className={`${cell} border-b border-slate-200 ${label}`}>Horizon</td>
                  <td className={`${cell} border-b border-slate-200`}>
                    <input className={inp} type="number" min={1} max={15} value={horizon}
                           data-testid="ci-wc-horizon"
                           onChange={e => { setHorizon(Number(e.target.value)); setPrev(null) }} />
                  </td>
                </tr>
                <tr>
                  <td className={`${cell} border-b border-slate-200 ${label}`}>Examined</td>
                  <td className={`${cell} border-b border-slate-200 font-mono tabular-nums`}
                      data-testid="ci-wc-examined">
                    {examined.length ? examined.join(', ') : 'none yet'}
                  </td>
                </tr>
              </tbody>
            </table>
            <button className="mt-2 border border-slate-400 px-2 py-0.5 text-[13px]"
                    data-testid="ci-wc-preview" disabled={busy || !chosen?.admissible}
                    onClick={preview}>
              {busy ? 'Fitting…' : 'Fit this window'}
            </button>
            {pErr && <p className="mt-2 text-[13px] text-red-800" data-testid="ci-wc-fit-error">{pErr}</p>}
          </div>

          <div>
            {!prev && <p className={foot}>
              Fit a window to see what it costs in precision. Nothing is recorded until you
              propose it, and proposing is not approving.
            </p>}
            {prev && (prev.refusals ?? []).length > 0 && (
              <ul className="space-y-1 text-[13px] text-red-800" data-testid="ci-wc-refusals">
                {prev.refusals.map((r: string, i: number) => <li key={i}>· {r}</li>)}
              </ul>
            )}
            {prev && cal && (
              <>
                <div className={`${statusLine} mb-1`} data-testid="ci-wc-fit">
                  <span className="font-mono tabular-nums">
                    {cal.first_year}–{cal.last_year}</span><span>·</span>
                  <span className="font-mono tabular-nums">n={cal.observations}</span><span>·</span>
                  <span className="font-mono tabular-nums">
                    log L {nf(Number(cal.loglik), 2)}</span><span>·</span>
                  <span className="font-mono">{prev.terms}</span><span>·</span>
                  <span className="font-mono">{String(cal.series_sha256).slice(0, 16)}</span>
                  <span>·</span><span>{prev.records_nothing ? 'recorded nothing' : 'RECORDED'}</span>
                </div>
                <table className="w-full border-collapse text-[13px]">
                  <thead><tr>
                    <th className={th}>Parameter</th><th className={thr}>Estimate</th>
                    <th className={thr}>Std error</th><th className={th}>Standing</th>
                  </tr></thead>
                  <tbody>
                    {Object.entries(idp).map(([k, v]: [string, any]) => (
                      <tr key={k}>
                        <td className={`${td} font-mono`}>{k}</td>
                        <td className={tdr}>{nf(Number(v.value), 6)}</td>
                        <td className={tdr}>
                          {typeof v.standard_error === 'number' ? nf(v.standard_error, 6) : '—'}</td>
                        <td className={td} data-testid={`ci-wc-standing-${k}`}>
                          {v.on_a_bound ? 'on a bound — not estimated from the data'
                            : !v.identified ? 'no standard error — not estimated from the data'
                            : v.distinguishable_from_zero === false
                              ? 'estimated, not distinguishable from zero'
                              : 'estimated'}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
                <ul className={`${foot} mt-2 space-y-1`} data-testid="ci-wc-warnings">
                  {(prev.warnings ?? []).map((w: string, i: number) => <li key={i}>· {w}</li>)}
                  <li>· {prev.identification?.note}</li>
                </ul>

                <div className={`${label} mt-3`}>Propose this window</div>
                {prev.can_be_proposed === false && (
                  /* A study stays runnable here and is recordable as a SENSITIVITY
                     calibration; it simply cannot occupy an approval slot. The server decides
                     this (reference_catalog.PRICING_TERMS) and sends the reason — the screen
                     never works out which terms can price. */
                  <p className="text-[13px] text-amber-800" data-testid="ci-wc-not-proposable">
                    Not proposable as the window in force: {prev.proposal_refusal}
                  </p>
                )}
                {prev.can_be_proposed !== false && inForce.length > 0 && (
                  <p className="text-[13px] text-amber-800" data-testid="ci-wc-withdraw-first">
                    {inForce.length === 1 ? 'One window is' : `${inForce.length} windows are`} already
                    in force for {code} ({inForce.map((a: any) => a.parameter_key).join(', ')}).
                    A second cannot be approved: withdraw {inForce.length === 1 ? 'it' : 'all but one'}
                    {' '}above first. Proposing is still recorded.
                  </p>
                )}
                <div className="mt-1 flex items-start gap-2">
                  <input className={inp} value={note} data-testid="ci-wc-note"
                         placeholder="why this window (recorded on the row)"
                         onChange={e => setNote(e.target.value)} />
                  <button className="shrink-0 border border-slate-400 px-2 py-0.5 text-[13px]"
                          data-testid="ci-wc-propose"
                          disabled={busy || prev.can_be_proposed === false} onClick={propose}>
                    Propose {first}–{cands.last_year}
                  </button>
                </div>
                {pxErr && <p className="mt-1 text-[13px] text-red-800"
                              data-testid="ci-wc-propose-error">{pxErr}</p>}
                {ok && <p className="mt-1 text-[13px] text-slate-700"
                          data-testid="ci-wc-proposed">{ok}</p>}
              </>
            )}
          </div>
        </div>
      )}
    </section>
  )
}

export default CostIndexConsolePage
