<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useQuery, useQueryClient } from '@tanstack/vue-query'
import { api, message, WorkspaceError } from '@/api/local'
import { useWorkspace } from '@/stores/workspace'
import type { WorkspaceData } from '@/types/demo'
import type { Profile, Save } from './types'
import FactEditor from './FactEditor.vue'
import ProfileHistory from './ProfileHistory.vue'
import ProfilePreferences from './ProfilePreferences.vue'
import ResumeReview from './ResumeReview.vue'
import { readDemo } from '@/api/demo'
import { useConversation } from '@/stores/conversation'
const chat = useConversation()
const props = defineProps<{ data: WorkspaceData }>()
const steps = [
  'personal',
  'education',
  'skills',
  'projects',
  'experience',
  'availability',
  'preferences',
  'review',
  'complete',
]
const store = useWorkspace(),
  client = useQueryClient()
const key = ['candidate-view']
const {
  data: view,
  isPending,
  isError,
  refetch,
  error: readError,
} = useQuery({
  queryKey: key,
  queryFn: ({ signal }) => api<Profile | null>('/api/v2/profile', 'GET', undefined, signal),
  retry: false,
  refetchOnWindowFocus: false,
  gcTime: 0,
})
const tab = ref(''),
  sample = ref<WorkspaceData>(),
  busy = ref(false),
  error = ref(''),
  zone = ref(Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC')
const current = computed(
  () =>
    tab.value ||
    (view.value?.onboarding.step === 'start' ? 'review' : view.value?.onboarding.step) ||
    'personal',
)
watch(
  view,
  (p) => {
    if (p) zone.value = p.timezone
  },
  { immediate: true },
)
const save: Save = async (path, method, input) => {
  if (busy.value) return false
  busy.value = true
  error.value = ''
  try {
    const next = await api<Profile>(
      '/api/v2/' + path,
      method,
      input instanceof File
        ? input
        : { ...input, ...(view.value ? { expected_version: view.value.version } : {}) },
    )
    if (store.problem) return false
    client.setQueryData(key, next)
    await client.invalidateQueries({ queryKey: ['aurora'] })
    store.notify('Local profile updated')
    return true
  } catch (e) {
    if (e instanceof WorkspaceError && e.status === 401) store.fail(e)
    error.value =
      e instanceof WorkspaceError && e.status === 422
        ? 'Check the fields, link format and dates. Compensation requires currency and period.'
        : path.startsWith('resumes')
          ? 'Check the file type, size and readable text. Reload if the version changed.'
          : message(e)
    return false
  } finally {
    busy.value = false
  }
}
async function advance(step: string) {
  if (await save('onboarding', 'POST', { step, confirm: step === 'complete' })) tab.value = step
}
async function example() {
  sample.value = await readDemo()
}
function reload() {
  error.value = ''
  tab.value = ''
  void refetch()
}
</script>
<template>
  <section class="studio inner-page">
    <div class="bar">
      <h1>My profile</h1>
      <button
        v-if="data.local?.localAssistant && view && !sample"
        class="text-action"
        @click="
          chat.start({
            kind: 'profile',
            key: String(view.revision),
            label: 'Profile revision ' + view.revision,
          })
        "
      >
        Ask about this profile
      </button>
      <RouterLink to="/settings">Settings</RouterLink>
    </div>
    <p role="status" v-if="isPending">Loading local profile…</p>
    <div role="alert" v-if="error || isError">
      {{ error || message(readError) }} <button @click="reload">Reload record</button>
    </div>
    <template v-if="!isPending && !isError && !view">
      <div class="glass studio">
        <h2>Start your profile</h2>
        <p>
          Review every suggestion before it becomes a confirmed fact. You can return to unfinished
          sections.
        </p>
        <label>Time zone<input v-model="zone" maxlength="64" /></label>
        <div class="cluster">
          <button
            class="primary"
            :disabled="busy"
            @click="save('profile', 'POST', { mode: 'blank', timezone: zone })"
          >
            Start blank
          </button>
          <button :disabled="busy" @click="save('profile', 'POST', { mode: 'resume', timezone: zone })">
            Start from a résumé
          </button>
          <button @click="example">Explore sample profile</button>
        </div>
      </div>
      <div v-if="sample" class="glass studio">
        <h2>Fictional demonstration</h2>
        <p>{{ sample.name }} · {{ sample.skills.join(' · ') }}</p>
        <p>Read-only example. Nothing is added to your local record.</p>
        <button @click="sample = undefined">Close example</button>
      </div>
    </template>
    <p v-else-if="view?.onboarding.origin === 'demo'">
      This database contains a demonstration profile. <a href="/">Open the original demo workspace</a>
    </p>
    <template v-else-if="view">
      <div class="glass studio">
        <div class="bar">
          <strong>Revision {{ view.revision }} · {{ view.completeness.percent }}% complete</strong
          ><span>{{ view.completeness.pending }} pending review</span>
        </div>
        <nav aria-label="Profile sections" class="cluster">
          <button
            v-for="s in [...steps, 'history']"
            :key="s"
            :aria-pressed="current === s"
            @click="tab = s"
          >
            {{
              s === 'review'
                ? 'Résumé & review'
                : s === 'complete'
                  ? 'Finish'
                  : s[0]!.toUpperCase() + s.slice(1)
            }}
          </button>
        </nav>
        <p class="hint">
          Saved step · {{ view.onboarding.step }}. Changing sections leaves unsaved form edits behind.
        </p>
      </div>
      <fieldset class="studio" :disabled="busy" :key="view.version + current">
        <form
          class="glass cluster"
          v-if="current === 'personal'"
          @submit.prevent="save('profile', 'PUT', { timezone: zone })"
        >
          <label>Time zone<input v-model="zone" required maxlength="64" /></label
          ><button>Save time zone</button>
        </form>
        <ProfileHistory v-if="current === 'history'" :profile="view" :save="save" />
        <ProfilePreferences
          v-else-if="['availability', 'preferences'].includes(current)"
          :profile="view"
          :save="save"
          :windows="current === 'availability'"
        />
        <template v-else-if="current === 'complete'"
          ><div class="glass studio">
            <h2>Review and finish</h2>
            <p>
              {{ view.completeness.pending }} proposals awaiting review. Optional gaps ·
              {{ view.completeness.missing.join(', ') || 'none' }}
            </p>
            <button v-if="view.completeness.pending" @click="tab = 'review'">Review proposals</button>
            <button v-else class="primary" @click="advance('complete')">Confirm profile setup</button>
            <RouterLink v-if="view.onboarding.completed" to="/">Return to Overview</RouterLink>
          </div></template
        >
        <template v-else
          ><ResumeReview
            v-if="current === 'review'"
            :profile="view"
            :active="props.data.local?.activeResume"
            :save="save" />
          <FactEditor :profile="view" :section="current" :save="save"
        /></template>
        <div v-if="steps.includes(current) && current !== 'complete'" class="bar">
          <button @click="advance(current)">Save step for later</button
          ><button class="primary" @click="advance(steps[steps.indexOf(current) + 1]!)">
            Continue to {{ steps[steps.indexOf(current) + 1] }}
          </button>
        </div>
      </fieldset></template
    >
    <p role="status" v-if="busy">Updating local profile…</p>
    <a href="/">Original workspace</a>
  </section>
</template>
