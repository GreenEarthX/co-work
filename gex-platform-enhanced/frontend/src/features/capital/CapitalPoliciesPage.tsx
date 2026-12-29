// Screen: Bank rules (/capital-policies, /gex-console/capital-policies)
/**
 * The rules behind capital eligibility. GEX staff keep the default rules, a bank
 * keeps its own, and a project owner states the rules of a bank that is not a GEX
 * client. The server decides which of these the caller is, and what it may read.
 */
import { useCallback, useEffect, useState } from 'react'
import { useSelectedProject } from '@/contexts/ProjectContext'
import { useVisibleProjects } from '@/hooks/useVisibleProjects'
import { th, td, foot, label } from '@/lib/houseStyle'
import { capitalCall, type Policies, type PolicyRule } from './capitalApi'

const INTRO = {
  gex: 'Default bank rules - GEX. They apply where a bank has no rule of its own. A second administrator approves each one.',
  bank: "Your institution's rules. Without a project they apply to all your clients; with one, to that project only. A colleague approves each one.",
  owner: 'Rules of a bank that is not a GEX client, as you state them. They are labelled as not confirmed by the bank, apply to this project only, and only your company reads them.',
}
const EMPTY = { institution_id: '', instrument: '', condition: '', value: '', source_name: '' }

const FIGURES = ['dscr_min', 'offtake_coverage_min']
const box = 'border border-slate-300 px-1'

/** The value, picked from the choices the server sends for the condition. */
function ValueInput({ condition, choices, value, onChange }: {
  condition: string; choices?: { value: string; label: string }[]; value: string; onChange: (v: string) => void
}) {
  const [other, setOther] = useState(false)
  if (condition === 'required_gates' && choices) {
    const picked = value ? value.split(',') : []
    const toggle = (id: string) => onChange(choices.map(c => c.value)
      .filter(v => v === id ? !picked.includes(v) : picked.includes(v)).join(','))
    return (
      <details className="relative">
        <summary aria-label="Value" className={`${box} cursor-pointer`}>
          {picked.length ? picked.map(v => v.split('_')[0]).join(', ') : 'Choose gates'}
        </summary>
        <div className="absolute z-10 w-64 border border-slate-400 bg-white p-1">
          {choices.map(c => <label key={c.value} className="flex items-center gap-1">
            <input type="checkbox" checked={picked.includes(c.value)} onChange={() => toggle(c.value)} />{c.label}
          </label>)}
        </div>
      </details>
    )
  }
  const figure = FIGURES.includes(condition)
  if (!choices) {
    return <input aria-label="Value" placeholder="Value" className={box} value={value} disabled={!condition}
      onChange={e => onChange(e.target.value)} />
  }
  return <>
    <select aria-label="Value" className={box} value={other ? 'other' : value}
      onChange={e => { const v = e.target.value; setOther(v === 'other'); onChange(v === 'other' ? '' : v) }}>
      <option value="">Value</option>
      {choices.map(c => <option key={c.value} value={c.value}>{c.label}</option>)}
      {figure && <option value="other">Other number…</option>}
    </select>
    {other && <input aria-label="Other value" className={`${box} w-24`} value={value}
      placeholder={condition === 'dscr_min' ? 'e.g. 1.33' : 'e.g. 0.62'} onChange={e => onChange(e.target.value)} />}
  </>
}

