import { defineStore } from 'pinia'

export interface Reference {
  kind: 'role' | 'profile' | 'application'
  key: string
  label: string
}
export interface Citation {
  key: string
  id: string
  revision: string
  at: string | null
  label: string
  company: string
  title: string
}
export interface Match {
  key: string
  company: string
  title: string
  pay: string
  eligibility: string
  technical: number | null
  priority: number
  readiness: string
  preference: string[]
  reasons: string[]
  projects: number
  python: boolean
}
export interface Message {
  id?: string
  groups?: Record<string, Match[]>
  totals?: Record<string, number>
  page?: number
  filters?: Record<string, unknown>
  profileVersion?: number | null
  profileEvidence?: { id: string; label: string; source: string; status: string }[]
  sources?: Citation[]
  updates?: { key: string; title: string }[]
  binding?: string
  steps?: { tool: string; status: string }[]
  outcome?: string
  handoff?: string
  thread: string
  question: string
  text: string
  at: string | null
  kind: string
  context: Reference | null
  local: boolean
  rows: (string | number | null)[][]
  source: string | null
  draft: {
    company: string
    recipient: string | null
    subject: string
    body: string
    resume: number | null
  } | null
}
export const useConversation = defineStore('conversation', {
  state: () => ({
    opened: false,
    full: false,
    thread: '',
    context: null as Reference | null,
    input: '',
    quick: false,
    busy: false,
    cleared: false,
  }),
  actions: {
    select(thread = '', context: Reference | null = null) {
      if (this.busy) return
      this.thread = thread || window.crypto.randomUUID()
      this.context = context
      this.cleared = false
      this.input = ''
    },
    start(ref?: Reference, prompt?: string) {
      if (this.busy) return
      if (!this.thread) this.select()
      if (ref) {
        this.context = ref
        this.cleared = false
      }
      if (prompt) {
        this.input = prompt
        this.quick = true
      }
      this.opened = true
    },
  },
})
