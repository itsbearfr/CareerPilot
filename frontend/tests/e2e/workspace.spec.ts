import { test, expect, type Page } from '@playwright/test'
import AxeBuilder from '@axe-core/playwright'

async function dashboard(page: Page) {
  await page.goto('./')
  await expect(page.locator('.role-card')).toHaveCount(3)
}
function button(page: Page, name: string) {
  return page.getByRole('button', { name, exact: true })
}
async function fits(page: Page) {
  expect(
    await page.evaluate(() =>
      [document.documentElement, ...document.querySelectorAll('dialog[open],main')]
        .filter((el) => el.scrollWidth > el.clientWidth + 1)
        .map((el) => el.tagName),
    ),
  ).toEqual([])
}
test('keyboard entry, contextual draft and clearing the demo stay local', async ({ page }) => {
  const unexpected: string[] = []
  await page.route('**/*', (route) => {
    const request = route.request()
    if (
      !request.url().startsWith('http://127.0.0.1:4173/v2/') ||
      request.method() !== 'GET' ||
      ['fetch', 'xhr'].includes(request.resourceType())
    ) {
      unexpected.push(request.resourceType())
      return route.abort()
    }
    return route.continue()
  })
  await dashboard(page)
  await page.keyboard.press('Tab')
  await expect(page.getByText('Skip to content')).toBeFocused()
  await page.keyboard.press('Enter')
  await expect(page.getByRole('main')).toBeFocused()
  await page.keyboard.press('Control+k')
  const dialog = page.getByRole('dialog')
  await expect(dialog.getByRole('searchbox')).toBeFocused()
  await page.keyboard.type('Vertex')
  await page.keyboard.press('Enter')
  await expect(dialog).toContainText('Backend Engineering Intern')
  await dialog.getByRole('button', { name: 'Explain my fit' }).click()
  await expect(dialog.getByRole('log')).toContainText('at Vertex')
  await dialog.getByRole('button', { name: 'Draft an enquiry' }).click()
  await expect(dialog.locator('.draft')).toContainText('Draft preview · Unsent')
  await expect(dialog.locator('.draft')).toContainText('Hello Vertex team')
  await expect(dialog.getByRole('button', { name: 'Send', exact: true })).toHaveCount(0)
  await page.keyboard.press('Escape')
  await expect(dialog).toHaveCount(0)
  await page.keyboard.press('/')
  await expect(page.locator('#command')).toBeFocused()
  await page.keyboard.type('What is my next interview?')
  await page.keyboard.press('Enter')
  await expect(dialog.getByRole('log')).toContainText('10:30 AM')
  await expect(dialog.getByRole('log')).toContainText('Fieldwork')
  await dialog.getByText('Show remote internships').click()
  await expect(dialog.getByRole('log')).toContainText('three remote internships')
  await dialog.getByText('Show saved opportunities').click()
  await expect(dialog.getByRole('log')).toContainText('your saved demo opportunities')
  await page.keyboard.press('Escape')
  await button(page, 'Settings').click()
  await button(page, 'Clear demo conversation').click()
  await button(page, 'Clear messages').click()
  await expect(page.getByText('Demo conversation cleared')).toBeVisible()
  await button(page, 'AI Assistant').click()
  await expect(dialog.getByRole('log')).toContainText('How can I help?')
  // Vue Router writes its empty scroll-position map when establishing the root route.
  expect(await page.evaluate(() => ({ ...localStorage }))).toEqual({ 'aurora:theme': 'dark' })
  expect(await page.evaluate(() => ({ ...sessionStorage }))).toEqual({ 'vue-router:scroll': '{}' })
  expect(unexpected).toEqual([])
})

test('theme and rail survive reload while demo changes reset', async ({ page }) => {
  await dashboard(page)
  await button(page, 'Collapse sidebar').click()
  await page.getByRole('button', { name: 'light theme' }).click()
  await page.locator('.save').first().click()
  await expect(page.locator('.save').first()).toHaveAttribute('aria-pressed', 'true')
  await page.reload()
  await expect(button(page, 'Expand sidebar')).toBeVisible()
  await expect(page.getByRole('link', { name: 'Saved', exact: true })).toBeVisible()
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'light')
  await expect(page.locator('.save').first()).toHaveAttribute('aria-pressed', 'false')
  await button(page, 'Expand sidebar').click()
  await page.getByRole('button', { name: 'system theme' }).click()
  for (const colorScheme of ['dark', 'light'] as const) {
    await page.emulateMedia({ colorScheme })
    await expect(page.locator('html')).toHaveCSS(
      'background-color',
      colorScheme === 'dark' ? 'rgb(12, 13, 21)' : 'rgb(245, 246, 251)',
    )
  }
  await page.getByRole('button', { name: /Profile menu/ }).click()
  await expect(page.getByRole('dialog')).toContainText('Synthetic student profile')
  await page.keyboard.press('Escape')
  await expect(page.getByRole('button', { name: /Profile menu/ })).toBeFocused()
})

