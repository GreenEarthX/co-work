/**
 * D1 (JML, 29 Nov 2026): a screen never writes a currency itself; it shows the record's (lib/money).
 *
 * The screens of the India demo film are guarded: their code (comments stripped) may not contain "€" or "EUR".
 * The legacy fallback lives in lib/money.ts only. Other screens still label EUR for EUR records; they are listed
 * in demo/india_h2_meoh/AUDIT_V4.md §4 and join this list as they are converted.
 */
import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import { describe, expect, it } from 'vitest'
import { ccyOf, millions, perKg, amount } from '../money'

const SRC = join(__dirname, '..', '..')
export const GUARDED = [
  'features/finance/CalculationChain.tsx', 'features/finance/SubprojectsPanel.tsx', 'features/finance/CostWorkbook.tsx',
  'features/finance/TeaRunReport.tsx', 'features/finance/TeaReportSections.tsx', 'features/finance/TeaCharts.tsx',
  'features/finance/ReturnsPage.tsx', 'features/finance/returnsModel.ts', 'features/finance/ReturnsDetail.tsx',
  'features/finance/PublishedCases.tsx', 'features/finance/FinancingPanels.tsx', 'features/finance/CapitalStack.tsx',
  'features/finance/DebtCashflowWaterfall.tsx', 'features/trader/MarketDiscoveryPage.tsx',
  'features/listings/ListingWizard.tsx', 'features/trader/SupplyCandidates.tsx', 'features/trader/TraderDashboardPage.tsx',
  'features/trader/RFQManagementPage.tsx', 'features/matching/MatchingPage.tsx', 'features/contracts/ContractsPage.tsx',
  'lib/projectFigures.ts', 'features/deals/DealsPage.tsx',
  'features/finance/teaResults/TeaResultsPage.tsx', 'features/finance/teaResults/sections.tsx',
  'features/finance/teaResults/CommitteeReport.tsx', 'features/finance/teaResults/charts.tsx', 'features/finance/teaResults/api.ts',
  'features/greenmesh/AttributeChainPage.tsx', 'features/greenmesh/attributeChain.ts',
]

/** The code without its comments (block, line and JSX comments). */
export function code(text: string): string {
  return text.replace(/\{\/\*[\s\S]*?\*\/\}/g, '').replace(/\/\*[\s\S]*?\*\//g, '')
    .split('\n').map(l => l.replace(/(^|[^:"'`])\/\/.*$/, '$1')).join('\n')
}

describe('no screen of the film writes a currency itself', () => {
  it.each(GUARDED)('%s', file => {
    const lines = code(readFileSync(join(SRC, file), 'utf8')).split('\n')
    const hits = lines.map((l, i) => [i + 1, l] as const).filter(([, l]) => l.includes('€') || /\bEUR\b/.test(l))
    expect(hits.map(([n, l]) => `${file}:${n}: ${l.trim()}`)).toEqual([])
  })

  it('the stripper keeps code and drops comments', () => {
    expect(code("const a = 'x' // EUR here\n/* € */ b {/* EUR */}")).toBe("const a = 'x' \n b ")
    expect(code("const u = 'https://x'")).toBe("const u = 'https://x'")
  })
})

describe('money', () => {
  it('shows the record currency, and EUR only for a record that states none', () => {
    expect(ccyOf({ currency: 'usd' })).toBe('USD')
    expect(ccyOf(null, { currency: 'USD' })).toBe('USD')
    expect(ccyOf({})).toBe('EUR')
    expect(millions(21_818_181.82, 'USD')).toBe('USD 21.8M')
    expect(perKg(1.2, 'USD')).toBe('USD 1.20/kg')
    expect(amount(1200, 'USD', 't')).toBe('USD 1,200/t')
  })

  it('never shows a missing value as zero', () => {
    expect(millions(null, 'USD')).toBe('—')
    expect(perKg(undefined, 'USD')).toBe('—')
    expect(millions(null, 'USD', 1, 'unknown')).toBe('unknown')
  })
})
