<script setup lang="ts">
import WorkspaceHealth from './WorkspaceHealth.vue'
import { useQuery } from '@tanstack/vue-query'
import { api, personal, scope } from '@/api/local'
import type { WorkspaceData } from '@/types/demo'
import ThemeSwitcher from '@/components/ThemeSwitcher.vue'
import { ref, watch } from 'vue'
defineProps<{ data: WorkspaceData }>()
const {
  data: state,
  isError,
  refetch,
} = useQuery({
  queryKey: ['readiness'],
  queryFn: ({ signal }) =>
    api<{
      upload_limit: number
      gmail_connected: boolean
      model_available: boolean
      campaign_authorized: boolean
    }>('/api/v2/readiness', 'GET', undefined, signal),
  retry: false,
  gcTime: 0,
})
const reduced = ref(document.documentElement.classList.contains('low-motion'))
watch(reduced, (v) => document.documentElement.classList.toggle('low-motion', v))
</script>
<template>
  <section class="inner-page studio">
    <h1>Settings</h1>
    <section class="glass studio">
      <h2>Account and workspace</h2>
      <p>
        {{
          data.name || (personal ? 'Personal workspace' : scope ? 'Local workspace' : 'Local operator')
        }}
        · {{ data.local?.timezone }}
      </p>
      <p v-if="personal">
        Your records are saved on this computer. Close the original tab to end the session. Reopen with
        the personal launcher.
      </p>
      <RouterLink to="/profile">Profile, preferences and availability →</RouterLink>
    </section>
    <section class="glass studio">
      <h2>Appearance and accessibility</h2>
      <ThemeSwitcher />
      <label class="consent"
        ><input type="checkbox" v-model="reduced" />Reduce transitions in this tab. System reduced motion
        always applies.</label
      >
    </section>
    <section class="glass studio">
      <h2>Privacy and integrations</h2>
      <p>
        Private documents and approved facts stay in the local workspace. Theme and rail choices are
        saved in the browser.
      </p>
      <button v-if="isError" @click="refetch()">Status unavailable · Try again</button>
      <dl v-if="state" class="facts">
        <dt>Gmail</dt>
        <dd>{{ state.gmail_connected ? 'Reported connected · delivery untested' : 'Disconnected' }}</dd>
        <dt>AI</dt>
        <dd>{{ state.model_available ? 'Provider configured · health unverified' : 'Unavailable' }}</dd>
        <dt>Uploads</dt>
        <dd>{{ state.upload_limit }} bytes maximum</dd>
        <dt>Campaign grant</dt>
        <dd>
          {{
            state.campaign_authorized ? 'Reported · requires action checks' : 'Unavailable on this host'
          }}
        </dd>
      </dl>
    </section>
    <WorkspaceHealth v-if="data.local" />
    <section class="glass studio">
      <h2>Notifications and automation</h2>
      <p>Review actions appear in the workspace. No external notifications are activated here.</p>
      <p>
        Local planning · {{ data.local?.planningStopped ? 'Stopped' : 'Check original controls' }}.
        External execution is disabled in Aurora.
      </p>
      <p v-if="personal">
        Provider connections and scheduled runs are off. Check individual drafts in the review desk.
      </p>
      <a v-else-if="!scope" href="/">Original workspace and controls →</a>
    </section>
  </section>
</template>
<style>
.low-motion *,
.low-motion *::after,
.low-motion *::before {
  transition: none !important;
  animation: none !important;
}
.studio a:not(.router-link-active) {
  color: var(--accent);
  text-decoration: underline;
  text-underline-offset: 3px;
}
</style>
