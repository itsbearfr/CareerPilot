<script setup lang="ts">
import WorkspaceHealth from './WorkspaceHealth.vue'
import { useQuery } from '@tanstack/vue-query'
import { api, personal, scope } from '@/api/local'
import type { WorkspaceData } from '@/types/demo'
import ThemeSwitcher from '@/components/ThemeSwitcher.vue'
import { ref, watch } from 'vue'
defineProps<{ data: WorkspaceData }>()
const labels = {
  gmail_read: 'Gmail · read',
  gmail_compose: 'Gmail · compose',
  gmail_send: 'Gmail · send only',
  calendar: 'Calendar · owned events',
} as const
const statuses = {
  disconnected: 'Disconnected',
  expired: 'Expired · reconnect through the authorized host',
  insufficient_scope: 'Scope mismatch · review permissions',
  unavailable: 'Status unavailable',
  available: 'Grant current · action checks still required',
} as const
const {
  data: state,
  isError,
  isFetching,
  refetch,
} = useQuery({
  queryKey: ['readiness', scope],
  queryFn: ({ signal }) =>
    api<{
      upload_limit: number
      connections: Record<keyof typeof labels, keyof typeof statuses>
      model_available: boolean
      campaign_authorized: boolean
    }>('/api/v2/readiness', 'GET', undefined, signal),
  retry: false,
  refetchInterval: 30000,
  refetchOnWindowFocus: 'always',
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
      <p>
        These permissions are separate from sign-in. No message or calendar change is authorized here.
      </p>
      <button :disabled="isFetching" @click="refetch()">
        {{
          isFetching
            ? 'Checking permissions…'
            : isError
              ? 'Status unavailable · Try again'
              : 'Refresh permissions'
        }}
      </button>
      <dl v-if="state && !isError" class="facts" aria-label="Integration permissions">
        <template v-for="(label, key) in labels" :key="key">
          <dt>{{ label }}</dt>
          <dd>{{ statuses[state.connections?.[key]] ?? statuses.unavailable }}</dd>
        </template>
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
