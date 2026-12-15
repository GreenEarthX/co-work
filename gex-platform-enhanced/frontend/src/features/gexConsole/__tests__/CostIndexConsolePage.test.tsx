// The cost index record screen (R2/R3, 3 Dec 2026): data-point entry and calibration inputs.
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { CostIndexConsolePage } from '../CostIndexConsolePage'

const CEPCI = {
  index_code: 'CEPCI', label: 'Chemical Engineering Plant Cost Index', region: 'ANY',
  frequency: 'ANNUAL', basis: '1957-59 = 100', observations: 63, first_period: '1963',
  last_period: '2025', state: 'proposed', publisher: 'Chemical Engineering',
  licence: 'paywalled', last: { period: '2025', value: '813.1', kind: 'DERIVED' },
  role: 'PRICES_RUNS', model: 'GABILLON2F', prices_runs: true, calibratable: true,
}
const EU = {
  index_code: 'EU_PPI_C28', label: 'Producer prices, machinery (NACE C28), EU27', region: 'EU',
  frequency: 'MONTHLY', basis: '2021=100', observations: 321, first_period: '2000-01',
  last_period: '2026-09', state: 'proposed', publisher: 'Eurostat', licence: 'CC BY 4.0',
  last: { period: '2026-09', value: '122.4', kind: 'PUBLISHED' },
  role: 'HELD', model: null, prices_runs: false, calibratable: false,
  model_refusal: 'the Gabillon two-factor model calibrates the CEPCI forward curve and nothing else, and EU_PPI_C28 is not the CEPCI.',
}
const CAL_ANNUAL = {
  engine_route: 'POST /pf/index/forward (PF engine, :8001)',
  fields: [
    { name: 'index_code', kind: 'index', value: 'CEPCI', note: 'The registered index.' },
    { name: 'window_first', kind: 'period', value: '1963',
      options: ['1963', '1964', '1965', '1990', '2024'], note: 'THE WINDOW IS AN INPUT' },
    { name: 'window_last', kind: 'period', value: '2024',
      options: ['1963', '1964', '1965', '1990', '2024'], note: 'PUBLISHED levels only' },
    { name: 'horizon_years', kind: 'int', value: 5, min: 1, max: 15, note: 'The engine refuses outside 1..15.' },
    { name: 'lambda_S', kind: 'fixed', value: 0, note: 'a cost index is not traded' },
  ],
  derived: { points_available: 5, minimum_points: 10, enough: false },
  blocked: null,
  result_is_a_proposal: 'A person approves each row. No script, and no screen, approves.',
}
const CAL_BASIS = {
  calibration_id: '79012fe5-025c-445c-821c-c09e26e58fce', standing: 'BASIS',
  window_first: '1963', window_last: '2025', observations: 63, loglik: 103.928,
  series_sha256: 'cbf025bf616c' + 'd'.repeat(52), model: 'Gabillon two-factor',
  method: 'Kalman ML', horizon_years: 5, engine: 'pf_engine 1.0.0',
  filtered_level: 822.38, last_observed: 813.1, calibrated_at: '2026-12-04T09:58:00Z',
  recorded_by: 'CEPCI_FORWARD_20261203', produced_keys: ['index_forward_CEPCI_2026'],
  params: { kappa: 1.92, sigma_L: 0.063, mu_L: 0.0357 },
  standard_errors: { kappa: 0.713, sigma_L: 0.011, mu_L: 0.008 },
  on_a_bound: ['sigma_S'],
  identified: {
    parameters: {
      kappa: { value: 1.92, standard_error: 0.713, on_a_bound: false, identified: true, distinguishable_from_zero: true },
      sigma_L: { value: 0.063, standard_error: 0.011, on_a_bound: false, identified: true, distinguishable_from_zero: true },
      mu_L: { value: 0.0357, standard_error: 0.008, on_a_bound: false, identified: true, distinguishable_from_zero: true },
    },
    drivers_unidentified: [], drivers_not_distinguishable_from_zero: [],
    all_drivers_identified: true, note: 'Every forward driver is estimated from the data.',
  },
}
const CAL_SENS = {
  ...CAL_BASIS, calibration_id: '5169e854-4fdc-4000-8000-000000000000', standing: 'SENSITIVITY',
  terms: 'REAL', deflator_code: 'US_PIDEF_STRUCT',
  deflator_sha256: 'aabbccdd1122' + 'f'.repeat(52),
  window_first: '1990', observations: 36, loglik: 55.429, filtered_level: 917.72,
  series_sha256: '5169e8544fdc' + 'e'.repeat(52),
  identified: {
    parameters: {
      kappa: { value: 0.1999, standard_error: 0.1771, on_a_bound: false, identified: true, distinguishable_from_zero: true },
      sigma_L: { value: 0.002, standard_error: null, on_a_bound: true, identified: false, distinguishable_from_zero: null },
      mu_L: { value: 0.0277, standard_error: 0.0055, on_a_bound: false, identified: true, distinguishable_from_zero: true },
    },
    drivers_unidentified: ['sigma_L'], drivers_not_distinguishable_from_zero: [],
    all_drivers_identified: false,
    note: 'A driver left on a bound is not estimated from the data; the band is not a band.',
  },
}
const WIN_NOMINAL = {
  ref_id: 'r1', parameter_key: 'index_window_CEPCI', state: 'proposed', terms: 'NOMINAL',
  deflator_code: null, window_first: 1963, windows_examined: [1963, 2000],
  source_name: 'scan', note: null, decided_by: null, decided_at: null,
  proposed_by: 'INDEX_WINDOW_R4_20261204',
}
const WIN_REAL = {
  ...WIN_NOMINAL, ref_id: 'r2', parameter_key: 'index_window_CEPCI_real_US_PIDEF_STRUCT',
  terms: 'REAL', deflator_code: 'US_PIDEF_STRUCT',
}
const AWAITING = { index_code: 'CEPCI', state: 'AWAITING_APPROVAL',
                   proposed: [WIN_NOMINAL, WIN_REAL],
                   message: '2 window(s) proposed for CEPCI; none approved. A person approves one on the staff console — no script does.' }
const APPROVED = { index_code: 'CEPCI', state: 'APPROVED', proposed: [],
                   window: { ...WIN_NOMINAL, state: 'approved', decided_by: 'JML',
                             decided_at: '2026-12-05T09:00:00Z' } }
const CONFLICT = { index_code: 'CEPCI', state: 'CONFLICT',
                   approved: [WIN_NOMINAL, WIN_REAL], proposed: [],
                   message: '2 estimation windows are approved for CEPCI (index_window_CEPCI, index_window_CEPCI_real_US_PIDEF_STRUCT). One index is fitted one way: withdraw all but one on the staff console \u2014 each by the person who approved it. Nothing chooses between them here.' }

const FAMILIES = [
  { key: 'PRICED_HISTORY', title: 'The priced history', codes: ['CEPCI'],
    why: 'One CEPCI history, with provenance published per span.' },
  { key: 'COMPONENTS', title: 'European components', codes: ['EU_PPI_C28'],
    why: 'Eurostat STS series (CC BY 4.0), the published parts a European analogue would be built from.' },
]
const LIST = { indices: [CEPCI, EU], families: FAMILIES, selected: null, observations: [], notes: ['append-only'],
               calibration: { ...CAL_ANNUAL, fields: [], derived: { points_available: 0, minimum_points: 10, enough: false }, blocked: 'Select an index.' } }
const SELECTED = {
  indices: [CEPCI, EU], families: FAMILIES, selected: 'CEPCI', calibration: CAL_ANNUAL, notes: ['append-only'],
  calibrations: [CAL_BASIS, CAL_SENS], window_policy: AWAITING,
  observations: [
    { period: '2025', value: '813.1', kind: 'DERIVED', source: 'JML', published_at: null,
      revision_of: null, note: 'publisher reported +1.6%', recorded_by: 'COST_INDEX_LOAD',
      recorded_at: '2026-12-03T10:00:00Z' },
    { period: '2024', value: '800.3', kind: 'PUBLISHED', source: 'JML', published_at: '2026-01-01',
      revision_of: null, note: null, recorded_by: 'COST_INDEX_LOAD', recorded_at: '2026-12-03T10:00:00Z' },
  ],
}

let urls: string[] = []
function route(map: Record<string, { body: unknown; status?: number }>) {
  urls = []
  vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
    urls.push(String(url))
    // longest key first: every cost-index URL contains 'cost-indices', so a bare prefix would
    // swallow '/window-preview' and the stub would answer the wrong call.
    const key = Object.keys(map).sort((a, b) => b.length - a.length)
      .find(k => String(url).includes(k)) ?? ''
    const hit = map[key] ?? { body: { detail: { message: `no stub for ${url}` } }, status: 500 }
    void init
    return new Response(JSON.stringify(hit.body), { status: hit.status ?? 200 })
  }))
}
const draw = () => render(<MemoryRouter><CostIndexConsolePage /></MemoryRouter>)

