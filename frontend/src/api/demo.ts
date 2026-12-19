import type { WorkspaceData } from '@/types/demo'

// No transport, session or mutation in the standalone preview.
export async function readDemo(): Promise<WorkspaceData> {
  const { demo } = await import('@/fixtures/catalog')
  return demo()
}
