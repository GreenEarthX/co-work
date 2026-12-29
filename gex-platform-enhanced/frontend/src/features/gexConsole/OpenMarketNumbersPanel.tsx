/**
 * Open market numbers — where GEX staff enter the yardstick figures (JML, 2026-12-18).
 *
 * The yardstick is the comparison a client sees while GEX holds fewer than five comparable projects.
 * Every figure is a reference-registry row: it is PROPOSED here with its source and price date, a
 * SECOND GEX administrator approves it under "Reference values awaiting approval" (the proposer is
 * refused), and only then does any screen read it. No figure is typed anywhere else, and none is
 * defaulted: a metric with no approved row reads "not recorded".
 *
 * Reads GET /api/v1/reference/catalog and /parameters; writes POST /api/v1/reference/parameters.
 */
import { useCallback, useEffect, useMemo, useState } from 'react'
import { cisoCall } from '@/features/ciso/cisoApi'

export const OPEN_MARKET_LABEL = 'Open market numbers, compiled by GEX'
const PREFIX = 'open_market_'
// Mirrors reference_catalog.PATHWAYS without the technology sub-pathways: a market figure is per molecule.
const MOLECULES: [string, string][] = [['H2', 'Hydrogen'], ['NH3', 'Ammonia'], ['E_METHANOL', 'e-Methanol'], ['E_NG', 'e-NG'], ['SAF', 'SAF']]
const SOURCE_CLASSES: [string, string][] = [['public_source', 'A published source'], ['gex_assumption', 'A GEX assumption (name who compiled it)']]

interface CatalogRow { parameter_key: string; family: string; units: string[]; description: string }
interface InForce {
  parameter_key: string; pathway: string; region: string; value_low: number | null; value_base: number
  value_high: number | null; unit: string; price_base_date: string | null; source_name: string
  source_url: string | null; approved_by: string | null
}

const card = 'rounded-none border border-[var(--border)] bg-[var(--bg-card)]'
const input = 'w-full border border-[var(--border)] bg-transparent px-2 py-1 text-xs'
const lab = 'block text-[11px] text-[var(--text-secondary)]'
const th = 'px-2 py-1 text-left font-semibold'
const td = 'px-2 py-1 align-top'

