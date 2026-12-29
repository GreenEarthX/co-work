/**
 * WP4 part 3 (brief B3 / B5): accounting brackets screen-wide, a single rule above and a double rule below totals,
 * the CEPCI escalation under Capital, and the one-axis yardstick chart whose bands come only from a recorded covenant.
 */
import { fireEvent, render, screen, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { describe, expect, it } from 'vitest'
import { TeaResultsView } from '../TeaResultsPage'
import { acct, M, Rows } from '../sections'
import { CashFlowChart, ScaleChart } from '../charts'
import type { TeaResults } from '../api'

const ESC = { cost_base_year: 2026, source: 'GEX CEPCI record', lines: [{ name: 'E78 Electrolyser', basis: 'QUOTE', stated_amount: 16e6, price_year: 2023, price_year_stated: true,
  index_price_year: { value: 797.9, kind: 'PUBLISHED' }, index_cost_base: { value: 834.6, kind: 'FORWARD' }, factor: 1.04, fx: null, amount: 16.6e6 }], series: [], construction: null, construction_reason: 'no schedule' }
const RUN = (esc?: any) => ({ claim_id: 'C', lcop: 5.26, run_by: 'u', engine_version: '3.2.3', created_at: '2026-12-01T10:00:00Z', report: { ref: 'R' }, inputs_now: { status: 'UNCHANGED' },
  tea_inputs: { request: {}, defaults_used: [], analysis: { cost_basis: { currency: 'USD', cost_year: 2026 }, escalation: esc,
    breakdown: { per_kg: { capital: 3, fixed: {}, variable: {}, by_product_credit: 0, levelized_cost: 5.26 }, capital_costs: { fixed_capital: 10e6 }, years: [] }, sensitivity: { tornado: [] } } } })
const r = (over: any = {}, esc?: any): TeaResults => ({ project: { project_id: 'p', project_name: 'P' }, access: 'OWNER', currency: 'USD', run: RUN(esc), cost_basis: null,
  version: { identity: { case_name: 'c', version_number: 1 }, currency: 'USD', results: { npv_unlevered_eur: -27_094_703, unlevered_irr: -0.02, total_investment_eur: 10e6, fci_eur: 10e6, devex_eur: 0,
    debt_metrics: { dscr_min: 1.1, llcr_status: 'COMPUTED' }, flows: { first_period: 0, unlevered: [] }, timeline: [] } },
  version_note: null, basis: null, rate: { value: 0.1, basis: 'STATED' }, reference_price: null, revenue_standing: { status: 'x', label: 'x' }, statement: 's',
  cash_profile_computed: false, segments: [], transfer: null, open_items: [], not_computed: { consolidated_levelised_cost: 'n', one_way_curves: 'n' }, people: {}, ...over } as any)
const show = (x: TeaResults, tab?: string) => { render(<MemoryRouter><TeaResultsView r={x} /></MemoryRouter>); if (tab) fireEvent.click(screen.getByRole('tab', { name: tab })) }

describe('accounting convention', () => {
  it('negatives in brackets, positives plain, a figure that rounds to zero without brackets', () => {
    expect(acct(-1234.5, 2)).toBe('(1,234.50)'); expect(acct(1234.5, 2)).toBe('1,234.50'); expect(acct(-0.001, 2)).toBe('0.00')
    expect(M(-27_094_703)).toBe('(27.09)'); expect(M(null)).toBe('—')
  })
  it('the decision strip shows the NPV in brackets and the IRR with its sign', () => {
    show(r())
    expect(within(screen.getByTestId('metric-npv')).getByText('(27.09)')).toBeTruthy()
    expect(screen.getByTestId('tea-results').textContent).not.toMatch(/−27\.09/)
  })
  it('a Total row has a single rule above and a double rule below', () => {
    render(<table><Rows rows={[['Fixed capital', '10.00'], ['Total investment', '10.00']]} /></table>)
    const row = screen.getByText('Total investment').closest('tr')!
    expect(row.getAttribute('data-total')).toBe('true'); expect(row.style.borderBottom).toContain('double')
    expect(screen.getByText('Fixed capital').closest('tr')!.getAttribute('data-total')).toBeNull()
  })
})

describe('chart axes follow the convention', () => {
  it('a negative tick is in brackets, with no minus sign', () => {
    const { container } = render(<CashFlowChart periods={[0, 1, 2]} flows={[-6e6, -4e6, 3e6]} cumulative={[-6e6, -10e6, -7e6]} unit="M USD" phases={[]} />)
    const ticks = Array.from(container.querySelectorAll('text')).map(t => t.textContent ?? '')
    expect(ticks.some(t => /^\(\d/.test(t))).toBe(true)
    expect(ticks.some(t => /^[−-]\d/.test(t))).toBe(false)
  })
})

describe('cost escalation under Capital', () => {
  it('shows the per-line table and the index chart when the run recorded them', () => {
    show(r({}, ESC), 'Capital and funding')
    expect(within(screen.getByTestId('escalation')).getByTestId('escalation-lines').textContent).toContain('E78 Electrolyser')
  })
  it('says so when the run recorded no escalation, never an empty panel', () => {
    show(r(), 'Capital and funding')
    expect(screen.getByTestId('escalation-none')).toBeTruthy()
  })
})

describe('yardstick scale chart', () => {
  const yard = { label: 'Open market numbers, compiled by GEX', marker: 'Open market', no_comparison: 'No available comparison.',
    figures: { open_market_min_dscr: { metric: 'open_market_min_dscr', recorded: true, value_base: 1.48, unit: 'x', price_base_date: '2026-10-01', source_name: 'S', approved_by: 'a' } } }
  it('draws the project and open-market markers with no band when no covenant is recorded, and says so', () => {
    show(r({ peer_position: null, open_market_yardstick: yard }))
    const box = screen.getByTestId('yardstick-scale')
    expect(within(box).getByTestId('marker-project')).toBeTruthy(); expect(within(box).getByTestId('marker-market')).toBeTruthy()
    expect(within(box).queryAllByTestId('scale-band')).toHaveLength(0)
    expect(box.textContent).toContain('No covenant is recorded'); expect(box.textContent).toContain('Open market: 1.48')
  })
  it('draws the three neutral bands with factual labels from a covenant the record states', () => {
    render(<ScaleChart label="Minimum DSCR" project={1.1} market={1.48} marker="Open market" covenant={1.3} />)
    const bands = screen.getAllByTestId('scale-band')
    expect(bands).toHaveLength(3)
    const txt = bands.map(b => b.textContent).join('|')
    expect(txt).toContain('Cash flow below debt service (< 1.00)'); expect(txt).toContain('Below the covenant minimum (1.00–1.30)')
    expect(txt).toContain('At or above the covenant minimum (≥ 1.30)')
    expect(txt).not.toMatch(/strong|breakeven|viable|fail/i)
  })
  it('draws nothing for the project when the version has no computed DSCR', () => {
    show(r({ peer_position: null, open_market_yardstick: yard, version: { ...r().version, results: { ...r().version!.results, debt_metrics: { dscr_min: null, llcr_status: 'NOT_COMPUTED' } } } }))
    expect(screen.queryByTestId('yardstick-scale')).toBeNull()
  })
})
