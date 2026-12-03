// A reader's review of a published returns version (alembic 132, India demo E4, 27 Nov 2026).
// A reader the owner shared a version with records CONDITIONS, QUESTIONS or DECLINED on it (GEX records no
// approval). The owner sees every review; a reader sees its own company's. A review rests on ONE version:
// when a later version exists, it is shown as superseded, never carried over. The server decides all of it.
import { useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { getAuthHeader } from '@/lib/authToken'
import { formatTime, personLabel } from './teaDisplay'

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(path, { ...init, headers: { 'Content-Type': 'application/json', ...getAuthHeader() } })
  const body = await res.json().catch(() => ({}))
  if (!res.ok) {
    const d = body?.detail
    throw new Error(typeof d === 'string' ? d : d?.message ?? `The server answered ${res.status}.`)
  }
  return body as T
}

interface Review { review_id: string; version_id: string; version_number: number | null; reviewer_user_id: string
  decision: 'CONDITIONS' | 'QUESTIONS' | 'DECLINED'; conditions: string[]; note: string | null; reviewed_at: string
  basis: { basis: 'CURRENT' | 'SUPERSEDED' | 'WITHDRAWN' | 'UNKNOWN'; detail: string } }
interface ReviewList { reviews: Review[]; people: Record<string, unknown>; meaning: string }
interface VersionRef { version_id: string; case_name: string; version_number: number; withdrawal?: unknown }

const DECISION_LABEL = { CONDITIONS: 'Conditions', QUESTIONS: 'Questions', DECLINED: 'Declined' } as const
const BASIS_STYLE: Record<string, string> = { CURRENT: 'bg-slate-100 text-slate-800',
  SUPERSEDED: 'bg-amber-100 text-amber-900', WITHDRAWN: 'bg-red-100 text-red-900', UNKNOWN: 'bg-slate-100 text-slate-600' }
const button = 'rounded border border-[var(--border)] px-2 py-1 text-xs hover:bg-[var(--surface-hover,#f8fafc)] disabled:opacity-40'

export function ReturnsReviews({ projectId, versions, isReader }: { projectId: string; versions: VersionRef[]; isReader: boolean }) {
  const qc = useQueryClient()
  const P = encodeURIComponent(projectId)
  const q = useQuery({ queryKey: ['returns-reviews', projectId], retry: false,
    queryFn: () => call<ReviewList>(`/api/v1/returns-cases/${P}/reviews`) })
  const open = versions.filter(v => !v.withdrawal)
  const [versionId, setVersionId] = useState(open[0]?.version_id ?? '')
  const [decision, setDecision] = useState<Review['decision']>('CONDITIONS')
  const [items, setItems] = useState('')
  const [note, setNote] = useState('')
  const [msg, setMsg] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  if (q.error) return null

  async function submit() {
    setBusy(true); setMsg(null)
    try {
      await call(`/api/v1/returns-cases/${P}/versions/${encodeURIComponent(versionId)}/reviews`, { method: 'POST',
        body: JSON.stringify({ decision, conditions: items.split('\n').map(s => s.trim()).filter(Boolean),
          note: note.trim() || null }) })
      setMsg('Review recorded on this version.'); setItems(''); setNote('')
      qc.invalidateQueries({ queryKey: ['returns-reviews', projectId] })
    } catch (e) { setMsg((e as Error).message) } finally { setBusy(false) }
  }

  return (
    <div data-testid="returns-reviews" className="rounded border border-[var(--border)] bg-[var(--surface)] p-4 space-y-3 text-xs">
      <div className="text-sm font-semibold">Reviews of published versions</div>
      {q.data && <div className="text-[var(--text-muted)]">{q.data.meaning}</div>}
      {/* A response without a reviews list (an older server, a stub) shows nothing, never a blank screen. */}
      {q.data && !Array.isArray(q.data.reviews) && <div>Reviews could not be read.</div>}
      {q.data && Array.isArray(q.data.reviews) && q.data.reviews.length === 0 && <div>No review recorded.</div>}
      {(Array.isArray(q.data?.reviews) ? q.data!.reviews : []).map(r => (
        <div key={r.review_id} className="border-t border-[var(--border)] pt-2 space-y-1">
          <div className="flex flex-wrap items-center gap-2">
            <span className="font-semibold">{DECISION_LABEL[r.decision]}</span>
            <span>on v{r.version_number ?? '?'}</span>
            <span>by {personLabel(q.data!.people, r.reviewer_user_id)}, {formatTime(r.reviewed_at)}</span>
            <span data-testid="review-basis" className={`rounded px-2 py-0.5 ${BASIS_STYLE[r.basis?.basis] ?? ''}`}>
              {r.basis?.basis === 'CURRENT' ? 'current version' : (r.basis?.basis ?? 'unknown').toLowerCase()}</span>
          </div>
          {r.basis?.basis !== 'CURRENT' && <div className="text-[var(--text-muted)]">{r.basis?.detail}</div>}
          {r.conditions.length > 0 && <ol className="list-decimal pl-5">{r.conditions.map((c, i) => <li key={i}>{c}</li>)}</ol>}
          {r.note && <div>{r.note}</div>}
        </div>))}
      {isReader && open.length > 0 && (
        <div className="border-t border-[var(--border)] pt-3 space-y-2" data-testid="review-form">
          <div className="font-semibold">Record your review</div>
          <div className="flex flex-wrap gap-2">
            <label className="flex flex-col">Version
              <select aria-label="Version" className="rounded border px-1 py-0.5" value={versionId} onChange={e => setVersionId(e.target.value)}>
                {open.map(v => <option key={v.version_id} value={v.version_id}>{v.case_name} v{v.version_number}</option>)}
              </select></label>
            <label className="flex flex-col">Decision
              <select aria-label="Decision" className="rounded border px-1 py-0.5" value={decision}
                onChange={e => setDecision(e.target.value as Review['decision'])}>
                {(Object.keys(DECISION_LABEL) as Review['decision'][]).map(d => <option key={d} value={d}>{DECISION_LABEL[d]}</option>)}
              </select></label>
          </div>
          <label className="flex flex-col">{decision === 'QUESTIONS' ? 'Questions' : 'Conditions'}, one per line
            <textarea aria-label="Items" rows={3} className="rounded border px-1 py-0.5" value={items} onChange={e => setItems(e.target.value)} /></label>
          <label className="flex flex-col">Note{decision === 'DECLINED' ? ' (the reason, required)' : ''}
            <input aria-label="Note" className="rounded border px-1 py-0.5" value={note} onChange={e => setNote(e.target.value)} /></label>
          <button type="button" className={button} disabled={busy || !versionId} onClick={submit}>Record review</button>
          <div className="text-[var(--text-muted)]">A review records your position on this version only. It is not a credit approval or a financing commitment.</div>
        </div>)}
      {msg && <div role="status">{msg}</div>}
    </div>
  )
}
