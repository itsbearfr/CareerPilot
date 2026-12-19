import { test, expect } from '@playwright/test'
import type { Page } from '@playwright/test'

const screen = async (p: Page, name: string) => {
  if (await p.locator('.ribbon').count()) {
    await p.evaluate(
      () =>
        new Promise<void>((resolve) =>
          requestAnimationFrame(() => requestAnimationFrame(() => resolve())),
        ),
    )
    await expect(p.locator('.ribbon canvas:not([data-pending])')).toBeVisible()
  }
  expect(await p.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true)
  await p.screenshot({ path: '../private/phase3-final/demo/' + name + '.png', animations: 'disabled' })
}
test('Aurora production layouts and contextual actions', async ({ page: p }) => {
  p.on('pageerror', (e) => {
    throw e
  })
  await p.setViewportSize({ width: 1440, height: 900 })
  await p.goto('./')
  await expect(p.locator('.role-card')).toHaveCount(3)
  await screen(p, 'desktop-dark')
  await p.getByRole('button', { name: 'light theme' }).click()
  await screen(p, 'desktop-light')
  await p.getByRole('button', { name: 'dark theme' }).click()
  await p.getByRole('button', { name: 'Collapse sidebar' }).click()
  await screen(p, 'collapsed')
  await p.getByRole('button', { name: 'Expand sidebar' }).click()
  await p.getByRole('button', { name: 'Machine Learning Intern', exact: true }).click()
  await expect(p.getByRole('dialog')).toBeVisible()
  await screen(p, 'opportunity')
  await p.getByRole('dialog').getByRole('button', { name: 'Explain my fit' }).click()
  await expect(p.getByRole('log')).toContainText('Your sample profile')
  await screen(p, 'assistant')
  await p.keyboard.press('Escape')
  await p.getByRole('link', { name: 'Discover', exact: true }).click()
  await p.getByRole('searchbox').fill('Python')
  await expect(p.locator('.role-card')).toHaveCount(8)
  await screen(p, 'search')
  await p.getByRole('link', { name: 'Overview', exact: true }).click()
  await expect(p.locator('.role-card')).toHaveCount(3)
  for (const [width, height] of [
    [390, 844],
    [320, 700],
    [360, 800],
    [551, 740],
    [768, 1024],
    [1024, 768],
    [1280, 720],
  ] as const) {
    await p.setViewportSize({ width, height })
    await screen(p, 'dashboard-' + width)
  }
})
