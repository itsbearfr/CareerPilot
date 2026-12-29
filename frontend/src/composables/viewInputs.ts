import { watch, type Ref } from 'vue'
import { api, scope } from '@/api/local'

type Snapshot = { sequence: number; data: Record<string, string> }
const store: Snapshot = { sequence: 0, data: {} }
let path = ''
let timer: number | undefined
let dirty = false
// Only an opaque tab identifier is persisted in the browser. The server requires
// the current authenticated workspace stamp and expires the values after 30 min.
export async function restoreViews() {
  if (!scope) return
  try {
    const id = 'aurora:tab'
    const navigation = window.performance.getEntriesByType('navigation')[0] as
      PerformanceNavigationTiming | undefined
    const previous = navigation?.type === 'reload' && window.sessionStorage.getItem(id)
    const tab = previous || window.crypto.randomUUID()
    window.sessionStorage.setItem(id, tab)
    path = '/views/' + tab
    if (previous) {
      const result = await api<Snapshot | null>(path, 'GET', undefined, AbortSignal.timeout(3000))
      if (result) Object.assign(store, result)
    }
    window.addEventListener('pagehide', flush)
    window.addEventListener('aurora-expired', () => {
      window.clearTimeout(timer)
      path = ''
      store.data = {}
      dirty = false
    })
  } catch {
    // Disabled storage and unsupported hosts retain ordinary in-page behavior.
    path = ''
  }
}

function flush() {
  if (!path || !dirty || !scope) return
  dirty = false
  const body = JSON.stringify(store)
  void window
    .fetch('/api/v2/aurora' + path, {
      method: 'PUT',
      keepalive: true,
      mode: 'same-origin',
      credentials: 'same-origin',
      redirect: 'error',
      headers: { 'Content-Type': 'application/json', 'X-Workspace-Scope': scope },
      body,
    })
    .catch(() => {
      dirty = true
    })
}

export function keepView(panel: string, fields: Record<string, Ref>) {
  if (!path) return
  const raw = store.data[panel]
  if (raw) {
    try {
      const saved = JSON.parse(raw)
      for (const [key, field] of Object.entries(fields)) {
        const v = saved[key]
        if (v == null || typeof field.value !== typeof v || Array.isArray(v)) continue
        if (
          typeof v === 'number' &&
          (!Number.isSafeInteger(v) || Math.abs(v) > 10000 || (key === 'page' && v < 1))
        )
          continue
        if (
          typeof v === 'object' &&
          !Object.entries(v).every(
            ([k, x]) =>
              /^[a-z_]+$/.test(k) && (x === null || ['string', 'boolean', 'number'].includes(typeof x)),
          )
        )
          continue
        field.value = v
      }
    } catch {
      delete store.data[panel]
    }
  }
  watch(
    Object.values(fields),
    () => {
      const data = JSON.stringify(
        Object.fromEntries(Object.entries(fields).map(([key, field]) => [key, field.value])),
      )
      if (data.length > 8192) return
      store.data[panel] = data
      store.sequence = Math.max(store.sequence + 1, Date.now() * 1000)
      dirty = true
      window.clearTimeout(timer)
      timer = window.setTimeout(flush, 220)
    },
    { deep: true, flush: 'sync' },
  )
}
