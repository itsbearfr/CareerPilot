<script setup lang="ts">
import { connected } from '@/api/local'
import { computed } from 'vue'
import { Bookmark, MapPin, Clock3 } from '@lucide/vue'
import { useWorkspace } from '@/stores/workspace'
import CompanyMark from '@/components/CompanyMark.vue'
import StatusBadge from '@/components/ui/StatusBadge.vue'
import type { Opportunity } from '@/types/demo'
const props = defineProps<{ role: Opportunity }>()
const store = useWorkspace()
const saved = computed(() => store.saved.includes(props.role.id))
</script>
<template>
  <article class="role-card glass">
    <div class="role-main">
      <span v-if="connected" class="company-mark" aria-hidden="true">{{
        role.company.slice(0, 1).toUpperCase()
      }}</span><CompanyMark v-else :mark="role.mark" />
      <div class="role-info">
        <h3>
          <button class="stretched" @click="store.open('detail', role)">{{ role.title }}</button>
        </h3>
        <p class="role-meta">
          <strong>{{ role.company }}</strong><span v-if="role.mode || role.location" class="dot"></span
          ><span v-if="role.mode || role.location"
            ><MapPin :size="14" />{{
              (role.mode === 'Remote' ? [role.mode, role.location] : [role.location, role.mode])
                .filter(Boolean)
                .join(' · ')
            }}</span
          >
        </p>
      </div>
      <StatusBadge v-if="role.match !== null" tone="good">{{
        connected ? 'Score ' + role.match : role.match + '% match'
      }}</StatusBadge>
      <button
        class="save"
        :aria-busy="store.writing === role.id"
        :disabled="!!store.writing"
        :class="{ saved }"
        :aria-label="(saved ? 'Unsave ' : 'Save ') + role.title + ' at ' + role.company"
        :aria-pressed="saved"
        @click="store.toggle(role)"
      >
        <Bookmark :size="19" :fill="saved ? 'currentColor' : 'none'" />
      </button>
    </div>
    <p v-if="connected && role.freshness" class="source-line">
      {{
        [
          role.availability,
          role.compensation,
          role.duration && role.duration + (role.duration === '1' ? ' month' : ' months'),
          role.source,
          role.boardRecorded && 'Recorded',
          role.freshness,
        ]
          .filter(Boolean)
          .join(' · ')
      }}
    </p>
    <div v-if="role.skills.length || role.deadline || role.eligibility" class="role-footer">
      <ul class="skills">
        <li v-for="skill in role.skills" :key="skill">{{ skill }}</li>
      </ul>
      <span v-if="connected && role.eligibility" class="due">Eligibility · {{ role.eligibility }}</span
      ><span v-else-if="role.deadline" :class="['due', { urgent: role.deadline === 'Today' }]"
        ><Clock3 :size="13" />{{
          role.deadline === 'Today' ? 'Due today' : 'Due ' + role.deadline
        }}</span
      >
    </div>
    <RouterLink
      v-if="connected && store.preparation"
      style="position: relative; z-index: 2"
      :to="{ path: '/calendar', query: { prepare: '1', role: role.id } }"
      >Prepare for interview</RouterLink
    >
  </article>
</template>
