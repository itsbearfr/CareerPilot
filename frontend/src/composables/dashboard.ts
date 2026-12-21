import { computed, watch } from 'vue'
import { useQuery } from '@tanstack/vue-query'
import { connected, loadLocal, message, scope } from '@/api/local'
import { readDemo } from '@/api/demo'
import { useWorkspace } from '@/stores/workspace'

export function useDashboard() {
  const store = useWorkspace()
  const query = useQuery({
    queryKey: ['aurora', connected ? (scope ?? 'local') : 'synthetic'],
    queryFn: ({ signal }) => (connected ? loadLocal(signal) : readDemo()),
    staleTime: connected ? 30000 : Infinity,
    refetchInterval: connected ? 60000 : false,
    retry: false,
    gcTime: 0,
  })
  watch(
    query.data,
    (data) => {
      if (data?.local) store.sync(data.local)
    },
    { immediate: true, flush: 'sync' },
  )
  const issue = computed(
    () => store.problem || (query.isError.value && connected ? message(query.error.value) : ''),
  )
  const data = computed(() => (issue.value ? undefined : query.data.value))
  return { data, issue, isError: query.isError }
}
