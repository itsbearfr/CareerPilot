import type { Opportunity } from '@/types/demo'

// Demo roles are immutable. Reuse the same search text in the quick finder and full list.
const index = new WeakMap<Opportunity, string>()
export function matches(role: Opportunity, term: string) {
  if (!term) return true
  let text = index.get(role)
  if (!text) {
    text = [role.company, role.title, role.mode, role.location, ...role.skills].join(' ').toLowerCase()
    index.set(role, text)
  }
  return text.includes(term)
}
