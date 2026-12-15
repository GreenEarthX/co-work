// Screen: Shared panels (no screen) — the financing view as the Capital Stack and the Debt Waterfall show it
/**
 * Both screens read useFinancingView and nothing else (JML, 24 Nov 2026). Every figure here is a stored
 * one: a published returns version's results, or an owner's financing case. Nothing is computed, assumed
 * or taken from the project record. Where there is no record, the panel says so.
 */
import { ccyOf, millionsLabel } from '@/lib/money'
import { Link } from 'react-router-dom'
import { th, thr, td, tdr, foot, label, statusLine } from '@/lib/houseStyle'
import { formatTime, personLabel } from './teaDisplay'
import { eurM, pct, STANDING_LABEL, type FinancingView, type Published, type WorkingCase } from './financingView'

const CHAIN = '/finance/calculation-chain'

export function PublishedStatus({ p, people }: { p: Published; people: FinancingView['people'] }) {
  const sv = p.source_versions ?? {}
  return (
    <div className={statusLine} data-testid="published-status">
      <span className="font-semibold">{p.identity.case_name} v{p.identity.version_number}</span>
      <span>published {formatTime(p.identity.published_at)}</span>
      <span>by {personLabel(people, p.identity.published_by)}</span>
      {sv.cost_basis && <span>· cost basis v{sv.cost_basis.version_number}</span>}
      {sv.tea_base_case && <span>· TEA {sv.tea_base_case.claim_id} ({String(sv.tea_base_case.review_basis ?? 'review not recorded').toLowerCase()})</span>}
      {sv.financing_case && <span>· financing v{sv.financing_case.version_number}</span>}
      {p.review.needs_review && <span className="text-amber-700" data-testid="needs-review">· needs review: {p.review.changes.map(c => c.detail).join(' ')}</span>}
    </div>
  )
}

export function NothingPublished({ view }: { view: FinancingView }) {
  return (
    <div className="border border-slate-300 bg-slate-50 px-3 py-2 text-sm text-slate-700" data-testid="nothing-published">
      {view.published_none}{' '}
      {view.disclosure === 'OWNER'
        ? <>Figures appear here once a returns version is published from <Link className="underline" to={CHAIN}>the calculation chain</Link> (step 4).</>
        : <>The owner shares a published returns version; nothing else is shown.</>}
    </div>
  )
}

export function RemainingAssumptions({ p }: { p: Published }) {
  if (!p.remaining_assumptions.length) return null
  return (
    <section>
      <div className={label}>Remaining assumptions of this version</div>
      <table className="w-full text-xs">
        <thead><tr><th className={th}>Input</th><th className={thr}>Value</th><th className={th}>Source</th><th className={th}>Standing</th></tr></thead>
        <tbody>{p.remaining_assumptions.map(a => (
          <tr key={a.name}><td className={td}>{a.name}</td><td className={tdr}>{String(a.value)}</td>
            <td className={td}>{a.source}</td><td className={td}>{a.verification_status}</td></tr>))}</tbody>
      </table>
    </section>
  )
}

export function ConstructionTable({ p }: { p: Published }) {
  const rows = p.figures.construction ?? []
  if (!rows.length) return null
  return (
    <section>
      <div className={label}>Construction drawdown ({millionsLabel(ccyOf(p))}), stored with the version</div>
      <table className="w-full text-xs" data-testid="construction-table">
        <thead><tr><th className={th}>Period</th><th className={thr}>CAPEX</th><th className={thr}>Debt draw</th>
          <th className={thr}>Equity</th><th className={thr}>Grant</th><th className={thr}>IDC</th></tr></thead>
        <tbody>{rows.map(r => (
          <tr key={r.period}><td className={td}>{r.period}</td><td className={tdr}>{eurM(r.capex)}</td><td className={tdr}>{eurM(r.debt_draw)}</td>
            <td className={tdr}>{eurM(r.equity)}</td><td className={tdr}>{eurM(r.grant)}</td><td className={tdr}>{eurM(r.idc)}</td></tr>))}</tbody>
      </table>
    </section>
  )
}

export function WorkingCases({ cases, people }: { cases: WorkingCase[]; people: FinancingView['people'] }) {
  return (
    <section data-testid="working-cases">
      <div className={label}>Your financing cases (owner only, not published)</div>
      {!cases.length ? <p className={foot}>No financing case is saved on <Link className="underline" to={CHAIN}>the calculation chain</Link>.</p> : (
        <table className="w-full text-xs">
          <thead><tr><th className={th}>Case</th><th className={th}>Standing</th><th className={th}>TEA run</th><th className={thr}>FCI</th>
            <th className={thr}>Debt</th><th className={thr}>Grant</th><th className={thr}>Rate</th><th className={thr}>Tenor</th>
            <th className={thr}>Unfunded need</th><th className={thr}>at index 95%</th>
            <th className={th}>Saved</th></tr></thead>
          <tbody>{cases.map(c => (
            <tr key={c.version_id} data-testid={`case-${c.standing.standing}`}>
              <td className={td}>v{c.version_number}</td>
              <td className={td}><span className="font-semibold">{STANDING_LABEL[c.standing.standing]}</span>
                {c.standing.reasons.map((r, i) => <div key={i} className="text-slate-600">{r}</div>)}</td>
              <td className={td}>{c.tea_claim_id ?? '—'}</td>
              <td className={tdr}>{eurM(c.fci_eur)}</td><td className={tdr}>{eurM(c.debt_eur)}</td><td className={tdr}>{eurM(c.grant_eur)}</td>
              <td className={tdr}>{pct(c.interest_rate)}</td><td className={tdr}>{c.debt_tenor_years ?? '—'}</td>
              <td className={tdr}>{c.funding ? (c.funding.remaining_need_eur == null ? 'unknown' : eurM(c.funding.remaining_need_eur)) : 'no plan'}</td>
              {/* R7: the same need with the cost index at the top of its 90% band. A dash means
                  the run records no band that applies, which the funding panel states in words. */}
              <td className={tdr} data-testid={`case-index-need-${c.version_id}`}>
                {c.funding?.index_exposure?.applies
                  ? (c.funding.index_exposure.remaining_need_at_index_high == null
                      ? 'unknown' : eurM(c.funding.index_exposure.remaining_need_at_index_high))
                  : '—'}</td>
              <td className={td}>{personLabel(people, c.saved_by)}, {formatTime(c.saved_at)}</td>
            </tr>))}</tbody>
        </table>)}
      {/* The unit names the cases' own currencies. With no case there is no amount to label, so no unit is
          printed: a default would name a currency nothing on the screen is in (an INR project read "M EUR"). */}
      <p className={foot} data-testid="working-cases-foot">{cases.length ? <>{[...new Set(cases.map(c => millionsLabel(ccyOf(c))))].join(', ')}. Standing is re-derived on every read from the TEA run each case cites. </> : null}Only a version published
        from <Link className="underline" to={CHAIN}>the chain</Link> reaches a lender.</p>
    </section>
  )
}
