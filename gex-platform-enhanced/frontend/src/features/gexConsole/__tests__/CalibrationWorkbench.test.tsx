// The cost index calibration workbench (JML, 7 Dec 2026).
/**
 * Every test here is about a claim the screen makes, not about its layout — except one, which
 * IS about layout because the claim is: the effective sample size must not be the headline.
 * Measured on the CEPCI, a weighting that puts two of three parameters inside two standard
 * errors still leaves N_eff at 52.8 of 61, so a workbench that leads with N_eff reports the
 * damage as if there were none.
 */
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { CalibrationWorkbench } from '../CalibrationWorkbench'

const COST = {
  basis: 'sandwich (A^-1 B A^-1); weighting makes this an M-estimator',
  parameters: [
    { parameter: 'alpha', t_uniform: 2.27, t_weighted: 1.33, value_uniform: 1.1992,
      value_weighted: 1.4, se_uniform: 0.5288, se_weighted: 1.0526 },
    { parameter: 'H1', t_uniform: 3.69, t_weighted: 2.30, value_uniform: 0.0719,
      value_weighted: 0.0812, se_uniform: 0.0195, se_weighted: 0.0353 },
    { parameter: 'H2', t_uniform: 2.16, t_weighted: 1.27, value_uniform: 0.0406,
      value_weighted: 0.0486, se_uniform: 0.0188, se_weighted: 0.0383 },
  ],
  fell_below_two_se: ['H2', 'alpha'], fell_below_one_se: [],
  reading: 'reported, not scored: these are the standard errors the data supports, and whether '
    + 'a weighting that loosens them is worth it is the decision, not a test it passes.',
}
const WEIGHTED = {
  index_code: 'CEPCI', model: 'REDUCED_LBW', model_name: 'Reduced LBW', measure: 'P',
  first_year: 1963, last_year: 2025, levels: 63, horizon_years: 15,
  minimum_levels: 6, minimum_positive_weights: 4,
  weights: {
    method: 'MANUAL', default_weight: 1, overrides: { 2021: 3, 2022: 3, 2023: 3 },
    effective: Array.from({ length: 61 }, (_, i) => ({
      year: 1965 + i, weight: [2021, 2022, 2023].includes(1965 + i) ? 3 : 1 })),
    lag_only_years: [1963, 1964], transition_first: 1965, transition_last: 2025,
    positive_weight_count: 61, effective_sample_size: 52.8,
    uniform: false, is_a_likelihood: false,
  },
  calibration: { loglik: 112.4, loglik_is_a_likelihood: false,
                 params: { alpha: 1.4, H1: 0.0812, H2: 0.0486 } },
  forward: [{ year: 2030, expected: 994.6, p05: 778.9, p95: 1244.4 }],
  uniform_calibration: { loglik: 103.58, params: { alpha: 1.1992 } },
  uniform_forward: [{ year: 2030, expected: 963.9, p05: 771.0, p95: 1184.7 }],
  cost: COST,
  warnings: ["a weighted fit: its objective is a quasi-likelihood and must not be compared with "
             + "the unweighted fit's, nor with another weighting's"],
  objective_is_a_likelihood: false,
  records_nothing: true,
  cannot_be_proposed: [
    'A weight configuration is a per-year vector and `reference_parameter` holds one value a row, so there is no key shape for it yet.',
    '`index_calibration` refuses a second model on the same series at the same horizon.',
  ],
  standing_when_recordable: 'SENSITIVITY',
  prices_nothing: 'No TEA run is priced by this model.',
  observation_notes: [
    { year: 2021, value: 708.0, kind: 'PUBLISHED', source: 'Chemical Engineering', note: null },
    { year: 2025, value: 813.1, kind: 'DERIVED', source: 'JML',
      note: 'publisher stated +1.6%, no level printed' },
  ],
}

