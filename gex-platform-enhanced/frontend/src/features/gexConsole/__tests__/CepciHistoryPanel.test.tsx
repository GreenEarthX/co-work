// The CEPCI published history on the Gabillon parameters screen (R5, 3 Dec 2026).
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { CepciHistoryPanel } from '../CepciHistoryPanel'

const BODY = {
  index: 'CEPCI', basis: '1957-59 = 100', publisher: 'Chemical Engineering (CEPCI), annual average',
  observations: 4, first_year: 2022, last_year: 2025, last_published_year: 2024,
  derived_years: [2025], source_file: 'data/reference/cepci_annual.csv', sha256: 'abcdef0123456789',
  rows: [
    { year: 2022, value: 816.0, kind: 'PUBLISHED', source: 'JML', note: '' },
    { year: 2023, value: 797.9, kind: 'PUBLISHED', source: 'JML', note: '' },
    { year: 2024, value: 800.3, kind: 'PUBLISHED', source: 'JML', note: 'openpytea ships 800.0' },
    { year: 2025, value: 813.1, kind: 'DERIVED', source: 'JML', note: 'publisher reported +1.6%' },
  ],
  notes: ['A DERIVED year is not injected into openpytea’s index.'],
  recorded: {
    readable: true, registered: true, state: 'proposed', observations: 4, years: [2022, 2025],
    derived_years: [2025], licence: 'not established', publisher: 'CEPCI', basis: '1957-59 = 100',
    rows: [
      { year: 2022, value: 816.0, kind: 'PUBLISHED', obs_id: 'o1' },
      { year: 2023, value: 797.9, kind: 'PUBLISHED', obs_id: 'o2' },
      { year: 2024, value: 800.3, kind: 'PUBLISHED', obs_id: 'o3' },
      { year: 2025, value: 813.1, kind: 'DERIVED', obs_id: 'o4' },
    ],
  },
  drift: { checked: true, agrees: true, in_file_only: [], recorded_only: [], value_differs: [], kind_differs: [] },
}

function answer(body: unknown, status = 200) {
  vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify(body), { status })))
}

beforeEach(() => localStorage.clear())
afterEach(() => vi.unstubAllGlobals())

describe('CEPCI published history', () => {
  it('states the window, the basis and the file sha256 it read', async () => {
    answer(BODY)
    render(<CepciHistoryPanel />)
    await screen.findByTestId('cepci-history')
    expect(screen.getByText('4 observations')).toBeInTheDocument()
    expect(screen.getByText('2022–2025')).toBeInTheDocument()
    expect(screen.getByText('basis 1957-59 = 100')).toBeInTheDocument()
    expect(screen.getByText('last published 2024')).toBeInTheDocument()
    expect(screen.getByText(/abcdef012345/)).toBeInTheDocument()
  })

  it('says a derived level is not a published one, and never shows a figure as published', async () => {
    answer(BODY)
    render(<CepciHistoryPanel />)
    const warn = await screen.findByTestId('cepci-derived-warning')
    expect(warn.textContent).toMatch(/2025/)
    expect(warn.textContent).toMatch(/DERIVED/)
    expect(warn.textContent).toMatch(/not published as a level|not published/)
    // the row itself carries its own label
    expect(screen.getByText('DERIVED')).toBeInTheDocument()
  })

  it('shows the year-on-year change computed from the rows, not a stated figure', async () => {
    answer(BODY)
    render(<CepciHistoryPanel />)
    await screen.findByTestId('cepci-history')
    expect(screen.getByText('-2.2%')).toBeInTheDocument()   // 797.9 / 816.0 - 1
    expect(screen.getByText('+1.6%')).toBeInTheDocument()   // 813.1 / 800.3 - 1
    expect(screen.getByText('—')).toBeInTheDocument()       // the first row has no predecessor
  })

  it('offers the file itself and reports a refusal instead of staying silent', async () => {
    vi.stubGlobal('fetch', vi.fn(async (url: string) =>
      String(url).endsWith('.csv')
        ? new Response(JSON.stringify({ detail: { message: 'GEX staff only.' } }), { status: 403 })
        : new Response(JSON.stringify(BODY), { status: 200 })))
    vi.stubGlobal('URL', { ...URL, createObjectURL: () => 'blob:x', revokeObjectURL: () => {} })
    render(<CepciHistoryPanel />)
    fireEvent.click(await screen.findByTestId('cepci-history-download'))
    await waitFor(() => expect(screen.getByText(/GEX staff only|403/)).toBeInTheDocument())
  })

  it('says what is RECORDED, since that is what prices a run — not only what the file holds', async () => {
    answer(BODY)
    render(<CepciHistoryPanel />)
    const rec = await screen.findByTestId('cepci-recorded')
    expect(rec.textContent).toMatch(/Recorded and pricing TEA runs/)
    expect(rec.textContent).toMatch(/4 observations 2022–2025/)
    expect(rec.textContent).toMatch(/proposed/)
    expect(rec.textContent).toMatch(/agree/)
    expect(screen.queryByTestId('cepci-drift')).toBeNull()
  })

  it('reports drift between the file and the record instead of picking one', async () => {
    answer({
      ...BODY,
      drift: {
        checked: true, agrees: false, in_file_only: [1963], recorded_only: [],
        value_differs: [{ year: 2024, file: 800.3, recorded: 800.0 }],
        kind_differs: [{ year: 2025, file: 'DERIVED', recorded: 'PUBLISHED' }],
      },
    })
    render(<CepciHistoryPanel />)
    const drift = await screen.findByTestId('cepci-drift')
    expect(drift.textContent).toMatch(/do NOT agree/)
    expect(drift.textContent).toMatch(/2024 file 800.3 vs recorded 800/)
    expect(drift.textContent).toMatch(/2025 file DERIVED vs recorded PUBLISHED/)
    expect(drift.textContent).toMatch(/in the file only: 1963/)
    expect(drift.textContent).toMatch(/Resolve it before approving/)
  })

  it('an unreadable record says the engine series is pricing instead', async () => {
    answer({ ...BODY, recorded: { readable: false, reason: 'no database' }, drift: { checked: false, reason: 'x' } })
    render(<CepciHistoryPanel />)
    const rec = await screen.findByTestId('cepci-recorded')
    expect(rec.textContent).toMatch(/could not be read: no database/)
    expect(rec.textContent).toMatch(/openpytea ships/)
  })

  it('a read failure says so and shows no history', async () => {
    answer({ detail: { message: 'GEX staff only.' } }, 403)
    render(<CepciHistoryPanel />)
    await screen.findByTestId('cepci-history-error')
    expect(screen.queryByTestId('cepci-history')).toBeNull()
  })
})

