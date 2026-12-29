// Screen: Capital eligibility ladder (on Capital Stack, Capital Eligibility and Producer Bankability)
/**
 * The six steps (GEX v5). Steps 1-3 are GEX's computation from the gates and the
 * rules in force; steps 4-6 are what the institution did, and GEX never computes
 * them. A step GEX cannot judge says so; it is never shown as met.
 */
import { useCallback, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { th, td, foot, label } from '@/lib/houseStyle'
import { capitalCall, fileSha256, type DecisionEvent, type Eligibility, type Ladder, type StepValue } from './capitalApi'

export const STEPS = [
  'Potential eligibility', 'Ready to engage', 'Ready for due diligence',
  'Conditional approval', 'Binding commitment', 'Available for drawdown',
]
const institutionName = (id: string) => (id === 'GEX' ? 'Default assumptions by GEX' : id)

const computed = (v: StepValue) =>
  v === true ? <span className="font-semibold text-emerald-700">Met</span>
    : v === false ? <span>Not met</span>
      : v === 'NO_APPROVED_POLICY' ? <span className="text-amber-700">No approved policy</span>
        : <span className="text-amber-700">Not assessable</span>

const recorded = (e: DecisionEvent | null) =>
  !e ? <span className="text-slate-400">—</span>
    : e.in_effect ? <span className="font-semibold text-emerald-700">Recorded {e.decided_at}</span>
      : <span className="text-amber-700">Awaiting second person</span>

export function CapitalLadder({ projectId }: { projectId?: string | null }) {
  const [data, setData] = useState<Eligibility | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [institution, setInstitution] = useState('')

  const load = useCallback(() => {
    if (!projectId || projectId === 'all') return
    setError(null)
    capitalCall<Eligibility>(`capital-eligibility/${encodeURIComponent(projectId)}`)
      .then(d => {
        if (!Array.isArray(d?.ladders)) throw new Error('The server sent no eligibility result.')
        setData(d)
      }).catch(e => { setData(null); setError(e.message) })
  }, [projectId])
  useEffect(load, [load])

  if (!projectId || projectId === 'all') return null
  if (error) return <p className={foot} role="alert">Capital eligibility: {error}</p>
  if (!data) return <p className={foot}>Reading capital eligibility…</p>

  const names = [...new Set(data.ladders.map(l => l.institution_id))]
  const current = names.includes(institution) ? institution : names[0]
  const ladders = data.ladders.filter(l => l.institution_id === current)

  return (
    <section data-testid="capital-ladder" className="space-y-1">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <div className={label}>Capital eligibility</div>
        <div className="flex items-baseline gap-3 text-xs">
          {names.length > 1 && (
            <select aria-label="Institution" className="border border-slate-300 px-1 py-0.5 text-xs"
              value={current} onChange={e => setInstitution(e.target.value)}>
              {names.map(n => <option key={n} value={n}>{institutionName(n)}</option>)}
            </select>
          )}
          <Link className="underline" to="/capital-policies">Bank rules</Link>
        </div>
      </div>
      {data.readiness.message && <p className="text-xs text-amber-700">{data.readiness.message}</p>}
      {!current ? <p className={foot}>No institution to show.</p> : (
        <table className="w-full text-xs">
          <thead><tr><th className={th}>{institutionName(current)}</th>
            {STEPS.map((s, i) => <th key={s} className={th}>{i + 1}. {s}</th>)}</tr></thead>
          <tbody>
            {ladders.map(l => <Row key={l.instrument} l={l} name={data.instruments[l.instrument] ?? l.instrument}
              you={data.you} projectId={data.project_id} onChange={load} />)}
          </tbody>
        </table>
      )}
      <p className={foot}>
        Steps 1–3 are GEX's computation from the gates and the rules in force. Steps 4–6 are recorded from the
        institution. GEX does not approve, commit or release capital.
      </p>
    </section>
  )
}

function Row({ l, name, you, projectId, onChange }: {
  l: Ladder; name: string; you: Eligibility['you']; projectId: string; onChange: () => void
}) {
  const [open, setOpen] = useState(false)
  const rules = Object.entries(l.rules)
  const writes = you.can_record && l.institution_id !== 'GEX' &&
    (you.role === 'gex' || you.company_id === l.institution_id)
  return (
    <>
      <tr>
        <td className={td}>
          <button type="button" className="text-left underline" aria-expanded={open}
            onClick={() => setOpen(!open)}>{name}</button>
        </td>
        <td className={td}>{computed(l.step_1_potential_eligibility)}</td>
        <td className={td}>{computed(l.step_2_engagement_ready)}</td>
        <td className={td}>{computed(l.step_3_due_diligence_ready)}</td>
        <td className={td}>{recorded(l.step_4_conditional_approval)}</td>
        <td className={td}>{recorded(l.step_5_binding_commitment)}</td>
        <td className={td}>{recorded(l.step_6_available_for_drawdown)}</td>
      </tr>
      {open && (
        <tr><td className={td} colSpan={7}>
          {l.blocking_conditions.length > 0
            ? <ul className="list-disc pl-4">{l.blocking_conditions.map(b => <li key={b}>{b}</li>)}</ul>
            : <p>Nothing is blocking the computed steps.</p>}
          {l.gate_basis && <p className={foot}>Gates required by: {l.gate_basis}</p>}
          {rules.length > 0 && <p className={foot}>Rules used: {rules.map(([c, r]) =>
            `${c.replace(/_/g, ' ')} ${r.value} (${r.label}; ${r.source})`).join(' · ')}</p>}
          {writes && <Decisions l={l} you={you} projectId={projectId} onChange={onChange} />}
        </td></tr>
      )}
    </>
  )
}

/** Record, confirm and withdraw steps 4-6. Shown only to the institution and GEX staff. */
function Decisions({ l, you, projectId, onChange }: {
  l: Ladder; you: Eligibility['you']; projectId: string; onChange: () => void
}) {
  const [step, setStep] = useState(4)
  const [decidedAt, setDecidedAt] = useState('')
  const [file, setFile] = useState<File | null>(null)
  const [reason, setReason] = useState('')
  const [error, setError] = useState<string | null>(null)
  const events = [l.step_4_conditional_approval, l.step_5_binding_commitment, l.step_6_available_for_drawdown]
    .filter(Boolean) as DecisionEvent[]
  const base = `capital-decisions/${encodeURIComponent(projectId)}`
  const run = (act: () => Promise<unknown>) => { setError(null); act().then(onChange).catch(e => setError(e.message)) }
  const record = () => run(async () => capitalCall(base, {
    institution_id: l.institution_id, instrument: l.instrument, step,
    decided_at: decidedAt, evidence_sha256: await fileSha256(file!),
  }))
  return (
    <div className="mt-2 space-y-1 border-t border-slate-200 pt-1">
      {events.map(e => (
        <div key={e.event_id} className="flex flex-wrap items-baseline gap-2">
          <span>Step {e.step}: {STEPS[e.step - 1]}, decided {e.decided_at}</span>
          {e.state === 'awaiting_confirmation' && (e.recorded_by === you.user_id
            ? <span className="text-amber-700">A second person must confirm it.</span>
            : <button type="button" className="underline" onClick={() => run(() =>
              capitalCall(`${base}/${e.event_id}/confirm`, {}))}>Confirm</button>)}
          <button type="button" className="underline disabled:text-slate-400" disabled={!reason.trim()}
            onClick={() => run(() => capitalCall(`${base}/${e.event_id}/withdraw`, { reason }))}>Withdraw</button>
        </div>
      ))}
      {events.length > 0 && <input aria-label="Reason for withdrawal" placeholder="Reason for withdrawal"
        className="w-64 border border-slate-300 px-1" value={reason} onChange={e => setReason(e.target.value)} />}
      <div className="flex flex-wrap items-center gap-2">
        <select aria-label="Step" className="border border-slate-300 px-1" value={step}
          onChange={e => setStep(Number(e.target.value))}>
          {[4, 5, 6].map(n => <option key={n} value={n}>{n}. {STEPS[n - 1]}</option>)}
        </select>
        <input aria-label="Decided on" type="date" className="border border-slate-300 px-1"
          value={decidedAt} onChange={e => setDecidedAt(e.target.value)} />
        <input aria-label="Supporting document" type="file" onChange={e => setFile(e.target.files?.[0] ?? null)} />
        <button type="button" className="border border-slate-400 px-2 disabled:text-slate-400"
          disabled={!decidedAt || !file} onClick={record}>Record decision</button>
      </div>
      <p className={foot}>The document stays with you: only its fingerprint (sha256) is recorded.</p>
      {error && <p className="text-red-700" role="alert">{error}</p>}
    </div>
  )
}
