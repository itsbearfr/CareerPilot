import { ref } from 'vue'
import { useQueryClient } from '@tanstack/vue-query'
import { useWorkspace } from '@/stores/workspace'
import { api, message, WorkspaceError } from '@/api/local'
export function useLocal() {
  const store = useWorkspace(),
    client = useQueryClient(),
    busy = ref(false),
    issue = ref('')
  async function run<T>(path: string, payload: object, method: 'PUT' | 'POST' = 'POST', write = true) {
    if (busy.value || !store.versions) return
    const version = store.versions.version
    busy.value = true
    issue.value = ''
    // A write advances the version used by Discover. Cancel the previous read
    // before dispatch and resume after the dashboard refresh, even on failure.
    if (write) store.searchPauses++
    try {
      if (write) await client.cancelQueries({ queryKey: ['local-search'] })
      const value = await api<T>(path, method, { version, ...payload })
      if (write) await client.invalidateQueries({ queryKey: ['aurora'] })
      return value
    } catch (e) {
      issue.value =
        e instanceof WorkspaceError && e.status === 422
          ? 'Check the entered fields and supported options.'
          : message(e)
    } finally {
      if (write) store.searchPauses--
      busy.value = false
    }
  }
  return { run, busy, issue, store }
}
