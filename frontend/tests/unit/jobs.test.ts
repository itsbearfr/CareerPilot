import { it, expect, vi } from 'vitest'
import { createApp, h } from 'vue'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import JobPanel from '@/features/workbench/JobPanel.vue'
import { api } from '@/api/local'
vi.mock('@/api/local', () => ({ api: vi.fn(), message: () => 'Refresh failed.' }))
it('bounds polling even when the server repeats an identical status and never resumes from a read', async () => {
  vi.useFakeTimers()
  const mock = vi.mocked(api)
  const row = {
    queue: 'discovery',
    id: 'safe',
    status: 'working',
    progress: 20,
    cancellable: true,
    resumable: false,
    created: '2026-01-01T00:00:00Z',
  }
  mock.mockResolvedValue({ mode: 'local', broker: 'disabled', jobs: [row] })
  const node = document.createElement('div')
  const client = new QueryClient()
  const app = createApp({ render: () => h(JobPanel) })
  app.use(VueQueryPlugin, { queryClient: client })
  try {
    app.mount(node)
    await vi.advanceTimersByTimeAsync(80000)
    expect(mock).toHaveBeenCalledTimes(30)
    expect(node.textContent).toContain('Automatic checks paused')
    expect(mock.mock.calls.every((args) => args[1] === 'GET')).toBe(true)
    expect(node.textContent).not.toContain('Resume job')
  } finally {
    app.unmount()
    client.clear()
    vi.useRealTimers()
  }
})
