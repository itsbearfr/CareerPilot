import { defineConfig } from '@playwright/test'
export default defineConfig({
  testDir: './tests/e2e',
  outputDir: '../private/phase3-final/test-results',
  workers: 1,
  timeout: 60000,
  expect: { timeout: 12000 },
  reporter: 'list',
  use: {
    baseURL: 'http://127.0.0.1:4183/v2/',
    serviceWorkers: 'block',
    trace: 'off',
    reducedMotion: 'reduce',
  },
  webServer: {
    command: 'npm run preview -- --port 4183',
    url: 'http://127.0.0.1:4183/v2/',
    reuseExistingServer: false,
    timeout: 90000,
  },
})
