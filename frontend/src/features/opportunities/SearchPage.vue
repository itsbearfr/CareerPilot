<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { Search } from '@lucide/vue'
import { useWorkspace } from '@/stores/workspace'
import { Button } from '@/components/ui/button'
import type { WorkspaceData } from '@/types/demo'
import EmptyState from '@/components/ui/EmptyState.vue'
import { matches } from './search'
import LocalSearch from './LocalSearch.vue'
import BoardPanel from '../workbench/BoardPanel.vue'
import OpportunityList from './OpportunityList.vue'
const props = defineProps<{ data: WorkspaceData }>()
const store = useWorkspace()
const route = useRoute()
const savedOnly = computed(() => route.name === 'Saved')
const term = ref('')
const mode = ref('All locations')
const page = ref(1)
const size = 8
const results = computed(() => {
  const q = term.value.trim().toLowerCase()
  return props.data.roles.filter(
    (role) =>
      (!savedOnly.value || store.saved.includes(role.id)) &&
      (mode.value === 'All locations' || mode.value === role.mode) &&
      matches(role, q),
  )
})
const pages = computed(() => Math.max(1, Math.ceil(results.value.length / size)))
watch([term, mode], () => {
  page.value = 1
})
watch(pages, (n) => {
  page.value = Math.min(n, page.value)
})
function clearFilters() {
  term.value = ''
  mode.value = 'All locations'
}
</script>
<template>
  <section class="inner-page">
    <h1>{{ savedOnly ? 'Saved opportunities' : 'Discover internships' }}</h1>
    <template v-if="data.local"
      ><p>
        {{
          savedOnly
            ? 'Bookmarks in the local catalogue.'
            : 'Active local catalogue · ' +
              (data.local.profileVersion ? 'Profile preferences applied' : 'Workspace ranking')
        }}
      </p>
      <BoardPanel
        v-if="!savedOnly"
        :configured="!!data.local.boardAccess"
        :warnings="data.local.boardWarnings ?? 0"
        :timezone="data.local.timezone" />
      <LocalSearch :saved-only="savedOnly" :searches="data.local.searches"
    /></template>
    <template v-else
      ><p>
        {{
          savedOnly
            ? 'Bookmarks last until you reload this demo.'
            : 'Explore 500 synthetic opportunities.'
        }}
      </p>
      <div class="filters">
        <label class="search-field"
          ><Search :size="18" /><input
            v-model="term"
            aria-label="Search opportunities"
            placeholder="Search roles, skills or companies"
            maxlength="100"
            type="search"
        /></label>
        <select v-model="mode" aria-label="Work mode">
          <option v-for="opt in ['All locations', 'Remote', 'Hybrid', 'On-site']" :key="opt">
            {{ opt }}
          </option>
        </select>
      </div>
      <div class="pagination">
        <span role="status">{{ results.length }} opportunities</span>
        <div v-if="pages > 1">
          <Button size="sm" variant="ghost" :disabled="page === 1" @click="page--">Previous</Button
          >{{ page }} / {{ pages
          }}<Button size="sm" variant="ghost" :disabled="page === pages" @click="page++">Next</Button>
        </div>
      </div>
      <h2 v-if="results.length" class="sr-only">Search results</h2>
      <OpportunityList v-if="results.length" :roles="results.slice((page - 1) * size, page * size)" />
      <EmptyState
        v-else-if="savedOnly && !store.saved.length"
        title="No saved roles yet"
        detail="Bookmark an internship to keep it here."
        ><RouterLink to="/discover">Explore internships</RouterLink></EmptyState
      >
      <EmptyState v-else title="No matches" detail="Try a broader search or another work mode."
        ><Button @click="clearFilters">Clear filters</Button></EmptyState
      >
    </template>
  </section>
</template>
