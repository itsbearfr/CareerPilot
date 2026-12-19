export interface Fact {
  id: string
  kind: string
  value: string
  status: string
  source: string
  quote?: string
  reference?: string
  category?: string
  proficiency?: string
  project?: {
    description?: string
    technologies?: string[]
    supporting_evidence?: string
    [k: string]: unknown
  }
}
export interface Availability {
  track: string
  start?: string | null
  end?: string | null
  duration_months?: number | null
  max_hours_per_week?: number | null
  max_hours_per_day?: number | null
  work_mode?: string | null
  locations: string[]
  confirmed: boolean
}
export interface Snapshot {
  timezone: string
  windows: Availability[]
  facts: Fact[]
}
export interface Resume {
  version: number
  sha256: string
  document_id: string
  source: string
  created_at: string
}
export interface Profile extends Snapshot {
  version: number
  revision: number
  preferences: Record<string, string[] | string | number | boolean | null>
  resumes: Resume[]
  completeness: { percent: number; pending: number; missing: string[] }
  onboarding: { origin: string; step: string; completed: boolean }
}
export type Save = (path: string, method: 'POST' | 'PUT', input: object) => Promise<boolean>
export const split = (v: string) =>
  v
    .split(',')
    .map((s) => s.trim())
    .filter(Boolean)
export function copy<T>(data: T): T {
  return JSON.parse(JSON.stringify(data))
}
