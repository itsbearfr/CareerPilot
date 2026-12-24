import { defineStore } from 'pinia'
import { ref } from 'vue'
import type { Activity, WorkspaceData, Opportunity, Panel, Turn } from '@/types/demo'
import { connected, message, saveLocal } from '@/api/local'
import type { LocalSnapshot, SnapshotVersion } from '@/types/local'
import { answer } from '@/features/assistant/respond'

export const useWorkspace = defineStore('workspace', () => {
  const saved = ref<string[]>(connected ? [] : ['demo-1', 'demo-8', 'demo-10'])
  const turns = ref<Turn[]>([])
  const panel = ref<Panel>()
  const selected = ref<Opportunity>()
  const event = ref<Activity>()
  const toast = ref('')
  const findText = ref('')
  const viewedUpdates = ref(false)
  let timer: ReturnType<typeof setTimeout> | undefined
  function notify(text: string) {
    clearTimeout(timer)
    toast.value = text
    timer = setTimeout(() => {
      toast.value = ''
    }, 2500)
  }
  const preparation = ref(false)
  const versions = ref<SnapshotVersion>()
  const writing = ref('')
  const searchPauses = ref(0)
  const problem = ref('')
  function fail(error: unknown) {
    close()
    saved.value = []
    problem.value = message(error)
  }
  function sync(local: LocalSnapshot) {
    if (versions.value && local.version < versions.value.version) return
    if (versions.value && versions.value.profileVersion !== local.profileVersion) close()
    preparation.value = !!local.agenda?.preparation
    versions.value = { version: local.version, profileVersion: local.profileVersion }
    saved.value = [...local.saved]
  }
  async function toggle(role: Opportunity) {
    if (connected) {
      if (!versions.value || writing.value || problem.value) return
      writing.value = role.id
      try {
        const result = await saveLocal(versions.value, role.id, !saved.value.includes(role.id))
        if (!versions.value || result.version < versions.value.version) return
        versions.value = { ...versions.value, version: result.version }
        saved.value = saved.value.filter((id) => id !== role.id)
        if (result.saved) saved.value.push(role.id)
        notify(result.saved ? 'Opportunity saved' : 'Bookmark removed')
      } catch (error) {
        fail(error)
        problem.value += ' Check your bookmarks before making another change.'
      } finally {
        writing.value = ''
      }
      return
    }
    if (saved.value.includes(role.id)) {
      saved.value = saved.value.filter((id) => id !== role.id)
      notify('Removed from saved opportunities')
    } else {
      saved.value.push(role.id)
      notify('Saved for this demo session')
    }
  }
  function open(view: Panel, role?: Opportunity, activity?: Activity) {
    findText.value = ''
    selected.value = role
    event.value = activity
    panel.value = view
    if (view === 'updates') viewedUpdates.value = true
  }
  function ask(question: string, data: WorkspaceData, role?: Opportunity) {
    if (connected || !question.trim()) return
    turns.value.push(answer(question.trim().slice(0, 300), data, saved.value, role))
    open('assistant', role)
  }
  function close() {
    panel.value = undefined
    selected.value = undefined
    event.value = undefined
  }
  return {
    findText,
    versions,
    preparation,
    writing,
    problem,
    searchPauses,
    fail,
    sync,
    saved,
    turns,
    panel,
    selected,
    event,
    toast,
    viewedUpdates,
    notify,
    toggle,
    open,
    ask,
    close,
  }
})