export function CapitalPoliciesPage() {
  const { selectedProjectId, setSelectedProjectId } = useSelectedProject()
  const { projects } = useVisibleProjects()
  const projectId = selectedProjectId && selectedProjectId !== 'all' ? selectedProjectId : ''
  const [data, setData] = useState<Policies | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [form, setForm] = useState(EMPTY)
  const [oneProject, setOneProject] = useState(false)
  const [reason, setReason] = useState('')

  const load = useCallback(() => {
    capitalCall<Policies>(`capital-policies${projectId ? `?project_id=${encodeURIComponent(projectId)}` : ''}`)
      .then(d => { setData(d); setError(null) }).catch(e => { setData(null); setError(e.message) })
  }, [projectId])
  useEffect(load, [load])

  const run = (act: () => Promise<unknown>) => { setError(null); act().then(load).catch(e => setError(e.message)) }
  const role = data?.you.role
  const set = (k: keyof typeof EMPTY) => (e: { target: { value: string } }) => setForm({ ...form, [k]: e.target.value })
  const ready = form.instrument && form.condition && form.value && form.source_name &&
    (role !== 'owner' || (form.institution_id && projectId))

  const submit = () => run(async () => {
    const { institution_id, ...rule } = form
    if (role === 'owner') await capitalCall('capital-policies/entered', { ...rule, institution_id, project_id: projectId })
    else await capitalCall('capital-policies', { ...rule, ...(oneProject && projectId ? { project_id: projectId } : {}) })
    setForm(EMPTY)
  })

  // Whether this caller may change this row. The server refuses anything else.
  const mine = (r: PolicyRule) =>
    role === 'gex' ? r.level === 'GEX_DEFAULT'
      : role === 'bank' ? r.institution_id === data!.you.company_id
        : r.level === 'PROJECT_OWNER'
  const act = (r: PolicyRule, verb: string) =>
    run(() => capitalCall(`capital-policies/${r.rule_id}/${verb}`, verb === 'approve' ? {} : { reason }))

  return (
    <div className="mx-auto max-w-6xl space-y-2 px-2 pb-8">
      <header className="flex flex-wrap items-baseline justify-between gap-2 border-b border-slate-400 pb-1">
        <h1 className="text-[13px] font-semibold">Bank rules</h1>
        {role !== 'gex' && (
          <select aria-label="Project" className="border border-slate-300 px-1 text-xs" value={projectId}
            onChange={e => setSelectedProjectId(e.target.value)}>
            <option value="">Select a project</option>
            {projects.map(p => <option key={p.id} value={p.id}>{p.name}</option>)}
          </select>
        )}
      </header>
      {error && <p className="text-sm text-red-700" role="alert">{error}</p>}
      {data && role && <>
        <p className={foot}>{INTRO[role]}</p>
        <table className="w-full text-xs">
          <thead><tr>{['Whose rule', 'Institution', 'Funding type', 'Condition', 'Value', 'Source', 'State', ''].map(h =>
            <th key={h} className={th}>{h}</th>)}</tr></thead>
          <tbody>
            {data.rules.length === 0 && <tr><td className={td} colSpan={8}>No rule is recorded.</td></tr>}
            {data.rules.map(r => (
              <tr key={r.rule_id}>
                <td className={td}>{data.labels[r.level] ?? r.level}</td>
                <td className={td}>{r.institution_id}</td>
                <td className={td}>{data.instruments[r.instrument] ?? r.instrument}</td>
                <td className={td}>{data.conditions[r.condition] ?? r.condition}</td>
                <td className={`${td} font-mono`}>{r.value}</td>
                <td className={td}>{r.source_name}</td>
                <td className={td}>{r.state === 'proposed' ? 'awaiting approval' : r.state}</td>
                <td className={td}>
                  {mine(r) && data.you.can_write && <span className="flex gap-2">
                    {r.state === 'proposed' && <>
                      {r.proposed_by === data.you.user_id ? <span className={foot}>a second person approves</span>
                        : <button type="button" className="underline" onClick={() => act(r, 'approve')}>Approve</button>}
                      <button type="button" className="underline disabled:text-slate-400" disabled={!reason.trim()}
                        onClick={() => act(r, 'reject')}>Reject</button>
                    </>}
                    {(r.state === 'entered' || (r.state === 'approved' && r.approved_by === data.you.user_id)) &&
                      <button type="button" className="underline disabled:text-slate-400" disabled={!reason.trim()}
                        onClick={() => act(r, 'withdraw')}>Withdraw</button>}
                  </span>}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        {data.you.can_write && <>
          <input aria-label="Reason" placeholder="Reason, needed to reject or withdraw"
            className="w-80 border border-slate-300 px-1 text-xs" value={reason} onChange={e => setReason(e.target.value)} />
          <div className={label}>{role === 'owner' ? 'State a bank rule' : 'Propose a rule'}</div>
          {role === 'owner' && !projectId ? <p className={foot}>Select a project first.</p> : (
            <div className="flex flex-wrap items-center gap-2 text-xs">
              {role === 'owner' && <input aria-label="Bank name" placeholder="Bank name" className="border border-slate-300 px-1"
                value={form.institution_id} onChange={set('institution_id')} />}
              <select aria-label="Funding type" className="border border-slate-300 px-1" value={form.instrument} onChange={set('instrument')}>
                <option value="">Funding type</option>
                {Object.entries(data.instruments).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
              </select>
              <select aria-label="Condition" className="border border-slate-300 px-1" value={form.condition}
                onChange={e => setForm({ ...form, condition: e.target.value, value: '' })}>
                <option value="">Condition</option>
                {Object.entries(data.conditions).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
              </select>
              <ValueInput key={form.condition} condition={form.condition} choices={data.choices?.[form.condition]}
                value={form.value} onChange={value => setForm(f => ({ ...f, value }))} />
              <input aria-label="Source document" placeholder="Source document" className="border border-slate-300 px-1"
                value={form.source_name} onChange={set('source_name')} />
              {role === 'bank' && projectId && <label className="flex items-center gap-1">
                <input type="checkbox" checked={oneProject} onChange={e => setOneProject(e.target.checked)} />
                This project only</label>}
              <button type="button" className="border border-slate-400 px-2 disabled:text-slate-400" disabled={!ready}
                onClick={submit}>{role === 'owner' ? 'Record' : 'Propose'}</button>
            </div>
          )}
        </>}
      </>}
    </div>
  )
}
