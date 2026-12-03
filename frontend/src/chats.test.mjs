import assert from 'node:assert/strict'
import test from 'node:test'
import {
  clearChatHistory,
  createChat,
  groupCitations,
  removeChat,
  resolveScopeDocs,
  toggleTypeGroup,
  TYPE_GROUPS,
} from './chats.js'

test('clearChatHistory clears only the active chat and keeps other chats intact', () => {
  const c1 = { ...createChat(), id: 'c1', title: 'First chat', messages: [{ role: 'user', text: 'Hi' }] }
  const c2 = { ...createChat({ documentIds: ['d1'], fileTypes: ['pdf'] }), id: 'c2', title: 'Second chat', messages: [{ role: 'user', text: 'Rohan?' }] }

  const updated = clearChatHistory([c1, c2], 'c2')

  assert.equal(updated[0].messages.length, 1)
  assert.equal(updated[0].title, 'First chat')
  assert.equal(updated[1].messages.length, 0)
  assert.equal(updated[1].title, 'New chat')
  assert.deepEqual(updated[1].documentIds, ['d1'])
  assert.deepEqual(updated[1].fileTypes, ['pdf'])
})

test('createChat starts isolated empty conversation and removeChat falls back cleanly', () => {
  const c1 = { ...createChat(), id: 'c1', messages: [{ role: 'user', text: 'Old' }] }
  const c2 = createChat()

  assert.equal(c2.messages.length, 0)
  assert.notEqual(c1.id, c2.id)

  const afterRemove = removeChat([c1], 'c1', 'c1')
  assert.equal(afterRemove.chats.length, 1)
  assert.equal(afterRemove.chats[0].messages.length, 0)
})

test('resolveScopeDocs combines multiple document selections and document types', () => {
  const docs = [
    { id: 'd1', file_name: 'a.pdf', file_type: 'pdf' },
    { id: 'd2', file_name: 'b.xlsx', file_type: 'xlsx' },
    { id: 'd3', file_name: 'c.txt', file_type: 'txt' },
  ]
  const excelGroup = TYPE_GROUPS.find((g) => g.id === 'excel')
  const types = toggleTypeGroup([], excelGroup)
  const chat = createChat({ documentIds: ['d1'], fileTypes: types })

  const scope = resolveScopeDocs(docs, chat)
  assert.equal(scope.isFiltered, true)
  assert.deepEqual(scope.docs.map((d) => d.id), ['d1', 'd2'])
})

test('groupCitations groups same-person records together and separates Jonathan (1) vs Jonathan (2)', () => {
  const citations = [
    { key: 'S1', file_name: 'Car.xlsx', sheet_name: 'Car Sales', row_number: 7, customer_label: 'Jonathan (1)', group_key: 'jonathan::1', fields: [{ label: 'Car Name', value: 'Thar' }] },
    { key: 'S2', file_name: 'Car.xlsx', sheet_name: 'Car Sales', row_number: 11, customer_label: 'Jonathan (1)', group_key: 'jonathan::1', fields: [{ label: 'Car Name', value: 'Nexon' }] },
    { key: 'S3', file_name: 'Car.xlsx', sheet_name: 'Car Sales', row_number: 19, customer_label: 'Jonathan (2)', group_key: 'jonathan::2', fields: [{ label: 'Car Name', value: 'Swift' }] },
  ]

  const groups = groupCitations(citations)
  assert.equal(groups.length, 2)
  assert.equal(groups[0].heading, 'Jonathan (1)')
  assert.deepEqual(groups[0].items.map((i) => i.row_number), [7, 11])
  assert.equal(groups[1].heading, 'Jonathan (2)')
  assert.deepEqual(groups[1].items.map((i) => i.row_number), [19])
})
