import { describe, expect, it } from 'vitest'
import { capitalLine, cepciLabel, parseLineName } from '../capitalLines'

const CB = [{ equipment_id: 'PEM_ELEC_120MW', name: 'PEM Electrolyser Stack — 120 MW', quantity: 1, oem: 'Plug Power' },
            { equipment_id: 'A01', kind: 'QUOTE', name: 'Methanol loop', quantity: 2, source: 'Vendor quote Q-17, 12 Mar 2025' },
            { equipment_id: 'AGG', kind: 'AGGREGATE', name: 'Balance of plant', quantity: 1, estimate_class: 4, source: 'FEED study' }]

describe('capital lines: one fact per column', () => {
  it('reads the quantity once, as a number, out of the stored line name', () => {
    expect(parseLineName('PEM_ELEC_120MW x1')).toEqual({ code: 'PEM_ELEC_120MW', qty: 1 })
    expect(parseLineName('A01 x2')).toEqual({ code: 'A01', qty: 2 })
  })

  it('names a catalogue line in words and keeps the cost basis version out of the source', () => {
    const l = capitalLine('PEM_ELEC_120MW x1', { source: 'cost basis v1: catalogue PEM_ELEC_120MW x1' }, CB)
    expect(l).toEqual({ code: 'PEM_ELEC_120MW', name: 'PEM Electrolyser Stack — 120 MW', qty: 1, kind: 'CATALOGUE',
                        source: 'Catalogue PEM_ELEC_120MW (Plug Power)' })
    expect(l.source).not.toMatch(/cost basis v\d/)
    expect(l.source).not.toMatch(/ x1$/)
  })

  it('says what kind of price each line is: vendor quote, aggregate with its class', () => {
    expect(capitalLine('A01 x2', { source: 'cost basis v3: quote A01, Vendor quote Q-17, 12 Mar 2025' }, CB).source)
      .toBe('Vendor quote: Vendor quote Q-17, 12 Mar 2025')
    expect(capitalLine('AGG x1', { source: 'cost basis v3: aggregate AGG, FEED study' }, CB).source)
      .toBe('Aggregate, class 4: FEED study')
  })

  it('without the cost basis still parses the stored source, and shows an unknown one as stored', () => {
    expect(capitalLine('A01 x2', { source: 'cost basis v3: quote A01, Q-17' }).source).toBe('Vendor quote: Q-17')
    const odd = capitalLine('Electrolyser', { source: 'Vendor quote Q-17' })
    expect(odd.kind).toBe('STATED')
    expect(odd.source).toBe('Vendor quote Q-17')
  })

  it('shows the CEPCI basis in words and keeps the row id for the hover', () => {
    const c = cepciLabel('CEPCI 2026 (Gabillon forward, row 317b8568-9a55-4700-b850-dbbcd004d481)')
    expect(c.text).toBe('CEPCI 2026 (Gabillon forward, approved)')
    expect(c.rowId).toBe('317b8568-9a55-4700-b850-dbbcd004d481')
    expect(cepciLabel('CEPCI 2024').text).toBe('CEPCI 2024')
  })
})