beforeEach(() => localStorage.clear())
afterEach(() => vi.unstubAllGlobals())

describe('cost index record', () => {
  it('keeps policy visible and preserves inputs while navigating the workspace', async () => {
    route({ 'cost-indices': { body: SELECTED } })
    draw()
    const overview = await screen.findByRole('tab', { name: 'Overview' })
    expect(overview).toHaveAttribute('aria-selected', 'true')
    const entry = screen.getByTestId('ci-new-observation').closest('details')!
    expect(entry.open).toBe(false)
    fireEvent.click(screen.getByText('Add observation'))
    expect(entry.open).toBe(true)
    fireEvent.change(screen.getByLabelText('Period'), { target: { value: '2026' } })
    fireEvent.mouseDown(screen.getByRole('tab', { name: 'Calibration' }), { button: 0, ctrlKey: false })
    expect(screen.getByRole('tab', { name: 'Calibration' })).toHaveAttribute('aria-selected', 'true')
    fireEvent.change(screen.getByTestId('ci-horizon'), { target: { value: '7' } })
    fireEvent.mouseDown(screen.getByRole('tab', { name: 'Observation history' }), { button: 0, ctrlKey: false })
    expect(screen.getByRole('tab', { name: 'Observation history' })).toHaveAttribute('aria-selected', 'true')
    expect(screen.getByTestId('ci-window-policy').closest('[role="tabpanel"]')).toBeNull()
    fireEvent.mouseDown(screen.getByRole('tab', { name: 'Calibration' }), { button: 0, ctrlKey: false })
    expect(screen.getByTestId('ci-horizon')).toHaveValue(7)
    expect(screen.getByLabelText('Period')).toHaveValue('2026')
  })

  it('lists every index with its licence, frequency and coverage', async () => {
    route({ 'cost-indices': { body: LIST } })
    draw()
    await waitFor(() => expect(screen.getByTestId('cost-index-console')).toBeInTheDocument())
    expect(screen.getByText('CEPCI')).toBeInTheDocument()
    expect(screen.getByText('EU_PPI_C28')).toBeInTheDocument()
    expect(screen.getByText('CC BY 4.0')).toBeInTheDocument()
    expect(screen.getByText(/2 indices/)).toBeInTheDocument()
    expect(screen.getByText(/384 observations/)).toBeInTheDocument()
  })

  it('shows a 403 in words and no table', async () => {
    route({ 'cost-indices': { body: { detail: { message: 'The GEX staff console is for GEX platform administrators.' } }, status: 403 } })
    draw()
    await waitFor(() => expect(screen.getByTestId('cost-index-error')).toBeInTheDocument())
    expect(screen.queryByTestId('cost-index-console')).not.toBeInTheDocument()
  })

  it('offers the window as an input and counts the points the choice leaves', async () => {
    route({ 'cost-indices': { body: SELECTED } })
    draw()
    await waitFor(() => expect(screen.getByTestId('ci-calibration')).toBeInTheDocument())
    const first = screen.getByTestId('ci-window-first') as HTMLSelectElement
    expect(first.value).toBe('1963')
    // `win` is set by an effect that runs after the payload lands, so this has to WAIT for it.
    // Read without waiting it passed by luck, and the second fetch the window-choice panel makes
    // changed the flush order enough to turn that luck into a failure (5 Dec 2026).
    await waitFor(() => expect(screen.getByTestId('ci-points').textContent).toMatch(/5 in window/))
    fireEvent.change(first, { target: { value: '1990' } })
    await waitFor(() => expect(screen.getByTestId('ci-points').textContent).toMatch(/2 in window/))
  })

  it('says the engine refuses a window under its minimum', async () => {
    route({ 'cost-indices': { body: SELECTED } })
    draw()
    await waitFor(() => expect(screen.getByTestId('ci-points')).toBeInTheDocument())
    expect(screen.getByTestId('ci-points').textContent).toMatch(/refuses fewer than\s*10/)
  })

  it('shows lambda S as fixed and not editable', async () => {
    route({ 'cost-indices': { body: SELECTED } })
    draw()
    await waitFor(() => expect(screen.getByTestId('ci-lambda')).toBeInTheDocument())
    expect(screen.getByTestId('ci-lambda')).toBeDisabled()
  })

  it('states that a calibration is only a proposal', async () => {
    route({ 'cost-indices': { body: SELECTED } })
    draw()
    await waitFor(() => expect(screen.getByTestId('ci-proposal-note')).toBeInTheDocument())
    expect(screen.getByTestId('ci-proposal-note').textContent).toMatch(/no screen, approves/)
  })

  it('will not record until period, value and source are given', async () => {
    route({ 'cost-indices': { body: SELECTED } })
    draw()
    await waitFor(() => expect(screen.getByTestId('ci-record')).toBeInTheDocument())
    expect(screen.getByTestId('ci-record')).toBeDisabled()
    fireEvent.change(screen.getByTestId('ci-period'), { target: { value: '2026' } })
    fireEvent.change(screen.getByTestId('ci-value'), { target: { value: '830.0' } })
    expect(screen.getByTestId('ci-record')).toBeDisabled()
    fireEvent.change(screen.getByTestId('ci-source'), { target: { value: 'Chemical Engineering' } })
    await waitFor(() => expect(screen.getByTestId('ci-record')).toBeEnabled())
  })

  it('will not record a DERIVED level with no derivation', async () => {
    route({ 'cost-indices': { body: SELECTED } })
    draw()
    await waitFor(() => expect(screen.getByTestId('ci-record')).toBeInTheDocument())
    fireEvent.change(screen.getByTestId('ci-period'), { target: { value: '2026' } })
    fireEvent.change(screen.getByTestId('ci-value'), { target: { value: '830.0' } })
    fireEvent.change(screen.getByTestId('ci-source'), { target: { value: 'CE' } })
    fireEvent.change(screen.getByTestId('ci-kind'), { target: { value: 'DERIVED' } })
    await waitFor(() => expect(screen.getByTestId('ci-record')).toBeDisabled())
    fireEvent.change(screen.getByTestId('ci-note'), { target: { value: '800.3 x 1.016' } })
    await waitFor(() => expect(screen.getByTestId('ci-record')).toBeEnabled())
  })

  it('posts the observation and shows the server refusal in words', async () => {
    route({
      'cost-index/CEPCI/observations': {
        body: { detail: { code: 'OBSERVATION_REFUSED', message: 'a DERIVED level must say how it was derived' } },
        status: 422,
      },
      'cost-indices': { body: SELECTED },
    })
    draw()
    await waitFor(() => expect(screen.getByTestId('ci-record')).toBeInTheDocument())
    fireEvent.change(screen.getByTestId('ci-period'), { target: { value: '2026' } })
    fireEvent.change(screen.getByTestId('ci-value'), { target: { value: '830.0' } })
    fireEvent.change(screen.getByTestId('ci-source'), { target: { value: 'CE' } })
    fireEvent.click(screen.getByTestId('ci-record'))
    await waitFor(() => expect(screen.getByTestId('ci-save-error').textContent)
      .toMatch(/must say how it was derived/))
  })

  it('marks a DERIVED observation apart from a published one', async () => {
    route({ 'cost-indices': { body: SELECTED } })
    draw()
    await waitFor(() => expect(screen.getByTestId('ci-observations')).toBeInTheDocument())
    const rows = screen.getByTestId('ci-observations').querySelectorAll('tbody tr')
    expect(rows[0].textContent).toMatch(/DERIVED/)
    expect(rows[0].querySelector('.text-amber-800')).not.toBeNull()
    expect(rows[1].querySelector('.text-amber-800')).toBeNull()
  })

  it('says why a monthly index cannot be calibrated yet instead of showing empty fields', async () => {
    route({ 'cost-indices': { body: { ...SELECTED, selected: 'EU_PPI_C28',
      calibration: { ...CAL_ANNUAL, fields: [], derived: { points_available: 0, minimum_points: 10, enough: false },
                     blocked: 'This index is not annual. The calibration takes annual points.' } } } })
    draw()
    await waitFor(() => expect(screen.getByTestId('ci-cal-blocked')).toBeInTheDocument())
    expect(screen.queryByTestId('ci-window-first')).not.toBeInTheDocument()
  })
})

