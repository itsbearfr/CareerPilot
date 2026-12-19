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
    busy.value = true
    issue.value = ''
    try {
      const value = await api<T>(path, method, { version: store.versions.version, ...payload })
      if (write) await client.invalidateQueries({ queryKey: ['aurora'] })
      return value
    } catch (e) {
      issue.value =
        e instanceof WorkspaceError && e.status === 422
          ? 'Check the entered fields and supported options.'
          : message(e)
    } finally {
      busy.value = false
    }
  }
  return { run, busy, issue, store }
}
