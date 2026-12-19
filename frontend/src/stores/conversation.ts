import { defineStore } from 'pinia'

export interface Reference {
  kind: 'role' | 'profile' | 'application'
  key: string
  label: string
}
export interface Message {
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
  }),
  actions: {
    select(thread = '', context: Reference | null = null) {
      if (this.busy) return
      this.thread = thread || window.crypto.randomUUID()
      this.context = context
      this.input = ''
    },
    start(ref?: Reference, prompt?: string) {
      if (this.busy) return
      if (!this.thread) this.select()
      if (ref) this.context = ref
      if (prompt) {
        this.select()
        this.input = prompt
        this.quick = true
      }
      this.opened = true
    },
  },
})
