// The committee report: the same results object as an A4 document (Phase 2 brief §2.2). Draft, never approved by
// GEX; the review and approval table is for the readers to sign. Scenario and uncertainty views are not part of it.
/* eslint-disable @typescript-eslint/no-explicit-any */
import { formatTime, versionLabel } from '../teaDisplay'
import { analysis, breakdown, personOf, results, type TeaResults } from './api'
import { BoundaryDiagram, CashFlowChart, Tornado, Waterfall } from './charts'
import { M, OpenMarketYardstick, boundaryFlows, costParts, fullYear, phases, tornadoRows } from './sections'

const n = (v: number | null | undefined, d = 2) =>
  v == null || !Number.isFinite(Number(v)) ? '—' : Number(v).toLocaleString('en-GB', { minimumFractionDigits: d, maximumFractionDigits: d })
const pct = (v: number | null | undefined, d = 1) => (v == null ? '—' : `${n(Number(v) * 100, d)} %`)

const PRINT_CSS = `
@page { size: A4; margin: 18mm 16mm 20mm 16mm;
  @bottom-left { content: var(--gex-run-ref); font: 9px "JetBrains Mono", monospace; color: #64748b; }
  @bottom-right { content: "Page " counter(page) " of " counter(pages); font: 9px "Inria Sans", sans-serif; color: #64748b; } }
@media print {
  body * { visibility: hidden; }
  [data-testid="committee-report"], [data-testid="committee-report"] * { visibility: visible; }
  [data-testid="committee-report"] { position: absolute; left: 0; top: 0; width: 100%; box-shadow: none !important; margin: 0 !important; padding: 0 !important; }
  .cr-section { break-inside: auto; } .cr-keep { break-inside: avoid; } table { width: 100%; table-layout: fixed; }
  td, th { overflow-wrap: anywhere; }
}`

function H({ k, children }: { k: number; children: React.ReactNode }) {
  return <h2 className="mt-7 border-b border-slate-900 pb-1 font-serif text-[17px] font-semibold text-slate-900">{k}. {children}</h2>
}
/** A cell holding a figure (right-aligned, tabular); text stays left in the body face. */
const isFigure = (c: React.ReactNode) => typeof c === 'number' || (typeof c === 'string' && /^[−\-+(]?[\d.,]+\)?( ?(%|M|yr|years))?$/.test(c.trim()))

function T({ head, rows, testId }: { head: string[]; rows: React.ReactNode[][]; testId?: string }) {
  // A column holding any figure is right-aligned throughout, so its words ("Not defined") line up with its numbers.
  const num = head.map((_, j) => j > 0 && rows.some(r => isFigure(r[j])))
  return (
    <table className="cr-keep mt-2 w-full text-[11px]" data-testid={testId}>
      <thead><tr className="border-b border-slate-900 text-left text-slate-600">{head.map((h, i) =>
        <th key={i} className={`py-1 pr-2 ${num[i] ? 'text-right' : ''}`}>{h}</th>)}</tr></thead>
      <tbody>{rows.map((r, i) => <tr key={i} className="border-b border-slate-200">{r.map((c, j) =>
        <td key={j} className={`py-1 pr-2 align-top ${num[j] ? 'text-right font-mono tabular-nums' : ''}`}>{c}</td>)}</tr>)}</tbody>
    </table>
  )
}

