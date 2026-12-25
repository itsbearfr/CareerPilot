import { readReply } from './stream'
import type { WorkspaceData, Opportunity } from '@/types/demo'
import type { LocalSnapshot, Results, RoleRecord, SnapshotVersion } from '@/types/local'

// Only the authenticated server can select connected mode. Neither URLs nor
// browser storage are a source of mode, identity, access tokens or profile facts.
export const connected = document.documentElement.dataset.aurora === 'connected'

export const personal = connected && document.documentElement.dataset.personal === 'yes'
export const scope = connected ? document.documentElement.dataset.scope : undefined
const lifetime = new AbortController()

function openChannel() {
  if (!connected || !scope || typeof BroadcastChannel === 'undefined') return
  try {
    return new BroadcastChannel('aurora-refresh-' + scope)
  } catch {
    // The dashboard also revalidates on its normal interval.
    return
  }
}
export const workspaceUpdates = openChannel()

function expire() {
  if (!connected || lifetime.signal.aborted) return
  lifetime.abort()
  workspaceUpdates?.close()
  window.dispatchEvent(new Event('aurora-expired'))
}

async function validate(response: Response) {
  if (response.status === 401 || (scope && response.headers.get('X-Workspace-Scope') !== scope)) expire()
  if (lifetime.signal.aborted) throw new WorkspaceError(401)
  if (!response.ok) throw new WorkspaceError(response.status)
}

export async function checkSession() {
  if (!scope || lifetime.signal.aborted) return
  try {
    const response = await fetch('/api/v2/session', {
      cache: 'no-store',
      credentials: 'same-origin',
      mode: 'same-origin',
      redirect: 'error',
      headers: { 'X-Workspace-Scope': scope },
      signal: AbortSignal.timeout(5000),
    })
    await validate(response)
    // Finish the small loopback response before the next workspace request.
    await response.arrayBuffer()
  } catch {
    expire()
  }
}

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
  onReply?: (text: string) => void,
): Promise<T> {
  if (lifetime.signal.aborted) throw new WorkspaceError(401)
  const headers: Record<string, string> = scope ? { 'X-Workspace-Scope': scope } : {}
  const stream = onReply && path === '/assistant' && method === 'POST'
  if (stream) headers.Accept = 'application/x-ndjson'
  const limits = AbortSignal.timeout(
    path === '/boards/refresh'
      ? 145000
      : path === '/studio/library/scan'
        ? 35000
        : body instanceof File
          ? 60000
          : 15000,
  )
  const requestSignal = AbortSignal.any([limits, lifetime.signal, ...(signal ? [signal] : [])])
  const response = await fetch(path.startsWith('/api/') ? path : '/api/v2/aurora' + path, {
    method,
    mode: 'same-origin',
    credentials: 'same-origin',
    cache: 'no-store',
    redirect: 'error',
    signal: requestSignal,
    ...(body instanceof File
      ? {
          headers: {
            ...headers,
            'Content-Type': 'application/octet-stream',
            'X-Document-Name': encodeURIComponent(body.name),
          },
          body,
        }
      : body
        ? { headers: { ...headers, 'Content-Type': 'application/json' }, body: JSON.stringify(body) }
        : { headers }),
  })
  await validate(response)
  const value =
    stream && onReply
      ? await readReply(response, requestSignal, onReply, checkSession)
      : await response.json()
  // A response can have been buffered before a change of membership.
  if (scope) await checkSession()
  if (lifetime.signal.aborted) throw new WorkspaceError(401)
  // Other tabs receive only an invalidation signal. Never share records or grant authority.
  if (['/boards/refresh', '/bookmark', '/assistant', '/watch'].includes(path) && method !== 'GET') {
    workspaceUpdates?.postMessage('refresh')
  }
  return value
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

export async function downloadDocument(path: string, sha256: string) {
  return verifiedDownload('/api/v2/aurora' + path, sha256)
}
export async function downloadOriginal(id: string, sha256: string) {
  if (!/^[a-f0-9]{64}$/.test(id)) throw new WorkspaceError(409)
  return verifiedDownload('/api/product/assistant/download/' + id + '/original', sha256)
}
async function verifiedDownload(path: string, sha256: string) {
  const response = await fetch(path, {
    cache: 'no-store',
    mode: 'same-origin',
    credentials: 'same-origin',
    redirect: 'error',
    headers: scope ? { 'X-Workspace-Scope': scope } : {},
    signal: AbortSignal.any([lifetime.signal, AbortSignal.timeout(15000)]),
  })
  await validate(response)
  const bytes = await response.arrayBuffer()
  const digest = Array.from(new Uint8Array(await window.crypto.subtle.digest('SHA-256', bytes)))
    .map((n) => n.toString(16).padStart(2, '0'))
    .join('')
  if (digest !== sha256) throw new WorkspaceError(409)
  if (scope) await checkSession()
  if (lifetime.signal.aborted) throw new WorkspaceError(401)
  return new window.Blob([bytes], {
    type: response.headers.get('Content-Type') ?? 'application/octet-stream',
  })
}
