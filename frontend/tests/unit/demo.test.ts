import { describe, expect, it } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import { demo } from '../../src/fixtures/catalog'
import { answer } from '../../src/features/assistant/respond'
import { useWorkspace } from '../../src/stores/workspace'

describe('isolated synthetic catalogue', () => {
  const data = demo()
  it('keeps the day, opportunity keys and event references coherent', () => {
    const ids = new Set(data.roles.map((r) => r.id))
    expect(ids.size).toBe(500)
    expect(data.roles.filter((r) => r.newMatch)).toHaveLength(12)
    expect(data.activities.every((e) => ids.has(e.jobId))).toBe(true)
    const due = data.roles.filter((r) => r.deadline === 'Today').map((r) => r.id)
    expect(
      data.activities.filter((a) => a.when === 'Today' && a.kind === 'Deadline').map((a) => a.jobId),
    ).toEqual(due)
  })
  it('keeps bookmarks and turns in the current app only', () => {
    setActivePinia(createPinia())
    const store = useWorkspace()
    const role = data.roles[0]!
    store.toggle(role)
    store.ask('show saved', data)
    expect(store.turns[0]?.roles).toContain(role.id)
    store.toggle(role)
    expect(store.saved).not.toContain(role.id)
    setActivePinia(createPinia())
    expect(useWorkspace().turns).toEqual([])
    expect(useWorkspace().saved).not.toContain(role.id)
  })
  it('returns remote examples and handles an empty selection', () => {
    const response = answer('remote', data, [])
    expect(response.roles).toHaveLength(3)
    expect(response.roles?.every((id) => data.roles.find((j) => j.id === id)?.mode === 'Remote')).toBe(
      true,
    )
    expect(answer('saved', data, []).text).toContain('no saved')
  })
  it('uses only fixture evidence and the selected role', () => {
    const role = data.roles[1]!
    const result = answer('explain my fit', data, [], role)
    expect(result.text).toContain('Python, FastAPI.')
    expect(result.context).toBe(role.id)
    expect(answer('draft an enquiry', data, [], role).draft).toContain('Vertex')
    expect(answer('next interview', data, []).text).toContain('10:30 AM')
    expect(answer('submit this application', data, []).draft).toBeUndefined()
  })
})
