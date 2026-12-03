export function normalizeCitations(text) {
  return String(text || '')
    .replace(/\[((?:S\d+\s*,\s*)+S\d+)\]/g, (_, group) =>
      group
        .split(',')
        .map((part) => `[S${Number(part.trim().slice(1))}]`)
        .join('')
    )
    .replace(/\[S0*(\d+)\]/g, '[S$1]')
}

export function splitCitationParts(text, citations = []) {
  const byKey = new Map(citations.map((c) => [c.key, c]))
  return normalizeCitations(text)
    .split(/(\[S\d+\])/g)
    .filter(Boolean)
    .map((part) => {
      const match = /^\[S(\d+)\]$/.exec(part)
      const citation = match ? byKey.get(`S${match[1]}`) || null : null
      return { part, citation }
    })
}
