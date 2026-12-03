import assert from 'node:assert/strict'
import test from 'node:test'
import { splitCitationParts } from './citations.js'

test('expands grouped [S1, S2] citations into clickable source parts', () => {
  const citations = [
    { key: 'S1', file_name: 'a.pdf', location_label: 'Page 1' },
    { key: 'S2', file_name: 'b.pdf', location_label: 'Page 2' },
  ]
  const parts = splitCitationParts('Revenue grew [S1, S2] and stayed steady [S02].', citations)
  const linked = parts.filter((p) => p.citation).map((p) => [p.part, p.citation.key])

  assert.deepEqual(linked, [
    ['[S1]', 'S1'],
    ['[S2]', 'S2'],
    ['[S2]', 'S2'],
  ])
})

test('leaves unknown citation keys unlinked', () => {
  const parts = splitCitationParts('Claim [S9].', [{ key: 'S1' }])
  assert.deepEqual(parts, [
    { part: 'Claim ', citation: null },
    { part: '[S9]', citation: null },
    { part: '.', citation: null },
  ])
})
