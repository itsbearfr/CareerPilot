import type { Opportunity } from './demo'

export interface SnapshotVersion {
  version: number
  profileVersion: number | null
}
export interface AgendaEntry {
  id: string
  revision: number
  kind: string
  title: string
  local: string
  at?: string
  day?: string
  source: string
  originalZone: string
  precision: string
  state: string
  open: boolean
  reminder?: string
  ack?: boolean
  done?: boolean
  snooze?: string
  role?: string
  application?: string
  review?: string
  ref?: string
  received?: string
  history: { revision: number; state: string; at?: string; date?: string }[]
}
export interface RecordedEvent {
  day?: string
  local?: string
  state?: string
  id: string
  kind: 'interview' | 'deadline' | 'assessment'
  at: string
  today: boolean
  title: string
}
export interface Review {
  id: string
  kind: 'approval' | 'draft' | 'reconciliation' | 'confirmation'
  title: string
  company: string
}
export type ActivityReport = {
  applications: { submitted: number; interviews: number; offers: number }
  counts: Record<string, number | null>
  start: string
  end: string
  zone: string
  cutoff: string
  simulation: boolean
  coverage: string
  cohort: {
    originals: number
    responders: number | null
    pending: number | null
    rate: number | null
    medianHours: number | null
    interviews: number
  }
  status: {
    unevaluated: number
    undated: Record<string, number>
    checked: string | null
    last: string | null
    pending: number
    held: number
  }
}
export interface LocalSnapshot extends SnapshotVersion {
  report?: ActivityReport
  source: 'local'
  boardAccess?: boolean
  boardWarnings?: number
  localAssistant?: boolean
  outreach?: {
    enabled: boolean
    roles: { key: string; role: string; status: string; tracking?: string; company?: string }[]
  }
  planningStopped?: boolean
  activeResume?: number | null
  searches?: SavedSearch[]
  completion?: number | null
  priorities?: { title: string; reason: string; to: string; at: string | null }[]
  recent?: { title: string; group: string; status: string; at: string }[]
  name: string | null
  timezone: string
  asOf: string
  step: string | null
  complete: boolean
  revision: number | null
  track: string
  saved: string[]
  total: number
  agenda?: { preparation?: boolean; entries: AgendaEntry[]; coverage: string; today: string }
  events: RecordedEvent[]
  actions: Review[]
  applications: Tracked[]
  counts: Record<
    'interviews' | 'deadlines' | 'assessments' | 'scheduled' | 'outstanding' | 'approvals' | 'drafts',
    number
  >
}
export type RoleRecord = Omit<Opportunity, 'mark' | 'deadline' | 'newMatch'>
export interface Results {
  items: RoleRecord[]
  total: number
  page: number
  pages: number
}

export type Filters = Partial<
  Record<
    | 'role'
    | 'employer'
    | 'company'
    | 'location'
    | 'source'
    | 'category'
    | 'skill'
    | 'duration'
    | 'stipend'
    | 'eligibility'
    | 'track'
    | 'status'
    | 'posted'
    | 'due'
    | 'freshness'
    | 'saved'
    | 'sort',
    string
  >
> & { minimum?: number | null }
export interface Criteria {
  text: string
  mode: string
  filters: Filters
}
export interface SavedSearch {
  id: string
  name: string
  criteria: Criteria
}

export interface Tracked {
  id: string
  title: string
  company: string
  status: string
  at: string
  version: number
  history?: { action: string; to: string; at: string }[]
  targets?: string[]
  owner?: string
  resume?: string
  created?: string
  submittedAt?: string
}