let urls: string[] = []
function route(body: unknown, status = 200) {
  urls = []
  vi.stubGlobal('fetch', vi.fn(async (url: string) => {
    urls.push(String(url))
    return new Response(JSON.stringify(body), { status })
  }))
}
const draw = (frequency = 'ANNUAL') => render(
  <CalibrationWorkbench code="CEPCI" frequency={frequency} lastPeriod="2025" lastValue="813.1" />)

afterEach(() => vi.unstubAllGlobals())

describe('the calibration workbench', () => {
  it('offers the four methodologies and says what each one does', () => {
    route(WEIGHTED); draw()
    for (const m of ['UNIFORM', 'MANUAL', 'DECAY', 'ROLLING']) {
      expect(screen.getByTestId(`cw-method-${m}`)).toBeInTheDocument()
    }
    expect(screen.getByTestId('cw-method-why'))
      .toHaveTextContent(/only configuration whose objective is a likelihood/)
    fireEvent.click(screen.getByTestId('cw-method-DECAY'))
    expect(screen.getByTestId('cw-method-why')).toHaveTextContent(/Halve the weight every half-life/)
  })

  it('leads with the sandwich standard errors against the uniform fit', async () => {
    route(WEIGHTED); draw()
    fireEvent.click(screen.getByTestId('cw-run'))
    await waitFor(() => expect(screen.getByTestId('cw-cost')).toBeInTheDocument())
    expect(screen.getByTestId('cw-cost')).toHaveTextContent(/sandwich/)
    const a = screen.getByTestId('cw-param-alpha')
    expect(a).toHaveTextContent('2.27')
    expect(a).toHaveTextContent('1.33')
    expect(a).toHaveTextContent(/within two standard errors of zero/)
    expect(screen.getByTestId('cw-fell')).toHaveTextContent(/H2, alpha/)
    expect(screen.getByTestId('cw-reading')).toHaveTextContent(/not scored/)
  })

  it('does NOT make the effective sample size the headline', async () => {
    route(WEIGHTED); draw()
    fireEvent.click(screen.getByTestId('cw-run'))
    await waitFor(() => expect(screen.getByTestId('cw-diagnostics')).toBeInTheDocument())
    // It is reported — 52.8 of 61 — but the cost panel comes FIRST in the document, and the
    // warning says in words that this number does not show the damage.
    const d = screen.getByTestId('cw-diagnostics')
    expect(d).toHaveTextContent(/52\.8 of 61/)
    const order = screen.getByTestId('cw-cost').compareDocumentPosition(d)
    expect(order & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    expect(screen.getByTestId('cw-fell'))
      .toHaveTextContent(/effective sample size does not show this/)
  })

  it('says a weighted objective is a quasi-likelihood and not comparable', async () => {
    route(WEIGHTED); draw()
    fireEvent.click(screen.getByTestId('cw-run'))
    await waitFor(() => expect(screen.getByTestId('cw-likelihood')).toBeInTheDocument())
    expect(screen.getByTestId('cw-likelihood')).toHaveTextContent(/quasi-likelihood/)
    expect(screen.getByTestId('cw-likelihood')).not.toHaveTextContent(/log-likelihood 112/)
    expect(screen.getByTestId('cw-warnings')).toHaveTextContent(/must not be compared/)
  })

  it('weights a transition, not a level, and names the lag-only years', async () => {
    route(WEIGHTED); draw()
    fireEvent.click(screen.getByTestId('cw-run'))
    await waitFor(() => expect(screen.getByTestId('cw-weights')).toBeInTheDocument())
    expect(screen.getByTestId('cw-weights')).toHaveTextContent(/Weight on each transition/)
    expect(screen.getByTestId('cw-weights')).toHaveTextContent(/1963, 1964\s*carry none/)
    expect(screen.getByTestId('cw-weight-row-2021')).toHaveTextContent('3.000')
  })

  it('shows the record’s own note for a year and invents no label for it', async () => {
    route(WEIGHTED); draw()
    fireEvent.click(screen.getByTestId('cw-run'))
    await waitFor(() => expect(screen.getByTestId('cw-weight-row-2025')).toBeInTheDocument())
    expect(screen.getByTestId('cw-weight-row-2025'))
      .toHaveTextContent(/publisher stated \+1\.6%/)
    expect(screen.getByTestId('cw-weight-row-2025')).toHaveTextContent('DERIVED')
    // Nothing on the screen narrates a year. The mockup labelled 2020 "Pandemic"; a reason for
    // a weight is a claim and belongs on the proposal that carries it.
    // Asserted on the TABLE, not the panel: the panel's own footnote names those labels in
    // order to say they do not belong here, and a regex over the whole panel cannot tell the
    // difference between narrating a year and refusing to.
    expect(screen.getByTestId('cw-weights-table').textContent)
      .not.toMatch(/pandemic|supply.chain|inflation shock|normalisation|recent observation/i)
    expect(screen.getByTestId('cw-no-labels')).toHaveTextContent(/belongs on the proposal/)
  })

  it('has no propose button, and says why before any preview is run', () => {
    route(WEIGHTED); draw()
    expect(screen.getByTestId('cw-blocked')).toHaveTextContent(/no key shape for it yet/)
    expect(screen.getByTestId('cw-blocked')).toHaveTextContent(/second model on the same series/)
    expect(screen.getByTestId('cw-prices-nothing')).toHaveTextContent(/SENSITIVITY/)
    expect(screen.queryByText(/^Propose/)).not.toBeInTheDocument()
  })

  it('shows a refusal in words and draws no fit', async () => {
    route({ detail: 'a rolling window of 3 year(s) leaves fewer than 4 weighted transitions' }, 422)
    draw()
    fireEvent.click(screen.getByTestId('cw-run'))
    await waitFor(() => expect(screen.getByTestId('cw-error')).toBeInTheDocument())
    expect(screen.getByTestId('cw-error')).toHaveTextContent(/fewer than 4 weighted transitions/)
    expect(screen.queryByTestId('cw-cost')).not.toBeInTheDocument()
    expect(screen.queryByTestId('cw-forward')).not.toBeInTheDocument()
  })

  it('sends each methodology’s own parameters and nothing else', async () => {
    route(WEIGHTED); draw()
    fireEvent.click(screen.getByTestId('cw-run'))
    await waitFor(() => expect(urls.length).toBe(1))
    expect(urls[0]).toMatch(/method=UNIFORM/)
    expect(urls[0]).not.toMatch(/half_life|window_years|[?&]w=/)

    fireEvent.click(screen.getByTestId('cw-method-DECAY'))
    fireEvent.change(screen.getByTestId('cw-half-life'), { target: { value: '7' } })
    fireEvent.click(screen.getByTestId('cw-run'))
    await waitFor(() => expect(urls.length).toBe(2))
    expect(urls[1]).toMatch(/method=DECAY/)
    expect(urls[1]).toMatch(/half_life=7/)
    expect(urls[1]).not.toMatch(/window_years/)

    fireEvent.click(screen.getByTestId('cw-method-ROLLING'))
    fireEvent.change(screen.getByTestId('cw-window-years'), { target: { value: '12' } })
    fireEvent.click(screen.getByTestId('cw-run'))
    await waitFor(() => expect(urls.length).toBe(3))
    expect(urls[2]).toMatch(/window_years=12/)
  })

  it('sends a manual weighting as year:weight, and the server computes the weights', async () => {
    route(WEIGHTED); draw()
    fireEvent.click(screen.getByTestId('cw-method-MANUAL'))
    fireEvent.click(screen.getByTestId('cw-run'))
    await waitFor(() => expect(screen.getByTestId('cw-weight-2021')).toBeInTheDocument())
    fireEvent.change(screen.getByTestId('cw-weight-2021'), { target: { value: '3' } })
    fireEvent.change(screen.getByTestId('cw-weight-2022'), { target: { value: '3' } })
    fireEvent.click(screen.getByTestId('cw-run'))
    await waitFor(() => expect(urls.length).toBe(2))
    expect(decodeURIComponent(urls[1])).toMatch(/w=2021:3,2022:3/)
  })

  it('reports the forward beside the uniform one and says it prices nothing', async () => {
    route(WEIGHTED); draw()
    fireEvent.click(screen.getByTestId('cw-run'))
    await waitFor(() => expect(screen.getByTestId('cw-forward')).toBeInTheDocument())
    expect(screen.getByTestId('cw-forward')).toHaveTextContent(/prices nothing/)
    const r = screen.getByTestId('cw-forward-2030')
    expect(r).toHaveTextContent('963.9')
    expect(r).toHaveTextContent('994.6')
    expect(r).toHaveTextContent('+3.18%')
  })

  // The horizon is the reader's, and it must reach the SERVER: a horizon the browser keeps to
  // itself would show a curve the engine was never asked for.
  it('sends the chosen horizon to the server and offers it as choices, not only a spinner',
     async () => {
    route(WEIGHTED); draw()
    expect(screen.getByTestId('cw-horizon')).toHaveValue(15)
    for (const h of [5, 10, 15]) expect(screen.getByTestId(`cw-horizon-${h}`)).toBeInTheDocument()

    // Nothing is spent before the reader asks: changing the horizon on an empty panel calls
    // no engine at all.
    fireEvent.click(screen.getByTestId('cw-horizon-10'))
    expect(urls).toHaveLength(0)

    fireEvent.click(screen.getByTestId('cw-run'))
    await waitFor(() => expect(urls.some(u => u.includes('horizon_years=10'))).toBe(true))

    fireEvent.click(screen.getByTestId('cw-horizon-5'))
    await waitFor(() => expect(urls.some(u => u.includes('horizon_years=5'))).toBe(true))
    expect(screen.getByTestId('cw-horizon')).toHaveValue(5)

    fireEvent.change(screen.getByTestId('cw-horizon'), { target: { value: '12' } })
    await waitFor(() => expect(urls.some(u => u.includes('horizon_years=12'))).toBe(true))
  })

  it('refuses to run a horizon the engine would reject, and states the bound', async () => {
    route(WEIGHTED); draw()
    // The cap is the ENGINE's, raised to 100 on 8 Dec 2026 (JML) so one number governs this
    // engine, the reference model and the v0.2 package. The form must offer what the server
    // accepts and no more, so the note and the input's max are read from the same place.
    expect(screen.getByTestId('cw-horizon-note')).toHaveTextContent(/accepts 1 to 100 years/)
    expect(screen.getByTestId('cw-horizon')).toHaveAttribute('max', '100')
    // And it must say what a long horizon is for, or 100 reads as a forecast anyone may rely on.
    expect(screen.getByTestId('cw-horizon-note')).toHaveTextContent(/band is wider than the level/)
    // the fit does not change with the horizon, and the note must say so: otherwise a different
    // curve length reads as a different calibration.
    expect(screen.getByTestId('cw-horizon-note'))
      .toHaveTextContent(/never the parameters/)
    // 40 used to be out of range and is not any more; 101 is. Both ends must be refused by
    // the form, not sent and refused by the server with the reader waiting.
    fireEvent.change(screen.getByTestId('cw-horizon'), { target: { value: '40' } })
    expect(screen.getByTestId('cw-run')).not.toBeDisabled()
    fireEvent.change(screen.getByTestId('cw-horizon'), { target: { value: '101' } })
    expect(screen.getByTestId('cw-run')).toBeDisabled()
    fireEvent.change(screen.getByTestId('cw-horizon'), { target: { value: '0' } })
    expect(screen.getByTestId('cw-run')).toBeDisabled()
  })

  it('states that a preview records nothing', () => {
    route(WEIGHTED); draw()
    expect(screen.getByTestId('cw-records-nothing')).toHaveTextContent('records nothing')
  })

  it('is not offered for a non-annual index, and says why', () => {
    route(WEIGHTED); draw('MONTHLY')
    expect(screen.getByTestId('cw-nonannual')).toHaveTextContent(/differences\s+adjacent ANNUAL levels/)
    expect(screen.queryByTestId('cw-run')).not.toBeInTheDocument()
  })
})
