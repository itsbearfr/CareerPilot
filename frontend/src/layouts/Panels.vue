<script setup lang="ts">
import { computed, defineAsyncComponent, ref } from 'vue'
import { Search, Sparkles, Bookmark, PenLine } from '@lucide/vue'
import type { WorkspaceData, Panel } from '@/types/demo'
import { useWorkspace } from '@/stores/workspace'
import AccessibleModal from '@/components/ui/AccessibleModal.vue'
import { Button } from '@/components/ui/button'
import ThemeSwitcher from '@/components/ThemeSwitcher.vue'
import CompanyMark from '@/components/CompanyMark.vue'
import StatusBadge from '@/components/ui/StatusBadge.vue'
import ActivityTimeline from '@/features/planner/ActivityTimeline.vue'
import LocalSearch from '@/features/opportunities/LocalSearch.vue'
import LocalRecords from '@/features/planner/LocalRecords.vue'
import { stamp } from '@/api/local'
import { matches } from '@/features/opportunities/search'
import Sidebar from './Sidebar.vue'
const AssistantPanel = defineAsyncComponent(() => import('@/features/assistant/AssistantPanel.vue'))
const props = defineProps<{ data: WorkspaceData }>()
const store = useWorkspace()
const role = computed(() => store.selected)
const saved = computed(() => role.value && store.saved.includes(role.value.id))
const search = ref('')
const results = computed(() => {
  const q = search.value.trim().toLowerCase()
  return props.data.roles.filter((role) => matches(role, q)).slice(0, 6)
})
const titles: Record<Panel, string> = {
  detail: 'Opportunity details',
  assistant: 'AI Assistant',
  profile: props.data.local ? 'My profile' : 'Demo profile',
  settings: 'Settings',
  search: 'Quick search',
  activity: 'Up next',
  updates: 'Notifications',
  reset: 'Clear demo conversation?',
  menu: 'Navigation',
}
function reset() {
  store.turns = []
  store.close()
  store.notify('Demo conversation cleared')
}
</script>
<template>
  <AccessibleModal
    v-if="store.panel"
    :key="store.panel"
    :title="titles[store.panel]"
    :drawer="store.panel === 'menu'"
    @close="store.close"
  >
    <Sidebar v-if="store.panel === 'menu'" :name="data.name" />
    <AssistantPanel v-else-if="!data.local && store.panel === 'assistant'" :data="data" />
    <div v-else class="panel-body">
      <template v-if="data.local && store.panel === 'assistant'">
        <p>
          <strong v-if="role">{{ role.company }} · {{ role.title }}</strong> Continue your conversation
          in the original workspace. Your existing consent settings apply there.
        </p>
        <a href="/">Open original workspace</a>
      </template>
      <LocalSearch v-else-if="data.local && store.panel === 'search'" compact />
      <template v-else-if="store.panel === 'search'">
        <label class="search-field"
          ><Search :size="18" /><input
            v-model="search"
            data-initial
            type="search"
            aria-label="Search demo catalogue"
            placeholder="Search roles, companies or skills"
            @keydown.enter.prevent="results[0] && store.open('detail', results[0])"
        /></label>
        <p v-if="!results.length" role="status">No matches. Try another role or skill.</p>
        <button v-for="job in results" :key="job.id" class="lookup" @click="store.open('detail', job)">
          <CompanyMark :mark="job.mark" /><span
            >{{ job.title }}<small>{{ job.company }} · {{ job.mode }}</small></span
          >
        </button>
      </template>
      <template v-else-if="role && (store.panel === 'detail' || store.panel === 'activity')">
        <div class="detail-title">
          <span v-if="data.local" class="company-mark" aria-hidden="true">{{
            role.company.slice(0, 1).toUpperCase()
          }}</span><CompanyMark v-else :mark="role.mark" />
          <div>
            <h3>{{ role.title }}</h3>
            <p>{{ [role.company, role.location, role.mode].filter(Boolean).join(' · ') }}</p>
          </div>
        </div>
        <div v-if="store.event" class="draft">
          <strong>{{ store.event.kind }} · {{ store.event.when }}, {{ store.event.time }}</strong>
          <p>{{ store.event.note }}</p>
        </div>
        <p>{{ role.summary || 'No description recorded.' }}</p>
        <ul class="skills">
          <li v-for="skill in role.skills" :key="skill">{{ skill }}</li>
        </ul>
        <template v-if="data.local">
          <p v-if="role.match !== null">Score {{ role.match }} · {{ role.track || data.local.track }}</p>
          <p v-if="role.explanation">{{ role.explanation }}</p>
          <p v-for="reason in role.evidence" :key="reason">{{ reason.replaceAll('_', ' ') }}</p>
          <dl class="facts">
            <template
              v-for="(v, k) in {
                Status: role.availability,
                Source: role.source,
                Freshness: role.freshness,
                Compensation: role.compensation,
                Duration:
                  role.duration && role.duration + (role.duration === '1' ? ' month' : ' months'),
                Deadline: role.due,
                Required: role.required?.join(', '),
                Responsibilities: role.responsibilities?.join(' · '),
                Qualifications: role.qualifications?.join(' · '),
                Route: role.route,
              }"
              :key="k"
              ><dt>{{ k }}</dt>
              <dd>{{ v || 'Not recorded' }}</dd></template
            >
          </dl>
          <button class="text-action" @click="store.open('assistant', role)">
            Ask about this opportunity
          </button>
          <div v-if="data.local.outreach?.enabled">
            <p>
              {{
                data.local.outreach.roles.filter((r) => r.role === role?.id && r.status === 'review')
                  .length
              }}
              pending outreach reviews for this role
            </p>
            <RouterLink :to="{ path: '/outreach', query: { key: role.id } }" @click="store.close"
              >Open in Outreach</RouterLink
            >
            <p v-for="d in data.local.outreach.roles.filter((r) => r.role === role?.id)" :key="d.key">
              <RouterLink :to="{ path: '/outreach', query: { key: d.key } }" @click="store.close"
                >Saved outreach · {{ d.tracking || d.status }}</RouterLink
              >
            </p>
          </div>
          <p v-if="role.employerUrlProvided !== undefined">
            FreeHire sample · {{ role.upstream || 'Upstream source unspecified' }} ·
            {{ role.employerUrlProvided ? 'Employer URL unverified' : 'No employer URL supplied' }}.
            Verify with the employer before applying.
          </p>
          <p v-if="role.boardLabel">
            {{ role.boardLabel }} · {{ role.boardRecorded ? 'Recorded · offline' : 'Public listing' }} ·
            Published
            {{
              role.publishedAt
                ? stamp(role.publishedAt, data.local.timezone, { dateStyle: 'medium' })
                : 'date unknown'
            }}
          </p>
          <a
            v-if="role.boardLink && !role.boardRecorded"
            :href="role.boardLink"
            target="_blank"
            rel="noreferrer noopener"
            >View public source</a
          >
          <p v-if="role.eligibility">Eligibility · {{ role.eligibility }}</p>
          <p>
            {{
              role.observedAt && Number.isFinite(Date.parse(role.observedAt))
                ? 'Observed ' +
                  stamp(role.observedAt, data.local.timezone, {
                    dateStyle: 'medium',
                    timeStyle: 'short',
                  }) +
                  ' · ' +
                  data.local.timezone
                : 'Observation time unavailable'
            }}
          </p>
          <Button :disabled="!!store.writing" :aria-pressed="!!saved" @click="store.toggle(role)"
            ><Bookmark :size="16" />{{ store.writing ? 'Updating…' : saved ? 'Unsave' : 'Save' }}</Button
          >
        </template>
        <template v-else
          ><div class="flex items-center justify-between gap-2">
            <StatusBadge tone="good">{{ role.match }}% match</StatusBadge
            ><span>Deadline · {{ role.deadline }}</span>
          </div>
          <p class="demo-note">Fictional opportunity · Illustrative match score</p>
          <div class="panel-actions">
            <Button @click="store.ask('Explain my fit', data, role)"
              ><Sparkles :size="16" />Explain my fit</Button
            >
            <Button variant="outline" @click="store.ask('Draft an enquiry', data, role)"
              ><PenLine :size="16" />Draft an enquiry</Button
            >
            <Button variant="ghost" :aria-pressed="!!saved" @click="store.toggle(role)"
              ><Bookmark :size="16" />{{ saved ? 'Unsave' : 'Save' }}</Button
            >
          </div>
        </template>
      </template>
      <LocalRecords
        v-else-if="data.local && store.panel === 'updates'"
        :local="data.local"
        view="actions"
      />
      <template v-else-if="store.panel === 'updates'">
        <p>Today’s pending actions · Synthetic data</p>
        <ActivityTimeline
          :data="data"
          :events="data.activities.filter((a) => a.kind === 'Draft' || a.kind === 'Approval')"
        />
      </template>
      <template v-else-if="store.panel === 'settings'">
        <h3>Appearance</h3>
        <ThemeSwitcher />
        <p>Dark, light or follow your system. Only display preferences are stored in this browser.</p>
        <template v-if="data.local"
          ><h3>Local workspace</h3>
          <p>Timezone · {{ data.local.timezone }}</p>
          <a href="/">Manage profile and preferences</a></template
        >
        <template v-else
          ><h3>Demo session</h3>
          <p>Your bookmarks and assistant conversation reset on reload.</p>
          <Button v-if="store.turns.length" variant="outline" @click="store.open('reset')"
            >Clear demo conversation</Button
          >
        </template>
      </template>
      <template v-else-if="store.panel === 'reset'">
        <p>This removes the messages in the current demo session.</p>
        <div class="panel-actions">
          <Button variant="outline" @click="store.close">Cancel</Button
          ><Button @click="reset">Clear messages</Button>
        </div>
      </template>
      <template v-else-if="store.panel === 'profile' && data.local">
        <h3>{{ data.name || 'My profile' }}</h3>
        <p v-if="data.local.revision">
          Revision {{ data.local.revision }} ·
          {{ data.local.complete ? 'Setup complete' : 'Setup step · ' + data.local.step }}
        </p>
        <p v-else>
          No connected candidate profile. Create or review your profile in the original workspace.
        </p>
        <p>{{ data.local.timezone }}</p>
        <a href="/">Open original workspace</a>
      </template>
      <template v-else-if="store.panel === 'profile'">
        <div class="detail-title">
          <span class="avatar">AM</span>
          <div>
            <h3>{{ data.name }}</h3>
            <p>Synthetic student profile</p>
          </div>
        </div>
        <ul class="skills">
          <li v-for="s in data.skills" :key="s">{{ s }}</li>
        </ul>
        <p>These sample details stay separate from your approved CareerPilot profile.</p>
        <Button variant="outline" @click="store.open('settings')">Display settings</Button>
      </template>
    </div>
  </AccessibleModal>
</template>
