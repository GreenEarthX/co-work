// Screen parts of the TEA run report added 26 Nov 2026 (docs/TEA_RESULTS_SCREEN_BRIEF.md, Phase B).
/**
 *   CostEscalation   per line as applied (stored with the run) and over construction as a DISCLOSURE (Q3)
 *   ReturnsSection   NPV, IRR, payback, tax and cash flow of the returns version that cites THIS run,
 *                    read from the financing view. Never the hurdle or its test: no verdict on this screen.
 *   BasisOfPreparation  the committee print's closing notes, from the run's record
 * Every figure is a stored one; nothing is computed here except display arithmetic (shares, cumulative).
 */
import { acc, foot, label, nf, td, tdr, tdtt, th, thr } from '@/lib/houseStyle'
import { CashFlowChart, IndexChart } from './TeaCharts'
import { useFinancingView } from './financingView'
import { formatTime, personLabel, versionLabel } from './teaDisplay'
import { ccyOf, millionsLabel } from '@/lib/money'

/* eslint-disable @typescript-eslint/no-explicit-any */
const m = (n: number | null | undefined) => (n == null ? '—' : acc(n / 1e6, 2))
const pc = (n: number | null | undefined, d = 2) => (n == null ? '—' : `${acc(n * 100, d)}%`)

function Kind({ ix }: { ix: any }) {
  if (!ix) return <>—</>
  return <span className="font-mono text-[10px]" title={ix.ref_id ? `Approved reference row ${ix.ref_id}` : undefined}>
    {ix.kind === 'FORWARD' ? `FORWARD ${String(ix.ref_id ?? '').slice(0, 8)}` : ix.gex_supplied ? 'PUBLISHED (GEX-supplied)' : 'PUBLISHED'}</span>
}

export function CostEscalation({ esc, ccy }: { esc: any; ccy: string }) {
  if (!esc) return <p className={foot} data-testid="escalation-none">Cost escalation per line: not recorded for this run (runs before 26 Nov 2026).</p>
  if (!esc.lines) return <p className={foot} data-testid="escalation-none">Cost escalation per line: {esc.reason}</p>
  const c = esc.construction
  return (
    <section className="space-y-2" data-testid="cost-escalation">
      <div className={label}>Cost escalation · CEPCI to the cost base {esc.cost_base_year}, as applied by the run</div>
      <table className="w-full text-xs" data-testid="escalation-lines">
        <thead><tr><th className={th}>Line</th><th className={th}>Source</th><th className={thr}>Stated, M {ccy}</th>
          <th className={thr}>Price year</th><th className={thr}>Index then</th><th className={thr}>Index at {esc.cost_base_year}</th>
          <th className={thr}>Factor</th><th className={th}>FX</th><th className={thr}>Run, M {ccy}</th></tr></thead>
        <tbody>
          {esc.lines.map((l: any) => (
            <tr key={l.name}>
              <td className={td}>{l.name}</td><td className={td}>{l.source ?? (l.basis === 'CORRELATION' ? 'cost correlation' : '—')}</td>
              <td className={tdr}>{m(l.stated_amount)}</td>
              <td className={tdr} data-testid="price-year">{l.price_year_stated ? l.price_year : <span className="whitespace-nowrap">not stated → {l.price_year}</span>}</td>
              <td className={tdr}>{nf(l.index_price_year?.value, 1)} <Kind ix={l.index_price_year} /></td>
              <td className={tdr}>{nf(l.index_cost_base?.value, 1)} <Kind ix={l.index_cost_base} /></td>
              <td className={tdr}>{nf(l.factor, 5)}</td>
              <td className={td}>{l.fx ? `${nf(l.fx.rate, 4)} ${l.fx.pair}` : 'none'}</td>
              <td className={tdr}>{m(l.amount)}</td>
            </tr>))}
          <tr><td className={tdtt} colSpan={8}>Lines, total</td>
            <td className={`${tdtt} text-right font-mono tabular-nums`}>{m(esc.lines.reduce((s: number, l: any) => s + l.amount, 0))}</td></tr>
        </tbody>
      </table>
      <p className={foot}>Run = stated × factor{esc.lines.some((l: any) => l.fx) ? ' × FX' : ''}, as the TEA engine applied it. FX none: the line is quoted in the run currency. Index: {esc.source}; a FORWARD year is an approved
        GEX index forward row, never a published value. A line with no stated price year is taken at the cost base, unescalated.</p>
      <IndexChart esc={esc} />
      <div className={label}>Escalation over construction · disclosure</div>
      {!c ? <p className="text-xs" data-testid="construction-none">{esc.construction_reason}</p> : (
        <div data-testid="construction">
          <table className="w-full text-xs">
            <thead><tr><th className={thr}>Run year</th><th className={thr}>Calendar year</th><th className={thr}>Spend share</th>
              <th className={thr}>Index</th><th className={thr}>Factor vs {c.cost_base_year}</th>
              <th className={thr}>Capital, cost base, M {ccy}</th><th className={thr}>Capital, escalated, M {ccy}</th></tr></thead>
            <tbody>
              {c.years.map((r: any) => (
                <tr key={r.year}><td className={tdr}>{r.year}</td><td className={tdr}>{r.calendar_year}</td><td className={tdr}>{pc(r.spend_share, 0)}</td>
                  <td className={tdr}>{nf(r.index.value, 1)} <Kind ix={r.index} /></td><td className={tdr}>{nf(r.factor, 5)}</td>
                  <td className={tdr}>{m(r.capital_cost_base)}</td><td className={tdr}>{m(r.capital_escalated)}</td></tr>))}
              <tr><td className={tdtt} colSpan={5}>Fixed capital</td><td className={`${tdtt} text-right font-mono tabular-nums`}>{m(c.fixed_capital_cost_base)}</td>
                <td className={`${tdtt} text-right font-mono tabular-nums`}>{m(c.fixed_capital_escalated)}</td></tr>
            </tbody>
          </table>
          <p className={foot}>{c.note} Construction starts at the FID target date {c.fid_target_date} (schedule card). COD {c.cod_year}: {c.cod_basis}
            {c.forecast_cod_date ? `; the schedule card states ${c.forecast_cod_date}${c.forecast_cod_matches === false ? ', a different year — not reconciled' : ''}` : ''}.
            Working capital {m(c.working_capital_not_escalated)} M {ccy} is not escalated.</p>
        </div>)}
    </section>
  )
}

