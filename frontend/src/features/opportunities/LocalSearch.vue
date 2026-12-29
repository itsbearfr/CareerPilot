<script setup lang="ts">
import { keepView } from '@/composables/viewInputs'
import { computed, ref, watch, onBeforeUnmount } from 'vue'
import { useQuery, useQueryClient } from '@tanstack/vue-query'
import { Search } from '@lucide/vue'
import { WorkspaceError, searchLocal } from '@/api/local'
import { useWorkspace } from '@/stores/workspace'
import { Button } from '@/components/ui/button'
import EmptyState from '@/components/ui/EmptyState.vue'
import QueryState from '@/components/ui/QueryState.vue'
import { useRoute, useRouter } from 'vue-router'
import type { Opportunity } from '@/types/demo'
import type { Filters, SavedSearch } from '@/types/local'
import OpportunityCard from './OpportunityCard.vue'
import Ranking from '../workbench/Ranking.vue'
import DiscoveryFilters from './DiscoveryFilters.vue'
import CompareRoles from './CompareRoles.vue'

const props = defineProps<{
  savedOnly?: boolean
  compact?: boolean
  company?: string
  searches?: SavedSearch[]
}>()
const store = useWorkspace()
const term = ref(props.compact ? store.findText : '')
const text = ref(term.value.trim())
const route = useRoute(),
  router = useRouter()
