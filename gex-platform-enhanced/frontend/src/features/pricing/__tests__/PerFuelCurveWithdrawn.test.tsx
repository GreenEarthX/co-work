import { render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { describe, expect, it } from 'vitest'

import { PerFuelCurveWithdrawn } from '../PerFuelCurveWithdrawn'
import { GabillonAdminPage } from '../GabillonAdminPage'
import MoleculeLineage from '../MoleculeLineage'
import { MoleculePriceCurve } from '../MoleculePriceCurve'

const draw = (el: React.ReactElement) => render(<MemoryRouter>{el}</MemoryRouter>)

describe('the per-fuel Gabillon curve is withdrawn', () => {
  it('names the model that does apply, and does not merely say "unavailable"', () => {
    draw(<PerFuelCurveWithdrawn screen="Pricing curves" />)
    const n = screen.getByTestId('per-fuel-curve-withdrawn')
    expect(n).toHaveTextContent('calibrates the CEPCI forward curve and nothing else')
    expect(n).toHaveTextContent('LBW is')
    expect(n).not.toHaveTextContent(/unavailable|try again|temporarily/i)
  })

  it('says why no LBW curve is shown instead, so the blank is not read as a fault', () => {
    draw(<PerFuelCurveWithdrawn screen="Pricing curves" />)
    const n = screen.getByTestId('per-fuel-curve-withdrawn')
    expect(n).toHaveTextContent('ten annual observations')
    expect(n).toHaveTextContent('no price history for any fuel')
    expect(n).toHaveTextContent('never measured prices')
  })

  it('names what to use instead and where Gabillon still applies', () => {
    draw(<PerFuelCurveWithdrawn screen="Pricing curves" />)
    const n = screen.getByTestId('per-fuel-curve-withdrawn')
    expect(n).toHaveTextContent('approved reference value')
    expect(n).toHaveTextContent('CEPCI forward')
  })

  it('all three withdrawn screens render the notice and no curve', () => {
    for (const [el, label] of [
      [<GabillonAdminPage />, 'ciso-pricing'],
      [<MoleculeLineage />, 'pricing-lineage'],
      [<MoleculePriceCurve />, 'pricing-curves'],
    ] as [React.ReactElement, string][]) {
      const { unmount } = draw(el)
      expect(screen.getByTestId('per-fuel-curve-withdrawn'), label).toBeInTheDocument()
      // No calibrate / publish control survives on any of them.
      expect(screen.queryByText(/^Calibrate$/)).toBeNull()
      expect(screen.queryByText(/^Publish$/)).toBeNull()
      unmount()
    }
  })

  it('the withdrawn bodies are KEPT, not deleted', () => {
    // Same reason as the registry's real-terms checks and the weighted workbench: deleting a
    // working implementation would let a future widening of the rule drop it silently.
    expect(typeof (GabillonAdminPage as unknown as Record<string, unknown>).unreachableByRule1)
      .toBe('function')
  })
})
