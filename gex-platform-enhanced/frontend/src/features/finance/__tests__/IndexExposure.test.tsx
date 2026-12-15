// R7 (4 Dec 2026): the cost index's 95% case on the funding plan, beside the expected case.
import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { FundingSummary } from '../CostWorkbook'

const BASE = {
  uses: [{ kind: 'CONSTRUCTION', amount_eur: 273.017e6, origin: 'CALCULATED' }],
  unknown_uses: [], total_uses_eur: 273.017e6, total_is_floor: false,
  openpytea_working_capital_eur: null, received_eur: 0, binding_available_eur: 273.017e6,
  remaining_need_eur: 0, conditional: [], uncommitted: [], pipeline: [], pipeline_total_eur: 0,
  gearing: [], notes: [], currency: 'USD',
}
const EXPOSURE = {
  applies: true, construction_expected: 273.017e6, construction_at_index_high: 278.635e6,
  increase: 5.618e6, increase_pct: 0.0206, total_uses_at_index_high: 278.635e6,
  committed_eur: 273.017e6, remaining_need_at_index_high: 5.618e6,
  additional_need: 5.618e6, covered: false, total_is_floor: false,
  basis: 'The cost index only: the TEA run priced again with every forward index year at its 95% value.',
  not_covered: ['Electricity: Gabillon does not apply to power.'],
}

describe('cost-index exposure on the funding plan', () => {
  it('states the 95% construction, the increase and the need it leaves', () => {
    render(<FundingSummary f={{ ...BASE, index_exposure: EXPOSURE }} />)
    const el = screen.getByTestId('index-exposure')
    expect(el.textContent).toMatch(/construction USD 278\.6M/)
    expect(el.textContent).toMatch(/\+USD 5\.6M, 2\.1%/)
    expect(el.textContent).toMatch(/remaining need USD 5\.6M/)
  })

  it('shows the expected need unchanged beside it — the band never replaces it', () => {
    render(<FundingSummary f={{ ...BASE, index_exposure: EXPOSURE }} />)
    expect(screen.getByText(/remaining funding need USD 0M/)).toBeInTheDocument()
    expect(screen.getByTestId('index-exposure')).toBeInTheDocument()
  })

  it('says how much more than the expected case it needs', () => {
    render(<FundingSummary f={{ ...BASE, index_exposure: EXPOSURE }} />)
    expect(screen.getByTestId('index-exposure').textContent)
      .toMatch(/USD 5\.6M more than the expected case/)
  })

  it('says when the committed sources still cover the 95% case', () => {
    render(<FundingSummary f={{ ...BASE, index_exposure: { ...EXPOSURE, covered: true, additional_need: 0, remaining_need_at_index_high: 0 } }} />)
    expect(screen.getByTestId('index-exposure').textContent).toMatch(/still cover it/)
  })

  it('carries what the band does not cover, so it is not read as a capital band', () => {
    render(<FundingSummary f={{ ...BASE, index_exposure: EXPOSURE }} />)
    expect(screen.getByTestId('index-exposure').textContent).toMatch(/Not in this band:.*power/)
    expect(screen.getByTestId('index-exposure').textContent).toMatch(/cost index only/)
  })

  it('says why it was not assessed rather than showing a zero', () => {
    render(<FundingSummary f={{ ...BASE, index_exposure: { applies: false, reason: 'no forward, so no band.' } }} />)
    expect(screen.getByTestId('index-exposure-none').textContent).toMatch(/not assessed.*no forward/)
    expect(screen.queryByTestId('index-exposure')).not.toBeInTheDocument()
  })

  it('marks a zero exposure as zero with its reason, not as a clean result', () => {
    render(<FundingSummary f={{ ...BASE, index_exposure: { ...EXPOSURE, moves_nothing: true, increase: 0, reason: 'No line is priced before the cost-base year' } }} />)
    expect(screen.getByTestId('index-exposure-flat').textContent)
      .toMatch(/zero.*No line is priced before/)
  })

  it('renders nothing at all when the server sends no exposure', () => {
    render(<FundingSummary f={BASE} />)
    expect(screen.queryByTestId('index-exposure')).not.toBeInTheDocument()
    expect(screen.queryByTestId('index-exposure-none')).not.toBeInTheDocument()
  })
})
