import { createApp, h, nextTick, type Component } from 'vue'
import { createPinia } from 'pinia'
import { afterEach, expect, it, vi } from 'vitest'
import CommandBar from '@/features/assistant/CommandBar.vue'
import QueryState from '@/components/ui/QueryState.vue'
import ThemeSwitcher from '@/components/ThemeSwitcher.vue'
import OpportunityCard from '@/features/opportunities/OpportunityCard.vue'
import { demo } from '@/fixtures/catalog'

let unmount: () => void
function mount(component: Component, props: Record<string, unknown> = {}) {
  const app = createApp({ render: () => h(component, props) })
  const host = document.createElement('section')
  document.body.appendChild(host)
  app.use(createPinia()).mount(host)
  unmount = () => {
    app.unmount()
    host.remove()
  }
  return host
}
afterEach(() => unmount())
it('submits trimmed input once and prevents an empty submission', async () => {
  const onAsk = vi.fn()
  const bar = mount(CommandBar, { onAsk })
  const form = bar.querySelector('form')!
  const input = bar.querySelector('input')!
  form.dispatchEvent(new Event('submit'))
  expect(onAsk).not.toHaveBeenCalled()
  input.value = '  Next interview  '
  input.dispatchEvent(new Event('input'))
  form.dispatchEvent(new Event('submit'))
  await nextTick()
  expect(onAsk).toHaveBeenCalledExactlyOnceWith('Next interview')
  expect(input.value).toBe('')
})
it('announces loading without inventing results', () => {
  const root = mount(QueryState, { failed: false })
  expect(root.querySelector('[role=status]')?.textContent).toContain('Loading')
  expect(root.querySelector('.role-card')).toBeNull()
})
it('offers a real retry on catalogue failure', () => {
  const onRetry = vi.fn()
  const root = mount(QueryState, { failed: true, onRetry })
  expect(root.querySelector('[role=alert]')).not.toBeNull()
  root.querySelector('button')!.click()
  expect(onRetry).toHaveBeenCalledOnce()
})
it('marks the active display preference', async () => {
  const root = mount(ThemeSwitcher)
  root.querySelector<HTMLButtonElement>('[aria-label="system theme"]')!.click()
  await nextTick()
  expect(root.querySelector('[aria-pressed=true]')?.getAttribute('aria-label')).toBe('system theme')
  expect(document.documentElement.dataset.theme).toBe('system')
})
it('renders untrusted text literally and reflects save state', async () => {
  const role = { ...demo().roles[0]!, title: '<b>Example</b>' }
  const root = mount(OpportunityCard, { role })
  expect(root.querySelector('b')).toBeNull()
  expect(root.querySelector('h3')?.textContent).toContain(role.title)
  const button = root.querySelector<HTMLButtonElement>('.save')!
  button.click()
  await nextTick()
  expect(button.getAttribute('aria-pressed')).toBe('true')
  button.click()
  await nextTick()
  expect(button.getAttribute('aria-pressed')).toBe('false')
})
