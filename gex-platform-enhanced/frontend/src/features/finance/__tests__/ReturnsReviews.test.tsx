/**
 * A reader's review of a published returns version (India demo E4, 27 Nov 2026): a shared reader records
 * Conditions / Questions / Declined (no "approved" choice exists); a review resting on an older version
 * says so; the owner sees reviews but no form.
 */
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { ReturnsReviews } from '../ReturnsReviews'

const VERSIONS = [{ version_id: 'v1', case_name: 'Base case', version_number: 1 },
                  { version_id: 'v2', case_name: 'Base case', version_number: 2 }]
const REVIEW = { review_id: 'r1', version_id: 'v1', version_number: 1, reviewer_user_id: 'u_bank', decision: 'CONDITIONS',
  conditions: ['CAPEX reduced by a priced EPC offer'], note: null, reviewed_at: '2026-11-27T10:00:00+00:00',
  basis: { basis: 'SUPERSEDED', detail: 'A later version (v2) of this case exists; this review is about v1 and is not carried over.' } }
const LIST = { reviews: [REVIEW], meaning: 'GEX records no approval.',
  people: { u_bank: { name: 'TEST Banker', organisation: 'Macquarie (illustrative demo account) — Sydney',
    organisation_notice: 'Illustrative — not affiliated with or endorsed by Macquarie' } } }

function mount(isReader: boolean, fetchImpl: (url: string, init?: RequestInit) => Promise<Response>) {
  vi.stubGlobal('fetch', vi.fn(fetchImpl))
  render(<QueryClientProvider client={new QueryClient()}>
    <ReturnsReviews projectId="P" versions={VERSIONS} isReader={isReader} /></QueryClientProvider>)
}

afterEach(() => vi.unstubAllGlobals())

describe('ReturnsReviews', () => {
  it('shows a review on an older version as superseded, with the reviewer and its notice', async () => {
    mount(false, async () => new Response(JSON.stringify(LIST), { status: 200 }))
    expect(await screen.findByTestId('review-basis')).toHaveTextContent('superseded')
    expect(screen.getByText(/TEST Banker, Macquarie \(illustrative demo account\) — Sydney \(Illustrative — not affiliated/)).toBeInTheDocument()
    expect(screen.queryByTestId('review-form')).toBeNull()          // the owner records no review
  })

  it('a shared reader records conditions on the version it chose; no approval is offered', async () => {
    const calls: { url: string; body?: string }[] = []
    mount(true, async (url, init) => {
      calls.push({ url: String(url), body: init?.body as string | undefined })
      return new Response(JSON.stringify(init?.method === 'POST' ? { review_id: 'r2' } : { ...LIST, reviews: [] }), { status: 200 })
    })
    const form = await screen.findByTestId('review-form')
    const decisions = within(form).getByLabelText('Decision') as HTMLSelectElement
    expect([...decisions.options].map(o => o.value)).toEqual(['CONDITIONS', 'QUESTIONS', 'DECLINED'])
    fireEvent.change(within(form).getByLabelText('Version'), { target: { value: 'v2' } })
    fireEvent.change(within(form).getByLabelText('Items'), { target: { value: 'Offtake contracted\n\nCO2 supplier named' } })
    fireEvent.click(within(form).getByText('Record review'))
    await waitFor(() => expect(calls.some(c => c.url.endsWith('/versions/v2/reviews'))).toBe(true))
    const post = calls.find(c => c.url.endsWith('/versions/v2/reviews'))!
    expect(JSON.parse(post.body!)).toEqual({ decision: 'CONDITIONS', conditions: ['Offtake contracted', 'CO2 supplier named'], note: null })
  })
})

describe('ReturnsReviews, defensive', () => {
  it('a response without a reviews list shows a line, never crashes the panel', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify({ project_id: 'p' }), { status: 200 })))
    render(<QueryClientProvider client={new QueryClient()}><ReturnsReviews projectId="p" versions={[]} isReader={false} /></QueryClientProvider>)
    expect(await screen.findByText('Reviews could not be read.')).toBeInTheDocument()
  })
})
