import { test, expect, type Page } from '@playwright/test'
import AxeBuilder from '@axe-core/playwright'

const job = {
  id: 'a'.repeat(64),
  title: 'Engineering Intern',
  company: 'Sample Studio',
  location: 'North',
  mode: 'Hybrid',
  summary: 'Example role',
  match: null,
  observedAt: null,
  skills: ['Python'],
}
function sample() {
  return {
    source: 'local',
    asOf: '2026-08-08T22:00:00Z',
    name: 'Sky Example',
    timezone: 'Asia/Kolkata',
    step: 'personal',
    complete: false,
    revision: 3,
    profileVersion: 5,
    version: 2,
    track: 'summer_2027',
    total: 1,
    roles: [job],
    saved: [] as string[],
    events: [
      {
        kind: 'interview',
        today: true,
        at: '2026-08-09T06:30:00Z',
        title: 'Engineering discussion',
        id: 'i',
      },
      { kind: 'deadline', today: false, at: '2026-08-10T06:30:00Z', title: 'Tomorrow only', id: 'd' },
    ],
    actions: [
      { kind: 'draft', id: 'a', title: 'Review a letter', company: 'Sample Studio' },
      { kind: 'approval', id: 'b', title: 'Pending package', company: 'Sample Studio' },
    ],
    applications: [
      {
        id: 'j',
        company: 'Sample Studio',
        title: 'Engineering Intern',
        status: 'needs_verification',
        at: '2026-08-07T02:00:00Z',
      },
    ],
    counts: {
      scheduled: 1,
      interviews: 1,
      deadlines: 0,
      assessments: 0,
      drafts: 1,
      approvals: 1,
      outstanding: 2,
    },
  }
}
async function local(page: Page) {
  const snapshot = sample()
  const traffic = { writes: 0, status: 200, failWrite: false, failSearch: false, loads: 0 }
  const unexpected: string[] = []
  await page.route('**/*', async (route) => {
    const r = route.request()
    const url = new URL(r.url())
    if (url.origin !== 'http://127.0.0.1:4183') {
      unexpected.push('external')
      return route.abort()
    }
    if (url.pathname === '/v2/') {
      const response = await route.fetch()
      const html = await response.text()
      return route.fulfill({
        response,
        body: html.replace('data-aurora="demo"', 'data-aurora="connected"'),
      })
    }
    if (url.pathname.startsWith('/v2/assets/') && !url.pathname.includes('/catalog-'))
      return route.continue()
    if (url.pathname === '/api/v2/aurora' && r.method() === 'GET') {
      traffic.loads++
      return route.fulfill({ status: traffic.status, json: traffic.status === 200 ? snapshot : {} })
    }
    if (url.pathname === '/api/v2/aurora/bookmark' && r.method() === 'PUT') {
      traffic.writes++
      const body = r.postDataJSON()
      if (traffic.failWrite) return route.fulfill({ status: 409, json: {} })
      expect(body).toEqual({
        version: snapshot.version,
        profileVersion: 5,
        key: job.id,
        saved: !snapshot.saved.length,
      })
      snapshot.saved = body.saved ? [job.id] : []
      return route.fulfill({ json: { version: ++snapshot.version, key: job.id, saved: body.saved } })
    }
    if (url.pathname === '/api/v2/aurora/search' && r.method() === 'POST') {
      const body = r.postDataJSON()
      expect(body.version).toBe(snapshot.version)
      if (traffic.failSearch) return route.fulfill({ status: 503, json: {} })
      const items =
        (body.scope === 'saved' && !snapshot.saved.length) || body.text === 'absent' ? [] : [job]
      return route.fulfill({ json: { total: items.length, page: 1, pages: 1, items } })
    }
    unexpected.push(url.pathname)
    await route.abort()
  })
  return { traffic, unexpected, snapshot }
}

