/**
 * /projects/new takes an optional map position (India demo E5, 27 Nov 2026): both coordinates or
 * neither. One alone is refused before anything is sent; a blank position is sent as nothing, never 0.
 */
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { afterEach, describe, expect, it, vi } from 'vitest'

const create = vi.fn(async (_body: Record<string, unknown>) => ({ id: 'proj_new' }))
vi.mock('@/api', () => ({ projectsAPI: { create: (b: Record<string, unknown>) => create(b) } }))
vi.mock('@/contexts/UserRoleContext', () => ({
  useUserRole: () => ({ role: { company_name: 'TEST Producer' }, sessionTier: 'authenticated' }),
}))

import { NewProjectPage } from '../NewProjectPage'

function renderPage() {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter><NewProjectPage /></MemoryRouter>
    </QueryClientProvider>,
  )
  fireEvent.change(screen.getByPlaceholderText('e.g. North Sea e-Methanol'), { target: { value: 'TEST plant' } })
}

afterEach(() => create.mockClear())

describe('NewProjectPage coordinates', () => {
  it('sends both coordinates when both are stated', async () => {
    renderPage()
    fireEvent.change(screen.getByPlaceholderText('e.g. 23.03'), { target: { value: '23.03' } })
    fireEvent.change(screen.getByPlaceholderText('e.g. 70.22'), { target: { value: '70.22' } })
    fireEvent.submit(screen.getByRole('button', { name: /create/i }).closest('form')!)
    await waitFor(() => expect(create).toHaveBeenCalledTimes(1))
    expect(create.mock.calls[0][0]).toMatchObject({ lat: 23.03, lng: 70.22 })
  })

  it('refuses one coordinate alone and sends nothing', async () => {
    renderPage()
    fireEvent.change(screen.getByPlaceholderText('e.g. 23.03'), { target: { value: '23.03' } })
    expect(await screen.findByRole('alert')).toHaveTextContent(/both latitude and longitude/)
    fireEvent.submit(screen.getByRole('button', { name: /create/i }).closest('form')!)
    expect(create).not.toHaveBeenCalled()
  })

  it('sends no position at all when none is stated', async () => {
    renderPage()
    fireEvent.submit(screen.getByRole('button', { name: /create/i }).closest('form')!)
    await waitFor(() => expect(create).toHaveBeenCalledTimes(1))
    expect(create.mock.calls[0][0]).not.toHaveProperty('lat')
    expect(create.mock.calls[0][0]).not.toHaveProperty('lng')
  })

  it('sends a blank CapEx as null, never 0 (a USD project states no EUR CapEx)', async () => {
    renderPage()
    fireEvent.submit(screen.getByRole('button', { name: /create/i }).closest('form')!)
    await waitFor(() => expect(create).toHaveBeenCalledTimes(1))
    expect(create.mock.calls[0][0].capex_eur).toBeNull()
  })
})

describe('NewProjectPage scale', () => {
  it('accepts a fractional capacity (a 0.73 t/day pilot plant), which the browser would otherwise refuse silently', () => {
    renderPage()
    const capacity = screen.getByText('Capacity').closest('label, div')!.querySelector('input')!
    fireEvent.change(capacity, { target: { value: '0.7343' } })
    expect(capacity.getAttribute('step')).toBe('any')
    expect(capacity.checkValidity()).toBe(true)
  })
})