describe('reaching an index by link', () => {
  it('opens on the index named by ?code=, so the window panel is linkable', async () => {
    // Without this the panel -- and the withdrawal it carries -- appeared only after clicking a
    // row, so a link to this screen landed on the index list and the control looked absent.
    const seen: string[] = []
    vi.stubGlobal('fetch', vi.fn(async (url: string) => {
      seen.push(String(url))
      return new Response(JSON.stringify({ ...SELECTED, caller_user_id: 'jml' }), { status: 200 })
    }))
    render(<MemoryRouter initialEntries={['/gex-console/cost-indices?code=CEPCI']}>
      <CostIndexConsolePage /></MemoryRouter>)
    await waitFor(() => expect(seen.some(u => u.includes('code=CEPCI'))).toBe(true))
    await waitFor(() => expect(screen.getByTestId('ci-window-state')).toBeInTheDocument())
  })

  it('asks for no index when the URL names none', async () => {
    const seen: string[] = []
    vi.stubGlobal('fetch', vi.fn(async (url: string) => {
      seen.push(String(url)); return new Response(JSON.stringify(LIST), { status: 200 })
    }))
    draw()
    await waitFor(() => expect(seen.length).toBeGreaterThan(0))
    expect(seen.every(u => !u.includes('code='))).toBe(true)
  })
})

describe('calibrations on record (R6)', () => {
  it('states the window, n, the log-likelihood and the series hash of each run', async () => {
    route({ 'cost-indices?code=CEPCI': { body: SELECTED }, 'cost-indices': { body: LIST } })
    draw()
    fireEvent.click(await screen.findByText('CEPCI'))
    const panel = await screen.findByTestId('ci-calibrations')
    expect(panel.textContent).toContain('1963\u20132025')
    expect(panel.textContent).toContain('63')
    expect(panel.textContent).toContain('103.93')          // log-likelihood, 2 dp
    expect(panel.textContent).toContain('cbf025bf616c')     // the series hash, abbreviated
    expect(panel.textContent).toContain('pf_engine 1.0.0')
  })

  it('shows every parameter with its standard error', async () => {
    route({ 'cost-indices?code=CEPCI': { body: SELECTED }, 'cost-indices': { body: LIST } })
    draw()
    fireEvent.click(await screen.findByText('CEPCI'))
    const k = await screen.findByTestId('ci-param-BASIS-kappa')
    expect(k.textContent).toContain('1.9200')
    expect(k.textContent).toContain('0.7130')
  })

  it('says a driver left on a bound is not estimated from the data', async () => {
    route({ 'cost-indices?code=CEPCI': { body: SELECTED }, 'cost-indices': { body: LIST } })
    draw()
    fireEvent.click(await screen.findByText('CEPCI'))
    const s = await screen.findByTestId('ci-param-SENSITIVITY-sigma_L')
    expect(s.textContent).toContain('on bound')
    expect(s.textContent).toContain('not estimated')
    const drivers = await screen.findByTestId('ci-drivers-SENSITIVITY')
    expect(drivers.textContent).toContain('sigma_L')
    expect(drivers.textContent).toContain('not a band')
  })

  it('marks a sensitivity run as never proposed from', async () => {
    route({ 'cost-indices?code=CEPCI': { body: SELECTED }, 'cost-indices': { body: LIST } })
    draw()
    fireEvent.click(await screen.findByText('CEPCI'))
    const row = await screen.findByTestId('ci-cal-SENSITIVITY')
    expect(row.textContent).toContain('never proposed from')
    expect(screen.getByTestId('ci-cal-BASIS').textContent).not.toContain('never proposed from')
  })

  it('says so plainly when an index has no calibration on record', async () => {
    route({
      'cost-indices?code=CEPCI': { body: { ...SELECTED, calibrations: [] } },
      'cost-indices': { body: LIST },
    })
    draw()
    fireEvent.click(await screen.findByText('CEPCI'))
    const none = await screen.findByTestId('ci-calibrations-none')
    expect(none.textContent).toContain('in prose')
    expect(screen.queryByTestId('ci-calibrations')).toBeNull()
  })
})

// The estimation window as a decision on screen (R4, 4 Dec 2026). The panel reports what the
// server says and approves nothing: approval is the reference-values screen, as for every row.
describe('the estimation window', () => {
  it('lists every candidate awaiting a person, with its terms and the range examined', async () => {
    route({ 'cost-indices': { body: SELECTED } })
    draw()
    await waitFor(() => expect(screen.getByTestId('ci-window-policy')).toBeInTheDocument())
    expect(screen.getByTestId('ci-window-state').textContent).toMatch(/AWAITING_APPROVAL/)
    expect(screen.getByTestId('ci-window-state').textContent).toMatch(/no script does/)
    const rows = screen.getAllByTestId('ci-window-candidate')
    expect(rows).toHaveLength(2)
    expect(rows[0].textContent).toMatch(/index_window_CEPCI/)
    expect(rows[1].textContent).toMatch(/US_PIDEF_STRUCT/)
    expect(rows[0].textContent).toMatch(/1963–2000/)
    expect(screen.getByTestId('ci-window-policy').textContent).toMatch(/Approve exactly one/)
  })

  it('names the approved window, its terms and who decided it', async () => {
    route({ 'cost-indices': { body: { ...SELECTED, window_policy: APPROVED } } })
    draw()
    await waitFor(() => expect(screen.getByTestId('ci-window-state')).toBeInTheDocument())
    const t = screen.getByTestId('ci-window-state').textContent ?? ''
    expect(t).toMatch(/index_window_CEPCI/)
    expect(t).toMatch(/NOMINAL/)
    expect(t).toMatch(/1963/)
    expect(t).toMatch(/Approved by JML/)
    expect(screen.queryAllByTestId('ci-window-candidate')).toHaveLength(0)
  })

  it('shows a conflict as a conflict and chooses nothing', async () => {
    route({ 'cost-indices': { body: { ...SELECTED, window_policy: CONFLICT } } })
    draw()
    await waitFor(() => expect(screen.getByTestId('ci-window-state')).toBeInTheDocument())
    const t = screen.getByTestId('ci-window-state').textContent ?? ''
    expect(t).toMatch(/CONFLICT/)
    expect(t).toMatch(/One index is fitted one way/)
    expect(t).not.toMatch(/Approved by/)
  })

  it('is absent until an index is selected', async () => {
    route({ 'cost-indices': { body: LIST } })
    draw()
    await waitFor(() => expect(screen.getByTestId('cost-index-console')).toBeInTheDocument())
    expect(screen.queryByTestId('ci-window-policy')).not.toBeInTheDocument()
  })

  it('states the terms of each calibration, and that a real fit needs an inflation view', async () => {
    route({ 'cost-indices': { body: SELECTED } })
    draw()
    await waitFor(() => expect(screen.getByTestId('ci-calibrations')).toBeInTheDocument())
    expect(screen.getByTestId('ci-cal-terms-BASIS').textContent).toMatch(/NOMINAL/)
    const real = screen.getByTestId('ci-cal-terms-SENSITIVITY').textContent ?? ''
    expect(real).toMatch(/REAL/)
    expect(real).toMatch(/÷ US_PIDEF_STRUCT/)
    expect(real).toMatch(/aabbccdd1122/)
    expect(real).toMatch(/needs an inflation view/)
  })
})

// ── whether a level prices a run (4 Dec 2026) ────────────────────────────────
// The kind column says what a level IS; it cannot say whether it reaches the deflator. A DERIVED
// level does only where a person approved its index_level_<CODE>_<YEAR> row, and that approval
// authorises use without making the level published.
describe('whether an observation prices a run', () => {
  const withAcceptance = (acceptance: unknown) => ({
    ...SELECTED,
    observations: [{ ...SELECTED.observations[0], acceptance }, SELECTED.observations[1]],
  })

  it('a published level always prices, and carries no acceptance', async () => {
    route({ 'cost-indices': { body: SELECTED } })
    draw()
    await waitFor(() => expect(screen.getByTestId('ci-observations')).toBeInTheDocument())
    expect(screen.getByTestId('ci-obs-prices-2024').textContent).toMatch(/yes · published/)
  })

  it('a derived level nobody proposed accepting prices nothing, and says so', async () => {
    route({ 'cost-indices': { body: SELECTED } })
    draw()
    await waitFor(() => expect(screen.getByTestId('ci-observations')).toBeInTheDocument())
    expect(screen.getByTestId('ci-obs-prices-2025').textContent)
      .toMatch(/no · nobody has proposed accepting it/)
  })

  it('a proposed acceptance is not an acceptance', async () => {
    route({ 'cost-indices': { body: withAcceptance({
      ref_id: 'e485911b', state: 'proposed', value_base: 813.1,
      proposed_by: 'INDEX_LEVEL_ACCEPT_20261204', approved_by: null, approved_at: null }) } })
    draw()
    await waitFor(() => expect(screen.getByTestId('ci-observations')).toBeInTheDocument())
    expect(screen.getByTestId('ci-obs-prices-2025').textContent).toMatch(/no · acceptance awaits/)
  })

  it('an approved acceptance prices that year and names the person', async () => {
    route({ 'cost-indices': { body: withAcceptance({
      ref_id: 'e485911b', state: 'approved', value_base: 813.1,
      proposed_by: 'INDEX_LEVEL_ACCEPT_20261204', approved_by: 'jean-marie_greenearthx_com',
      approved_at: '2026-12-04T15:00:00Z' }) } })
    draw()
    await waitFor(() => expect(screen.getByTestId('ci-observations')).toBeInTheDocument())
    const cell = screen.getByTestId('ci-obs-prices-2025').textContent ?? ''
    expect(cell).toMatch(/yes · accepted by jean-marie_greenearthx_com/)
    expect(cell).not.toMatch(/published/)      // acceptance is not publication
  })
})

