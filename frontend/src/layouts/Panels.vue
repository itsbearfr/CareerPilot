<script setup lang="ts">
import { computed, defineAsyncComponent, ref } from 'vue'
import { Search, Sparkles, Bookmark, PenLine } from '@lucide/vue'
import type { Demo, Panel } from '@/types/demo'
import { useWorkspace } from '@/stores/workspace'
import AccessibleModal from '@/components/ui/AccessibleModal.vue'
import { Button } from '@/components/ui/button'
import ThemeSwitcher from '@/components/ThemeSwitcher.vue'
import CompanyMark from '@/components/CompanyMark.vue'
import StatusBadge from '@/components/ui/StatusBadge.vue'
import ActivityTimeline from '@/features/planner/ActivityTimeline.vue'
import { matches } from '@/features/opportunities/search'
import Sidebar from './Sidebar.vue'
const AssistantPanel = defineAsyncComponent(() => import('@/features/assistant/AssistantPanel.vue'))
const props = defineProps<{ data: Demo }>()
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
  profile: 'Demo profile',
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
    <AssistantPanel v-else-if="store.panel === 'assistant'" :data="data" />
    <div v-else class="panel-body">
      <template v-if="store.panel === 'search'">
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
          <CompanyMark :mark="role.mark" />
          <div>
            <h3>{{ role.title }}</h3>
            <p>{{ role.company }} · {{ role.location }} · {{ role.mode }}</p>
          </div>
        </div>
        <div v-if="store.event" class="draft">
          <strong>{{ store.event.kind }} · {{ store.event.when }}, {{ store.event.time }}</strong>
          <p>{{ store.event.note }}</p>
        </div>
        <p>{{ role.summary }}</p>
        <ul class="skills">
          <li v-for="skill in role.skills" :key="skill">{{ skill }}</li>
        </ul>
        <div class="flex items-center justify-between gap-2">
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
        <h3>Demo session</h3>
        <p>Your bookmarks and assistant conversation reset on reload.</p>
        <Button v-if="store.turns.length" variant="outline" @click="store.open('reset')"
          >Clear demo conversation</Button
        >
      </template>
      <template v-else-if="store.panel === 'reset'">
        <p>This removes the messages in the current demo session.</p>
        <div class="panel-actions">
          <Button variant="outline" @click="store.close">Cancel</Button
          ><Button @click="reset">Clear messages</Button>
        </div>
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
