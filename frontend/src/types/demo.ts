import type { LocalSnapshot } from './local'

export interface Opportunity {
  track?: string
  source?: string
  freshness?: string
  compensation?: string
  duration?: string
  due?: string
  required?: string[]
  evidence?: string[]
  availability?: string
  route?: string
  explanation?: string
  qualifications?: string[]
  responsibilities?: string[]
  publishedAt?: string | null
  boardLink?: string | null
  upstream?: string | null
  employerUrlProvided?: boolean
  boardLabel?: string
  boardRecorded?: boolean
  observedAt?: string | null
  eligibility?: string | null
  id: string
  company: string
  title: string
  mark: number
  location: string
  mode: '' | 'Remote' | 'Hybrid' | 'On-site'
  skills: string[]
  match: number | null
  deadline: string
  summary: string
  newMatch: boolean
}
export interface Activity {
  id: string
  kind: 'Interview' | 'Deadline' | 'Draft' | 'Approval'
  when: 'Today' | 'Tomorrow'
  time: string
  jobId: string
  note: string
}
export interface WorkspaceData {
  local?: LocalSnapshot
  name: string
  date: string
  roles: Opportunity[]
  activities: Activity[]
  skills: string[]
}
export type Panel =
  'assistant' | 'detail' | 'activity' | 'search' | 'profile' | 'settings' | 'reset' | 'menu' | 'updates'
export type Theme = 'light' | 'dark' | 'system'
export interface Turn {
  question: string
  context?: string
  text: string
  roles?: string[]
  draft?: string
}