describe('withdrawing a window in force (migration 139, 4 Dec 2026)', () => {
  const CONFLICT_APPROVED = {
    ...CONFLICT,
    approved: [
      { ...WIN_NOMINAL, state: 'approved', decided_by: 'jml', decided_at: '2026-12-04T15:35:00Z' },
      { ...WIN_REAL, state: 'approved', decided_by: 'jml', decided_at: '2026-12-04T15:36:00Z' },
    ],
  }
  const withConflict = (caller: string | null) => ({
    ...SELECTED, caller_user_id: caller, window_policy: CONFLICT_APPROVED,
  })

  it('lists the rows in force and offers a withdrawal only to the approver', async () => {
    route({ 'cost-indices': { body: withConflict('jml') } })
    draw()
    await waitFor(() => expect(screen.getByTestId('ci-window-in-force')).toBeInTheDocument())
    expect(screen.getAllByTestId('ci-window-approved')).toHaveLength(2)
    expect(screen.getByTestId('ci-window-withdraw-r1')).toBeInTheDocument()
    expect(screen.getByTestId('ci-window-withdraw-r2')).toBeInTheDocument()
    expect(screen.getByTestId('ci-window-conflict-help')).toBeInTheDocument()
  })

  it('offers no button to anyone but the approver, and says who may', async () => {
    route({ 'cost-indices': { body: withConflict('someone_else') } })
    draw()
    await waitFor(() => expect(screen.getByTestId('ci-window-in-force')).toBeInTheDocument())
    expect(screen.queryByTestId('ci-window-withdraw-r1')).not.toBeInTheDocument()
    expect(screen.getAllByText(/only jml may withdraw it/).length).toBeGreaterThan(0)
  })

  it('refuses to send a withdrawal with no reason, and sends nothing', async () => {
    const fetchMock = vi.fn(async () =>
      new Response(JSON.stringify(withConflict('jml')), { status: 200 }))
    vi.stubGlobal('fetch', fetchMock)
    draw()
    await waitFor(() => expect(screen.getByTestId('ci-window-in-force')).toBeInTheDocument())
    const before = fetchMock.mock.calls.length

    fireEvent.click(screen.getByTestId('ci-window-withdraw-r2'))
    await waitFor(() => expect(screen.getByTestId('ci-window-withdraw-error')).toBeInTheDocument())
    expect(screen.getByTestId('ci-window-withdraw-error').textContent).toMatch(/Say why/)
    expect(fetchMock.mock.calls.length).toBe(before)
  })

  it('posts the reason to the reference router, not to this console', async () => {
    const seen: { url: string; init?: RequestInit }[] = []
    vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
      seen.push({ url: String(url), init })
      return new Response(JSON.stringify(
        String(url).includes('withdraw') ? { parameter: { state: 'withdrawn' } }
                                         : withConflict('jml')), { status: 200 })
    }))
    draw()
    await waitFor(() => expect(screen.getByTestId('ci-window-in-force')).toBeInTheDocument())

    fireEvent.change(screen.getByTestId('ci-window-why-r2'),
      { target: { value: 'not the chosen terms' } })
    fireEvent.click(screen.getByTestId('ci-window-withdraw-r2'))

    await waitFor(() => expect(seen.some(c => c.url.includes('withdraw'))).toBe(true))
    const call = seen.find(c => c.url.includes('withdraw'))!
    expect(call.url).toContain('/reference/parameters/r2/withdraw')
    expect(call.url).not.toContain('gex-console')
    expect(call.init?.method).toBe('POST')
    expect(JSON.parse(String(call.init?.body))).toEqual({ reason: 'not the chosen terms' })
  })

  it('shows the single row in force with no withdraw column when there is no conflict', async () => {
    route({ 'cost-indices': { body: { ...SELECTED, caller_user_id: 'jml', window_policy: APPROVED } } })
    draw()
    await waitFor(() => expect(screen.getByTestId('ci-window-in-force')).toBeInTheDocument())
    expect(screen.getAllByTestId('ci-window-approved')).toHaveLength(1)
    expect(screen.queryByTestId('ci-window-conflict-help')).not.toBeInTheDocument()
  })

  it('reports what the SERVER recorded, not that the click happened', async () => {
    // Two attempts on 4-5 Dec 2026 were reported as done while the rows stayed approved and no
    // reference_version was written. A silent success cannot tell a refusal from a click that
    // never fired, so the screen quotes the row the server sends back.
    vi.stubGlobal('fetch', vi.fn(async (url: string) =>
      new Response(JSON.stringify(
        String(url).includes('withdraw')
          ? { parameter: { parameter_key: 'index_window_CEPCI_real_US_GDPDEF',
                           state: 'withdrawn', withdrawn_by: 'jml' },
              version: { version_number: 21 } }
          : withConflict('jml')), { status: 200 })))
    draw()
    await waitFor(() => expect(screen.getByTestId('ci-window-in-force')).toBeInTheDocument())

    fireEvent.change(screen.getByTestId('ci-window-why-r2'), { target: { value: 'wrong terms' } })
    fireEvent.click(screen.getByTestId('ci-window-withdraw-r2'))

    await waitFor(() => expect(screen.getByTestId('ci-window-withdraw-ok')).toBeInTheDocument())
    const ok = screen.getByTestId('ci-window-withdraw-ok').textContent ?? ''
    expect(ok).toMatch(/index_window_CEPCI_real_US_GDPDEF withdrawn by jml/)
    expect(ok).toMatch(/reference version 21/)
    expect(screen.queryByTestId('ci-window-withdraw-error')).not.toBeInTheDocument()
  })

  it('calls a 200 that left the row approved a failure, not a success', async () => {
    vi.stubGlobal('fetch', vi.fn(async (url: string) =>
      new Response(JSON.stringify(
        String(url).includes('withdraw')
          ? { parameter: { parameter_key: 'index_window_CEPCI_real_US_GDPDEF', state: 'approved' } }
          : withConflict('jml')), { status: 200 })))
    draw()
    await waitFor(() => expect(screen.getByTestId('ci-window-in-force')).toBeInTheDocument())

    fireEvent.change(screen.getByTestId('ci-window-why-r2'), { target: { value: 'wrong terms' } })
    fireEvent.click(screen.getByTestId('ci-window-withdraw-r2'))

    await waitFor(() => expect(screen.getByTestId('ci-window-withdraw-error')).toBeInTheDocument())
    expect(screen.getByTestId('ci-window-withdraw-error').textContent)
      .toMatch(/the row is approved, not withdrawn/)
    expect(screen.queryByTestId('ci-window-withdraw-ok')).not.toBeInTheDocument()
  })

  it('the conflict message names withdrawing, never superseding', async () => {
    route({ 'cost-indices': { body: withConflict('jml') } })
    draw()
    await waitFor(() => expect(screen.getByTestId('ci-window-state')).toBeInTheDocument())
    const text = screen.getByTestId('ci-window-state').textContent ?? ''
    expect(text).toMatch(/withdraw/)
    expect(text).not.toMatch(/supersede/)
  })
})

// ── choosing the window (5 Dec 2026) ───────────────────────────────────────

