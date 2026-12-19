import type { Opportunity } from './demo'

export interface SnapshotVersion {
  version: number
  profileVersion: number | null
}
export interface RecordedEvent {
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
export interface LocalSnapshot extends SnapshotVersion {
  source: 'local'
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
  events: RecordedEvent[]
  actions: Review[]
  applications: { id: string; title: string; company: string; status: string; at: string }[]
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
