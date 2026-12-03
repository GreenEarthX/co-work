// Management subprojects (alembic 133, India demo E1, 27 Nov 2026): the parent and the subprojects of this
// project, what the parent supplies each (a management allocation), and the consolidated view in which that
// allocation is shown and eliminated. The server decides who may link, record or read the consolidated case.
import { useState } from 'react'
import { amount, ccyOf, millions } from '@/lib/money'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { getAuthHeader } from '@/lib/authToken'
import { formatTime } from './teaDisplay'

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(path, { ...init, headers: { 'Content-Type': 'application/json', ...getAuthHeader() } })
  const body = await res.json().catch(() => ({}))
  if (!res.ok) {
    const d = body?.detail
    const e = new Error(typeof d === 'string' ? d : d?.message ?? `The server answered ${res.status}.`) as Error & { status?: number }
    e.status = res.status
    throw e
  }
  return body as T
}

interface Stream { stream: string; quantity: number; unit: string; basis: string; transfer_price_eur_per_unit: number | null }
interface Transfer { version_number: number; streams: Stream[]; recorded_at: string }
interface Sub { subproject_id: string; project_name: string | null; transfer: Transfer | null }
interface Listing { parent: { parent_project_id: string; parent_project_name?: string | null } | null; subprojects: Sub[]; can_link: boolean
  can_record_transfer: boolean; meaning: string }
interface Segment { project_id: string; project_name: string | null; version_number: number; case_name: string
  npv_unlevered_eur: number | null; unlevered_irr: number | null; internal_amount_eur?: number | null }
interface YearRow { year: number; elimination_eur: number | null; consolidated: Record<string, number | null>
  [pid: string]: unknown }
interface Consolidated { segments: Segment[]; years: YearRow[]; checks: { check: string; result: string; detail: string }[]
  consolidated_returns: { npv: number; irr: number | null; rate: number } | null; rate_basis: string; basis: string
  currency?: string
  internal_amount_eur_per_year: number | null }

const button = 'rounded border border-[var(--border)] px-2 py-1 text-xs hover:bg-[var(--surface-hover,#f8fafc)] disabled:opacity-40'
// D1: the consolidated view states its currency; a transfer price is read in the project's evaluation currency.
const mm = (n: number | null | undefined, ccy: string) => millions(n, ccy, 2)
const pct = (n: number | null | undefined) => n == null ? 'not defined' : `${(n * 100).toFixed(1)}%`

function ConsolidatedView({ projectId }: { projectId: string }) {
  const q = useQuery({ queryKey: ['consolidated', projectId], retry: false,
    queryFn: () => call<Consolidated>(`/api/v1/calculation-chain/${encodeURIComponent(projectId)}/consolidated`) })
  if (q.isLoading) return <div>Adding the published cases…</div>
  if (q.error) return <div className="text-[var(--text-muted)]">Consolidated view: {(q.error as Error).message}</div>
  const c = q.data!
  const ccy = ccyOf(c)
  const m = (n: number | null | undefined) => mm(n, ccy)
  return (
    <div data-testid="consolidated" className="space-y-2">
      <div className="font-semibold">Consolidated view</div>
      <div className="text-[var(--text-muted)]">{c.basis}</div>
      <table className="w-full"><thead><tr className="text-left"><th>Segment</th><th>Case</th><th>Unlevered NPV</th><th>Unlevered IRR</th></tr></thead>
        <tbody>{c.segments.map(s => (
          <tr key={s.project_id} className="border-t border-[var(--border)]"><td>{s.project_name ?? s.project_id}</td>
            <td>{s.case_name} v{s.version_number}</td><td>{m(s.npv_unlevered_eur)}</td><td>{pct(s.unlevered_irr)}</td></tr>))}
          {c.consolidated_returns && <tr className="border-t-2 border-[var(--border)] font-semibold"><td>Consolidated</td>
            <td>at {pct(c.consolidated_returns.rate)} ({c.rate_basis})</td><td>{m(c.consolidated_returns.npv)}</td>
            <td>{pct(c.consolidated_returns.irr)}</td></tr>}
        </tbody></table>
      <table className="w-full"><thead><tr className="text-left"><th>Year</th>
        {c.segments.map(s => <th key={s.project_id}>{s.project_name ?? s.project_id} revenue</th>)}
        <th>Internal transfer eliminated</th><th>Consolidated revenue</th><th>Consolidated EBITDA</th></tr></thead>
        <tbody>{c.years.map(y => (
          <tr key={y.year} className="border-t border-[var(--border)]"><td>{y.year}</td>
            {c.segments.map(s => <td key={s.project_id}>{m((y[s.project_id] as Record<string, number | null>)?.revenue)}</td>)}
            <td>{y.elimination_eur == null ? 'no transfer price stated' : m(y.elimination_eur)}</td>
            <td>{m(y.consolidated.revenue)}</td><td>{m(y.consolidated.ebitda)}</td></tr>))}</tbody></table>
      {c.checks.map(k => <div key={k.check}><span className="font-semibold">{k.result}</span> {k.check}: {k.detail}</div>)}
    </div>
  )
}