const CANDS = {
  index_code: 'CEPCI', deflator_code: null, last_year: 2025, last_value: 813.1,
  total_points: 63, minimum_points: 10, gaps: [],
  latest_admissible_first_year: 2016,
  candidates: [
    { first_year: 1963, points: 63, admissible: true },
    { first_year: 1990, points: 36, admissible: true },
    { first_year: 2016, points: 10, admissible: true },
    { first_year: 2020, points: 6, admissible: false },
  ],
}
const FIT_63 = {
  index_code: 'CEPCI', first_year: 1963, last_year: 2025, points: 63, minimum_points: 10,
  deflator_code: null, terms: 'NOMINAL', horizon_years: 5, refusals: [],
  records_nothing: true,
  calibration: {
    observations: 63, first_year: 1963, last_year: 2025, loglik: 103.92754,
    engine_version: 'pf_engine 1.0.0', series_sha256: 'cbf025bf616ce454' + 'd'.repeat(48),
    params: { kappa: 1.9198, sigma_S: 0.002, sigma_L: 0.06272, rho: -0.3011, mu_L: 0.035668 },
    standard_errors: { kappa: 0.713, sigma_S: null, sigma_L: 0.0108, rho: 108.0, mu_L: 0.008 },
    parameters_on_a_bound: ['sigma_S'],
  },
  forward: [{ year: 2026, p05: 778.2, expected: 837.3, p95: 899.2 }],
  identification: {
    parameters: {
      kappa: { value: 1.9198, standard_error: 0.713, on_a_bound: false, identified: true, distinguishable_from_zero: true },
      sigma_S: { value: 0.002, standard_error: null, on_a_bound: true, identified: false, distinguishable_from_zero: null },
      rho: { value: -0.3011, standard_error: 108.0, on_a_bound: false, identified: true, distinguishable_from_zero: false },
    },
    drivers_unidentified: [], drivers_not_distinguishable_from_zero: [],
    all_drivers_identified: true, note: 'Every forward driver is estimated from the data.',
  },
  warnings: ['on a bound, so not estimated from the data: sigma_S',
             'not distinguished from zero at one standard error: rho'],
}
const FIT_36 = {
  ...FIT_63, first_year: 1990, points: 36,
  calibration: { ...FIT_63.calibration, observations: 36, first_year: 1990, loglik: 55.429 },
  warnings: ['on a bound, so not estimated from the data: sigma_L'],
}
const FIT_REAL = {
  ...FIT_63, deflator_code: 'US_GDPDEF', terms: 'REAL',
  // The server decides this and sends the reason (reference_catalog.PRICING_TERMS); the screen
  // never works out which terms can price.
  can_be_proposed: false,
  proposal_refusal: 'a REAL window against US_GDPDEF prices in constant money, and nothing in '
    + 'the platform carries an inflation view to turn its forward back into a nominal index, so '
    + 'it can never price a TEA run. That makes it a sensitivity study, not a decision: run it '
    + "on the console and record it with index_calibration.record(standing='SENSITIVITY').",
}
const REFUSED = {
  index_code: 'CEPCI', first_year: 2020, last_year: 2025, points: 6, minimum_points: 10,
  deflator_code: null, terms: 'NOMINAL', horizon_years: 5, records_nothing: true,
  calibration: null,
  refusals: ['a window from 2020 leaves 6 point(s); the engine needs at least 10'],
}

/** The window choice panel, with the candidate list and the fit stubbed in that order:
 *  `route` matches by substring and takes the FIRST key that matches, so the two
 *  `/cost-indices/CEPCI/window-*` paths must come before the plain `cost-indices`. */
function routeChoice(extra: Record<string, { body: unknown; status?: number }> = {},
                     policy: unknown = AWAITING) {
  route({ 'window-candidates': { body: CANDS }, ...extra,
          'index-window': extra['index-window'] ?? { body: {
            parameter_key: 'index_window_CEPCI', ref_id: '9f1c2d3e-0000-4000-8000-000000000001',
            state: 'proposed', value_base: 1963, value_low: 1963, value_high: 1990,
            proposed_by: 'jean-marie_greenearthx_com' } },
          'cost-indices': { body: { ...SELECTED, window_policy: policy } } })
}
const openChoice = async () => {
  draw()
  await waitFor(() => expect(screen.getByTestId('ci-window-choice')).toBeInTheDocument())
  await waitFor(() => expect(screen.getByTestId('ci-wc-first')).toBeInTheDocument())
}

describe('choosing the estimation window', () => {
  it('offers every first year with the points it leaves, and refuses the ones below the floor', async () => {
    routeChoice()
    await openChoice()
    const sel = screen.getByTestId('ci-wc-first') as HTMLSelectElement
    expect([...sel.options].map(o => o.textContent?.trim())).toEqual([
      '1963 · 63 points', '1990 · 36 points', '2016 · 10 points',
      '2020 · 6 points · below the floor'])
    expect([...sel.options].find(o => o.value === '2020')!.disabled).toBe(true)
    expect(sel.value).toBe('1963')
    // The last year is stated and is not offered as a choice.
    expect(screen.getByTestId('ci-wc-last').textContent).toMatch(/2025.*not a choice/)
    expect(screen.getByTestId('ci-wc-points').textContent).toMatch(/63 of 63 · 10 minimum/)
  })

  it('states for each parameter whether the data supports it, and that the fit recorded nothing',
     async () => {
    routeChoice({ 'window-preview': { body: FIT_63 } })
    await openChoice()
    fireEvent.click(screen.getByTestId('ci-wc-preview'))
    await waitFor(() => expect(screen.getByTestId('ci-wc-fit')).toBeInTheDocument())
    expect(screen.getByTestId('ci-wc-fit').textContent).toMatch(/1963–2025/)
    expect(screen.getByTestId('ci-wc-fit').textContent).toMatch(/n=63/)
    expect(screen.getByTestId('ci-wc-fit').textContent).toMatch(/recorded nothing/)
    expect(screen.getByTestId('ci-wc-standing-sigma_S').textContent)
      .toMatch(/on a bound — not estimated from the data/)
    expect(screen.getByTestId('ci-wc-standing-rho').textContent)
      .toMatch(/estimated, not distinguishable from zero/)
    expect(screen.getByTestId('ci-wc-standing-kappa').textContent).toBe('estimated')
    expect(screen.getByTestId('ci-wc-warnings').textContent).toMatch(/sigma_S/)
  })

  it('runs a real-deflated study but will not let it be proposed', async () => {
    // The study must stay runnable -- the four real-deflated CEPCI fits are how anyone knows
    // what the nominal window costs in precision. What it must not do is occupy an approval
    // slot: three of them did, and the production gate deadlocked on them.
    routeChoice({ 'window-preview': { body: FIT_REAL } })
    await openChoice()
    fireEvent.change(screen.getByTestId('ci-wc-first'), { target: { value: '1963' } })
    fireEvent.click(screen.getByTestId('ci-wc-preview'))
    await waitFor(() => expect(screen.getByTestId('ci-wc-fit')).toBeInTheDocument())
    expect(screen.getByTestId('ci-wc-not-proposable').textContent)
      .toMatch(/constant money/)
    expect(screen.getByTestId('ci-wc-not-proposable').textContent).toMatch(/SENSITIVITY/)
    // Stated BEFORE the button, and the button cannot be pressed: a rule a person meets only
    // by clicking Propose reads as a fault in the platform.
    expect(screen.getByTestId('ci-wc-propose')).toBeDisabled()
  })

  it('leaves a nominal window proposable and says nothing about terms', async () => {
    routeChoice({ 'window-preview': { body: FIT_63 } })
    await openChoice()
    fireEvent.change(screen.getByTestId('ci-wc-first'), { target: { value: '1963' } })
    fireEvent.click(screen.getByTestId('ci-wc-preview'))
    await waitFor(() => expect(screen.getByTestId('ci-wc-fit')).toBeInTheDocument())
    expect(screen.queryByTestId('ci-wc-not-proposable')).not.toBeInTheDocument()
    expect(screen.getByTestId('ci-wc-propose')).not.toBeDisabled()
  })

  it('shows a refusal rather than an empty fit', async () => {
    routeChoice({ 'window-preview': { body: REFUSED } })
    await openChoice()
    fireEvent.change(screen.getByTestId('ci-wc-first'), { target: { value: '1990' } })
    fireEvent.click(screen.getByTestId('ci-wc-preview'))
    await waitFor(() => expect(screen.getByTestId('ci-wc-refusals')).toBeInTheDocument())
    expect(screen.getByTestId('ci-wc-refusals').textContent).toMatch(/needs at least 10/)
    expect(screen.queryByTestId('ci-wc-fit')).not.toBeInTheDocument()
    expect(screen.queryByTestId('ci-wc-propose')).not.toBeInTheDocument()
  })

  it('records the years examined and sends them with the proposal', async () => {
    const calls: string[] = []
    vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
      const u = String(url)
      if (init?.body) calls.push(String(init.body))
      if (u.includes('window-candidates')) return new Response(JSON.stringify(CANDS))
      if (u.includes('window-preview')) {
        return new Response(JSON.stringify(u.includes('first_year=1990') ? FIT_36 : FIT_63))
      }
      if (u.includes('index-window')) {
        return new Response(JSON.stringify({
          parameter_key: 'index_window_CEPCI', ref_id: '9f1c2d3e-0000-4000-8000-000000000001',
          state: 'proposed', value_base: 1963, value_low: 1963, value_high: 1990 }))
      }
      return new Response(JSON.stringify({ ...SELECTED, window_policy: AWAITING }))
    }))
    await openChoice()
    fireEvent.change(screen.getByTestId('ci-wc-first'), { target: { value: '1990' } })
    fireEvent.click(screen.getByTestId('ci-wc-preview'))
    await waitFor(() => expect(screen.getByTestId('ci-wc-examined').textContent).toMatch(/1990/))
    fireEvent.change(screen.getByTestId('ci-wc-first'), { target: { value: '1963' } })
    fireEvent.click(screen.getByTestId('ci-wc-preview'))
    await waitFor(() =>
      expect(screen.getByTestId('ci-wc-examined').textContent).toMatch(/1963, 1990/))
    fireEvent.click(screen.getByTestId('ci-wc-propose'))
    await waitFor(() => expect(screen.getByTestId('ci-wc-proposed')).toBeInTheDocument())
    const body = JSON.parse(calls[calls.length - 1])
    expect(body).toEqual({ index_code: 'CEPCI', first_year: 1963, examined: [1963, 1990] })
    // What the SERVER recorded, and that it is not approved.
    expect(screen.getByTestId('ci-wc-proposed').textContent)
      .toMatch(/index_window_CEPCI proposed from 1963 — state proposed/)
    expect(screen.getByTestId('ci-wc-proposed').textContent)
      .toMatch(/A second administrator must approve it/)
  })

  it('says what has to be withdrawn before a new window could be approved', async () => {
    routeChoice({ 'window-preview': { body: FIT_63 } }, CONFLICT)
    await openChoice()
    fireEvent.click(screen.getByTestId('ci-wc-preview'))
    await waitFor(() => expect(screen.getByTestId('ci-wc-withdraw-first')).toBeInTheDocument())
    const t = screen.getByTestId('ci-wc-withdraw-first').textContent ?? ''
    expect(t).toMatch(/2 windows are already in force/)
    expect(t).toMatch(/index_window_CEPCI_real_US_PIDEF_STRUCT/)
    expect(t).toMatch(/withdraw all but one/)
  })

  it('shows the server refusal when a proposal is refused', async () => {
    routeChoice({ 'window-preview': { body: FIT_63 },
                  'index-window': { body: { detail: { message: 'already proposed' } }, status: 409 } })
    await openChoice()
    fireEvent.click(screen.getByTestId('ci-wc-preview'))
    await waitFor(() => expect(screen.getByTestId('ci-wc-propose')).toBeInTheDocument())
    fireEvent.click(screen.getByTestId('ci-wc-propose'))
    await waitFor(() => expect(screen.getByTestId('ci-wc-propose-error')).toBeInTheDocument())
    expect(screen.queryByTestId('ci-wc-proposed')).not.toBeInTheDocument()
  })

  it('is not offered for an index the engine cannot fit', async () => {
    route({ 'cost-indices': { body: { ...SELECTED, selected: 'EU_PPI_C28' } } })
    draw()
    await waitFor(() => expect(screen.getByTestId('cost-index-console')).toBeInTheDocument())
    expect(screen.queryByTestId('ci-window-choice')).not.toBeInTheDocument()
  })
})

