import { createApp, h } from 'vue'
import { expect, it } from 'vitest'
import OutreachUpdates from '@/features/workbench/OutreachUpdates.vue'
import type { LocalSnapshot } from '@/types/local'

function updates(tracking?: string) {
  const host = document.createElement('div')
  const local = {
    outreach: {
      enabled: true,
      roles: [
        {
          key: 'review-test',
          role: 'test',
          status: 'accepted',
          company: '<img src="https://image.invalid"/>',
          tracking,
        },
      ],
    },
  } as LocalSnapshot
  const app = createApp({ render: () => h(OutreachUpdates, { local }) })
  app.component('RouterLink', { template: '<a><slot/></a>' })
  app.mount(host)
  const copy = host.cloneNode(true) as HTMLElement
  app.unmount()
  return copy
}

it('keeps ordinary records out of the simulation panel', () => {
  expect(updates().querySelector('section')).toBeNull()
})
it('labels a stopped simulation and escapes employer text', () => {
  const host = updates('Follow-up stopped')
  expect(host.textContent).toContain('Disposable simulation')
  expect(host.textContent).toContain('Follow-up stopped')
  expect(host.querySelector('img')).toBeNull()
})