export function SubprojectsPanel({ projectId, readsFinancialPlans }: { projectId: string; readsFinancialPlans: boolean }) {
  const qc = useQueryClient()
  const P = encodeURIComponent(projectId)
  const q = useQuery({ queryKey: ['subprojects', projectId], retry: false,
    queryFn: () => call<Listing>(`/api/v1/calculation-chain/${P}/subprojects`) })
  // The owner's evaluation basis names the project's currency (404 NOT_STATED: a project from before D1, EUR).
  const basis = useQuery({ queryKey: ['evaluation-basis', projectId], retry: false,
    queryFn: () => call<{ basis: { currency: string } }>(`/api/v1/calculation-chain/${P}/evaluation-basis`) })
  const ccy = ccyOf(basis.data?.basis)
  const [subId, setSubId] = useState('')
  const [h2, setH2] = useState({ quantity: '', price: '', basis: '' })
  const [msg, setMsg] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  if (q.isLoading || q.error || !q.data) return null
  const d = q.data
  const refresh = () => { qc.invalidateQueries({ queryKey: ['subprojects', projectId] }); qc.invalidateQueries({ queryKey: ['consolidated', projectId] }) }
  async function act(fn: () => Promise<unknown>, ok: string) {
    setBusy(true); setMsg(null)
    try { await fn(); setMsg(ok); refresh() } catch (e) { setMsg((e as Error).message) } finally { setBusy(false) }
  }

  return (
    <div data-testid="subprojects" className="rounded border border-[var(--border)] p-3 text-xs space-y-2">
      <div className="font-semibold">Management subprojects</div>
      <div className="text-[var(--text-muted)]">{d.meaning}</div>
      {d.parent && <div>This project is a management subproject of <span className="font-semibold">{d.parent.parent_project_name ?? d.parent.parent_project_id}</span>.</div>}
      {!d.parent && d.subprojects.length === 0 && <div>No subproject is linked to this project.</div>}
      {d.subprojects.map(s => (
        <div key={s.subproject_id} className="border-t border-[var(--border)] pt-2 space-y-1">
          <div className="font-semibold">{s.project_name ?? s.subproject_id}</div>
          {s.transfer ? (
            <table className="w-full"><tbody>{s.transfer.streams.map(t => (
              <tr key={t.stream}><td>{t.stream}</td><td>{t.quantity.toLocaleString('en-GB')} {t.unit}</td>
                <td>{t.transfer_price_eur_per_unit == null ? 'no transfer price' : amount(t.transfer_price_eur_per_unit, ccy, t.unit.split('/')[0], 2)}</td>
                <td>{t.basis}</td></tr>))}</tbody>
              <caption className="caption-bottom text-left text-[var(--text-muted)]">Transfer v{s.transfer.version_number}, {formatTime(s.transfer.recorded_at)}</caption></table>
          ) : <div>No internal transfer recorded.</div>}
          {d.can_record_transfer && (
            <div className="flex flex-wrap items-end gap-2">
              <label className="flex flex-col">Hydrogen (t/yr)<input aria-label="Hydrogen t/yr" className="rounded border px-1 py-0.5"
                value={h2.quantity} onChange={e => setH2({ ...h2, quantity: e.target.value })} /></label>
              <label className="flex flex-col">Transfer price ({ccy}/t, optional)<input aria-label="Transfer price" className="rounded border px-1 py-0.5"
                value={h2.price} onChange={e => setH2({ ...h2, price: e.target.value })} /></label>
              <label className="flex flex-col">Basis<input aria-label="Basis" className="rounded border px-1 py-0.5"
                value={h2.basis} onChange={e => setH2({ ...h2, basis: e.target.value })} /></label>
              <button type="button" className={button} disabled={busy || !h2.quantity || !h2.basis}
                onClick={() => act(() => call(`/api/v1/calculation-chain/${P}/subprojects/${encodeURIComponent(s.subproject_id)}/transfers`,
                  { method: 'POST', body: JSON.stringify({ streams: [{ stream: 'hydrogen', quantity: Number(h2.quantity), unit: 't/yr',
                    basis: h2.basis, transfer_price_eur_per_unit: h2.price === '' ? null : Number(h2.price) }] }) }),
                  'Internal transfer recorded as a new version.')}>Record transfer</button>
            </div>)}
        </div>))}
      {d.can_link && (
        <div className="flex flex-wrap items-end gap-2 border-t border-[var(--border)] pt-2">
          <label className="flex flex-col">Your project to link as a subproject (id)
            <input aria-label="Subproject id" className="rounded border px-1 py-0.5" value={subId} onChange={e => setSubId(e.target.value)} /></label>
          <button type="button" className={button} disabled={busy || !subId.trim()}
            onClick={() => act(() => call(`/api/v1/calculation-chain/${P}/subprojects`, { method: 'POST',
              body: JSON.stringify({ subproject_id: subId.trim() }) }), 'Subproject linked.')}>Link subproject</button>
        </div>)}
      {msg && <div role="status">{msg}</div>}
      {readsFinancialPlans && d.subprojects.length > 0 && <ConsolidatedView projectId={projectId} />}
    </div>
  )
}
