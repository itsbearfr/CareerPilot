<script setup lang="ts">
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
      <CompanyMark :mark="role.mark" />
      <div class="role-info">
        <h3>
          <button class="stretched" @click="store.open('detail', role)">{{ role.title }}</button>
        </h3>
        <p class="role-meta">
          <strong>{{ role.company }}</strong><span class="dot"></span
          ><span
            ><MapPin :size="14" />{{
              role.mode === 'Remote' ? 'Remote · ' + role.location : role.location + ' · ' + role.mode
            }}</span
          >
        </p>
      </div>
      <StatusBadge tone="good">{{ role.match }}% match</StatusBadge>
      <button
        class="save"
        :class="{ saved }"
        :aria-label="(saved ? 'Unsave ' : 'Save ') + role.title + ' at ' + role.company"
        :aria-pressed="saved"
        @click="store.toggle(role)"
      >
        <Bookmark :size="19" :fill="saved ? 'currentColor' : 'none'" />
      </button>
    </div>
    <div class="role-footer">
      <ul class="skills">
        <li v-for="skill in role.skills" :key="skill">{{ skill }}</li>
      </ul>
      <span :class="['due', { urgent: role.deadline === 'Today' }]"
        ><Clock3 :size="13" />{{
          role.deadline === 'Today' ? 'Due today' : 'Due ' + role.deadline
        }}</span
      >
    </div>
  </article>
</template>
