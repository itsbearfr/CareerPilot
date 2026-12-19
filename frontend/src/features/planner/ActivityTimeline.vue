<script setup lang="ts">
import { Video, Clock3, FilePenLine, ShieldCheck, ChevronRight } from '@lucide/vue'
import type { WorkspaceData, Activity } from '@/types/demo'
import { useWorkspace } from '@/stores/workspace'
const props = defineProps<{ data: WorkspaceData; events: Activity[] }>()
const store = useWorkspace()
const icons = { Interview: Video, Deadline: Clock3, Draft: FilePenLine, Approval: ShieldCheck }
const labels = {
  Interview: 'Technical interview',
  Deadline: 'Application deadline',
  Draft: 'Review enquiry draft',
  Approval: 'Approval pending',
}
function role(a: Activity) {
  return props.data.roles.find((r) => r.id === a.jobId)!
}
</script>
<template>
  <ol class="timeline">
    <li v-for="event in events" :key="event.id">
      <button @click="store.open('activity', role(event), event)">
        <span class="event-icon" :data-kind="event.kind"
          ><component :is="icons[event.kind]" :size="17"
        /></span>
        <span class="event-body"
          ><span class="event-time">{{ event.time }}</span
          ><strong>{{ labels[event.kind] }}</strong
          ><span>{{ role(event).company }}</span></span
        >
        <ChevronRight :size="16" class="event-arrow" />
      </button>
    </li>
  </ol>
</template>