test('connected shell uses the backend clock, supporting records and local ownership', async ({
  page,
}) => {
  const { unexpected, traffic } = await local(page)
  await page.goto('./')
  await expect(page.locator('.date')).toContainText('August 9, 2026')
  await expect(page.locator('h1')).toContainText('Sky')
  await expect(page.locator('.summary')).toContainText('1 interview')
  await expect(page.locator('.summary')).toContainText('0 deadlines')
  await expect(page.getByText('Engineering discussion')).toBeVisible()
  await expect(page.getByText('Tomorrow only')).toHaveCount(0)
  await expect(page.getByText('1 pending approval · 1 draft review')).toBeVisible()
  await expect(page.locator('.badge')).toHaveCount(0)
  await expect(page.locator('.role-card')).not.toContainText('Due')
  await expect(page.getByText('Demo data')).toHaveCount(0)
  expect((await new AxeBuilder({ page }).analyze()).violations.map((v) => v.id)).toEqual([])
  await page.getByRole('button', { name: 'light theme' }).click()
  expect((await new AxeBuilder({ page }).analyze()).violations.map((v) => v.id)).toEqual([])
  await page.locator('.save').click()
  await expect(page.getByText('Opportunity saved')).toBeVisible()
  await page.reload()
  await expect(page.locator('.save')).toHaveAttribute('aria-pressed', 'true')
  await page.getByRole('link', { name: 'Saved 1' }).click()
  await page.locator('.save').click()
  await expect(page.getByText('No saved roles yet')).toBeVisible()
  expect(traffic.writes).toBe(2)
  await page.getByRole('link', { name: 'Calendar', exact: true }).click()
  await expect(page.getByText('Tomorrow only')).toBeVisible()
  await page.getByRole('link', { name: 'Applications', exact: true }).click()
  await expect(page.locator('.app-card').getByText('needs verification', { exact: true })).toBeVisible()
  await expect(page.locator('.app-card')).toContainText('Held · Do not retry')
  await page.keyboard.press('Control+k')
  await page.getByRole('dialog').getByRole('searchbox').fill('absent')
  await expect(page.getByText('No matches')).toBeVisible()
  await page.getByText('Clear filters').click()
  await page.locator('.lookup').first().click()
  await expect(page.getByRole('dialog')).toContainText('Observation time unavailable')
  await page.keyboard.press('Escape')
  await page.getByRole('button', { name: 'AI Assistant', exact: true }).click()
  await expect(page.getByRole('dialog').getByRole('link')).toHaveAttribute('href', '/')
  expect(await page.evaluate(() => JSON.stringify([localStorage, sessionStorage]))).not.toMatch(
    /Sample Studio|Sky Example|absent|Engineering/,
  )
  expect(unexpected).toEqual([])
})
test('expired login, retry, absent profile and stale version never revert to samples or replay a write', async ({
  page,
}) => {
  const { traffic, snapshot, unexpected } = await local(page)
  traffic.status = 401
  await page.goto('./')
  await expect(page.getByRole('alert')).toContainText('session expired')
  traffic.status = 200
  Object.assign(snapshot, { name: null, profileVersion: null, revision: null })
  await page.getByRole('button', { name: 'Try again' }).click()
  await expect(page.locator('h1')).toHaveText('Good morning.')
  traffic.failWrite = true
  await page.locator('.save').click()
  await expect(page.getByRole('alert')).toContainText('workspace changed')
  await page.getByRole('button', { name: 'Try again' }).click()
  await expect(page.locator('.save')).toHaveAttribute('aria-pressed', 'false')
  expect(traffic.writes).toBe(1)
  expect(unexpected).toEqual([])
})
test('a failed local read can be retried without losing focusable search controls', async ({ page }) => {
  const { traffic, unexpected } = await local(page)
  await page.setViewportSize({ width: 360, height: 800 })
  await page.goto('./')
  traffic.failSearch = true
  await page.getByRole('button', { name: 'Quick search', exact: true }).last().click()
  const search = page.getByRole('dialog').getByRole('searchbox')
  await expect(search).toBeVisible()
  await expect(page.getByRole('alert')).toContainText('local search failed')
  traffic.failSearch = false
  await page.getByRole('button', { name: 'Try again' }).click()
  await expect(page.locator('.lookup')).toBeVisible()
  await search.fill('Engineering')
  await expect(page.locator('.lookup')).toBeVisible()
  await search.press('Enter')
  await expect(page.getByRole('dialog')).toContainText('Observation time unavailable')
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true)
  expect(traffic.writes).toBe(0)
  expect(unexpected).toEqual([])
})
test('narrow layout handles long local content and an empty catalogue', async ({ page }) => {
  const { snapshot, unexpected } = await local(page)
  snapshot.name = 'Sample'.repeat(12)
  snapshot.roles = []
  snapshot.total = 0
  await page.setViewportSize({ width: 320, height: 700 })
  await page.goto('./')
  await expect(page.getByText('No matching opportunities')).toBeVisible()
  await page.getByText('Review actions').click()
  await expect(page.getByRole('dialog')).toContainText('2 open')
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true)
  expect(unexpected).toEqual([])
})