const SCHEDULE_COLS: [string, string][] = [
  ['revenue', 'Revenue'], ['opex', 'Operating cost'], ['ebitda', 'EBITDA'], ['depreciation', 'Depreciation'],
  ['interest', 'Interest'], ['tax_unlevered', 'Tax, project'], ['tax_levered', 'Tax, equity'], ['net_income', 'Net income'],
  ['fcf_unlevered', 'Project cash flow'], ['fcf_equity', 'Equity cash flow'],
]

/* The cost index's own band carried into the return (R7, 7 Dec 2026). The PF engine prices the same
   plant at the top of the band and reports the UNLEVERED figures only; the levered ones are withheld
   there with their reason, and this names them rather than showing a dash a reader could mistake for
   zero. Never shown INSTEAD of the published figure: always beside it. */
function IndexBandReturn({ ib, mU }: { ib: any; mU: string }) {
  if (!ib) {
    return <p className={foot} data-testid="band-return-none">Return at the top of the cost-index band: not recorded for this
      version (published before 7 Dec 2026, or the run records no band).</p>
  }
  if (ib.applies === false) {
    return <p className={foot} data-testid="band-return-none">Return at the top of the cost-index band: not priced. {ib.reason}</p>
  }
  const w = ib.withheld ?? {}
  return (
    <section className="space-y-2" data-testid="band-return">
      <div className={label}>Return at the top of the cost-index band · unlevered only</div>
      <table className="w-full text-xs" data-testid="band-return-figures">
        <thead><tr><th className={th}>Figure</th><th className={thr}>At expected capital</th>
          <th className={thr}>At the band&rsquo;s top</th><th className={thr}>Change</th><th className={th}>Unit</th></tr></thead>
        <tbody>
          <tr><td className={td}>Construction capital</td><td className={tdr}>{m(ib.construction_expected)}</td>
            <td className={tdr} data-testid="band-capital">{m(ib.construction_at_index_high)}</td>
            <td className={tdr}>{m(ib.increase)} ({pc(ib.increase_pct)})</td><td className={td}>{mU}</td></tr>
          <tr><td className={`${td} font-semibold`}>NPV, project</td><td className={tdr}>{m(ib.npv_at_expected_eur)}</td>
            <td className={`${tdr} font-semibold`} data-testid="band-npv">{m(ib.npv_unlevered_eur)}</td>
            <td className={tdr}>{m(ib.delta_npv_unlevered)}</td><td className={td}>{mU}</td></tr>
          <tr><td className={td}>IRR, project</td><td className={tdr}>{pc(ib.irr_at_expected)}</td>
            <td className={tdr} data-testid="band-irr">{pc(ib.unlevered_irr)}</td>
            <td className={tdr}>{ib.delta_unlevered_irr_bps == null ? '—' : `${acc(ib.delta_unlevered_irr_bps, 1)} bp`}</td><td className={td}></td></tr>
          <tr><td className={td}>Payback, project</td><td className={tdr}>{ib.payback_at_expected == null ? 'none recorded' : nf(ib.payback_at_expected, 2)}</td>
            <td className={tdr}>{ib.payback_years == null ? 'none recorded' : nf(ib.payback_years, 2)}</td>
            <td className={tdr}></td><td className={td}>years</td></tr>
        </tbody>
      </table>
      {ib.moves_nothing && <p className={foot} data-testid="band-moves-nothing">{ib.reason}</p>}
      <p className={foot} data-testid="band-withheld"><span className="font-semibold">Not computed at this capital:</span>{' '}
        {(w.figures ?? []).join(', ')}. {w.reason} {ib.basis} {ib.schedule_basis} What the band itself does not cover
        is stated on the Cost index and market reference tab, with the approved index rows it rests on.</p>
    </section>
  )
}

