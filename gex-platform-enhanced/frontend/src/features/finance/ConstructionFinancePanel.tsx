// Calculate interest during construction and fees for one financing case (GEX, 21 Dec 2026).
/**
 * Sits under a financing case version in the Calculation Chain. It asks for what GEX will not assume
 * (the timeline, the equity-first ratio, each debt source's two fees), calls the owner-only route, and
 * shows what the PF engine calculated by quarter. "Preview" saves nothing; "Calculate and save" writes a
 * NEW DRAFT of the same case with the three CALCULATED uses, which must be promoted again.
 *
 * A blank is not zero: a fee is sent only if typed, so the server refuses the rest by name. Every amount
 * is in the case's own currency (lib/money). No figure here is computed in the browser.
 */
import { useState } from 'react'
import { ccyOf, millions } from '@/lib/money'

/* eslint-disable @typescript-eslint/no-explicit-any */
type Props = {
  projectId: string
  version: any                                   // a financing case version with its funding_plan
  busy?: boolean
  call: (path: string, init: RequestInit) => Promise<any>
  onSaved?: (message: string) => void
}

const field = 'border px-2 py-1 font-mono w-24'
const btn = 'border border-[var(--border)] px-2 py-1 text-xs hover:bg-[var(--surface-hover,#f8fafc)] disabled:opacity-40'
const LABEL: Record<string, string> = { idc: 'Interest during construction', upfront_fees: 'Upfront fees',
  commitment_fees: 'Commitment fees', financing_costs: 'Financing costs, total', total_uses: 'Total uses of the quarters',
  debt_drawn: 'Debt drawn by COD', total_equity: 'Equity', sponsor_shortfall: 'of which sponsor shortfall (debt cannot cover it)',
  grants: 'Grants' }
const SHOWN = ['idc', 'upfront_fees', 'commitment_fees', 'financing_costs', 'total_uses', 'debt_drawn', 'total_equity', 'sponsor_shortfall', 'grants']

const num = (s: string) => (s.trim() === '' || !Number.isFinite(Number(s)) ? undefined : Number(s))

export function debtSources(version: any): any[] {
  const DEBT = ['SENIOR_DEBT', 'DFI_LOAN', 'GREEN_BOND', 'MEZZANINE']
  return ((version?.funding_plan?.sources ?? []) as any[]).filter(s => s.in_plan !== false && DEBT.includes(s.type))
}

/** The inputs the last calculation on this version was run with, stored on its calculated uses. */
export function storedInputs(version: any): any | null {
  const u = ((version?.funding_plan?.uses ?? []) as any[]).find(x => x.standing === 'CALCULATED' && x.calculation?.inputs)
  return u?.calculation?.inputs ?? null
}
const str = (v: unknown) => (v === null || v === undefined ? '' : String(v))

