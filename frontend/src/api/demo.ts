import { useQuery } from '@tanstack/vue-query'
import type { Demo } from '@/types/demo'

// This adapter has no transport, session, mutation, or access to the live API.
export async function readDemo(): Promise<Demo> {
  const { demo } = await import('@/fixtures/catalog')
  return demo()
}
export function useDemo() {
  return useQuery({
    queryKey: ['aurora', 'synthetic'],
    queryFn: readDemo,
    staleTime: Infinity,
    retry: false,
  })
}
