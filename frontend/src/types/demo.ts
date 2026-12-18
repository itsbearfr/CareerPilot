export interface Opportunity {
  id: string
  company: string
  title: string
  mark: number
  location: string
  mode: 'Remote' | 'Hybrid' | 'On-site'
  skills: string[]
  match: number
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
export interface Demo {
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
