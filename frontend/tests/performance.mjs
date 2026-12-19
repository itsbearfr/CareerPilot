// Production preview only. Each measured visit gets a new context and an empty HTTP cache.
import { chromium, expect } from '@playwright/test'
import { preview } from 'vite'
import { mkdir, readdir, readFile, writeFile } from 'node:fs/promises'
import { gzipSync } from 'node:zlib'
import { cpus, platform, arch } from 'node:os'

const base = 'http://127.0.0.1:4184/v2/'
const evidence = '../private/phase3-final/demo'
const assets = {}
for (const name of ['index.html', ...(await readdir('dist/assets')).map((n) => 'assets/' + n)]) {
  const data = await readFile('dist/' + name)
  assets[name] = { raw: data.length, gzip: gzipSync(data).length }
}

// Observe the first complete render and the first frame after the expected
// change. The second rAF is a paint proxy and includes frame scheduling.
function instrument() {
  const marks = (window.auroraMetrics = { cls: 0 })
  new PerformanceObserver((list) => {
    for (const entry of list.getEntries()) marks.lcpMs = entry.startTime
  }).observe({ type: 'largest-contentful-paint', buffered: true })
  new PerformanceObserver((list) => {
    for (const entry of list.getEntries()) if (!entry.hadRecentInput) marks.cls += entry.value
  }).observe({ type: 'layout-shift', buffered: true })
  function afterChange(metric, ready, start = 0) {
    function frame() {
      if (ready())
        requestAnimationFrame(() => {
          marks[metric] = performance.now() - start
        })
      else requestAnimationFrame(frame)
    }
    requestAnimationFrame(frame)
  }
  afterChange('completeMs', () => document.querySelector('.ribbon canvas:not(.invisible)'))
  afterChange('dashboardMs', () => document.querySelectorAll('.role-card').length === 3)
  document.addEventListener(
    'click',
    (e) => {
      if (e.target.closest('.save'))
        afterChange(
          'saveMs',
          () => document.querySelector('.save.saved') === document.querySelector('.save'),
          performance.now(),
        )
    },
    true,
  )
  document.addEventListener(
    'input',
    (e) => {
      if (e.target.type === 'search')
        afterChange(
          'searchMs',
          () =>
            document.querySelector('.pagination [role=status]')?.textContent === '250 opportunities' &&
            [...document.querySelectorAll('.role-card')].every((card) =>
              card.textContent.includes('Python'),
            ),
          performance.now(),
        )
    },
    true,
  )
}

async function run(browser, viewport) {
  const context = await browser.newContext({
    viewport,
    serviceWorkers: 'block',
    isMobile: viewport.width < 500,
    hasTouch: viewport.width < 500,
  })
  try {
    const page = await context.newPage()
    const requests = []
    page.on('request', (r) =>
      requests.push({ url: r.url(), method: r.method(), type: r.resourceType() }),
    )
    await page.addInitScript(instrument)
    await page.goto(base)
    await page.waitForFunction(
      () =>
        window.auroraMetrics.dashboardMs &&
        window.auroraMetrics.completeMs &&
        performance.getEntriesByName('first-contentful-paint').length,
    )
    await page.waitForFunction(() => window.auroraMetrics.lcpMs > 0)
    const metrics = await page.evaluate(() => {
      const scripts = performance.getEntriesByType('resource').filter((e) => e.name.endsWith('.js'))
      return {
        ...window.auroraMetrics,
        fcpMs: performance.getEntriesByName('first-contentful-paint')[0].startTime,
        cssTransferred: performance
          .getEntriesByType('resource')
          .filter((e) => e.name.endsWith('.css'))
          .reduce((n, e) => n + e.transferSize, 0),
        jsTransferred: scripts.reduce((n, e) => n + e.transferSize, 0),
        jsEncoded: scripts.reduce((n, e) => n + e.encodedBodySize, 0),
      }
    })
    metrics.initialRequests = requests.length
    expect(metrics.jsTransferred).toBeGreaterThan(0)
    const cdp = await context.newCDPSession(page)
    metrics.heapMiB = (await cdp.send('Runtime.getHeapUsage')).usedSize / 1024 ** 2
    await page.locator('.save').first().click()
    await page.waitForFunction(() => window.auroraMetrics.saveMs)
    await page.getByText('View all').click()
    await expect(page.getByText('500 opportunities')).toBeVisible()
    await page.getByRole('searchbox').fill('Python')
    await page.waitForFunction(() => window.auroraMetrics.searchMs)
    await expect(page.locator('.role-card')).toHaveCount(8)
    expect(
      requests.every(
        (r) =>
          r.url.startsWith(base) &&
          r.method === 'GET' &&
          ['document', 'stylesheet', 'script'].includes(r.type),
      ),
    ).toBe(true)
    return {
      ...metrics,
      ...(await page.evaluate(() => ({
        saveMs: window.auroraMetrics.saveMs,
        searchMs: window.auroraMetrics.searchMs,
      }))),
      throughSearchRequests: requests.length,
    }
  } finally {
    await context.close()
  }
}

const server = await preview({ preview: { port: 4184 } })
try {
  const browser = await chromium.launch()
  try {
    const results = {
      node: process.version,
      os: platform() + ' ' + arch(),
      cpu: cpus()[0].model,
      chromium: browser.version(),
      assets,
      visits: {},
    }
    for (const viewport of [
      { width: 1440, height: 900 },
      { width: 390, height: 844 },
    ]) {
      await run(browser, viewport)
      const samples = []
      for (let i = 0; i < 10; i++) samples.push(await run(browser, viewport))
      const stats = {}
      for (const key of Object.keys(samples[0])) {
        const values = samples.map((sample) => sample[key]).sort((a, b) => a - b)
        stats[key] = { median: (values[4] + values[5]) / 2, min: values[0], max: values[9] }
      }
      results.visits[viewport.width] = { viewport, stats, samples }
      console.log(viewport, stats)
    }
    await mkdir(evidence, { recursive: true })
    await writeFile(evidence + '/performance.json', JSON.stringify(results, null, 2) + '\n')
  } finally {
    await browser.close()
  }
} finally {
  await server.close()
}
