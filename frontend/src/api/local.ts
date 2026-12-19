import type { WorkspaceData, Opportunity } from '@/types/demo'
import type { LocalSnapshot, Results, RoleRecord, SnapshotVersion } from '@/types/local'

// Only the authenticated server can select connected mode. Neither URLs nor
// browser storage are a source of mode, identity, access tokens or profile facts.
export const connected = document.documentElement.dataset.aurora === 'connected'

export class WorkspaceError extends Error {
  constructor(readonly status: number) {
    super(
      status === 401
        ? 'Your local session expired. Sign in again using the private launcher.'
        : status === 409
          ? 'The workspace changed. Reload to see the latest records.'
          : 'The local workspace could not be reached. Check the connection and try again.',
    )
  }
}

export async function api<T>(
  path: string,
  method: 'GET' | 'POST' | 'PUT',
  body?: object,
  signal?: AbortSignal,
): Promise<T> {
  const limits = AbortSignal.timeout(body instanceof File ? 60000 : 15000)
  const response = await fetch(path.startsWith('/api/') ? path : '/api/v2/aurora' + path, {
    method,
    mode: 'same-origin',
    credentials: 'same-origin',
    cache: 'no-store',
    redirect: 'error',
    signal: signal ? AbortSignal.any([limits, signal]) : limits,
    ...(body instanceof File
      ? {
          headers: {
            'Content-Type': 'application/octet-stream',
            'X-Document-Name': encodeURIComponent(body.name),
          },
          body,
        }
      : body
        ? { headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }
        : {}),
  })
  if (response.status === 401 && connected) window.dispatchEvent(new Event('aurora-expired'))
  if (!response.ok) throw new WorkspaceError(response.status)
  return response.json()
}

export function message(error: unknown) {
  return error instanceof WorkspaceError ? error.message : new WorkspaceError(0).message
}

function role(row: RoleRecord): Opportunity {
  if (!row.id || !row.title || !row.company || !Array.isArray(row.skills)) throw new WorkspaceError(502)
  return { ...row, mark: -1, deadline: '', newMatch: false }
}

export function stamp(at: string, timezone: string, format: Intl.DateTimeFormatOptions) {
  return new Intl.DateTimeFormat('en-US', { ...format, timeZone: timezone }).format(new Date(at))
}

export async function loadLocal(signal: AbortSignal): Promise<WorkspaceData> {
  const { roles, ...local } = await api<LocalSnapshot & { roles: RoleRecord[] }>(
    '',
    'GET',
    undefined,
    signal,
  )
  if (
    local.source !== 'local' ||
    !Number.isInteger(local.version) ||
    !local.timezone ||
    !Array.isArray(local.saved) ||
    !Array.isArray(local.actions) ||
    !Array.isArray(local.events) ||
    !Array.isArray(local.applications) ||
    !local.counts
  )
    throw new WorkspaceError(502)
  return {
    name: local.name?.trim() || '',
    roles: roles.map(role),
    activities: [],
    skills: [],
    local,
    date: stamp(local.asOf, local.timezone, { dateStyle: 'full' }),
  }
}

export async function searchLocal(
  versions: SnapshotVersion,
  text: string,
  mode: string,
  saved: boolean,
  page: number,
  signal: AbortSignal,
  filters: object = {},
) {
  const result = await api<Results>(
    '/search',
    'POST',
    {
      ...versions,
      filters,
      text,
      mode,
      scope: saved ? 'saved' : 'active',
      page,
    },
    signal,
  )
  return { ...result, items: result.items.map(role) }
}

export async function saveLocal(versions: SnapshotVersion, key: string, saved: boolean) {
  const result = await api<{ key: string; saved: boolean; version: number }>('/bookmark', 'PUT', {
    ...versions,
    key,
    saved,
  })
  if (result.key !== key || result.saved !== saved || result.version !== versions.version + 1)
    throw new WorkspaceError(409)
  return result
}
