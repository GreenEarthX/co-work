/**
 * GreenMesh · attribute chain (India demo v4 Phase 4, D4: JML 30 Nov 2026). Read-only.
 *
 * Renders GET /calculation-chain/{p}/attribute-chain and nothing else: the planned chain of a project and its
 * subprojects (from the cost bases, TEA runs and internal transfer), what GreenMesh records for each link, the
 * certification evidence, and the premium's standing. Nothing here certifies, computes or writes; before production
 * every link reads "Not recorded" and the premium is zero.
 */
import { Fragment } from 'react'
import { useSearchParams } from 'react-router-dom'
import { useSelectedProject } from '@/contexts/ProjectContext'
import { STATE_WORDS, streamName, useAttributeChain, type AttributeChain, type ChainLink, type ChainSegment } from './attributeChain'

const num = (v: number | null | undefined, digits = 1) =>
  v == null ? 'not stated' : v.toLocaleString('en-US', { maximumFractionDigits: digits })

const ROLE: Record<string, string> = { PARENT: 'Parent', SUBPROJECT: 'Subproject', PROJECT: 'Project' }

function StateTag({ state }: { state: ChainLink['attribute']['state'] }) {
  const tone = state === 'RECORDED' ? 'border-[#0f766e] text-[#0f766e]'
    : state === 'NOT_IDENTIFIED' ? 'border-amber-600 text-amber-700' : 'border-slate-400 text-slate-600'
  return <span className={`inline-block rounded-sm border px-1.5 py-px text-[11px] font-medium ${tone}`}>{STATE_WORDS[state] ?? state}</span>
}

function LinkCard({ l }: { l: ChainLink }) {
  const product = l.kind === 'PRODUCT'
  return (
    <div className={`w-[250px] shrink-0 rounded border bg-white p-3 ${product ? 'border-slate-800' : 'border-slate-300'}`}
      data-testid={`link-${l.kind}-${l.stream}`}>
      <div className="flex items-baseline justify-between gap-2">
        <span className="text-[11px] uppercase tracking-wide text-slate-500">{product ? 'Product' : 'Input'}</span>
        <StateTag state={l.attribute.state} />
      </div>
      <div className="mt-1 text-[15px] font-semibold text-slate-900">{streamName(l)}</div>
      {l.origin && <div className="text-[12px] text-slate-700">{l.origin.label}</div>}
      {l.planned && (
        <div className="mt-2 text-[12px] text-slate-700">
          <span className="font-medium text-slate-900">Planned {num(l.planned.value)} {l.planned.unit}</span>
          {l.planned.required != null && <span> · requires {num(l.planned.required)} {l.planned.unit}</span>}
          {l.planned.basis && <span className="block text-[11px] text-slate-500">{l.planned.basis}</span>}
          <span className="block text-[11px] text-slate-500">{l.planned.source}</span>
        </div>)}
      {product && l.custody && (
        <div className="mt-2 text-[12px] text-slate-700">
          Custody: {l.custody.periods} period(s), {l.custody.lots} lot(s), {num(l.custody.lot_kg, 0)} kg
          {Object.keys(l.tokens ?? {}).length > 0 && (
            <span className="block">Tokens: {Object.entries(l.tokens!).map(([k, v]) => `${v} ${k.toLowerCase()}`).join(', ')}</span>)}
          {(l.confirmed_trades ?? []).length > 0 && <span className="block">Confirmed trade: {l.confirmed_trades!.join(', ')}</span>}
        </div>)}
      <p className="mt-2 border-t border-slate-100 pt-2 text-[11.5px] leading-snug text-slate-600">{l.attribute.detail}</p>
    </div>
  )
}

function Arrow({ label }: { label?: string }) {
  return (
    <div className="flex shrink-0 flex-col items-center justify-center px-1 text-slate-400" aria-hidden>
      {label && <span className="mb-1 max-w-[90px] text-center text-[10.5px] leading-tight text-slate-500">{label}</span>}
      <span className="text-xl leading-none">→</span>
    </div>
  )
}

