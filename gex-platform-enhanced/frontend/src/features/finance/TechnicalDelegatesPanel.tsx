// Technical delegates (India demo E2, 27 Nov 2026): the owner's executive lets ONE outside engineer save
// cost bases and run the TEA on this project. The server decides who may grant (`can_manage`) and checks
// every grantee; this panel only shows the answer. Rights: core/technical_delegate.py.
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

interface Delegate { entitlement_id: string; user_id: string; granted_by: string; granted_at: string
  expires_at: string | null; revoked_at: string | null; reason: string | null; status: string }
interface Listing { delegates: Delegate[]; can_manage: boolean; people: Record<string, unknown>; rights: string }

const button = 'rounded border border-[var(--border)] px-2 py-1 text-xs hover:bg-[var(--surface-hover,#f8fafc)] disabled:opacity-40'

export function TechnicalDelegatesPanel({ projectId }: { projectId: string }) {
  const qc = useQueryClient()
  const P = encodeURIComponent(projectId)
  const q = useQuery({ queryKey: ['technical-delegates', projectId], retry: false,
    queryFn: () => call<Listing>(`/api/v1/calculation-chain/${P}/technical-delegates`) })
  const [userId, setUserId] = useState('')
  const [reason, setReason] = useState('')
  const [msg, setMsg] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  if (q.isLoading || q.error || !q.data) return null
  const { delegates, can_manage, people, rights } = q.data
  const active = delegates.filter(d => d.status === 'active')

  async function act(fn: () => Promise<unknown>, ok: string) {
    setBusy(true); setMsg(null)
    try { await fn(); setMsg(ok); setUserId(''); setReason(''); qc.invalidateQueries({ queryKey: ['technical-delegates', projectId] }) }
    catch (e) { setMsg((e as Error).message) } finally { setBusy(false) }
  }

  return (
    <div data-testid="technical-delegates" className="rounded border border-[var(--border)] p-3 text-xs space-y-2">
      <div className="font-semibold">Technical delegates</div>
      <div className="text-[var(--text-muted)]">{rights}</div>
      {active.length === 0 ? <div>No outside engineer holds technical edit rights.</div> : (
        <table className="w-full"><tbody>
          {active.map(d => (
            <tr key={d.entitlement_id} className="border-t border-[var(--border)]">
              <td className="py-1">{personLabel(people, d.user_id)}</td>
              <td>granted by {personLabel(people, d.granted_by)}, {formatTime(d.granted_at)}</td>
              <td>{d.expires_at ? `until ${formatTime(d.expires_at)}` : 'until revoked'}</td>
              <td>{can_manage && <button type="button" className={button} disabled={busy}
                onClick={() => act(() => call(`/api/v1/calculation-chain/${P}/technical-delegates/${d.entitlement_id}`,
                  { method: 'DELETE' }), 'Technical edit rights revoked.')}>Revoke</button>}</td>
            </tr>))}
        </tbody></table>)}
      {can_manage && (
        <div className="flex flex-wrap items-end gap-2">
          <label className="flex flex-col">Engineer's user id
            <input aria-label="Engineer's user id" className="rounded border px-1 py-0.5" value={userId}
              onChange={e => setUserId(e.target.value)} /></label>
          <label className="flex flex-col">Reason
            <input aria-label="Reason" className="rounded border px-1 py-0.5" value={reason}
              onChange={e => setReason(e.target.value)} /></label>
          <button type="button" className={button} disabled={busy || !userId.trim()}
            onClick={() => act(() => call(`/api/v1/calculation-chain/${P}/technical-delegates`, { method: 'POST',
              body: JSON.stringify({ user_id: userId.trim(), reason: reason.trim() || null }) }),
              'Technical edit rights granted.')}>Grant technical edit</button>
        </div>)}
      {msg && <div role="status">{msg}</div>}
    </div>
  )
}