export function ReturnsSection({ projectId, claimId }: { projectId: string; claimId: string }) {
  const q = useFinancingView(projectId)
  if (q.isLoading) return <p className="text-xs">Reading the financing view…</p>
  if (q.error) return <p className="text-xs" data-testid="returns-refused">{(q.error as Error).message}</p>
  const v = q.data
  const p = v?.published as any
  if (!p) return <p className="text-xs" data-testid="returns-none">{v?.published_none ?? 'No returns version.'} The TEA run itself is pre-tax and unfinanced.</p>
  if (p.tea_claim_id !== claimId) {
    return <p className="text-xs" data-testid="returns-other-run">The latest returns version ({p.identity.case_name} v{p.identity.version_number},
      published {formatTime(p.identity.published_at)}) cites TEA run {p.tea_claim_id ?? 'none'}, not this one: its figures are not shown here.</p>
  }
  const f = p.figures ?? {}
  const dr = p.discount_rates ?? {}
  const mU = millionsLabel(ccyOf(p))                       // D1: the version's own currency
  const er = f.evaluation_rate                              // D2: the rate the project NPV is at
  const npvBasis = er?.basis === 'STATED'
    ? `Project flows at the owner's stated rate ${pc(er.rate)} (evaluation basis), valued at FID; the WACC after tax ${pc(dr.project_wacc_after_tax)} is reported, not used`
    : `Project flows at the WACC after tax ${pc(dr.project_wacc_after_tax)}, valued at FID`
  const sched: any[] = f.schedule ?? []
  const row = (k: string, val: string, unit: string, basis: string, strong = false) => (
    <tr><td className={`${td} ${strong ? 'font-semibold' : ''}`}>{k}</td><td className={`${tdr} ${strong ? 'font-semibold' : ''}`}>{val}</td>
      <td className={td}>{unit}</td><td className={td}><span className="font-mono text-[10px]">CALCULATED</span></td><td className={td}>{basis}</td></tr>)
  return (
    <section className="space-y-2" data-testid="returns-section">
      <div className={label}>Returns · {p.identity.case_name} v{p.identity.version_number} · published {formatTime(p.identity.published_at)} by {personLabel(v?.people, p.identity.published_by)}
        {v?.disclosure !== 'OWNER' ? ` · read as ${v?.disclosure === 'APPOINTED_ENGINEER' ? 'the appointed engineer' : 'a shared reader'}` : ''}</div>
      {f.case_label && <p className={foot}>{f.case_label}</p>}
      <table className="w-full text-xs" data-testid="returns-figures">
        <thead><tr><th className={th}>Figure</th><th className={thr}>Value</th><th className={th}>Unit</th><th className={th}>Standing</th><th className={th}>Basis</th></tr></thead>
        <tbody>
          {row('NPV, project', m(f.npv_unlevered_eur), mU, npvBasis, true)}
          {row('NPV, equity', m(f.npv_levered_eur), mU, `Equity flows at the cost of equity ${pc(dr.cost_of_equity)} (${dr.cost_of_equity_basis ?? 'basis not stated'})`)}
          {row('IRR, project', pc(f.unlevered_irr), '', 'Project flows, after project tax; no financing flows')}
          {row('IRR, equity', pc(f.levered_irr), '', 'Equity flows, after interest, principal and tax')}
          {row('Payback, project', f.payback_years == null ? 'none recorded' : nf(f.payback_years, 2), 'years', 'From FID, undiscounted; the version records none when it is not reached')}
          {row('Payback, equity', f.equity_payback_years == null ? 'none recorded' : nf(f.equity_payback_years, 2), 'years', 'The same measure on equity cash flow')}
          {row('Interest during construction', m(f.idc_eur), mU, 'Sized in the financing case')}
          {row('Debt', m(f.debt_eur), mU, 'Financing case')}
        </tbody>
      </table>
      <IndexBandReturn mU={mU} ib={f.index_band_case ? {
        ...f.index_band_case,
        // The published figures are the comparison's left column: read from the same version, never recomputed.
        npv_at_expected_eur: f.npv_unlevered_eur, irr_at_expected: f.unlevered_irr, payback_at_expected: f.payback_years,
      } : null} />
      <CashFlowChart flows={f.flows?.unlevered ?? []} label="Project cash flow" ccy={ccyOf(p)} />
      {f.flows?.levered?.length ? <CashFlowChart flows={f.flows.levered} label="Equity cash flow" ccy={ccyOf(p)} /> : null}
      {sched.length > 0 && <div className="max-h-96 overflow-auto print:max-h-none print:overflow-visible">
        <table className="w-full text-xs" data-testid="returns-schedule">
          <thead className="sticky top-0 bg-[var(--surface)]"><tr><th className={thr}>Year</th>{SCHEDULE_COLS.map(([, h]) => <th key={h} className={thr}>{h}</th>)}</tr></thead>
          <tbody>
            {sched.map(r => <tr key={r.period ?? r.year}><td className={tdr}>{r.year ?? r.period}</td>
              {SCHEDULE_COLS.map(([k]) => <td key={k} className={tdr}>{m(k === 'opex' || k.startsWith('tax') || k === 'interest' || k === 'depreciation' ? -(r[k] ?? 0) : r[k])}</td>)}</tr>)}
            <tr><td className={tdtt}>Total</td>{SCHEDULE_COLS.map(([k]) => <td key={k} className={`${tdtt} text-right font-mono tabular-nums`}>
              {m(sched.reduce((s, r) => s + (k === 'opex' || k.startsWith('tax') || k === 'interest' || k === 'depreciation' ? -(r[k] ?? 0) : (r[k] ?? 0)), 0))}</td>)}</tr>
          </tbody>
        </table>
      </div>}
      <p className={foot}>{mU}; costs, tax and interest in brackets. Every figure is the returns version's, as published from the calculation chain;
        nothing is recomputed here. The TEA run is pre-tax and unfinanced: tax, debt and returns are the financing case's.
        The band row above is the same version&rsquo;s figures priced again at the top of the run&rsquo;s cost-index band, at the same rate.</p>
    </section>
  )
}