function SegmentBlock({ s }: { s: ChainSegment }) {
  if (s.withheld) return (
    <div className="rounded border border-dashed border-slate-300 p-3 text-[12px] text-slate-600">
      {ROLE[s.role] ?? s.role} · {s.project_id}: {s.detail}</div>)
  const links = s.links ?? []
  const inputs = links.filter(l => l.kind === 'INPUT')
  const product = links.find(l => l.kind === 'PRODUCT')
  return (
    <section className="self-start rounded border border-slate-200 bg-slate-50 p-3" data-testid={`segment-${s.role}`}>
      <header className="mb-2 flex flex-wrap items-baseline gap-x-3 text-[12px] text-slate-600">
        <span className="text-[13px] font-semibold text-slate-900">{ROLE[s.role] ?? s.role} · {s.project_name}</span>
        <span>phase {s.phase ?? 'not stated'}</span>
        <span>TEA run {s.tea_run ?? 'none'}</span>
        <span>cost basis v{s.cost_basis_version ?? '—'}</span>
      </header>
      <div className="flex items-stretch gap-1 overflow-x-auto pb-1">
        <div className="flex flex-col gap-2">{inputs.map(l => <LinkCard key={l.stream} l={l} />)}</div>
        {product && <><Arrow /><div className="flex items-center"><LinkCard l={product} /></div></>}
      </div>
    </section>
  )
}

function Table({ head, rows }: { head: string[]; rows: (string | number | null | undefined)[][] }) {
  return (
    <table className="w-full text-[12.5px]">
      <thead><tr className="border-b border-slate-300 text-left text-[11px] uppercase tracking-wide text-slate-500">
        {head.map(h => <th key={h} className="py-1.5 pr-3 font-medium">{h}</th>)}</tr></thead>
      <tbody>{rows.map((r, i) => (
        <tr key={i} className="border-b border-slate-100 align-top">
          {r.map((c, j) => <td key={j} className="py-1.5 pr-3 text-slate-800">{c ?? '—'}</td>)}</tr>))}</tbody>
    </table>
  )
}

