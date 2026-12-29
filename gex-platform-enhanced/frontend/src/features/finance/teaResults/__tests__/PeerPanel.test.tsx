/**
 * TEA results brief B5, screen side (WP4). The screen only renders what the payload carries: no peer block when the
 * server flag is off, "No available comparison." with the labelled open-market figures below five projects, one factual
 * sentence per metric above it, and no peer statistic anywhere in the committee report (Q9).
 */
import { fireEvent, render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { describe, expect, it } from 'vitest'
import { TeaResultsView } from '../TeaResultsPage'
import type { TeaResults } from '../api'

const RUN = { claim_id: 'CLM-1', lcop: 5.26, run_by: 'u', engine: 'openpytea', engine_version: '3.2.3', created_at: '2026-12-01T10:00:00Z',
  report: { ref: 'GEX-TEA-1' }, inputs_now: { status: 'UNCHANGED' },
  tea_inputs: { request: {}, defaults_used: [], analysis: { cost_basis: { currency: 'USD', cost_year: 2026 },
    breakdown: { per_kg: { capital: 3, fixed: {}, variable: {}, by_product_credit: 0, levelized_cost: 5.26 }, capital_costs: {}, years: [] }, sensitivity: { tornado: [] } } } }
const base = (over: Partial<TeaResults> = {}) => ({
  project: { project_id: 'p1', project_name: 'P1' }, access: 'OWNER', currency: 'USD', run: RUN, cost_basis: null, version: null,
  version_note: 'no version', basis: null, rate: { value: 0.1, basis: 'STATED' }, reference_price: null,
  revenue_standing: { status: 'X', label: 'x' }, statement: 'The levelised cost is 5.26 USD/kg.', cash_profile_computed: false, segments: [],
  transfer: null, open_items: [], not_computed: { consolidated_levelised_cost: 'None.' }, people: {}, ...over }) as unknown as TeaResults

const SHOWN = { status: 'SHOWN', internal_only: true, n: 9, computed_at: '2026-12-18T09:00:00+00:00', snapshot_hash: 'abcdef0123456789',
  cohort: { matched_dimensions: ['molecule', 'country'], production_pathway: 'not recorded on a project or run; not matched',
    scale_band: "nameplate within a factor of 3 of this project's", currency: 'USD', min_cohort: 5 },
  metrics: [
    { key: 'levelized_cost', label: 'Levelised cost', status: 'SHOWN', n: 9, position: 'upper quartile',
      message: 'Against 9 comparable projects in GEX (molecule, country), the levelised cost of 5.26 USD/kg lies in the upper quartile (P25 3.10, P50 4.00, P75 5.00).' },
    { key: 'min_dscr', label: 'Minimum DSCR', status: 'NO_COMPARISON', n: 3, message: 'No available comparison.' }] }
const NONE = { status: 'NO_COMPARISON', message: 'No available comparison.', internal_only: true }
const YARD = { label: 'Open market numbers, compiled by GEX', marker: 'Open market', no_comparison: 'No available comparison.',
  figures: { open_market_min_dscr: { metric: 'open_market_min_dscr', recorded: true, value_base: 1.48, unit: 'x', price_base_date: '2026-10-01',
      source_name: 'Lender survey 2026', source_url: 'https://example.org/s', approved_by: 'a_admin' },
    open_market_tie: { metric: 'open_market_tie', recorded: false, reason: 'none' } } }
const view = (r: TeaResults, v: 'operator' | 'committee' = 'operator') => render(<MemoryRouter><TeaResultsView r={r} initialView={v} /></MemoryRouter>)

describe('peer position on the screen', () => {
  it('shows nothing when the server flag is off (no block in the payload)', () => {
    view(base())
    expect(screen.queryByTestId('peer-position')).toBeNull()
  })
  it('shows one factual sentence per metric, the provenance, and "No available comparison." for a thin metric', () => {
    view(base({ peer_position: SHOWN as any }))
    expect(screen.getByTestId('peer-levelized_cost').textContent).toContain('lies in the upper quartile')
    expect(screen.getByTestId('peer-position').textContent).toContain('No available comparison.')
    expect(screen.getByTestId('peer-provenance').textContent).toMatch(/9 comparable projects.*snapshot abcdef012345/)
    expect(screen.queryByTestId('open-market-yardstick')).toBeNull()        // the cohort is large enough
  })
  it('below five: "No available comparison." then the labelled yardstick with source, date and approver; never "peers"', () => {
    view(base({ peer_position: NONE as any, open_market_yardstick: YARD as any }))
    const box = screen.getByTestId('peer-position')
    expect(screen.getByTestId('no-comparison').textContent).toBe('No available comparison.')
    const y = screen.getByTestId('open-market-yardstick')
    expect(y.textContent).toContain('Open market numbers, compiled by GEX')
    expect(y.textContent).toContain('Open market: 1.48 x')
    expect(y.textContent).toContain('Lender survey 2026'); expect(y.textContent).toContain('2026-10-01'); expect(y.textContent).toContain('a_admin')
    expect(box.textContent).not.toMatch(/peers/i)
    expect(screen.queryByTestId('yardstick-open_market_tie')).toBeNull()      // an unrecorded figure is not drawn
  })
  it('with no approved figure it says where GEX staff enter them', () => {
    view(base({ peer_position: NONE as any, open_market_yardstick: { ...YARD, figures: { open_market_tie: YARD.figures.open_market_tie } } as any }))
    expect(screen.getByTestId('open-market-yardstick').textContent).toContain('Open market numbers')
    expect(screen.getByTestId('open-market-yardstick').textContent).toContain('second administrator approves')
  })
  it('a shared reader (peer block null) still sees the yardstick under the line, and no peer figure', () => {
    view(base({ peer_position: null, open_market_yardstick: YARD as any }))
    expect(screen.getByTestId('no-comparison')).toBeTruthy()
    expect(screen.getByTestId('open-market-yardstick')).toBeTruthy()
  })
})

describe('the committee report', () => {
  it('carries the yardstick with its sources and the line above it', () => {
    view(base({ peer_position: SHOWN as any, open_market_yardstick: YARD as any }), 'committee')
    const c = screen.getByTestId('committee-yardstick')
    expect(c.textContent).toContain('No available comparison.')
    expect(c.textContent).toContain('Lender survey 2026')
  })
  it('never carries a peer statistic (Q9)', () => {
    view(base({ peer_position: SHOWN as any }), 'committee')
    const text = screen.getByTestId('committee-report').textContent ?? ''
    expect(text).not.toContain('comparable projects')
    expect(text).not.toContain('snapshot')
    expect(text).not.toContain('upper quartile')
  })
})

describe('the dashboard carries no engine product name', () => {
  it('the operator view does not say OpenPyTEA', () => {
    view(base())
    expect(screen.getByTestId('tea-results').textContent).not.toMatch(/openpytea/i)
    fireEvent.click(screen.getByRole('tab', { name: 'Summary' }))
  })
})
