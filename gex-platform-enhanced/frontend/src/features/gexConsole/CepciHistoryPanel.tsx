// Screen: part of Gabillon parameters, GEX administrators (/gex-console/gabillon)
/**
 * The CEPCI annual history GEX holds (R5, 3 Dec 2026; R2's record 3 Dec), read only.
 *
 * Reads GET /api/v1/gex-console/cepci-history: the RECORDED series
 * (cost_index_observation — what the bridge sends with every TEA run), the load
 * file it came from (backend/data/reference/cepci_annual.csv, with its sha256),
 * and any drift between them. The index the TEA deflator and the Gabillon index
 * forward both rest on, so an approver can see what a forward was calibrated on
 * before approving it.
 *
 * A row states whether its level was PUBLISHED or DERIVED. A DERIVED level is
 * never shown as published and never reaches the deflator; the panel says so
 * where one exists. Drift is reported, never reconciled here: the file and the
 * record disagreeing is a fact for a person to resolve.
 */
import { useEffect, useState } from 'react'
import { cisoCall } from '@/features/ciso/cisoApi'
import { download } from '@/features/finance/CostWorkbook'
import { foot, label, nf, statusLine, td, tdr, th, thr } from '@/lib/houseStyle'

/* eslint-disable @typescript-eslint/no-explicit-any */
export function CepciHistoryPanel() {
  const [d, setD] = useState<any>(null)
  const [err, setErr] = useState<string | null>(null)
  const [open, setOpen] = useState(false)
  const [dlErr, setDlErr] = useState<string | null>(null)
  useEffect(() => { cisoCall('/gex-console/cepci-history').then(setD).catch(e => setErr(e.message)) }, [])

  if (err) return (
    <section data-testid="cepci-history-error">
      <div className={label}>CEPCI published history</div>
      <p className="text-xs text-red-800">{err}</p>
    </section>
  )
  if (!d) return <section><div className={label}>CEPCI published history</div>
    <div className="text-xs text-slate-500">Reading the history file…</div></section>

  const rows: any[] = d.rows ?? []
  const derived: number[] = d.derived_years ?? []
  const rec: any = d.recorded ?? { readable: false, reason: 'the server returned no recorded series' }
  const drift: any = d.drift ?? null
  const start = open ? 0 : Math.max(0, rows.length - 12)
  const shown = rows.slice(start)

  const get = () => download('/api/v1/gex-console/cepci-history.csv', 'cepci_annual.csv')
    .catch(e => setDlErr(e.message))

  return (
    <section data-testid="cepci-history">
      <div className={label}>
        CEPCI published history · what the index forward is calibrated on, and what the TEA deflator uses
      </div>
      <div className={statusLine}>
        <span>{d.observations} observations</span><span>·</span>
        <span>{d.first_year}–{d.last_year}</span><span>·</span>
        <span>basis {d.basis}</span><span>·</span>
        <span>last published {d.last_published_year ?? '—'}</span><span>·</span>
        <span className="font-mono text-[10px]">file sha256 {String(d.sha256).slice(0, 12)}</span>
        <span className="ml-auto font-sans">
          <button type="button" className="underline" onClick={get} data-testid="cepci-history-download">
            Download {d.source_file?.split('/').pop() ?? 'cepci_annual.csv'}
          </button>
          {' · '}
          <button type="button" className="underline" onClick={() => setOpen(v => !v)}>
            {open ? `Show last 12 years` : `Show all ${rows.length} years`}
          </button>
        </span>
      </div>
      {dlErr && <p className="text-xs text-red-800">{dlErr}</p>}
      <p className="mt-1 text-xs" data-testid="cepci-recorded">
        {!rec.readable
          ? <span className="text-red-800">The recorded series could not be read: {rec.reason}. TEA runs
            are pricing with the series openpytea ships.</span>
          : !rec.registered
            ? <span className="text-red-800">{rec.reason}</span>
            : <>
                <span className="font-medium">Recorded and pricing TEA runs:</span>{' '}
                {rec.observations} observations {rec.years?.[0]}–{rec.years?.[1]}, index state{' '}
                <span className="font-mono text-[10px] uppercase">{rec.state}</span>.
                {drift?.checked === false && <> Not compared with the file: {drift.reason}</>}
                {drift?.agrees && <> The file and the record agree.</>}
                {drift?.checked && !drift.agrees && (
                  <span className="text-amber-900" data-testid="cepci-drift">
                    {' '}The file and the record do NOT agree
                    {drift.value_differs?.length > 0 && <>, value: {drift.value_differs
                      .map((v: any) => `${v.year} file ${v.file} vs recorded ${v.recorded}`).join('; ')}</>}
                    {drift.kind_differs?.length > 0 && <>, level kind: {drift.kind_differs
                      .map((v: any) => `${v.year} file ${v.file} vs recorded ${v.recorded}`).join('; ')}</>}
                    {/* Provenance, since 8 Dec 2026. A source difference is NOT a value
                        difference and must not read as one: the level is the same and the
                        claim about where it came from is not. It decides whether the level
                        may be relied on, and under what licence. */}
                    {drift.source_differs?.length > 0 && <>; the levels agree but their stated
                      source does not, for {drift.source_differs.length} year
                      {drift.source_differs.length === 1 ? '' : 's'}
                      {' '}({drift.source_differs.slice(0, 4)
                        .map((v: any) => v.year).join(', ')}
                      {drift.source_differs.length > 4 ? ', …' : ''})
                      {drift.source_note ? <> — {drift.source_note}</> : null}</>}
                    {drift.in_file_only?.length > 0 && <>, in the file only: {drift.in_file_only.join(', ')}</>}
                    {drift.recorded_only?.length > 0 && <>, recorded only: {drift.recorded_only.join(', ')}</>}
                    . Resolve it before approving anything that rests on either.
                  </span>
                )}
              </>}
      </p>
      {derived.length > 0 && (
        <p className="mt-1 text-xs text-amber-900" data-testid="cepci-derived-warning">
          {derived.join(', ')}: the level was DERIVED from a published rate of change, not published
          as a level. It does not reach the TEA deflator: a year with no published level converts
          through an approved <span className="font-mono">index_forward_CEPCI_&lt;year&gt;</span> row,
          and is otherwise refused by name. Confirm it with the publisher before approving a forward
          calibrated on it.
        </p>
      )}
      <div className="mt-2 overflow-x-auto">
        <table className="w-full text-xs">
          <thead><tr>
            <th className={th}>Year</th><th className={thr}>Index</th><th className={thr}>Change</th>
            <th className={th}>Level</th><th className={th}>Source</th><th className={th}>Note</th>
          </tr></thead>
          <tbody>
            {shown.map((r, i) => {
              const prev = rows[start + i - 1]
              const chg = prev ? (r.value / prev.value - 1) * 100 : null
              return (
                <tr key={r.year}>
                  <td className={td}>{r.year}</td>
                  <td className={tdr}>{nf(r.value, 1)}</td>
                  <td className={tdr}>{chg === null ? '—' : `${chg >= 0 ? '+' : ''}${nf(chg, 1)}%`}</td>
                  <td className={`${td} font-mono text-[10px] uppercase`}>{r.kind}</td>
                  <td className={td}>{r.source}</td>
                  <td className={`${td} text-[10px]`}>{r.note || ''}</td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>
      {!open && rows.length > shown.length && (
        <div className={foot}>Showing the last {shown.length} of {rows.length} years.</div>
      )}
      <ul className={`${foot} list-disc pl-4`}>{(d.notes ?? []).map((n: string) => <li key={n}>{n}</li>)}</ul>
    </section>
  )
}

export default CepciHistoryPanel
