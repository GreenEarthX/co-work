// The "calculate interest during construction and fees" panel (21 Dec 2026).
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import { ConstructionFinancePanel, debtSources, storedInputs } from '../ConstructionFinancePanel'

const VERSION = {
  version_id: 'v1', currency: 'USD',
  funding_plan: { sources: [
    { name: 'ING', type: 'SENIOR_DEBT', amount_eur: 300e6, rate: 0.08, in_plan: true },
    { name: 'KfW', type: 'DFI_LOAN', amount_eur: 100e6, rate: 0.04, in_plan: true },
    { name: 'EU', type: 'GRANT', amount_eur: 20e6, in_plan: true },
    { name: 'Pipeline bank', type: 'SENIOR_DEBT', amount_eur: 9e8, rate: 0.5, in_plan: false }], uses: [] } }
const RESULT = { saved: false, inputs_sha256: 'abc123', currency: 'USD',
  totals: { idc: 26.4e6, upfront_fees: 7e6, commitment_fees: 1.5e6, financing_costs: 34.9e6, total_uses: 864e6, debt_drawn: 272e6 } }

function mount(call = vi.fn(async () => RESULT), version: any = VERSION) {
  const onSaved = vi.fn()
  render(<ConstructionFinancePanel projectId="p 1" version={version} call={call} onSaved={onSaved} />)
  return { call, onSaved }
}
const type = (label: string, value: string) => fireEvent.change(screen.getByLabelText(label), { target: { value } })
function fill() {
  type('Start year', '2027'); type('Quarters modelled', '24'); type('FID quarter', '9'); type('COD quarter', '21')
  type('Equity first (fraction)', '0.35')
}

const SAVED = { ...VERSION, funding_plan: { ...VERSION.funding_plan, uses: [
  { kind: 'DEVELOPMENT', amount_eur: 1, standing: 'STATED' },
  { kind: 'FINANCING_COSTS', component: 'IDC', amount_eur: 1, standing: 'CALCULATED', calculation: { inputs: {
    start_year: 2027, quarters: 24, fid_quarter: 9, cod_quarter: 21, equity_first_ratio: 0.35, construction_inflation: 0,
    tranches: [{ name: 'ING', upfront_fee: 0.02, commitment_fee: 0.01 }, { name: 'KfW', upfront_fee: 0, commitment_fee: 0.005 }] } } }] } }

