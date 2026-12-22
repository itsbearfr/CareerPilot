import { it, expect, vi } from 'vitest'
import { createApp, h, nextTick } from 'vue'
import Tailor from '@/features/workbench/Tailor.vue'
vi.mock('vue-router', () => ({ useRoute: () => ({ query: {} }) }))
vi.mock('@tanstack/vue-query', () => ({ useQueryClient: () => ({}) }))
vi.mock('@/api/local', () => ({
  scope: 'unit',
  api: async () => [
    { id: 'doc', number: 1, role: '<img src="https://example.invalid">', revision: 2, preset: 'ai' },
  ],
}))
it('keeps the personal target local and displays saved titles as text', async () => {
  const node = document.createElement('div')
  const app = createApp({ render: () => h(Tailor) })
  app.mount(node)
  await vi.waitFor(() => expect(node.textContent).toContain('Open version 1'))
  await nextTick()
  expect(node.querySelector('img')).toBeNull()
  expect(node.querySelector('textarea')?.value).toBe('')
  expect(node.querySelectorAll('select option')).toHaveLength(4)
  app.unmount()
})