export function CommitteeReport({ r }: { r: TeaResults }) {
  const ccy = r.currency, run = r.run, res = results(r), bd = breakdown(r), cp = res.cash_profile, cap = bd.capital_costs ?? {}
  // The sign-off block reads the run's review state (brief B4): who reviewed, for which company, on what basis. A raw enum
  // is never printed; a superseded run says so; no review is "not reviewed". GEX approves nothing: that row stays unsigned.
  const REVIEW_BASIS: Record<string, string> = { INDEPENDENT: 'independent review', OWNER_INTERNAL: "the owner's internal review, not independent" }
  const reviewLine = run?.approved_by
    ? `${personOf(r, run.approved_by)}${run.reviewed_by_company ? `, ${run.reviewed_by_company}` : ''} (${REVIEW_BASIS[String(run.review_basis ?? '')] ?? 'basis not recorded'})${run.state === 'superseded' ? '; this run is superseded by a later run' : ''}`
    : run?.state === 'superseded' ? 'not reviewed; this run is superseded by a later run' : 'not reviewed'
  const vid = r.version?.identity, vTitle = vid ? `${vid.case_name} (v${vid.version_number})` : ''
  const esc = analysis(r).escalation, mr = analysis(r).market_reference
  // forward index years the run relied on: the series and the construction years, deduplicated (each is an approved row, never published)
  const fwd: { year: number; ref_id?: string; low: number; high: number }[] = [
    ...((esc?.series ?? []) as any[]).map(p => ({ year: p.year, ...p })),
    ...((esc?.construction?.years ?? []) as any[]).map(y => ({ year: y.calendar_year, ...y.index }))]
    .filter(p => p.kind === 'FORWARD' && p.low != null && p.high != null)
    .filter((p, i, all) => all.findIndex(q => q.year === p.year) === i).sort((a, b) => a.year - b.year)
  const ref = run?.report?.ref ?? run?.claim_id
  const id = r.version?.identity
  const title = id ? `${id.case_name} (v${id.version_number})` : `TEA run ${run?.claim_id}`
  const { parts, total } = costParts(r)
  const fy = fullYear(r)
  const b = boundaryFlows(r)
  const flows: number[] = res.flows?.unlevered ?? []
  const life = res.timing?.operating_life_years
  return (
    <div className="mx-auto my-6 max-w-[820px] bg-white px-14 py-12 shadow print:my-0 print:shadow-none" data-testid="committee-report"
      style={{ ['--gex-run-ref' as any]: `"${ref} · ${r.project.project_name ?? ''}"` }}>
      <style>{PRINT_CSS}</style>
      <div className="text-[10px] font-semibold uppercase tracking-[0.14em] text-slate-500">Techno-economic assessment</div>
      <h1 className="mt-2 font-serif text-[28px] font-semibold leading-tight text-slate-900">{r.project.project_name}<br />{title}</h1>
      <p className="mt-1 text-[13px] text-slate-600">Results of model run <span className="font-mono">{ref}</span> for the reader named below</p>
      <div className="mt-4 border-t-2 border-slate-900" />
      <T testId="document-control" head={['Document control', '']} rows={[
        ['Project', `${r.project.project_name} (${r.project.project_id})`],
        ['Case', title],
        ['Model run', `${ref}, evaluated ${formatTime(run?.created_at)}; ${run?.engine} ${run?.engine_version}`],
        ['Prepared by', personOf(r, run?.run_by)],
        ['Prepared for', r.access === 'RETURNS_SHARE' ? 'The reader the owner shared this version with' : "The owner's investment committee"],
        ['Currency and units', `${ccy}; M ${ccy} = million ${ccy}; t = tonne`],
        ['Status', 'Draft for committee review — not approved (see section 10)'],
      ]} />
      <p className="mt-2 border-b border-slate-300 pb-2 text-[10px] text-slate-500">Confidential. Prepared for the named reader; not to be circulated further
        without the consent of the project owner. This document reports the stored output of one model run and the returns version that cites it; it is not
        an independent valuation, a credit opinion or an audit opinion. GEX states facts against the owner's rate and gives no verdict.</p>

      <div className="cr-section"><H k={1}>Summary of findings</H>
        <p className="mt-2 text-[12px] leading-5" data-testid="cr-statement">{r.statement}</p>
        <T head={['Measure', 'Result', 'Reference']} rows={[
          [`Levelised cost, ${ccy}/kg`, n(run?.lcop), r.reference_price ? `${n(r.reference_price.value)} ${r.reference_price.kind}` : 'none stated'],
          [`Net present value at ${pct(r.rate.value)}, M ${ccy}`, r.version ? M(res.npv_unlevered_eur) : 'Not computed', r.rate.basis === 'STATED' ? "owner's stated rate" : 'derived hurdle'],
          ['Unlevered IRR', r.version ? (res.unlevered_irr == null ? 'Not defined' : pct(res.unlevered_irr, 2)) : 'Not computed', pct(r.rate.value)],
          ['Capital recovery, discounted', !cp ? 'Not computed' : cp.payback_discounted_years == null ? 'Not reached' : `${n(cp.payback_discounted_years, 1)} yr`, life ? `${life}-year life` : ''],
          [`Peak cumulative cash requirement, M ${ccy}`, cp?.peak_requirement ? M(cp.peak_requirement.value) : 'Not computed', cp?.peak_requirement ? `year ${cp.peak_requirement.period}` : ''],
        ]} /></div>

      <div className="cr-section"><H k={2}>Project and scope</H>
        <p className="mt-2 text-[12px]">{b.title}, {b.subtitle}. Revenue: {r.revenue_standing.label}.</p>
        <div className="cr-keep mt-2"><BoundaryDiagram {...b} /></div></div>

      <div className="cr-section"><H k={3}>Capital cost</H>
        <div className="cr-keep"><Waterfall unit={`M ${ccy}`} height={220} total={{ label: 'Fixed capital', value: Number(cap.fixed_capital ?? 0) / 1e6 }}
          parts={[['ISBL', cap.isbl], ['OSBL', cap.osbl], ['Design & engineering', cap.design_and_engineering], ['Contingency', cap.contingency]]
            .map(([l, v]) => ({ label: String(l), value: Number(v ?? 0) / 1e6 }))} /></div>
        {r.cost_basis && <T head={['Line', `Installed, M ${ccy}`, 'Status']} rows={r.cost_basis.lines.map(l => [`${l.line_ref} ${l.description ?? ''}`, M(l.installed_cost_eur), l.status_label])} />}</div>

      <div className="cr-section"><H k={4}>Funding requirement</H>
        <T head={['Item', `M ${ccy}`, 'Source']} rows={r.version ? [
          ['Fixed capital (FCI)', M(res.fci_eur), 'PF engine'], ['Pre-FID spend (DEVEX)', M(res.devex_eur), 'PF engine'],
          ['Total investment', M(res.total_investment_eur), 'PF engine'], ['Interest during construction', M(res.idc_eur), 'financing case'],
          ['Working capital', M(cap.working_capital), 'TEA run'],
          ['Land, insurance in construction, financing fees, owner\'s costs', 'not entered', 'the total is incomplete']] : [['Funding', 'Not computed', r.version_note ?? '']]} /></div>

      <div className="cr-section"><H k={5}>Operating cost and revenue</H>
        <T head={['Item', `M ${ccy} per year`, 'Basis']} rows={[
          ...Object.entries(bd.variable_opex?.streams ?? {}).map(([k, v]) => [`Variable: ${k}`, M(Number(v), 3), 'TEA run, full output']),
          ...Object.entries(bd.fixed_opex?.components ?? {}).filter(([, v]) => Number(v) > 0).map(([k, v]) => [`Fixed: ${k.replace(/_/g, ' ')}`, M(Number(v), 3), 'TEA run']),
          ...(fy ? [[`Revenue, year ${fy.year}`, M(fy.revenue), r.revenue_standing.label]] : []),
        ]} /></div>

      <div className="cr-section"><H k={6}>Levelised cost</H>
        <div className="cr-keep"><Waterfall unit={`${ccy}/kg`} height={220} parts={parts} total={{ label: 'Levelised cost', value: total }}
          refLine={r.reference_price ? { value: r.reference_price.value, label: `${r.reference_price.kind} ${n(r.reference_price.value)}` } : null} /></div></div>

      <div className="cr-section"><H k={7}>Cash flow and returns</H>
        {r.version && cp ? <div className="cr-keep"><CashFlowChart periods={cp.periods} flows={flows} cumulative={cp.cumulative} unit={`M ${ccy}`}
          phases={phases(res.timeline ?? [])} lowest={cp.peak_requirement} positiveAt={cp.payback_undiscounted_years} /></div>
          : <p className="mt-2 text-[12px]">{r.version ? 'Cumulative and discounted cash: not computed by this version.' : r.version_note}</p>}</div>

      <div className="cr-section"><H k={8}>Sensitivity</H>
        <div className="cr-keep"><Tornado rows={tornadoRows(r).map(t => ({ label: t.label, low: t.low_lcop, high: t.high_lcop }))}
          base={Number(analysis(r).sensitivity?.base_lcop ?? run?.lcop)} unit={`Levelised cost, ${ccy}/kg`} /></div>
        <p className="text-[10px] text-slate-500">Each input moved on its own over the range the TEA engine ran (stated per input in the run). Scenario and uncertainty views are previews and are not part of this report.</p></div>

      <div className="cr-section"><H k={9}>Basis of preparation, assumptions and limitations</H>
        <ul className="mt-2 list-disc space-y-1 pl-5 text-[11px]">
          <li data-testid="basis-engine">Calculation engine: {versionLabel(run?.engine_version)}, run {formatTime(run?.created_at)} by {personOf(r, run?.run_by)}; report reference {run?.report?.ref ?? run?.claim_id}.
            Cost base {analysis(r).cost_basis?.cost_year}, {ccy}.</li>
          <li data-testid="basis-scope">{bd.note ?? 'Pre-tax, unfinanced levelised cost.'} The TEA is pre-tax and unfinanced. Tax, NPV, IRR, payback and every financing ratio are the PF engine's
            {r.version ? `, from ${vTitle} (published ${formatTime(r.version.identity?.published_at)}), which cites this run` : ' returns version, and none cites this run: they are not computed here'}.</li>
          <li data-testid="basis-cepci">Cost index: {analysis(r).cost_basis?.cepci_basis ?? 'GEX CEPCI record'}. {!esc?.lines
            ? 'The forward years the run relied on are not recorded for it (the escalation record starts with runs of 26 Nov 2026).'
            : fwd.length === 0
            ? 'No forward year is used.'
            : `Forward years (approved GEX index forward rows, each a forecast with its 90 % band, never a published value): ${fwd.map(f => `${f.year}${f.ref_id ? ` (row ${String(f.ref_id).slice(0, 8)})` : ''} ${n(f.low, 1)}–${n(f.high, 1)}`).join('; ')}.`}
            {` FX: ${analysis(r).cost_basis?.fx ? `${analysis(r).cost_basis.fx.pair} ${analysis(r).cost_basis.fx.rate}, ${analysis(r).cost_basis.fx.source}` : 'none applied'}.`} Escalation over construction is a disclosure and changes no figure of the run.</li>
          <li data-testid="basis-market">Market reference: {(mr?.reason ?? 'not recorded for this run').replace(/\.?$/, '.')} No fuel price curve is drawn.</li>
          <li>Rate: {pct(r.rate.value)}, {r.rate.basis === 'STATED' ? `the owner's stated evaluation rate${r.basis?.source ? ` (${r.basis.source})` : ''}` : 'the project hurdle derived from the capital stack'}.</li>
          {(run?.tea_inputs?.defaults_used ?? []).filter((d: any) => String(d.name).startsWith('openpytea.')).map((d: any) =>
            <li key={d.name}>OpenPyTEA default still applied: {d.name.split('.')[1]} = {JSON.stringify(d.value)} ({d.basis ?? 'default'}).</li>)}
          {r.open_items.filter(o => o.kind !== 'DEFAULTS').map((o, i) => <li key={i}>{o.text}</li>)}
          {Object.values(r.not_computed).map((t, i) => <li key={`nc${i}`}>Not computed: {t}</li>)}
        </ul></div>

      <div className="cr-section cr-keep"><H k={10}>Review and approval</H>
        <T testId="sign-off" head={['Role', 'Name and function', 'Signature', 'Date']} rows={[
          ['Prepared by', personOf(r, run?.run_by), '', formatTime(run?.created_at)],
          ['Reviewed by', reviewLine, '', run?.reviewed_at ? formatTime(run.reviewed_at) : ''],
          ['Approved by', 'not approved', '', ''],
        ]} /></div>

      {r.version && (res.schedule ?? []).length > 0 && <div className="cr-section"><H k={11}>Appendix A. Annual cash flow</H>
        <T testId="appendix-cash-flow" head={['Year', 'Revenue', 'Operating cost', 'EBITDA', 'Tax', 'Free cash flow']}
          rows={(res.schedule as any[]).map(s => [s.year, M(s.revenue), M(s.opex), M(s.ebitda), M(s.tax_unlevered), M(s.fcf_unlevered)])} />
        <p className="mt-1 text-[10px] text-slate-500">M {ccy}; project level, before financing; as stored with {title}.</p></div>}

      {/* B5 / Q10: the open-market yardstick may leave GEX, with its label, its sources and the "No available comparison"
          line above it. The peer cohort never does: nothing from r.peer_position is read in this file. */}
      {r.open_market_yardstick && <div className="cr-section" data-testid="committee-yardstick"><H k={12}>Appendix B. Comparison</H>
        <p className="mt-2 text-[12px] font-semibold">{r.open_market_yardstick.no_comparison}</p>
        <OpenMarketYardstick r={r} /></div>}
    </div>
  )
}
