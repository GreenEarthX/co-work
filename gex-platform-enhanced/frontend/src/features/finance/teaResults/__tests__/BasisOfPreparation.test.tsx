/** WP4 (brief B4): the committee report's basis of preparation states the CEPCI record and forward rows, the engine and its
 *  version, that the TEA is pre-tax and unfinanced, where returns come from, and that there is no fuel price curve and why. */
import { render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { describe, expect, it } from 'vitest'
import { TeaResultsView } from '../TeaResultsPage'

const ESC = { cost_base_year: 2026, lines: [], construction: { cod_year: 2029, years: [{ calendar_year: 2027, index: { value: 880, kind: 'FORWARD', low: 800, high: 960, ref_id: 'abcdef1234567' } }] },
  series: [{ year: 2025, value: 813.1, kind: 'PUBLISHED' }, { year: 2026, value: 834.6, kind: 'FORWARD', low: 749.2, high: 925.8, ref_id: '317b8568ffff' }] }
const r = (over: any = {}) => ({ project: { project_id: 'p', project_name: 'P' }, access: 'OWNER', currency: 'USD',
  run: { claim_id: 'CLM-1', lcop: 5, run_by: 'u', engine: 'openpytea', engine_version: '3.2.3', created_at: '2026-12-01T10:00:00Z', report: { ref: 'GEX-TEA-1' }, inputs_now: { status: 'UNCHANGED' },
    tea_inputs: { request: {}, defaults_used: [], analysis: { escalation: ESC, cost_basis: { currency: 'USD', cost_year: 2026, cepci_basis: 'CEPCI 2026 (GEX index forward)', fx: { pair: 'EUR/USD', rate: 1.08, source: 'cost basis' } },
      market_reference: { applies: false, reason: 'Gabillon calibrates the CEPCI forward only; a fuel price curve needs a recorded price series and none is recorded.' },
      breakdown: { note: 'Pre-tax, unfinanced.', per_kg: { capital: 3, fixed: {}, variable: {}, by_product_credit: 0, levelized_cost: 5 }, capital_costs: {}, years: [] }, sensitivity: { tornado: [] } } } },
  cost_basis: null, version: null, version_note: 'no version', basis: null, rate: { value: 0.1, basis: 'STATED' }, reference_price: null, revenue_standing: { status: 'x', label: 'x' }, statement: 's',
  cash_profile_computed: false, segments: [], transfer: null, open_items: [], not_computed: {}, people: {}, ...over } as any)
const show = (x: any) => render(<MemoryRouter><TeaResultsView r={x} initialView="committee" /></MemoryRouter>)

describe('basis of preparation: a run with no escalation record', () => {
  const old = () => { const x = r(); x.run.tea_inputs.analysis.escalation = undefined; x.run.tea_inputs.analysis.market_reference = undefined; return x }
  it('does not claim no forward year is used when the run recorded none', () => {
    show(old()); const t = screen.getByTestId('basis-cepci').textContent!
    expect(t).toContain('not recorded for it'); expect(t).not.toContain('No forward year is used')
  })
  it('ends the market reference reason with a full stop before the next sentence', () => {
    show(old()); expect(screen.getByTestId('basis-market').textContent).toContain('not recorded for this run. No fuel price curve is drawn.')
  })
})

describe('basis of preparation', () => {
  it('names the engine and version, the cost base and the run reference', () => {
    show(r()); const t = screen.getByTestId('basis-engine').textContent!
    expect(t).toContain('OpenPyTEA 3.2.3'); expect(t).toContain('GEX-TEA-1'); expect(t).toContain('Cost base 2026')
  })
  it('states pre-tax and unfinanced, and that no returns version cites the run when none does', () => {
    show(r()); const t = screen.getByTestId('basis-scope').textContent!
    expect(t).toContain('pre-tax and unfinanced'); expect(t).toContain("PF engine's"); expect(t).toContain('none cites this run')
  })
  it('names the returns version that cites the run', () => {
    show(r({ version: { identity: { case_name: 'Base', version_number: 2, published_at: '2026-12-02T09:00:00Z' }, currency: 'USD', results: {} }, version_note: null }))
    expect(screen.getByTestId('basis-scope').textContent).toContain('Base (v2)')
  })
  it('lists each forward year with its approved row and 90 % band, once, and the FX', () => {
    show(r()); const t = screen.getByTestId('basis-cepci').textContent!
    expect(t).toContain('2026 (row 317b8568) 749.2–925.8'); expect(t).toContain('2027 (row abcdef12) 800.0–960.0')
    expect(t).not.toContain('2025'); expect(t).toContain('EUR/USD 1.08'); expect(t).toContain('disclosure')
  })
  it('with no forward year it says none is used', () => {
    show(r({ run: { ...r().run, tea_inputs: { ...r().run.tea_inputs, analysis: { ...r().run.tea_inputs.analysis, escalation: { ...ESC, series: [], construction: null } } } } }))
    expect(screen.getByTestId('basis-cepci').textContent).toContain('No forward year is used')
  })
  it('states why there is no fuel price curve, from the run, never from the screen', () => {
    show(r()); const t = screen.getByTestId('basis-market').textContent!
    expect(t).toContain('CEPCI forward only'); expect(t).toContain('No fuel price curve is drawn')
  })
})