const num = (s: string) => (s.trim() === '' ? null : Number(s))
const currencyOf = (unit: string) => (/^(EUR|USD)\//.test(unit) ? unit.split('/')[0] : null)

export function OpenMarketNumbersPanel() {
  const [catalog, setCatalog] = useState<CatalogRow[]>([])
  const [inForce, setInForce] = useState<InForce[]>([])
  const [error, setError] = useState<string | null>(null)
  const [done, setDone] = useState<string | null>(null)
  const [f, setF] = useState({
    key: '', molecule: 'H2', region: 'ANY', low: '', base: '', high: '', unit: '', priceDate: '',
    sourceClass: 'public_source', sourceName: '', sourceUrl: '', note: '',
  })

  const metrics = useMemo(() => catalog.filter(c => c.parameter_key.startsWith(PREFIX)), [catalog])
  const chosen = metrics.find(m => m.parameter_key === f.key)
  const monetary = !!(f.unit && currencyOf(f.unit))

  const load = useCallback(() => {
    Promise.all([cisoCall<CatalogRow[]>('/reference/catalog'), cisoCall<InForce[]>('/reference/parameters')])
      .then(([c, p]) => {
        // A malformed answer must not take the console down: say so, show nothing.
        if (!Array.isArray(c) || !Array.isArray(p)) throw new Error('The reference registry answered in an unexpected shape.')
        setCatalog(c); setInForce(p.filter(r => r.parameter_key.startsWith(PREFIX))); setError(null)
      })
      .catch(e => setError(e instanceof Error ? e.message : String(e)))
  }, [])
  useEffect(load, [load])

  const set = (k: keyof typeof f, v: string) => setF(s => ({ ...s, [k]: v }))
  const pick = (key: string) => {
    const m = metrics.find(x => x.parameter_key === key)
    setF(s => ({ ...s, key, unit: m?.units[0] ?? '' }))
  }

  const submit = () => {
    setDone(null)
    cisoCall('/reference/parameters', undefined, {
      method: 'POST',
      body: JSON.stringify({
        parameter_key: f.key, pathway: f.molecule, region: f.region.trim() || 'ANY',
        value_low: num(f.low), value_base: num(f.base), value_high: num(f.high), unit: f.unit,
        currency: currencyOf(f.unit), price_base_date: monetary ? f.priceDate || null : (f.priceDate || null),
        source_class: f.sourceClass, source_name: f.sourceName, source_url: f.sourceUrl || null,
        note: f.note || null,
      }),
    })
      .then(() => { setDone('Proposed. It is not in use until a second GEX administrator approves it under “Reference values awaiting approval”.'); setError(null); load() })
      .catch(e => setError(e instanceof Error ? e.message : String(e)))
  }

  const ready = f.key && f.base.trim() !== '' && f.unit && f.sourceName.trim() && (!monetary || f.priceDate)

  return (
    <section className={`${card} p-4`} data-testid="open-market-numbers">
      <h2 className="text-sm font-bold text-[var(--text-primary)]">Open market numbers</h2>
      <p className="mt-1 text-xs text-[var(--text-secondary)]">
        Clients see these as “{OPEN_MARKET_LABEL}” while GEX holds fewer than five comparable projects for a metric;
        the project cohort then replaces them. Enter one figure per metric and molecule, with its source and price
        date. A second GEX administrator approves; until then nothing reads it. Nothing is filled in for you.
      </p>
      {error && <p className="mt-2 text-xs text-red-700 dark:text-red-300" role="alert">{error}</p>}
      {done && <p className="mt-2 text-xs text-[var(--text-secondary)]" role="status">{done}</p>}

      <div className="mt-3 grid grid-cols-2 gap-3 md:grid-cols-4">
        <label className={`${lab} col-span-2`}>Metric
          <select className={input} value={f.key} onChange={e => pick(e.target.value)} aria-label="Metric">
            <option value="">Choose a metric</option>
            {metrics.map(m => <option key={m.parameter_key} value={m.parameter_key}>{m.description.replace('Open market: ', '')}</option>)}
          </select>
        </label>
        <label className={lab}>Molecule
          <select className={input} value={f.molecule} onChange={e => set('molecule', e.target.value)} aria-label="Molecule">
            {MOLECULES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
          </select>
        </label>
        <label className={lab}>Region (ISO country, EU, ROW or ANY)
          <input className={input} value={f.region} onChange={e => set('region', e.target.value)} aria-label="Region" />
        </label>
        <label className={lab}>Low
          <input className={input} inputMode="decimal" value={f.low} onChange={e => set('low', e.target.value)} aria-label="Low" />
        </label>
        <label className={lab}>Typical (the figure shown)
          <input className={input} inputMode="decimal" value={f.base} onChange={e => set('base', e.target.value)} aria-label="Typical" />
        </label>
        <label className={lab}>High
          <input className={input} inputMode="decimal" value={f.high} onChange={e => set('high', e.target.value)} aria-label="High" />
        </label>
        <label className={lab}>Unit
          <select className={input} value={f.unit} onChange={e => set('unit', e.target.value)} aria-label="Unit" disabled={!chosen}>
            {(chosen?.units ?? []).map(u => <option key={u} value={u}>{u}</option>)}
          </select>
        </label>
        <label className={lab}>Price date{monetary ? ' (required)' : ''}
          <input className={input} type="date" value={f.priceDate} onChange={e => set('priceDate', e.target.value)} aria-label="Price date" />
        </label>
        <label className={lab}>Source type
          <select className={input} value={f.sourceClass} onChange={e => set('sourceClass', e.target.value)} aria-label="Source type">
            {SOURCE_CLASSES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
          </select>
        </label>
        <label className={`${lab} col-span-2`}>Source name
          <input className={input} value={f.sourceName} onChange={e => set('sourceName', e.target.value)} aria-label="Source name" />
        </label>
        <label className={`${lab} col-span-2`}>Source link
          <input className={input} value={f.sourceUrl} onChange={e => set('sourceUrl', e.target.value)} aria-label="Source link" />
        </label>
        <label className={`${lab} col-span-2`}>Note (how it was compiled, who checked it)
          <input className={input} value={f.note} onChange={e => set('note', e.target.value)} aria-label="Note" />
        </label>
      </div>
      <button type="button" className="mt-3 border border-[var(--border)] px-3 py-1 text-xs font-semibold disabled:opacity-50"
        disabled={!ready} onClick={submit}>Propose this figure</button>

      <h3 className="mt-4 text-xs font-bold text-[var(--text-primary)]">In force now</h3>
      {inForce.length === 0
        ? <p className="mt-1 text-xs text-[var(--text-muted)]">No open market number is approved. Clients see “No available comparison”.</p>
        : (
          <table className="mt-1 w-full text-xs">
            <thead><tr className="border-b border-[var(--border)]">{['Metric', 'Molecule · region', 'Low / typical / high', 'Source', 'Approved by'].map(h => <th key={h} className={th}>{h}</th>)}</tr></thead>
            <tbody>{inForce.map(r => (
              <tr key={`${r.parameter_key}|${r.pathway}|${r.region}`} className="border-b border-[var(--border)]">
                <td className={td}>{r.parameter_key.replace(PREFIX, '').replace(/_/g, ' ')}</td>
                <td className={td}>{r.pathway} · {r.region}</td>
                <td className={td}>{[r.value_low, r.value_base, r.value_high].map(v => v ?? '—').join(' / ')} {r.unit}{r.price_base_date ? ` · ${r.price_base_date}` : ''}</td>
                <td className={td}>{r.source_name}{r.source_url ? ` · ${r.source_url}` : ''}</td>
                <td className={td}>{r.approved_by ?? '—'}</td>
              </tr>))}</tbody>
          </table>
        )}
    </section>
  )
}
