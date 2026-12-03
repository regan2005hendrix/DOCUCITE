export const TYPE_GROUPS = [
  { id: 'pdf', label: 'PDF', extensions: ['pdf'] },
  { id: 'excel', label: 'Excel', extensions: ['xlsx', 'xls'] },
  { id: 'csv', label: 'CSV', extensions: ['csv'] },
  { id: 'docx', label: 'Word', extensions: ['docx'] },
  { id: 'txt', label: 'TXT', extensions: ['txt'] },
  { id: 'md', label: 'Markdown', extensions: ['md'] },
]

export function makeId() {
  if (typeof globalThis.crypto?.randomUUID === 'function') {
    return globalThis.crypto.randomUUID()
  }
  return `chat-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`
}

export function createChat({ documentIds = [], fileTypes = [] } = {}) {
  return {
    id: makeId(),
    title: 'New chat',
    messages: [],
    documentIds: [...documentIds],
    fileTypes: [...fileTypes],
  }
}

export function clearChatHistory(chats, activeChatId) {
  return chats.map((chat) =>
    chat.id === activeChatId ? { ...chat, title: 'New chat', messages: [] } : chat
  )
}

export function removeChat(chats, activeChatId, targetChatId) {
  const remaining = chats.filter((chat) => chat.id !== targetChatId)
  if (remaining.length === 0) {
    const fresh = createChat()
    return { chats: [fresh], activeChatId: fresh.id }
  }
  const nextActive = activeChatId === targetChatId ? remaining[0].id : activeChatId
  return { chats: remaining, activeChatId: nextActive }
}

export function resolveScopeDocs(documents, chat) {
  if (!chat) return { isFiltered: false, docs: documents, label: `All documents (${documents.length})` }
  const idSet = new Set(chat.documentIds || [])
  const typeSet = new Set((chat.fileTypes || []).map((t) => t.toLowerCase()))
  const isFiltered = idSet.size > 0 || typeSet.size > 0
  if (!isFiltered) {
    return {
      isFiltered: false,
      docs: documents,
      label: `All documents (${documents.length})`,
    }
  }
  const docs = documents.filter(
    (doc) => idSet.has(doc.id) || typeSet.has(String(doc.file_type || '').toLowerCase())
  )
  return {
    isFiltered: true,
    docs,
    label: `${docs.length} of ${documents.length} selected`,
  }
}

export function toggleTypeGroup(fileTypes, group) {
  const current = new Set(fileTypes || [])
  const allSelected = group.extensions.every((ext) => current.has(ext))
  if (allSelected) {
    group.extensions.forEach((ext) => current.delete(ext))
  } else {
    group.extensions.forEach((ext) => current.add(ext))
  }
  return [...current]
}

export function groupCitations(citations = []) {
  const groups = []
  const byKey = new Map()
  for (const c of citations) {
    const isTabular = c.row_number != null || (Array.isArray(c.fields) && c.fields.length > 0)
    const key = c.group_key || (c.customer_label ? `cust:${c.customer_label}` : `doc:${c.file_name}`)
    let group = byKey.get(key)
    if (!group) {
      group = {
        groupKey: key,
        heading: c.customer_label || c.file_name,
        fileName: c.file_name,
        sheetName: c.sheet_name || null,
        isTabular,
        items: [],
      }
      byKey.set(key, group)
      groups.push(group)
    }
    group.items.push(c)
  }
  return groups
}
