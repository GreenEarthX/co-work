/**
 * The market-position panel on the plant builder (JML, 9 December 2026).
 *
 * The case worth a test is the ABSENT market reference. All four figures arrive null together,
 * and `null > 0` is false in JavaScript -- so the panel used to render "Competitive at market —
 * no subsidy required" on missing data, and called `.toFixed()` on the null on the way. A blank
 * would have been honest; a false reassurance is not.
 */
import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'

import { MarketPosition } from '../PlantBuilder'

const OUT = {
  annual_output_tonnes: 1_000,
  annualised_capex_eur: 10_000_000,
  levelised_cost_eur_t: 6_000,
  market_price_eur_t: 5_500,
  competitive_gap_eur_t: 500,
  subsidy_needed_eur_t: 500,
  subsidy_needed_total_eur_yr: 500_000,
} as any

const MR = {
  applies: true, state: 'approved', source_name: 'a reference row',
  note: 'UNVERIFIED: approve only once the source of this value is confirmed.',
  basis: 'already per tonne', reason: null, ref_id: 'r-1', value_base: 5_500, unit: 'EUR/t',
} as any

const NONE = {
  applies: false, state: null, source_name: null, note: null, basis: null, ref_id: null,
  value_base: null, unit: null,
  reason: 'no approved market spot reference is recorded for HVO. One is a reference row '
        + 'proposed and then approved by a person on the GEX staff console.',
} as any

const WITHHELD = { ...OUT, market_price_eur_t: null, competitive_gap_eur_t: null,
                   subsidy_needed_eur_t: null, subsidy_needed_total_eur_yr: null } as any

describe('MarketPosition', () => {
  it('shows the reference, the gap and the subsidy when one is recorded', () => {
    render(<MarketPosition output={OUT} mr={MR} />)
    expect(screen.getByText('€5500/t')).toBeInTheDocument()
    expect(screen.getByText(/\+500 €\/t/)).toBeInTheDocument()
    expect(screen.getByText(/Concessional \/ subsidy required/)).toBeInTheDocument()
  })

  it('carries the row\'s own unconfirmed-source caveat beside the figure', () => {
    render(<MarketPosition output={OUT} mr={MR} />)
    // Printing an approved figure without its note swaps one unsourced number for another
    // that merely looks governed.
    expect(screen.getByTestId('market-reference-basis')).toHaveTextContent(/UNVERIFIED/)
  })

  it('says a stated price is the caller\'s own, not a reference value', () => {
    render(<MarketPosition output={OUT} mr={{ ...MR, state: 'STATED' }} />)
    expect(screen.getByTestId('market-reference-basis'))
      .toHaveTextContent(/Stated on this run, not a recorded reference value/)
  })

  it('withholds the gap and the subsidy when no reference is recorded, and says why', () => {
    render(<MarketPosition output={WITHHELD} mr={NONE} />)
    const w = screen.getByTestId('market-reference-withheld')
    expect(w).toHaveTextContent(/not computed/)
    expect(w).toHaveTextContent(/no approved market spot reference is recorded for HVO/)
  })

  it('NEVER says the plant is competitive when the market price is missing', () => {
    // The defect itself. Nothing in this render may read a null as zero.
    render(<MarketPosition output={WITHHELD} mr={NONE} />)
    expect(screen.queryByText(/Competitive at market/)).not.toBeInTheDocument()
    expect(screen.queryByText(/no subsidy required/)).not.toBeInTheDocument()
    expect(screen.queryByText(/Subsidy needed/)).not.toBeInTheDocument()
    expect(screen.queryByText(/0 €\/t/)).not.toBeInTheDocument()
  })

  it('renders without a market_reference at all', () => {
    // An older backend response carries no provenance block; it must not crash the panel.
    render(<MarketPosition output={WITHHELD} />)
    expect(screen.getByTestId('market-reference-withheld')).toBeInTheDocument()
  })
})