/**
 * The calibration bounds in force (141, 6 Dec 2026).
 *
 * This panel exists because this screen is where somebody reads "on a bound" beside a parameter.
 * Until these rows are approved that phrase means "sitting on a number nobody approved", and the
 * band's width — which construction is priced at the top of — depends on it.
 */
const B = (parameter: string, side: string, value: number, state = 'proposed',
           decided_by: string | null = null) => ({
  ref_id: `ref-${parameter}-${side}`, parameter_key: `index_bound_GABILLON2F_${parameter}_${side}`,
  parameter, side, state, value, considered: [value, value],
  source_name: 'DECLARED in the PF engine', note: 'does not certify the number is right',
  decided_by, decided_at: decided_by ? '2026-12-07T09:00:00Z' : null,
  proposed_by: 'CALIBRATION_BOUNDS_20261206',
})
const BOUNDS_AWAITING = {
  model: 'GABILLON2F', state: 'AWAITING_APPROVAL', approved: [],
  proposed: [B('KAPPA', 'min', 0.05), B('KAPPA', 'max', 5), B('MU_L', 'min', -0.05),
             B('MU_L', 'max', 0.15)],
  endpoints_expected: ['KAPPA_max', 'KAPPA_min', 'MU_L_max', 'MU_L_min'],
  message: 'GABILLON2F: 10 endpoint(s) proposed, none approved. A person approves them on the staff console — no script does.',
}
const BOUNDS_APPROVED = {
  model: 'GABILLON2F', state: 'APPROVED', proposed: [],
  approved: [B('KAPPA', 'min', 0.05, 'approved', 'JML'), B('KAPPA', 'max', 5, 'approved', 'JML')],
  endpoints_expected: ['KAPPA_max', 'KAPPA_min'],
}
const BOUNDS_PARTIAL = {
  model: 'GABILLON2F', state: 'PARTIAL',
  approved: [B('KAPPA', 'min', 0.05, 'approved', 'JML')],
  proposed: [B('KAPPA', 'max', 5)],
  endpoints_expected: ['KAPPA_max', 'KAPPA_min'],
  message: 'GABILLON2F: 1 of 10 endpoints are approved; KAPPA_max are not. A partial region is not used — it would price a run under bounds nobody chose. The engine’s own defaults apply until the set is complete, and a run records that they did.',
}

describe('the calibration bounds (141)', () => {
  it('shows each parameter as an interval, with who decided it', async () => {
    route({ 'cost-indices': { body: { ...SELECTED, bounds_policy: BOUNDS_APPROVED } } })
    draw()
    await waitFor(() => expect(screen.getByTestId('ci-bounds-policy')).toBeInTheDocument())
    const t = screen.getByTestId('ci-bounds-table')
    expect(t).toHaveTextContent('KAPPA')
    expect(t).toHaveTextContent('0.05')
    expect(t).toHaveTextContent('5')
    expect(t).toHaveTextContent('JML')
    expect(screen.getByTestId('ci-bounds-state')).toHaveTextContent(/All 2 endpoints approved/)
  })

  it('says a PARTIAL region is not used, rather than rounding it up to approved', async () => {
    route({ 'cost-indices': { body: { ...SELECTED, bounds_policy: BOUNDS_PARTIAL } } })
    draw()
    await waitFor(() => expect(screen.getByTestId('ci-bounds-state')).toBeInTheDocument())
    const s = screen.getByTestId('ci-bounds-state')
    expect(s).toHaveTextContent('PARTIAL')
    expect(s).toHaveTextContent(/not used/)
    expect(s).not.toHaveTextContent(/All .* endpoints approved/)
  })

  it('shows the proposed set as awaiting a person, and names no decider', async () => {
    route({ 'cost-indices': { body: { ...SELECTED, bounds_policy: BOUNDS_AWAITING } } })
    draw()
    await waitFor(() => expect(screen.getByTestId('ci-bounds-state')).toBeInTheDocument())
    expect(screen.getByTestId('ci-bounds-state')).toHaveTextContent(/no script does/)
    expect(screen.getByTestId('ci-bounds-table')).toHaveTextContent(/proposed by CALIBRATION_BOUNDS/)
  })

  it('says in words why these numbers are not only a guard against a bad optimum', async () => {
    route({ 'cost-indices': { body: { ...SELECTED, bounds_policy: BOUNDS_AWAITING } } })
    draw()
    await waitFor(() => expect(screen.getByTestId('ci-bounds-note')).toBeInTheDocument())
    const n = screen.getByTestId('ci-bounds-note')
    expect(n).toHaveTextContent(/width is set by these endpoints and not by the series/)
    expect(n).toHaveTextContent(/priced/)
  })

  it('is shown whether or not an index is selected — the region belongs to the model', async () => {
    route({ 'cost-indices': { body: { ...LIST, bounds_policy: BOUNDS_AWAITING } } })
    draw()
    await waitFor(() => expect(screen.getByTestId('cost-index-console')).toBeInTheDocument())
    expect(screen.getByTestId('ci-bounds-policy')).toBeInTheDocument()
    expect(screen.queryByTestId('ci-window-policy')).not.toBeInTheDocument()
  })

  it('renders nothing at all when the server sends no policy', async () => {
    route({ 'cost-indices': { body: SELECTED } })
    draw()
    await waitFor(() => expect(screen.getByTestId('cost-index-console')).toBeInTheDocument())
    expect(screen.queryByTestId('ci-bounds-policy')).not.toBeInTheDocument()
  })
})

/* ── The curve (7 Dec 2026) ───────────────────────────────────────────────────────────────────
 * The screen's job here is not to draw a nice line. It is to stop a calibration's own answer
 * being read as the figure that prices a run, when on the CEPCI the two differ by 5.45%. Every
 * test below is about that distinction or about a refusal, not about geometry. */
