/**
 * The return at the top of the cost-index band, on the TEA run report (R7 returns half, 7 Dec 2026).
 *
 * The capital half has been on the funding plan since 4 Dec (IndexExposure.test.tsx). This is the
 * other half, and what the screen must get right is not the arithmetic -- the engine does that -- but
 * the labelling:
 *
 *   * it is shown BESIDE the published figure, never instead of it, or the published return silently
 *     becomes the band's;
 *   * the levered figures it does not have are NAMED, with the reason. A dash reads as zero and an
 *     absence reads as "nothing to report"; neither is true -- nobody has decided the funding;
 *   * a version with no band says so rather than rendering an empty table.
 */
import { afterEach, describe, expect, it, vi } from 'vitest'
import { render, screen, within } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { ReturnsSection } from '../TeaReportSections'

/* eslint-disable @typescript-eslint/no-explicit-any */
const BAND = {
  applies: true,
  basis: 'The same plant at the top of its cost-index band: construction capital is replaced by the figure '
    + "the caller states, every other input is unchanged. Discounted at the BASE case's rate. Unlevered only.",
  schedule_basis: 'The construction schedule is scaled in proportion.',
  withheld: {
    figures: ['levered_irr', 'npv_levered_eur', 'equity_payback_years', 'dscr_min'],
    reason: "Not computed, deliberately. Every levered figure needs the higher capital's FUNDING decided.",
  },
  currency: 'USD',
  evaluation_rate: { rate: 0.1, basis: 'STATED' },
  construction_expected: 273_017_360,
  construction_at_index_high: 278_635_280,
  increase: 5_617_920,
  increase_pct: 0.0206,
  fci_applied: 278_635_280,
  unlevered_irr: 0.0912,
  npv_unlevered_eur: 14_292_664,
  payback_years: 9.19,
  delta_unlevered_irr_bps: -24.1,
  delta_npv_unlevered: -5_037_119,
}

const view = (band: any) => ({
  project_id: 'proj_TEST_x', disclosure: 'OWNER', published_none: null, people: {},
  published: {
    identity: { version_id: 'v1', case_name: 'Base', version_number: 2, published_at: '2026-12-07T10:00:00',
      published_by: 'cfo', currency: 'USD' },
    review: { needs_review: false, changes: [] }, terms: {}, source_versions: {}, remaining_assumptions: [],
    currency: 'USD', tea_claim_id: 'CLM-MBC-abc',
    discount_rates: { project_wacc_after_tax: 0.0693, cost_of_equity: 0.12, cost_of_equity_basis: 'stated' },
    figures: {
      evaluation_rate: { rate: 0.1, basis: 'STATED' },
      npv_unlevered_eur: 19_329_783, npv_levered_eur: 8_100_000, unlevered_irr: 0.1089, levered_irr: 0.1402,
      payback_years: 9.06, equity_payback_years: 11.2, idc_eur: 0, debt_eur: 180e6,
      flows: { unlevered: [-175e6, 1.5e6], levered: [-61e6, 1e6] }, schedule: [],
      ...(band === undefined ? {} : { index_band_case: band }),
    },
  },
})

const mockFetch = (body: any) => vi.spyOn(globalThis, 'fetch').mockResolvedValue(
  new Response(JSON.stringify(body), { status: 200, headers: { 'Content-Type': 'application/json' } }))

function show(band: any) {
  mockFetch(view(band))
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(<QueryClientProvider client={qc}><ReturnsSection projectId="proj_TEST_x" claimId="CLM-MBC-abc" /></QueryClientProvider>)
}

afterEach(() => { vi.restoreAllMocks() })

describe('the return at the top of the cost-index band', () => {
  it('shows it beside the published figure, not instead of it', async () => {
    show(BAND)
    const t = await screen.findByTestId('band-return-figures')
    // the published NPV is still the published NPV
    const pub = await screen.findByTestId('returns-figures')
    expect(within(pub).getByText('19.33')).toBeInTheDocument()
    // and the band's own column carries its own figure and the change
    expect(within(t).getByTestId('band-npv')).toHaveTextContent('14.29')
    expect(within(t).getByTestId('band-capital')).toHaveTextContent('278.64')
    expect(t).toHaveTextContent('(5.04)')            // the NPV gives way by 5.04 M, in brackets
    expect(t).toHaveTextContent('2.06%')
  })

  it('names the levered figures it does not have, with the reason', async () => {
    show(BAND)
    const w = await screen.findByTestId('band-withheld')
    expect(w).toHaveTextContent('levered_irr')
    expect(w).toHaveTextContent('npv_levered_eur')
    expect(w).toHaveTextContent('equity_payback_years')
    expect(w).toHaveTextContent('dscr_min')
    expect(w).toHaveTextContent('FUNDING decided')
    expect(w).toHaveTextContent('Unlevered only')
  })

  it('shows the IRR change in basis points and the payback at both capitals', async () => {
    show(BAND)
    const t = await screen.findByTestId('band-return-figures')
    expect(within(t).getByTestId('band-irr')).toHaveTextContent('9.12%')
    expect(t).toHaveTextContent('(24.1) bp')
    expect(t).toHaveTextContent('9.19')
    expect(t).toHaveTextContent('9.06')              // the published payback, for comparison
  })

  it('says a band that does not apply is not priced, carrying its reason', async () => {
    show({ applies: false, reason: 'The cost base and every quote year are published CEPCI years: no forward, so no band.' })
    expect(await screen.findByTestId('band-return-none')).toHaveTextContent('no forward, so no band')
    expect(screen.queryByTestId('band-return-figures')).toBeNull()
  })

  it('says so when the version records no band at all, rather than showing an empty table', async () => {
    show(undefined)
    expect(await screen.findByTestId('band-return-none')).toHaveTextContent('not recorded for this')
    expect(screen.queryByTestId('band-return-figures')).toBeNull()
  })

  it('reports a band that moves nothing with its warning, not as a missing figure', async () => {
    show({ ...BAND, moves_nothing: true, increase: 0, increase_pct: 0, delta_npv_unlevered: 0,
      npv_unlevered_eur: 19_329_783, unlevered_irr: 0.1089,
      reason: 'No line is priced before the cost-base year. A line whose real price year is earlier must state it.' })
    expect(await screen.findByTestId('band-moves-nothing')).toHaveTextContent('must state it')
    expect(screen.getByTestId('band-return-figures')).toBeInTheDocument()
  })

  it('reaches no verdict and shows no hurdle', async () => {
    const { container } = show(BAND)
    await screen.findByTestId('band-return-figures')
    expect(container.textContent).not.toMatch(/hurdle|clears|meets|still positive|remains|acceptable|breach/i)
  })

  it('names no currency of its own: every amount is the version\'s', async () => {
    show(BAND)
    const t = await screen.findByTestId('band-return')
    expect(t.textContent).not.toMatch(/€|EUR/)
    expect(t).toHaveTextContent('M USD')
  })
})
