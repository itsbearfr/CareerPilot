import { defineStore } from 'pinia'
import { ref } from 'vue'
import type { Activity, Demo, Opportunity, Panel, Turn } from '@/types/demo'
import { answer } from '@/features/assistant/respond'

export const useWorkspace = defineStore('workspace', () => {
  const saved = ref<string[]>(['demo-1', 'demo-8', 'demo-10'])
  const turns = ref<Turn[]>([])
  const panel = ref<Panel>()
  const selected = ref<Opportunity>()
  const event = ref<Activity>()
  const toast = ref('')
  const viewedUpdates = ref(false)
  let timer: ReturnType<typeof setTimeout> | undefined
  function notify(text: string) {
    clearTimeout(timer)
    toast.value = text
    timer = setTimeout(() => {
      toast.value = ''
    }, 2500)
  }
  function toggle(role: Opportunity) {
    if (saved.value.includes(role.id)) {
      saved.value = saved.value.filter((id) => id !== role.id)
      notify('Removed from saved opportunities')
    } else {
      saved.value.push(role.id)
      notify('Saved for this demo session')
    }
  }
  function open(view: Panel, role?: Opportunity, activity?: Activity) {
    selected.value = role
    event.value = activity
    panel.value = view
    if (view === 'updates') viewedUpdates.value = true
  }
  function ask(question: string, data: Demo, role?: Opportunity) {
    if (!question.trim()) return
    turns.value.push(answer(question.trim().slice(0, 300), data, saved.value, role))
    open('assistant', role)
  }
  function close() {
    panel.value = undefined
    selected.value = undefined
    event.value = undefined
  }
  return { saved, turns, panel, selected, event, toast, viewedUpdates, notify, toggle, open, ask, close }
})
