import { beforeEach, expect, it, vi } from 'vitest'
import { useLocal } from '@/features/workbench/useLocal'
import { api, WorkspaceError } from '@/api/local'

const { client, state } = vi.hoisted(() => ({
  client: { cancelQueries: vi.fn(), invalidateQueries: vi.fn() },
  state: { versions: { version: 7 }, searchPauses: 0 },
}))
vi.mock('@tanstack/vue-query', () => ({ useQueryClient: () => client }))
vi.mock('@/stores/workspace', () => ({ useWorkspace: () => state }))
vi.mock('@/api/local', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/api/local')>()),
  api: vi.fn(),
}))

beforeEach(() => {
  vi.resetAllMocks()
  state.versions.version = 7
  state.searchPauses = 0
})

it('cancels a superseded read before writing and never upgrades the version on a stale request', async () => {
  const editor = useLocal()
  client.cancelQueries.mockImplementation(async () => {
    state.versions.version++
  })
  vi.mocked(api).mockRejectedValueOnce(new WorkspaceError(409))
  await editor.run('/ranking/experiment', { action: 'label' })
  expect(client.cancelQueries).toHaveBeenCalledWith({ queryKey: ['local-search'] })
  expect(api).toHaveBeenCalledWith('/ranking/experiment', 'POST', { version: 7, action: 'label' })
  expect(editor.issue.value).toContain('Reload')
  expect(client.invalidateQueries).not.toHaveBeenCalled()
  expect(editor.busy.value).toBe(false)
  expect(state.searchPauses).toBe(0)
})

it('keeps searches paused until the last outstanding write settles, including refresh failure', async () => {
  let release!: () => void
  const wait = new Promise<void>((resolve) => {
    release = resolve
  })
  client.invalidateQueries.mockReturnValueOnce(wait).mockRejectedValueOnce(new Error('offline'))
  const first = useLocal(),
    second = useLocal()
  const result = first.run('/one', {})
  await vi.waitFor(() => expect(client.invalidateQueries).toHaveBeenCalledOnce())
  expect(state.searchPauses).toBe(1)
  const other = second.run('/two', {})
  expect(state.searchPauses).toBe(2)
  await other
  expect(second.issue.value).toBeTruthy()
  expect(state.searchPauses).toBe(1)
  release()
  await result
  expect(state.searchPauses).toBe(0)
})

it('leaves read-only previews and denied starts independent of search cancellation', async () => {
  const { run } = useLocal()
  await run('/read', {}, 'POST', false)
  client.cancelQueries.mockRejectedValueOnce(new Error('cancel failed'))
  await run('/write', {})
  expect(api).toHaveBeenCalledTimes(1)
  expect(client.cancelQueries).toHaveBeenCalledTimes(1)
  expect(state.searchPauses).toBe(0)
})