describe('construction finance panel', () => {
  it('lists the in-plan debt sources only, one row each, with a fee input for each', () => {
    mount()
    expect(debtSources(VERSION).map(s => s.name)).toEqual(['ING', 'KfW'])
    expect(screen.getAllByTestId('cf-tranche')).toHaveLength(2)
    expect(screen.getByLabelText('ING upfront fee')).toBeTruthy()
    expect(screen.queryByText('Pipeline bank')).toBeNull()
    expect(screen.getByText('USD 300M')).toBeTruthy()                                   // the case's currency
  })

  it('says so, and offers nothing, when the plan has no debt source', () => {
    mount(vi.fn(), { ...VERSION, funding_plan: { sources: [VERSION.funding_plan.sources[2]], uses: [] } })
    expect(screen.getByTestId('cf-no-debt')).toBeTruthy()
    expect(screen.queryByText(/Preview/)).toBeNull()
  })

  it('previews without saving and shows what the engine calculated in the case currency', async () => {
    const { call, onSaved } = mount()
    fill(); type('ING upfront fee', '0.02'); type('ING commitment fee', '0.01')
    type('KfW upfront fee', '0.01'); type('KfW commitment fee', '0.005')
    fireEvent.click(screen.getByText(/Preview/))
    await waitFor(() => expect(screen.getByTestId('cf-result')).toBeTruthy())
    const [path, init] = call.mock.calls[0] as unknown as [string, RequestInit]
    expect(path).toBe('/api/v1/calculation-chain/p%201/financing/v1/construction-finance')
    const sent = JSON.parse(String(init.body))
    expect(sent.save).toBe(false)
    expect(sent).toMatchObject({ start_year: 2027, quarters: 24, fid_quarter: 9, cod_quarter: 21, equity_first_ratio: 0.35 })
    expect(sent.fees).toEqual({ ING: { upfront_fee: 0.02, commitment_fee: 0.01 }, KfW: { upfront_fee: 0.01, commitment_fee: 0.005 } })
    expect(screen.getByTestId('cf-result').textContent).toContain('Interest during construction: USD 26.4M')
    expect(screen.getByTestId('cf-result').textContent).toContain('Preview, not saved')
    expect(onSaved).not.toHaveBeenCalled()
  })

  it('shows the sponsor shortfall on its own line, part of equity, a zero included', async () => {
    for (const [value, text] of [[52e6, 'USD 52M'], [0, 'USD 0M']] as const) {
      mount(vi.fn(async () => ({ ...RESULT, totals: { ...RESULT.totals, total_equity: 90e6, sponsor_shortfall: value } })))
      fireEvent.click(screen.getByText(/Preview/))
      const line = await waitFor(() => screen.getByText(/of which sponsor shortfall/))
      expect(line.textContent).toContain(text)
      cleanup()
    }
  })

  it('never sends a fee or a timeline figure that was left blank (a blank is not zero)', async () => {
    const { call } = mount()
    type('ING upfront fee', '0.02')                                   // everything else blank
    fireEvent.click(screen.getByText(/Preview/))
    await waitFor(() => expect(call).toHaveBeenCalled())
    const sent = JSON.parse(String((call.mock.calls[0] as any)[1].body))
    expect(sent.fees).toEqual({ ING: { upfront_fee: 0.02 }, KfW: {} })
    for (const k of ['start_year', 'quarters', 'fid_quarter', 'cod_quarter', 'equity_first_ratio', 'construction_inflation'])
      expect(k in sent).toBe(false)
  })

  it('shows the server\'s refusal in words and no figures', async () => {
    mount(vi.fn(async () => { throw new Error("State KfW's upfront and commitment fee (0 only if it is 0).") }))
    fireEvent.click(screen.getByText(/Preview/))
    await waitFor(() => expect(screen.getByTestId('cf-error').textContent).toContain('KfW'))
    expect(screen.queryByTestId('cf-result')).toBeNull()
  })

  it('save sends save:true, then says the new draft must be promoted again', async () => {
    const { call, onSaved } = mount(vi.fn(async () => ({ ...RESULT, saved: true })))
    fireEvent.click(screen.getByText(/Calculate and save/))
    await waitFor(() => expect(onSaved).toHaveBeenCalled())
    expect(JSON.parse(String((call.mock.calls[0] as any)[1].body)).save).toBe(true)
    expect(String(onSaved.mock.calls[0][0])).toContain('Promote it again')
    expect(screen.getByTestId('cf-result').textContent).toContain('Saved')
  })

  it('computes nothing in the browser and writes no currency of its own', () => {
    const src = readFileSync(resolve(__dirname, '..', 'ConstructionFinancePanel.tsx'), 'utf8').replace(/\/\*[\s\S]*?\*\/|\/\/.*$/gm, '')
    expect(src).not.toMatch(/€|\bEUR\b/)
    expect(src).not.toMatch(/Math\.(pow|exp)|\*\*/)
  })

  it('fills the form from the inputs stored with the last calculation, a stated 0 fee included, and assumes nothing else', () => {
    mount(vi.fn(), SAVED)
    expect(storedInputs(SAVED).fid_quarter).toBe(9)
    expect((screen.getByLabelText('FID quarter') as HTMLInputElement).value).toBe('9')
    expect((screen.getByLabelText('Equity first (fraction)') as HTMLInputElement).value).toBe('0.35')
    expect((screen.getByLabelText('ING upfront fee') as HTMLInputElement).value).toBe('0.02')
    expect((screen.getByLabelText('KfW upfront fee') as HTMLInputElement).value).toBe('0')       // stated zero stays zero
    expect((screen.getByLabelText('Construction inflation (fraction, optional)') as HTMLInputElement).value).toBe('')
    expect(screen.getByText(/filled from the last calculation saved on this version/)).toBeTruthy()
  })

  it('fills nothing when no calculation is stored', () => {
    mount()
    expect(storedInputs(VERSION)).toBeNull()
    expect((screen.getByLabelText('FID quarter') as HTMLInputElement).value).toBe('')
    expect(screen.queryByText(/filled from the last calculation/)).toBeNull()
  })

  it('says what the interest is and how it differs from the returns engine\'s view', async () => {
    mount()
    fireEvent.click(screen.getByText(/Preview/))
    await waitFor(() => expect(screen.getByTestId('cf-result')).toBeTruthy())
    expect(screen.getByTestId('cf-result').textContent).toMatch(/capitalised.*funded by the plan's sources.*equity cash/s)
  })
})