const FWD = [
  { year: 2026, expected: 837.3, p05: 778.2, p95: 899.2, median: 836.5 },
  { year: 2027, expected: 866.9, p05: 765.0, p95: 976.9, median: 864.5 },
  { year: 2030, expected: 964.7, p05: 770.5, p95: 1187.1, median: 958.0 },
]
const IN_FORCE = {
  rows: [
    { year: 2026, value: 834.6, low: 749.2, high: 925.8, parameter_key: 'cepci_forward_2026', ref_id: 'f1' },
    { year: 2027, value: 853.3, low: 753.2, high: 961.3, parameter_key: 'cepci_forward_2027', ref_id: 'f2' },
    { year: 2030, value: 914.8, low: 786.6, high: 1055.4, parameter_key: 'cepci_forward_2030', ref_id: 'f5' },
  ],
  periods: ['2026', '2027', '2030'], deprecated_key: true,
}
// Enough annual levels for a line, and one DERIVED among them.
const HIST = [
  { period: '2025', value: '813.1', kind: 'DERIVED', source: 'JML', published_at: null,
    revision_of: null, note: '+1.6%', recorded_by: 'LOAD', recorded_at: '2026-12-03T10:00:00Z' },
  { period: '2024', value: '800.3', kind: 'PUBLISHED', source: 'JML', published_at: '2026-01-01',
    revision_of: null, note: null, recorded_by: 'LOAD', recorded_at: '2026-12-03T10:00:00Z' },
  { period: '2023', value: '797.9', kind: 'PUBLISHED', source: 'JML', published_at: '2025-01-01',
    revision_of: null, note: null, recorded_by: 'LOAD', recorded_at: '2026-12-03T10:00:00Z' },
  { period: '2022', value: '816.0', kind: 'PUBLISHED', source: 'JML', published_at: '2024-01-01',
    revision_of: null, note: null, recorded_by: 'LOAD', recorded_at: '2026-12-03T10:00:00Z' },
]
const CURVE = {
  ...SELECTED, observations: HIST, forward_in_force: IN_FORCE,
  calibrations: [{ ...CAL_BASIS, forward: FWD },
                 { ...CAL_SENS, forward: FWD.map(f => ({ ...f, expected: f.expected * 0.4 })) }],
}
const ENVELOPE = {
  ...CURVE,
  calibrations: [{
    ...CAL_BASIS, forward: FWD, band_basis: 'PARAMETER_ENVELOPE',
    forward_envelope: {
      basis: 'PARAMETER_ENVELOPE', edges_on_declared_bounds: ['kappa', 'mu_L', 'rho'],
      forward: FWD.map(f => ({ year: f.year, p05_envelope: f.p05 * 0.86, p95_envelope: f.p95 * 1.11 })),
    },
  }],
}

// The same window re-run to ten years: it REPRODUCES the record over 2026-2030 and carries on.
const LONGER = {
  index_code: 'CEPCI', first_year: 1963, horizon_years: 10, records_nothing: true,
  forward: [...FWD, { year: 2031, expected: 1001.2, p05: 782.0, p95: 1281.6, median: 994.0 },
            { year: 2033, expected: 1077.5, p05: 801.4, p95: 1448.9, median: 1066.1 }],
}
// The same call answering with a DIFFERENT fit over the shared years: not an extension.
const DRIFTED = { ...LONGER, forward: LONGER.forward.map(f => ({ ...f, expected: f.expected * 1.04 })) }