const share = !props.compact && !props.company
const mode = ref(
  share && ['remote', 'hybrid', 'onsite'].includes(String(route.query.mode))
    ? String(route.query.mode)
    : '',
)
const cards = ref(share && route.query.view === 'cards')
const filters = ref<Filters>({ sort: 'rank' })
const applied = ref<Filters>({ employer: props.company })
const page = ref(1)
if (share) {
  keepView(props.savedOnly ? 'saved' : 'discover', { term, filters, page, mode, cards })
  text.value = term.value.trim()
  applied.value = { ...filters.value, employer: props.company }
}
const selected = ref<Opportunity[]>([])
const comparing = ref(false)
function clearSelection() {
  selected.value = []
  comparing.value = false
}
function compare(job: Opportunity) {
  if (selected.value.some((r) => r.id === job.id))
    selected.value = selected.value.filter((r) => r.id !== job.id)
  else if (selected.value.length < 4) selected.value.push(job)
  if (selected.value.length < 2) comparing.value = false
}
watch(
  () => store.versions?.profileVersion,
  () => {
    selected.value = []
    comparing.value = false
  },
)
watch([mode, cards], () => {
  if (share)
    void router.replace({
      query: { mode: mode.value || undefined, view: cards.value ? 'cards' : undefined },
    })
})
watch(
  filters,
  (_, __, cleanup) => {
    const timer = setTimeout(() => {
      applied.value = { ...filters.value, employer: props.company }
      page.value = 1
    }, 190)
    cleanup(() => clearTimeout(timer))
  },
  { deep: true },
)
let timer: ReturnType<typeof setTimeout>
watch(term, (value) => {
  clearTimeout(timer)
  timer = setTimeout(() => {
    text.value = value.trim()
    page.value = 1
  }, 180)
})
onBeforeUnmount(() => clearTimeout(timer))
watch(mode, () => {
  page.value = 1
})
const key = computed(
  () =>
    [
      'local-search',
      store.versions,
      text.value,
      mode.value,
      !!props.savedOnly,
      page.value,
      applied.value,
    ] as const,
)
const { data, isError, error, refetch } = useQuery({
  queryKey: key,
  queryFn: ({ queryKey: [, version, query, work, saved, index, extra], signal }) =>
    searchLocal(version!, query, work, saved, index, signal, extra),
  enabled: computed(() => Boolean(store.versions) && !store.searchPauses),
  retry: false,
  gcTime: 0,
})
const client = useQueryClient()
watch(error, (e) => {
  if (!(e instanceof WorkspaceError)) return
  if (e.status === 401) store.fail(e)
  // Refresh the version instead of discarding a student’s form. A new query
  // key resumes this read. Writes still require a fresh explicit decision.
  if (e.status === 409) void client.invalidateQueries({ queryKey: ['aurora'] })
})
const waiting = computed(() => text.value !== term.value.trim())
function choose() {
  if (props.compact && !waiting.value && data.value?.items[0]) store.open('detail', data.value.items[0])
}
function clear() {
  filters.value = { sort: 'rank' }
  term.value = ''
  mode.value = ''
}
</script>
<template>
  <div v-if="!compact && !company" class="studio discovery">
    <div class="bar">
      <label
        >Sort by<select v-model="filters.sort">
          <option value="rank">Workspace ranking</option>
          <option value="company">Company</option>
          <option value="recent">Latest observation</option>
          <option value="deadline">Earliest deadline</option>
        </select></label
      >
      <div class="cluster">
        <button :aria-pressed="!cards" @click="cards = false">List</button
        ><button :aria-pressed="cards" @click="cards = true">Cards</button
        ><button @click="clear">Clear all</button>
      </div>
    </div>
    <Ranking v-if="share && !savedOnly" :text="text" />
    <DiscoveryFilters
      v-model:text="term"
      v-model:mode="mode"
      v-model:filters="filters"
      :saved-only="savedOnly"
      :searches="searches"
      @clear="clear"
    />
  </div>
  <div class="filters">
    <label class="search-field"
      ><Search :size="18" /><input
        v-model="term"
        :data-initial="compact ? '' : undefined"
        aria-label="Search opportunities"
        placeholder="Search roles, locations or companies"
        maxlength="500"
        type="search"
        autocomplete="off"
        @keydown.enter.prevent="choose"
    /></label>
    <select v-if="!compact" v-model="mode" aria-label="Work mode">
      <option value="">All work modes</option>
      <option value="remote">Remote</option>
      <option value="hybrid">Hybrid</option>
      <option value="onsite">On-site</option>
    </select>
  </div>
  <div v-if="selected.length" class="studio">
    <div class="cluster">
      <button :disabled="selected.length < 2" @click="comparing = !comparing">
        {{ comparing ? 'Hide comparison' : 'Compare' }} · {{ selected.length }} of 4</button
      ><button @click="clearSelection">Clear selection</button>
    </div>
    <CompareRoles v-if="comparing" :items="selected" />
  </div>
  <QueryState
    v-if="waiting || !data || isError"
    local
    :failed="isError"
    issue="The local search failed. Try again."
    @retry="refetch()"
  />
  <template v-else>
    <div class="pagination">
      <span role="status"
        >{{ data.total }} {{ data.total === 1 ? 'opportunity' : 'opportunities' }}</span
      >
      <div v-if="data.pages > 1">
        <Button size="sm" variant="ghost" :disabled="data.page <= 1" @click="page = data.page - 1"
          >Previous</Button
        >{{ data.page }} / {{ data.pages
        }}<Button
          size="sm"
          variant="ghost"
          :disabled="data.page >= data.pages"
          @click="page = data.page + 1"
          >Next</Button
        >
      </div>
    </div>
    <EmptyState
      v-if="!data.items.length"
      :title="savedOnly && !store.saved.length ? 'No saved roles yet' : 'No matches'"
      detail="Try another filter or check the local catalogue."
    >
      <Button v-if="text || mode" @click="clear">Clear filters</Button>
      <RouterLink v-else-if="savedOnly" to="/discover">Explore internships</RouterLink>
    </EmptyState>
    <template v-else-if="compact">
      <button v-for="job in data.items" :key="job.id" class="lookup" @click="store.open('detail', job)">
        <span
          >{{ job.title
          }}<small>{{ job.company }} · {{ job.location || 'Location unlisted' }}</small></span
        >
      </button>
    </template>
    <template v-else>
      <h2 class="sr-only">Search results</h2>
      <div class="results-list" :class="{ cards }">
        <div v-for="job in data.items" :key="job.id">
          <OpportunityCard :role="job" />
          <label class="compare-choice"
            ><input
              type="checkbox"
              :checked="selected.some((r) => r.id === job.id)"
              :disabled="selected.length >= 4 && !selected.some((r) => r.id === job.id)"
              @change="compare(job)"
            />
            Compare<span class="sr-only">{{ job.title }} at {{ job.company }}</span></label
          >
        </div>
      </div>
    </template>
  </template>
</template>

<style>
.studio.discovery {
  margin-block: 20px;
  gap: 10px;
}
.studio summary {
  cursor: pointer;
  font-weight: 600;
  padding-block: 8px;
}
.studio details.glass {
  padding: 10px 18px;
}
.studio details .fields {
  margin-block: 16px;
}
.studio details .hint {
  margin-block: 12px;
}
.compare-choice {
  cursor: pointer;
  display: flex;
  gap: 8px;
  padding: 10px 14px;
  align-items: center;
  min-height: 44px;
  font-size: var(--small);
  color: var(--secondary);
}
.results-list,
.compare-grid {
  display: grid;
  gap: 14px;
  min-width: 0;
}
.results-list > div,
.compare-grid > div {
  min-width: 0;
  container-type: inline-size;
}
.results-list.cards {
  grid-template-columns: repeat(auto-fit, minmax(min(380px, 100%), 1fr));
}
.compare-grid {
  grid-template-columns: repeat(auto-fit, minmax(min(205px, 100%), 1fr));
}
.compare-grid dt {
  text-transform: capitalize;
  color: var(--muted);
  margin-top: 10px;
  font-size: var(--small);
}
.compare-grid .different {
  color: var(--accent);
  font-weight: 600;
}
</style>