export function BasisOfPreparation({ b, a }: { b: any; a: any }) {
  const cbx = a.cost_basis ?? {}
  const fwd = cbx.cepci_forward
  const tornado: any[] = a.sensitivity?.tornado ?? []
  const conv = Array.from(new Set(tornado.map(t => t.range_basis).filter(Boolean)))
  const review = b.state === 'verified'
    ? `Reviewed ${b.review_basis === 'INDEPENDENT' ? `independently by ${b.reviewed_by_company ?? 'the appointed reviewer'}` : "by the owner's internal function (not independent)"}${b.reviewed_at ? `, ${formatTime(b.reviewed_at)}` : ''}.`
    : b.state === 'superseded' ? 'Superseded by a later run.' : 'Not yet reviewed.'
  return (
    <section className="space-y-1 text-xs" data-testid="basis-of-preparation">
      <ol className="ml-4 list-decimal space-y-1">
        <li>Calculation engine: {versionLabel(b.engine_version)}, run {formatTime(b.created_at)} by {personLabel(b.people, b.run_by)}. Report reference {b.report?.ref}; the same reference reprints the same figures.</li>
        <li>Money: {cbx.currency ?? a.breakdown?.currency}, constant {cbx.cost_year} prices. Index: {cbx.cepci_basis ?? '—'}.
          {fwd ? ` The ${fwd.year} index is a GEX index forward (approved row ${fwd.ref_id}), 90% band ${nf(fwd.low, 1)}–${nf(fwd.high, 1)}, not a published value.` : ''}</li>
        <li>FX: {cbx.fx ? `${cbx.fx.pair} ${cbx.fx.rate}, ${cbx.fx.source}` : 'none applied'}.</li>
        <li>The TEA is pre-tax and unfinanced. NPV, IRR, payback and tax are the returns version's (section 7), never the TEA's.</li>
        <li>Sensitivity ranges: {conv.length ? conv.join('; ') : 'none recorded'}. No Monte Carlo.</li>
        <li>Market reference: {a.market_reference?.applies ? `${a.market_reference.model ?? 'Gabillon'} — ${a.market_reference.molecule}, ${a.market_reference.calibration_status}, ${a.market_reference.n_observations ?? 0} market observations; ${a.market_reference.floor_source ?? ''}` : (a.market_reference?.reason ?? 'not recorded')} Electricity is never priced on a mean-reverting commodity curve.</li>
        <li>Escalation over construction is a disclosure only and changes no figure of the run.</li>
        <li>Review: {review}</li>
      </ol>
    </section>
  )
}