describe('the calibrated forward curve', () => {
  it('draws the record, this fit and the rows in force, and names the one that prices a run', async () => {
    route({ 'cost-indices': { body: CURVE } })
    draw()
    await waitFor(() => expect(screen.getByTestId('ci-forward-curve')).toBeInTheDocument())
    expect(screen.getByTestId('ci-forward-svg')).toBeInTheDocument()
    expect(screen.getByTestId('ci-forward-expected')).toBeInTheDocument()
    expect(screen.getByTestId('ci-forward-in-force-line')).toBeInTheDocument()
    expect(screen.getAllByTestId('ci-forward-in-force-whisker')).toHaveLength(3)
    // The blue line is what prices a run; the fit is a proposal. Both said, in those words.
    const reading = screen.getByTestId('ci-forward-reading')
    expect(reading).toHaveTextContent(/prices a TEA run today/)
    expect(reading).toHaveTextContent(/prices nothing until a person approves/)
  })

  // The reader chooses the horizon over the ENGINE's range. Shorter than the record: a slice of
  // it. Longer: the same model re-run now, drawn and labelled as not being the record.
  it('shortens the horizon and truncates the fit AND the rows in force together', async () => {
    route({ 'cost-indices': { body: CURVE } })
    draw()
    await waitFor(() => expect(screen.getByTestId('ci-forward-horizon')).toBeInTheDocument())
    expect(screen.getByTestId('ci-forward-horizon-3')).toHaveTextContent('3y · recorded')
    expect(screen.getByTestId('ci-forward-row-2030')).toBeInTheDocument()
    expect(screen.getAllByTestId('ci-forward-in-force-whisker')).toHaveLength(3)

    fireEvent.click(screen.getByTestId('ci-forward-horizon-1'))
    await waitFor(() => expect(screen.queryByTestId('ci-forward-row-2030')).toBeNull())
    expect(screen.getByTestId('ci-forward-row-2026')).toBeInTheDocument()
    // the rows in force are cut to the SAME last year: two curves to different years is a
    // comparison of different things, and the gap line below would quote it.
    expect(screen.getAllByTestId('ci-forward-in-force-whisker')).toHaveLength(1)
    expect(screen.getByTestId('ci-forward-horizon-state')).toHaveTextContent('showing 1y of the 3y recorded')
  })

  it('goes PAST the recorded horizon by re-running the same window, and says those years are not '
     + 'on record', async () => {
    route({ 'cost-indices': { body: CURVE }, 'window-preview': { body: LONGER } })
    draw()
    await waitFor(() => expect(screen.getByTestId('ci-forward-horizon-10')).toBeInTheDocument())
    fireEvent.click(screen.getByTestId('ci-forward-horizon-10'))

    await waitFor(() => expect(screen.getByTestId('ci-forward-row-2033')).toBeInTheDocument())
    // the request carries the calibration's OWN window, not the page's default
    expect(urls.some(u => u.includes('window-preview') && u.includes('first_year=1963')
                          && u.includes('horizon_years=10'))).toBe(true)
    // the recorded years and the computed ones are drawn differently and labelled differently
    expect(screen.getByTestId('ci-forward-computed-now')).toBeInTheDocument()
    expect(screen.getByTestId('ci-forward-source-2030')).toHaveTextContent('on record')
    expect(screen.getByTestId('ci-forward-source-2033')).toHaveTextContent('computed now')
    expect(screen.getByTestId('ci-forward-beyond')).toHaveTextContent(/COMPUTED NOW, not on record/)
    expect(screen.getByTestId('ci-forward-horizon-state'))
      .toHaveTextContent('3y recorded, the rest computed now')
  })

  // Same series, same window, same bounds, same model: the re-run must reproduce the record
  // over the years both hold, or they are not the same fit and nothing may be spliced.
  it('checks the re-run against the record and says by how much it differs', async () => {
    route({ 'cost-indices': { body: CURVE }, 'window-preview': { body: LONGER } })
    draw()
    await waitFor(() => expect(screen.getByTestId('ci-forward-horizon-10')).toBeInTheDocument())
    fireEvent.click(screen.getByTestId('ci-forward-horizon-10'))
    await waitFor(() => expect(screen.getByTestId('ci-forward-drift')).toBeInTheDocument())
    expect(screen.getByTestId('ci-forward-drift')).toHaveTextContent(/the same fit, carried further/)
  })

  it('says a re-run that does NOT reproduce the record is a different calibration', async () => {
    route({ 'cost-indices': { body: CURVE }, 'window-preview': { body: DRIFTED } })
    draw()
    await waitFor(() => expect(screen.getByTestId('ci-forward-horizon-10')).toBeInTheDocument())
    fireEvent.click(screen.getByTestId('ci-forward-horizon-10'))
    await waitFor(() => expect(screen.getByTestId('ci-forward-drift'))
      .toHaveTextContent(/NOT the same fit/))
  })

  it('an engine that cannot re-run says so, and never shows an empty forecast', async () => {
    route({ 'cost-indices': { body: CURVE },
            'window-preview': { body: { detail: 'the PF engine could not calibrate this window' }, status: 422 } })
    draw()
    await waitFor(() => expect(screen.getByTestId('ci-forward-horizon-10')).toBeInTheDocument())
    fireEvent.click(screen.getByTestId('ci-forward-horizon-10'))
    await waitFor(() => expect(screen.getByTestId('ci-forward-beyond'))
      .toHaveTextContent(/no answer was obtained/))
  })

  // Without it the solid line and the dashed one read as one series measured throughout.
  it('marks where the record stops and every curve becomes a forecast', async () => {
    route({ 'cost-indices': { body: CURVE } })
    draw()
    await waitFor(() => expect(screen.getByTestId('ci-forward-boundary')).toBeInTheDocument())
    const b = screen.getByTestId('ci-forward-boundary')
    expect(b).toHaveTextContent('RECORDED')
    expect(b).toHaveTextContent('FORECAST')
  })

  it('states the gap between the fit and the rows in force at the far year', async () => {
    route({ 'cost-indices': { body: CURVE } })
    draw()
    await waitFor(() => expect(screen.getByTestId('ci-forward-gap')).toBeInTheDocument())
    // 964.7 against 914.8 = +5.45%, and the denominator is the figure IN FORCE, because that is
    // the one funding.index_exposure prices construction at.
    expect(screen.getByTestId('ci-forward-gap')).toHaveTextContent(/\+5\.45%/)
    expect(screen.getByTestId('ci-forward-gap')).toHaveTextContent(/funding\.index_exposure/)
    expect(screen.getByTestId('ci-forward-diff-2030')).toHaveTextContent('+5.45%')
  })

  it('shows every forward year beside the row in force for it, with that row’s key', async () => {
    route({ 'cost-indices': { body: CURVE } })
    draw()
    await waitFor(() => expect(screen.getByTestId('ci-forward-table')).toBeInTheDocument())
    expect(screen.getByTestId('ci-forward-row-2026')).toHaveTextContent('834.6')
    expect(screen.getByTestId('ci-forward-row-2026')).toHaveTextContent('837.3')
    expect(screen.getByTestId('ci-forward-row-2026')).toHaveTextContent('cepci_forward_2026')
    expect(screen.getByTestId('ci-forward-in-force-state')).toHaveTextContent('3 rows in force')
    expect(screen.getByTestId('ci-forward-curve')).toHaveTextContent(/deprecated\s+cepci_forward_ key/)
  })

  it('does NOT plot a real-terms fit and does NOT compare it with the nominal rows', async () => {
    route({ 'cost-indices': { body: CURVE } })
    draw()
    await waitFor(() => expect(screen.getByTestId('ci-forward-curve')).toBeInTheDocument())
    const sens = screen.getAllByTestId(/^ci-forward-pick-/)
      .find(b => b.textContent?.includes('sens.'))!
    fireEvent.click(sens)
    await waitFor(() => expect(screen.getByTestId('ci-forward-real')).toBeInTheDocument())
    expect(screen.getByTestId('ci-forward-real')).toHaveTextContent(/constant money/)
    // The curve is absent from the axis, and every comparison refuses.
    expect(screen.queryByTestId('ci-forward-expected')).not.toBeInTheDocument()
    expect(screen.queryByTestId('ci-forward-band-area')).not.toBeInTheDocument()
    expect(screen.queryByTestId('ci-forward-gap')).not.toBeInTheDocument()
    expect(screen.getByTestId('ci-forward-diff-2030')).toHaveTextContent('not comparable')
    // The record and the rows in force are still drawn: they are nominal and unaffected.
    expect(screen.getByTestId('ci-forward-in-force-line')).toBeInTheDocument()
  })

  it('says a band with no recorded basis is conditional on the fit, not the whole uncertainty', async () => {
    route({ 'cost-indices': { body: CURVE } })
    draw()
    await waitFor(() => expect(screen.getByTestId('ci-forward-band-basis')).toBeInTheDocument())
    const b = screen.getByTestId('ci-forward-band-basis')
    expect(b).toHaveTextContent(/CONDITIONAL on/)
    expect(b).toHaveTextContent(/nothing wider was recorded/)
    expect(screen.getByTestId('ci-forward-band-area')).toBeInTheDocument()
    expect(screen.queryByTestId('ci-forward-envelope-area')).not.toBeInTheDocument()
    expect(screen.queryByTestId('ci-forward-env-low-2030')).not.toBeInTheDocument()
  })

  it('draws the envelope outside the band where one was recorded, and names the bounds at its edges', async () => {
    route({ 'cost-indices': { body: ENVELOPE } })
    draw()
    await waitFor(() => expect(screen.getByTestId('ci-forward-envelope-area')).toBeInTheDocument())
    expect(screen.getByTestId('ci-forward-band-area')).toBeInTheDocument()
    const b = screen.getByTestId('ci-forward-band-basis')
    expect(b).toHaveTextContent(/PARAMETER_ENVELOPE/)
    expect(b).toHaveTextContent(/kappa, mu_L, rho/)
    expect(b).toHaveTextContent(/set by the bounds and not by the series/)
    expect(screen.getByTestId('ci-forward-env-low-2030')).toBeInTheDocument()
  })

  it('rings a DERIVED level, which is history and prices nothing on its own', async () => {
    route({ 'cost-indices': { body: CURVE } })
    draw()
    await waitFor(() => expect(screen.getByTestId('ci-forward-svg')).toBeInTheDocument())
    expect(screen.getAllByTestId('ci-forward-derived-point')).toHaveLength(1)
  })

  it('says so when no calibration is on record but rows price runs anyway', async () => {
    route({ 'cost-indices': { body: { ...CURVE, calibrations: [] } } })
    draw()
    await waitFor(() => expect(screen.getByTestId('ci-forward-none')).toBeInTheDocument())
    expect(screen.getByTestId('ci-forward-none')).toHaveTextContent(/IN FORCE/)
    expect(screen.getByTestId('ci-forward-none')).toHaveTextContent(/price runs today/)
    expect(screen.queryByTestId('ci-forward-svg')).not.toBeInTheDocument()
  })

  it('says every year still needs a row when nothing is in force', async () => {
    route({ 'cost-indices': { body: { ...CURVE, forward_in_force: { rows: [], periods: [] } } } })
    draw()
    await waitFor(() => expect(screen.getByTestId('ci-forward-reading')).toBeInTheDocument())
    expect(screen.getByTestId('ci-forward-reading')).toHaveTextContent(/still needs one/)
    expect(screen.queryByTestId('ci-forward-in-force-line')).not.toBeInTheDocument()
    expect(screen.getByTestId('ci-forward-diff-2030')).toHaveTextContent('nothing in force')
    expect(screen.getByTestId('ci-forward-in-force-state')).toHaveTextContent('nothing in force')
  })

  it('is not drawn for a non-annual index, and says why', async () => {
    route({ 'cost-indices': { body: { ...CURVE, selected: 'EU_PPI_C28' } } })
    draw()
    await waitFor(() => expect(screen.getByTestId('ci-forward-nonannual')).toBeInTheDocument())
    expect(screen.getByTestId('ci-forward-nonannual')).toHaveTextContent(/refuses to guess/)
    expect(screen.queryByTestId('ci-forward-svg')).not.toBeInTheDocument()
  })
})

// ── the registry is grouped by what each series is FOR (JML, 9 December 2026) ──
// Eleven recorded indices in one flat list read as eleven alternatives, and only one of them
// prices anything. That reading is what the estimation-window conflict grew out of.

describe('CostIndexConsolePage · index registry families', () => {
  it('groups the indices and gives each group its reason', async () => {
    route({ 'cost-indices': { body: LIST } })
    draw()
    expect(await screen.findByTestId('ci-family-PRICED_HISTORY')).toBeInTheDocument()
    expect(screen.getByTestId('ci-family-COMPONENTS')).toBeInTheDocument()
    expect(screen.getByText('The priced history')).toBeInTheDocument()
    expect(screen.getByText(/One CEPCI history, with provenance published per span/)).toBeInTheDocument()
    expect(screen.getByText(/the published parts a European analogue/)).toBeInTheDocument()
  })

  it('says which index prices a run, and never leaves the column blank', async () => {
    route({ 'cost-indices': { body: LIST } })
    draw()
    // A blank here would read as "not checked", which is the one thing it must not say.
    expect(await screen.findByTestId('ci-prices-CEPCI')).toHaveTextContent('yes · GABILLON2F')
    expect(screen.getByTestId('ci-prices-EU_PPI_C28')).toHaveTextContent('no')
  })

  it('still lists every index when the server sends no families', async () => {
    // An older payload must not render an empty registry.
    route({ 'cost-indices': { body: { ...LIST, families: undefined } } })
    draw()
    expect(await screen.findByTestId('ci-row-CEPCI')).toBeInTheDocument()
    expect(screen.getByTestId('ci-row-EU_PPI_C28')).toBeInTheDocument()
  })
})