export function ConstructionFinancePanel({ projectId, version, busy, call, onSaved }: Props) {
  const ccy = ccyOf(version)
  const debt = debtSources(version)
  const prev = storedInputs(version)                      // what it was last run with: shown, never assumed
  const [t, setT] = useState<Record<string, string>>({
    start_year: str(prev?.start_year), quarters: str(prev?.quarters), fid_quarter: str(prev?.fid_quarter),
    cod_quarter: str(prev?.cod_quarter), equity_first_ratio: str(prev?.equity_first_ratio),
    construction_inflation: prev && prev.construction_inflation ? str(prev.construction_inflation) : '' })
  const [fees, setFees] = useState<Record<string, { up: string; cf: string }>>(
    Object.fromEntries(((prev?.tranches ?? []) as any[]).map(x => [x.name, { up: str(x.upfront_fee), cf: str(x.commitment_fee) }])))
  const [result, setResult] = useState<any>(null)
  const [err, setErr] = useState<string | null>(null)
  const [working, setWorking] = useState(false)
  const P = encodeURIComponent(projectId)

  if (debt.length === 0) {
    return <div className="text-xs text-[var(--text-muted)]" data-testid="cf-no-debt">
      Interest during construction and fees need at least one debt source in this case's plan.</div>
  }
  const feeOf = (n: string) => fees[n] ?? { up: '', cf: '' }
  const feePayload = () => Object.fromEntries(debt.map(s => {
    const f = feeOf(s.name); const o: Record<string, number> = {}
    if (num(f.up) !== undefined) o.upfront_fee = num(f.up)!
    if (num(f.cf) !== undefined) o.commitment_fee = num(f.cf)!
    return [s.name, o]
  }))
  const body = (save: boolean) => {
    const b: Record<string, unknown> = { fees: feePayload(), save }
    for (const k of ['start_year', 'quarters', 'fid_quarter', 'cod_quarter', 'equity_first_ratio', 'construction_inflation']) {
      const v = num(t[k]); if (v !== undefined) b[k] = v
    }
    return b
  }
  async function run(save: boolean) {
    setWorking(true); setErr(null)
    try {
      const r = await call(`/api/v1/calculation-chain/${P}/financing/${version.version_id}/construction-finance`,
        { method: 'POST', body: JSON.stringify(body(save)) })
      setResult(r)
      if (save) onSaved?.('Saved as a new draft of this case with the calculated financing costs. Promote it again to make it eligible.')
    } catch (e) { setErr((e as Error).message); setResult(null) } finally { setWorking(false) }
  }
  const input = (k: string, label: string, hint: string) => (
    <label className="flex items-center gap-1">{label}
      <input aria-label={label} className={field} value={t[k]} placeholder={hint} onChange={e => setT({ ...t, [k]: e.target.value })} /></label>)

  return (
    <details className="border border-[var(--border)] p-2 text-xs space-y-2" data-testid="construction-finance">
      <summary className="cursor-pointer font-semibold">Calculate interest during construction and fees</summary>
      <p className="text-[var(--text-secondary)]">
        The PF engine works by quarter. Construction is spread from the FID quarter to the quarter before COD;
        development and owner's costs over the quarters before FID. GEX assumes none of the figures below.
        {prev ? ' They are filled from the last calculation saved on this version: change any of them and run it again.' : ''}</p>
      <div className="flex flex-wrap gap-3">
        {input('start_year', 'Start year', 'e.g. 2027')}
        {input('quarters', 'Quarters modelled', 'e.g. 24')}
        {input('fid_quarter', 'FID quarter', 'e.g. 9')}
        {input('cod_quarter', 'COD quarter', 'e.g. 21')}
        {input('equity_first_ratio', 'Equity first (fraction)', '0 to 1')}
        {input('construction_inflation', 'Construction inflation (fraction, optional)', 'blank = none stated')}
      </div>
      <table className="w-full"><thead><tr className="text-left text-[var(--text-muted)]">
        <th>Debt source</th><th>Commitment</th><th>Rate</th><th>Upfront fee (fraction)</th><th>Commitment fee (fraction)</th></tr></thead>
        <tbody>{debt.map(s => (
          <tr key={s.name} data-testid="cf-tranche">
            <td>{s.name}</td><td className="font-mono">{millions(s.amount_eur, ccy)}</td>
            <td className="font-mono">{s.rate == null ? <span className="text-red-800">no rate</span> : `${(s.rate * 100).toFixed(2)}%`}</td>
            <td><input aria-label={`${s.name} upfront fee`} className={field} value={feeOf(s.name).up}
              onChange={e => setFees({ ...fees, [s.name]: { ...feeOf(s.name), up: e.target.value } })} /></td>
            <td><input aria-label={`${s.name} commitment fee`} className={field} value={feeOf(s.name).cf}
              onChange={e => setFees({ ...fees, [s.name]: { ...feeOf(s.name), cf: e.target.value } })} /></td>
          </tr>))}</tbody></table>
      <div className="flex gap-2">
        <button type="button" className={btn} disabled={busy || working} onClick={() => run(false)}>Preview (saves nothing)</button>
        <button type="button" className={btn} disabled={busy || working} onClick={() => run(true)}>Calculate and save as a new draft</button>
      </div>
      {err && <div className="text-red-800" role="alert" data-testid="cf-error">{err}</div>}
      {result && (
        <div data-testid="cf-result" className="space-y-0.5">
          <div className="font-semibold">{result.saved ? 'Saved' : 'Preview, not saved'} · inputs <span className="font-mono">{result.inputs_sha256}</span></div>
          {SHOWN.filter(k => result.totals?.[k] != null).map(k => (
            <div key={k}>{LABEL[k]}: <span className="font-mono">{millions(result.totals[k], ccyOf(result))}</span></div>))}
          <div className="text-[var(--text-muted)]">Calculated by the PF engine, by quarter. Interest accrues on each tranche's opening balance from FID until COD,
            is capitalised and is funded by the plan's sources: this is what must be funded. The returns engine states its own interest during
            construction as equity cash, on a different basis; both appear on the published returns version.</div>
        </div>)}
    </details>
  )
}