test('expiry in another view clears a private assistant transcript without replay', async ({ page }) => {
  const { snapshot, unexpected, traffic } = await local(page)
  Object.assign(snapshot, { localAssistant: true, planningStopped: true })
  let expired = false
  await page.route('**/api/v2/aurora/assistant', (r) => {
    if (r.request().method() !== 'GET') {
      traffic.writes++
      expired = true
      return r.fulfill({ status: 401, json: {} })
    }
    const thread = 't'.repeat(24)
    return r.fulfill({
      json: {
        titles: { [thread]: 'Review' },
        turns: [
          {
            thread,
            local: true,
            question: 'Private example',
            text: '**Local** <img src=bad>',
            kind: 'Information',
            rows: [],
            context: null,
          },
        ],
      },
    })
  })
  await page.goto('./')
  await expect(page.getByRole('button', { name: 'Ask assistant', exact: true })).toBeVisible()
  await page.keyboard.press('Alt+j')
  const dialog = page.getByRole('dialog')
  await expect(dialog).toBeVisible()
  await dialog.getByRole('button', { name: 'Expand assistant' }).click()
  await dialog.getByRole('button', { name: 'Review', exact: true }).click()
  await expect(dialog.getByText('Private example')).toBeVisible()
  await expect(dialog.locator('img')).toHaveCount(0)
  await expect(dialog.locator('.line strong')).toHaveText('Local')
  expect((await new AxeBuilder({ page }).analyze()).violations.map((v) => v.id)).toEqual([])
  await dialog.getByLabel('Ask local assistant').fill('Private question')
  await page.keyboard.press('Enter')
  await expect(page.getByRole('alert')).toContainText('session expired')
  await expect(page.getByRole('dialog')).toHaveCount(0)
  expect(expired).toBe(true)
  expect(await page.locator('body').innerText()).not.toMatch(/Private|Sky|Engineering|Sample/)
  expect(await page.evaluate(() => JSON.stringify([localStorage, sessionStorage]))).not.toMatch(
    /Private|Sky|Engineering|Sample/,
  )
  await page.getByText('Try again').click()
  await expect(page.locator('h1')).toContainText('Sky')
  expect(traffic.writes).toBe(1)
  expect(unexpected).toEqual([])
})
test('keyboard opens a long role, returns focus and navigates the held record', async ({ page }) => {
  const { snapshot, unexpected } = await local(page)
  snapshot.roles = [{ ...job, company: 'Studio'.repeat(28), summary: 'Example '.repeat(700) }]
  await page.setViewportSize({ width: 320, height: 700 })
  await page.goto('./')
  const title = page.locator('.role-card h3 button')
  await title.focus()
  await page.keyboard.press('Enter')
  await expect(page.getByRole('dialog')).toContainText('Example')
  expect(await page.getByRole('dialog').evaluate((d) => d.scrollWidth <= d.clientWidth + 1)).toBe(true)
  await page.keyboard.press('Escape')
  await expect(title).toBeFocused()
  await page.getByRole('button', { name: 'Open navigation' }).focus()
  await page.keyboard.press('Enter')
  await page.getByRole('dialog').getByRole('link', { name: 'Applications' }).focus()
  await page.keyboard.press('Enter')
  await page.locator('.app-card').focus()
  await page.keyboard.press('Enter')
  await expect(page.getByRole('dialog')).toContainText('reconciliation')
  await expect(page.getByRole('dialog').locator('form')).toHaveCount(0)
  await page.keyboard.press('Escape')
  await page.goBack()
  await expect(title).toBeVisible()
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true)
  expect(unexpected).toEqual([])
})

test('asking from Discover refreshes search only after its new version arrives', async ({ page }) => {
  const { snapshot, unexpected } = await local(page)
  Object.assign(snapshot, { localAssistant: true })
  let thread = ''
  await page.route('**/api/v2/aurora/assistant', (r) => {
    if (r.request().method() === 'GET') {
      const turns = thread
        ? [
            {
              thread,
              local: true,
              question: 'Draft enquiry',
              text: 'Review enquiry',
              kind: 'Draft',
              context: null,
              rows: [],
            },
          ]
        : []
      return r.fulfill({ json: { turns, titles: {} } })
    }
    const body = r.request().postDataJSON()
    expect(body.context.key).toBe(job.id)
    expect(body.version).toBe(snapshot.version)
    thread = body.thread
    return r.fulfill({ json: { version: ++snapshot.version, external_action: false } })
  })
  await page.goto('./#/discover')
  await page.locator('.role-card h3 button').first().click()
  await page.getByText('Ask about this opportunity').click()
  await page.getByRole('button', { name: 'Draft enquiry' }).click()
  await expect(page.getByText('Review enquiry')).toBeVisible()
  await page.keyboard.press('Escape')
  await expect(page.locator('.role-card')).toHaveCount(1)
  expect(unexpected).toEqual([])
})
