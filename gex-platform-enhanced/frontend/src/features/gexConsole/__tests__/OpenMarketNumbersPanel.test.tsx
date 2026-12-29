/** Open market numbers: entry is a proposal, nothing is filled in, and the label is fixed. */
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { OpenMarketNumbersPanel, OPEN_MARKET_LABEL } from '../OpenMarketNumbersPanel'

const catalog = [
  { parameter_key: 'open_market_min_dscr', family: 'DIMENSIONLESS', units: ['-'], description: 'Open market: minimum debt service cover ratio' },
  { parameter_key: 'open_market_levelized_cost', family: 'COST_PER_MASS', units: ['EUR/kg', 'EUR/t', 'USD/t', 'USD/kg'], description: 'Open market: levelized cost of the product' },
  { parameter_key: 'market_spot_price', family: 'COST_PER_MASS', units: ['EUR/t'], description: 'Market spot' },
]

function stub(inForce: unknown[] = []) {
  const calls: { url: string; init?: RequestInit }[] = []
  vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
    calls.push({ url, init })
    const body = url.endsWith('/catalog') ? catalog : init?.method === 'POST' ? { ref_id: 'r1' } : inForce
    return { ok: true, status: init?.method === 'POST' ? 201 : 200, json: async () => body } as Response
  }))
  return calls
}
afterEach(() => vi.unstubAllGlobals())

describe('OpenMarketNumbersPanel', () => {
  it('offers only the open-market metrics, and the fixed label', async () => {
    stub()
    render(<OpenMarketNumbersPanel />)
    await waitFor(() => expect(screen.getByRole('option', { name: /minimum debt service/ })).toBeTruthy())
    expect(screen.queryByRole('option', { name: 'Market spot' })).toBeNull()
    expect(screen.getByTestId('open-market-numbers').textContent).toContain(OPEN_MARKET_LABEL)
    expect(screen.getByText(/No open market number is approved/)).toBeTruthy()
  })

  it('cannot be submitted until a figure, unit and source are given — nothing is prefilled', async () => {
    stub()
    render(<OpenMarketNumbersPanel />)
    await waitFor(() => screen.getByRole('option', { name: /minimum debt service/ }))
    const btn = screen.getByRole('button', { name: 'Propose this figure' }) as HTMLButtonElement
    expect(btn.disabled).toBe(true)
    expect((screen.getByLabelText('Typical') as HTMLInputElement).value).toBe('')
  })

  it('posts a proposal with the currency taken from the unit, and says a second person approves', async () => {
    const calls = stub()
    render(<OpenMarketNumbersPanel />)
    await waitFor(() => screen.getByRole('option', { name: /levelized cost/ }))
    fireEvent.change(screen.getByLabelText('Metric'), { target: { value: 'open_market_levelized_cost' } })
    fireEvent.change(screen.getByLabelText('Typical'), { target: { value: '1.9' } })
    fireEvent.change(screen.getByLabelText('Source name'), { target: { value: 'A published study' } })
    const btn = screen.getByRole('button', { name: 'Propose this figure' }) as HTMLButtonElement
    expect(btn.disabled).toBe(true)                       // a money figure needs its price date
    fireEvent.change(screen.getByLabelText('Price date'), { target: { value: '2026-06-30' } })
    expect(btn.disabled).toBe(false)
    fireEvent.click(btn)
    await waitFor(() => expect(screen.getByRole('status').textContent).toContain('second GEX administrator'))
    const post = calls.find(c => c.init?.method === 'POST')!
    expect(post.url).toBe('/api/v1/reference/parameters')
    const body = JSON.parse(String(post.init!.body))
    expect(body).toMatchObject({ parameter_key: 'open_market_levelized_cost', value_base: 1.9, unit: 'EUR/kg', currency: 'EUR', source_class: 'public_source' })
  })

  it('lists only open-market rows that are in force, with source and approver', async () => {
    stub([
      { parameter_key: 'open_market_min_dscr', pathway: 'NH3', region: 'EU', value_low: 1.1, value_base: 1.48, value_high: 1.9, unit: '-', price_base_date: null, source_name: 'Study X', source_url: null, approved_by: 'u2' },
      { parameter_key: 'market_spot_price', pathway: 'H2', region: 'ANY', value_low: null, value_base: 5500, value_high: null, unit: 'EUR/t', price_base_date: '2026-01-01', source_name: 'Other', source_url: null, approved_by: 'u3' },
    ])
    render(<OpenMarketNumbersPanel />)
    await waitFor(() => screen.getByText('Study X'))
    expect(screen.queryByText('Other')).toBeNull()
    expect(screen.getByText('u2')).toBeTruthy()
  })
})
