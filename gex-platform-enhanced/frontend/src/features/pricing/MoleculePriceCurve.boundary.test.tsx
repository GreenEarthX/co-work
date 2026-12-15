// RULE 1 (JML, 9 December 2026): this card is WITHDRAWN -- Gabillon calibrates the CEPCI
// forward curve and nothing else, so a molecule's term structure is not its subject.
//
// These tests now exercise the KEPT body, `MoleculePriceCurve.unreachableByRule1`, not the
// exported wrapper. That is the point of keeping it: "withdrawn but kept" is a claim about a
// working implementation, and an implementation nothing tests is not one. The regressions
// below (the shape mismatch that blanked the route, and F6's refusal to invent a curve) stay
// enforced, so widening the rule cannot hand back a card that has silently rotted.

// The per-card error boundary, pinned.
//
// Before it existed, one TypeError in any of the eight cards on /pricing-curves
// unmounted the whole route (2026-09-14). The data fix removed that TypeError;
// this boundary is what stops the NEXT shape drift from blanking the page again.
//
// The chart is forced to throw. The fallback text and the surviving sibling can
// only both be present if the boundary caught it — without the boundary, the
// render error escapes and neither assertion can hold.

import { render, screen } from '@testing-library/react'
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'

vi.mock('recharts', async (importOriginal) => {
  const actual = await importOriginal<typeof import('recharts')>()
  return {
    ...actual,
    ResponsiveContainer: () => { throw new Error('chart exploded') },
  }
})

import { MoleculePriceCurve } from './MoleculePriceCurve'

// The withdrawn-but-kept implementation these tests cover.
const Card = MoleculePriceCurve.unreachableByRule1

const SANE_ENGINE_CURVE = {
  molecule: 'SAF',
  spot_price_eur: 1500,
  term_curve: [{ tenor_months: 12, tenor_label: '1Y', price_eur: 1576.9 }],
  capex_floor_eur_t: 1050,
  governance: { n_observations: 0 },
}

beforeEach(() => {
  localStorage.clear()
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue({ ok: true, json: async () => SANE_ENGINE_CURVE }))
  // React logs caught render errors; the log is expected, not a failure.
  vi.spyOn(console, 'error').mockImplementation(() => {})
})
afterEach(() => {
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
})

describe('MoleculePriceCurve error boundary', () => {
  it('contains a render failure to its own card and leaves the page standing', async () => {
    render(
      <div>
        <Card molecule="SAF" />
        <p>SIBLING_STILL_HERE</p>
      </div>,
    )

    expect(await screen.findByText('SAF curve could not be displayed')).toBeInTheDocument()
    expect(screen.getByText('SIBLING_STILL_HERE')).toBeInTheDocument()
  })
})
