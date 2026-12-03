// Helper (no screen): how a TEA run's capital lines are shown (JML, 24 Nov 2026).
/**
 * One fact per column:
 *   Line       what the line is, in words ("PEM Electrolyser Stack — 120 MW"), from the cost basis
 *   Qty        the quantity, once, as a number
 *   Source     what kind of price it is and its reference: "Catalogue PEM_ELEC_120MW (Plug Power)",
 *              "Vendor quote: …", "Aggregate, class 4: …". The kind varies line by line; it is
 *              what a lender's engineer checks first.
 * The cost basis version is the same for every line of a run, so it is stated ONCE above the
 * table, never on each row. Stored runs are not rewritten: the stored line name and source are
 * read, and the cost basis version the run priced supplies the words. The exported workbook
 * follows the same rule (backend core/tea_report_workbook.py, capital_line).
 */

/* eslint-disable @typescript-eslint/no-explicit-any */
export interface CapitalLine { code: string; name: string; qty: number | null; kind: string; source: string }

const KIND_WORD: Record<string, string> = { catalogue: 'CATALOGUE', quote: 'QUOTE', aggregate: 'AGGREGATE' }

/** "PEM_ELEC_120MW x1" -> { code: "PEM_ELEC_120MW", qty: 1 } */
export function parseLineName(name: string): { code: string; qty: number | null } {
  const m = /^(.*?)\s+x(\d+(?:\.\d+)?)$/.exec(String(name ?? '').trim())
  return m ? { code: m[1], qty: Number(m[2]) } : { code: String(name ?? ''), qty: null }
}

/** The stored source without its "cost basis vN: " prefix, split into kind and the rest. */
function parseStoredSource(src: string | undefined): { kind: string | null; rest: string } {
  const s = String(src ?? '').replace(/^cost basis v\d+:\s*/, '')
  const m = /^(catalogue|quote|aggregate)\s+(.*)$/i.exec(s)
  return m ? { kind: KIND_WORD[m[1].toLowerCase()], rest: m[2] } : { kind: null, rest: s }
}

export function capitalLine(equipmentName: string, quote: any, cbLines: any[] = []): CapitalLine {
  const { code, qty } = parseLineName(equipmentName)
  const cb = cbLines.find((l: any) => l.equipment_id === code)
  const stored = parseStoredSource(quote?.source)
  if (!cb && !stored.kind) {
    // a source this helper does not recognise is shown exactly as stored, never re-labelled
    return { code, name: code, qty, kind: 'STATED', source: String(quote?.source ?? '') }
  }
  const kind = String(cb?.kind ?? stored.kind ?? 'CATALOGUE').toUpperCase()
  // an own line's stored source is "<kind> <id>, <the owner's source>"
  const ownSource = cb?.source ?? (stored.rest.includes(', ') ? stored.rest.slice(stored.rest.indexOf(', ') + 2) : null)
  const source = kind === 'CATALOGUE'
    ? `Catalogue ${code}${cb?.oem ? ` (${cb.oem})` : ''}`
    : kind === 'QUOTE'
      ? `Vendor quote: ${ownSource ?? code}`
      : `Aggregate${cb?.estimate_class ? `, class ${cb.estimate_class}` : ''}: ${ownSource ?? code}`
  return { code, name: cb?.name ?? code, qty: cb?.quantity ?? qty, kind, source }
}

/** "CEPCI 2026 (Gabillon forward, row 317b…)" -> "CEPCI 2026 (Gabillon forward, approved)" + the row id. */
export function cepciLabel(basis: string | undefined): { text: string; rowId: string | null } {
  const s = String(basis ?? '')
  const m = /,\s*row\s+([0-9a-f-]{8,})\)/i.exec(s)
  return m ? { text: s.replace(m[0], ', approved)'), rowId: m[1] } : { text: s, rowId: null }
}