export function AttributeChainView({ c }: { c: AttributeChain }) {
  const segs = c.segments
  const transfer = (s: ChainSegment) =>
    s.links?.some(l => l.origin?.code === 'INTERNAL_TRANSFER') ? 'internal transfer' : undefined
  const name = (pid: string) => segs.find(s => s.project_id === pid)?.project_name ?? pid
  return (
    <div className="min-h-full bg-[#f1f5f9]" data-testid="attribute-chain">
      <div className="border-b border-slate-200 bg-white px-6 py-4">
        <div className="text-[11px] font-semibold uppercase tracking-[0.12em] text-slate-500">GreenMesh · Attribute chain</div>
        <h1 className="mt-1 text-[22px] font-semibold text-slate-900">{segs[0]?.project_name ?? c.project.project_name}
          {segs.length > 1 && <span className="font-normal text-slate-500"> and {segs.length - 1} subproject(s)</span>}</h1>
        <p className="mt-1 text-[12px] text-slate-600">Read-only. Assembled from stored records; nothing on this page is
          computed, certified or written. Stage: <b>{c.stage === 'BEFORE_PRODUCTION' ? 'before production' : 'recording'}</b> ·
          Currency {c.currency}</p>
      </div>
      <main className="mx-auto max-w-[1360px] space-y-4 px-6 py-5">
        <p className="rounded border border-slate-200 bg-white px-4 py-3 text-[13.5px] text-slate-800" data-testid="statement">{c.statement}</p>

        <section className="space-y-2 rounded border border-slate-200 bg-white p-4">
          <h2 className="text-[13px] font-semibold text-slate-900">Chain, in flow order</h2>
          <div className="flex items-stretch gap-1 overflow-x-auto">
            {segs.map((s, i) => (
              <Fragment key={s.project_id}>
                {i > 0 && <Arrow label={transfer(s)} />}
                <SegmentBlock s={s} />
              </Fragment>))}
          </div>
        </section>

        <div className="grid gap-4 lg:grid-cols-2">
          <section className="rounded border border-slate-200 bg-white p-4" data-testid="mass-balance">
            <h2 className="mb-2 text-[13px] font-semibold text-slate-900">Mass balance</h2>
            <Table head={['Custody periods', 'Closed', 'Lots', 'Lot kg', 'Allocated kg']}
              rows={[[c.mass_balance.periods, c.mass_balance.closed_periods, c.mass_balance.lots,
                num(c.mass_balance.lot_kg, 0), num(c.mass_balance.allocated_kg, 0)]]} />
            <p className="mt-2 text-[12px] text-slate-600">{c.mass_balance.label}</p>
          </section>
          <section className="rounded border border-slate-200 bg-white p-4" data-testid="premium">
            <h2 className="mb-2 text-[13px] font-semibold text-slate-900">Certification premium</h2>
            <div className="flex items-baseline gap-2">
              <span className="text-[26px] font-semibold text-slate-900" style={{ fontVariantNumeric: 'tabular-nums' }}>
                {num(c.premium.applied.value, 2)}</span>
              <span className="text-[12px] text-slate-600">{c.premium.applied.currency} applied · {c.premium.status.toLowerCase()}</span>
            </div>
            <p className="text-[12.5px] text-slate-800">{c.premium.label}</p>
            <p className="mt-1 text-[12px] text-slate-600">Registry: {c.premium.reference.label}.</p>
          </section>
        </div>

        <section className="rounded border border-slate-200 bg-white p-4" data-testid="evidence">
          <h2 className="mb-2 text-[13px] font-semibold text-slate-900">Certification evidence and the reviewer's notes</h2>
          {c.evidence.length ? <Table head={['Item', 'Segment', 'Status', 'Note on record']}
            rows={c.evidence.map(e => [e.label, name(e.project_id), e.status.replace(/_/g, ' ').toLowerCase(), e.note])} />
            : <p className="text-[12px] text-slate-600">No certification evidence is on record.</p>}
        </section>

        <div className="grid gap-4 lg:grid-cols-2">
          <section className="rounded border border-slate-200 bg-white p-4">
            <h2 className="mb-2 text-[13px] font-semibold text-slate-900">Rules applied once production is recorded</h2>
            <Table head={['Rule', 'Valid from', 'Valid to']}
              rows={c.rules.map(r => [r.rule.replace(/_/g, ' ').toLowerCase(), r.valid_from ?? 'open', r.valid_to ?? 'open'])} />
            <p className="mt-2 text-[12px] text-slate-600">{c.rules_note}</p>
          </section>
          <section className="rounded border border-slate-200 bg-white p-4" data-testid="not-built">
            <h2 className="mb-2 text-[13px] font-semibold text-slate-900">Not built</h2>
            <ul className="space-y-1.5 text-[12.5px] text-slate-700">
              {c.not_built.map(n => <li key={n.item}><b>{n.item}.</b> {n.detail}</li>)}</ul>
          </section>
        </div>
      </main>
    </div>
  )
}

/** Route: /greenmesh?project= (else the selected project). */
export function AttributeChainPage() {
  const [params] = useSearchParams()
  const { selectedProjectId } = useSelectedProject()
  const project = params.get('project') || (selectedProjectId && selectedProjectId !== 'all' ? selectedProjectId : null)
  const q = useAttributeChain(project)
  if (!project) return <p className="p-6 text-sm">Choose a project.</p>
  if (q.isLoading) return <p className="p-6 text-sm text-slate-600">Reading the chain's records…</p>
  if (q.error) return <p className="p-6 text-sm">{(q.error as Error).message}</p>
  return <AttributeChainView c={q.data!} />
}
