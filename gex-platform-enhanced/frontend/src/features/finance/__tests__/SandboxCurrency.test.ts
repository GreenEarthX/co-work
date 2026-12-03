/**
 * The returns sandbox's currency (D1; found recording the India film, 30 Nov 2026): a bank reading a USD case saw
 * its sandbox labelled "EUR M", because without the owner's seed the page fell back to EUR.
 */
import { describe, expect, it } from 'vitest'
import { ccyOf } from '@/lib/money'
import { sandboxCurrency } from '../returnsModel'

describe('sandboxCurrency', () => {
  it("is the owner's seed currency when there is a seed", () => {
    expect(ccyOf(sandboxCurrency({ currency: 'USD' }, [{ currency: 'INR' }]))).toBe('USD')
  })
  it('is the published case currency for a reader without the seed', () => {
    expect(ccyOf(sandboxCurrency(undefined, [{ currency: null }, { currency: 'USD' }]))).toBe('USD')
  })
  it('is EUR only when nothing states a currency', () => {
    expect(ccyOf(sandboxCurrency(undefined, []))).toBe('EUR')
    expect(ccyOf(sandboxCurrency(undefined, undefined))).toBe('EUR')
  })
})