// JML's provenance decision, 8 Dec 2026: the drift reconciliation compares `source` too.
describe('provenance drift between the file and the record', () => {
  it('says the levels agree and their stated source does not, without calling it a value difference', async () => {
    answer({
      ...BODY,
      drift: {
        checked: true, agrees: false, in_file_only: [], recorded_only: [],
        value_differs: [], kind_differs: [],
        source_differs: [
          { year: 2022, file: 'Towering Skills', recorded: 'JML 2026-12-03' },
          { year: 2023, file: 'Towering Skills', recorded: 'JML 2026-12-03' },
        ],
        source_note: 'A level is corrected by a new observation citing the old one (revision_of).',
      },
    })
    render(<CepciHistoryPanel />)
    const d = await waitFor(() => screen.getByTestId('cepci-drift'))
    expect(d.textContent).toMatch(/levels agree but their stated source does not/i)
    expect(d.textContent).toMatch(/2 years/)
    expect(d.textContent).toContain('2022, 2023')
    expect(d.textContent).toMatch(/revision_of/)
    // The levels are the same, so nothing may read as a value or kind disagreement.
    expect(d.textContent).not.toMatch(/value: /)
    expect(d.textContent).not.toMatch(/level kind: /)
  })

  it('reports a value difference and a source difference as separate facts', async () => {
    answer({
      ...BODY,
      drift: {
        checked: true, agrees: false, in_file_only: [], recorded_only: [],
        value_differs: [{ year: 2024, file: 800.3, recorded: 800.0 }],
        kind_differs: [],
        source_differs: [{ year: 2022, file: 'Towering Skills', recorded: 'JML' }],
        source_note: 'A level is corrected by a new observation citing the old one (revision_of).',
      },
    })
    render(<CepciHistoryPanel />)
    const d = await waitFor(() => screen.getByTestId('cepci-drift'))
    expect(d.textContent).toContain('2024 file 800.3 vs recorded 800')
    expect(d.textContent).toMatch(/levels agree but their stated source does not/i)
  })

  it('says nothing about provenance when the file and the record agree', async () => {
    answer(BODY)
    render(<CepciHistoryPanel />)
    await waitFor(() => expect(screen.queryByTestId('cepci-drift')).toBeNull())
    expect(document.body.textContent).not.toMatch(/stated source does not/i)
  })
})