test('search, pagination, filters and bookmark empty states', async ({ page }) => {
  await dashboard(page)
  await page.locator('.save').first().click()
  await page.getByRole('link', { name: 'Saved 4', exact: true }).click()
  await expect(page.locator('.role-card')).toHaveCount(4)
  for (let n = 3; n >= 0; n--) {
    await page.locator('.save.saved').first().click()
    await expect(page.locator('.role-card')).toHaveCount(n)
  }
  await expect(page.getByText('No saved roles yet')).toBeVisible()
  await page.getByText('Explore internships').click()
  await expect(page.getByText('500 opportunities')).toBeVisible()
  await button(page, 'Next').click()
  await expect(page.locator('.pagination')).toContainText('2 / 63')
  await page.getByRole('searchbox').fill('Python')
  await expect(page.getByText('250 opportunities')).toBeVisible()
  await expect(page.locator('.pagination')).toContainText('1 / 32')
  await page.getByRole('combobox').selectOption('Remote')
  await expect(page.locator('.role-card')).toHaveCount(8)
  for (const card of await page.locator('.role-card').all()) {
    await expect(card).toContainText('Python')
    await expect(card).toContainText('Remote')
  }
  await page.getByRole('searchbox').fill('zz-no-match')
  await expect(page.getByText('No matches')).toBeVisible()
  await button(page, 'Clear filters').click()
  await expect(page.getByText('500 opportunities')).toBeVisible()
})

test('delayed catalogue, load error and recovery', async ({ page }) => {
  let release!: () => void
  const gate = new Promise<void>((resolve) => {
    release = resolve
  })
  const asset = '**/assets/catalog-*.js'
  await page.route(
    asset,
    async (route) => {
      await gate
      await route.abort('failed')
    },
    { times: 1 },
  )
  await page.goto('./', { waitUntil: 'commit' })
  try {
    await expect(page.locator('.skeleton')).toBeVisible()
  } finally {
    release()
  }
  await expect(page.getByRole('alert')).toContainText('Demo unavailable')
  await button(page, 'Try again').click()
  await expect(page.locator('.role-card')).toHaveCount(3)
})

test('touch drawer, planner and reduced motion', async ({ browser }) => {
  const page = await browser.newPage({
    baseURL: 'http://127.0.0.1:4173/v2/',
    viewport: { width: 320, height: 700 },
    hasTouch: true,
    isMobile: true,
    reducedMotion: 'reduce',
  })
  await dashboard(page)
  await button(page, 'Open navigation').tap()
  await expect(page.getByRole('dialog')).toBeVisible()
  await fits(page)
  await page.getByRole('link', { name: 'Calendar', exact: true }).tap()
  await expect(page.getByRole('dialog')).toHaveCount(0)
  await page.locator('.timeline button').first().tap()
  await expect(page.getByRole('dialog')).toContainText('Interview')
  await fits(page)
  await button(page, 'Close').tap()
  await button(page, 'Open navigation').tap()
  await page.getByRole('link', { name: 'Applications', exact: true }).tap()
  await expect(page.locator('.timeline button').first()).toBeVisible()
  await button(page, 'Open AI Assistant').tap()
  await page.getByRole('dialog').getByText('Draft an enquiry').tap()
  await expect(page.locator('.draft')).toContainText('Unsent')
  await fits(page)
  expect(
    await page.evaluate(() => document.getAnimations().filter((a) => a.playState === 'running').length),
  ).toBe(0)
  await page.close()
})

async function accessible(page: Page) {
  const { violations } = await new AxeBuilder({ page }).analyze()
  expect
    .soft(
      violations.map((v) => ({
        id: v.id,
        elements: v.nodes.map((node) => node.target),
        reason: v.nodes[0]?.failureSummary,
      })),
    )
    .toEqual([])
}
for (const width of [1440, 390]) {
  test('axe and layout at ' + width, async ({ page }) => {
    await page.setViewportSize({ width, height: 900 })
    await dashboard(page)
    await accessible(page)
    if (width === 390) {
      await button(page, 'Open navigation').click()
      await accessible(page)
    }
    await page.getByRole('button', { name: 'light theme' }).click()
    if (width === 390) await page.keyboard.press('Escape')
    await accessible(page)
    await button(page, 'Machine Learning Intern').click()
    await accessible(page)
    await page.getByRole('dialog').getByText('Explain my fit').click()
    await expect(page.getByRole('log')).toContainText('Your sample profile')
    await accessible(page)
    await page.keyboard.press('Escape')
    await page.getByText('View all').click()
    await expect(page.locator('.role-card')).toHaveCount(8)
    await accessible(page)
    await fits(page)
  })
}
