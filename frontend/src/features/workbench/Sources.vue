<script setup lang="ts">
import { ref, watch } from 'vue'
import { useQuery } from '@tanstack/vue-query'
import { api } from '@/api/local'
import JobPanel from './JobPanel.vue'
import ExtensionImport from './ExtensionImport.vue'
import CsvImport from './CsvImport.vue'
import { useLocal } from './useLocal'
const { run, busy, issue, store } = useLocal()
const company = ref(''),
  title = ref(''),
  url = ref(''),
  description = ref(''),
  feed = ref(''),
  origin = ref('manual'),
  board = ref('review'),
  field = ref('industry'),
  evidence = ref(''),
  source = ref('')
type Preview = {
  fingerprint: string
  preview: { company: string; title: string; possibleDuplicate: boolean }[]
}
const review = ref<Preview>()
const { data, isError, refetch } = useQuery({
  queryKey: ['sources'],
  queryFn: ({ signal }) =>
    api<{
      sources: {
        source: string
        status: string
        coverage: number
        lastSuccess: string | null
        checked?: string
        nextCheck?: string
        cooldown?: boolean
        live?: boolean
      }[]
      companies: {
        company: string
        watching: boolean
        evidence: { field: string; value: string; source: string; at: string }[]
      }[]
      notices: { title: string; kind: string; company: string; at: string }[]
    }>('/sources', 'GET', undefined, signal),
  gcTime: 0,
})
watch(
  [company, title, url, description, feed, origin, board, () => store.versions?.version],
  () => (review.value = undefined),
)
const jobsPanel = ref<InstanceType<typeof JobPanel>>()
const available = ref(false)
async function capture(background = false) {
  let jobs
  try {
    jobs = feed.value.trim()
      ? JSON.parse(feed.value)
      : [
          {
            company: company.value,
            title: title.value,
            application_url: url.value,
            description: description.value,
          },
        ]
  } catch {
    issue.value = 'Enter a valid JSON array.'
    return
  }
  const confirm = review.value?.fingerprint
  const result = await run<Preview>(
    background ? '/jobs/discovery' : '/sources',
    { batch: { board: board.value, source: origin.value, jobs }, confirm },
    'POST',
    !!confirm,
  )
  if (result && confirm) {
    review.value = undefined
    store.notify(background ? 'Check Local jobs for the reviewed import' : 'Reviewed listings recorded')
    await jobsPanel.value?.refresh()
    await refetch()
  } else review.value = result
}
async function track(name: string, enabled: boolean) {
  if (
    await run(
      '/watch',
      {
        company: name,
        enabled,
        field: field.value,
        source: source.value,
        evidence: enabled ? evidence.value : '',
      },
      'PUT',
    )
  ) {
    evidence.value = ''
    source.value = ''
    await refetch()
    store.notify('Watchlist updated')
  }
}
</script>
<template>
  <JobPanel ref="jobsPanel" @available="available = $event" @settled="refetch()" />
  <details class="glass studio">
    <summary>Watchlist and source review · {{ data?.notices.length ?? 0 }} recent changes</summary>
    <div class="studio">
      <p>
        Local captures only. A source label does not verify an active connection. Use permitted public
        listing content only.
      </p>
      <button v-if="isError" @click="refetch()">Retry source history</button>
      <label>Company name<input v-model="company" maxlength="150" /></label>
      <div class="bar">
        <label
          >Evidence type<select v-model="field">
            <option
              v-for="f in [
                'industry',
                'products',
                'teams',
                'location',
                'technology',
                'hiring',
                'size',
                'funding',
                'domain',
              ]"
              :key="f"
            >
              {{ f }}
            </option>
          </select></label
        >
        <label>Company evidence (optional)<input v-model="evidence" maxlength="800" /></label>
        <label>Source for evidence<input v-model="source" placeholder="Public HTTPS URL" /></label>
      </div>
      <button
        :disabled="busy || !company.trim() || (!!evidence && !source)"
        @click="track(company, true)"
      >
        Watch company
      </button>
      <div v-for="c in data?.companies.filter((c) => c.watching)" :key="c.company">
        <div class="bar">
          <strong>{{ c.company }}</strong><button :disabled="busy" @click="track(c.company, false)">
            Stop watching
          </button>
        </div>
        <RouterLink to="/desk">Prepare a general enquiry in Review desk</RouterLink>
        <p v-for="e in c.evidence" :key="e.at">
          {{ e.field }} · {{ e.value }} · {{ e.source }} · {{ e.at }}
        </p>
      </div>
      <CsvImport @recorded="refetch()" />
      <ExtensionImport @recorded="refetch()" />
      <h2>Import a listing</h2>
      <label>Internship title<input v-model="title" /></label>
      <label>Public listing URL<input type="url" v-model="url" placeholder="https://…" /></label>
      <label>Listing text<textarea v-model="description" maxlength="10000" /></label>
      <details>
        <summary>Structured import</summary>
        <div class="studio">
          <label
            >Source<select v-model="origin">
              <option
                v-for="name in [
                  'manual',
                  'github_tracker',
                  'greenhouse',
                  'lever',
                  'ashby',
                  'freehire',
                  'startup',
                  'university',
                  'career_page',
                  'job_alert',
                ]"
                :key="name"
              >
                {{ name }}
              </option>
            </select></label
          >
          <label>Board<input v-model="board" maxlength="80" /></label>
          <label
            >JSON array instead of individual fields<textarea
              v-model="feed"
              placeholder='[{"company":"…","title":"…","application_url":"https://…"}]'
            />
          </label>
        </div>
      </details>
      <div v-for="(j, i) in review?.preview" :key="i">
        {{ j.title }} · {{ j.company }}
        {{ j.possibleDuplicate ? '· Possible duplicate, check URL' : '' }}
      </div>
      <button
        class="primary"
        :disabled="busy || (!feed && (!company || !url || !title))"
        @click="capture()"
      >
        {{ review ? 'Confirm reviewed import' : 'Preview import' }}
      </button>
      <button v-if="review && available" :disabled="busy" @click="capture(true)">
        Queue reviewed import
      </button>
      <p role="alert" v-if="issue">{{ issue }}</p>
      <p v-for="s in data?.sources" :key="s.source">
        {{ s.source }} · {{ s.status }} · {{ s.coverage }} records · Last capture
        {{ s.lastSuccess || 'unknown' }}
        · {{ s.live ? 'Live' : 'Local capture' }}
        <span v-if="s.checked"> · Last check {{ s.checked }}</span>
        <span v-if="s.cooldown"> · Cooling down</span>
        <span v-if="s.nextCheck"> · Next eligible check {{ s.nextCheck }}</span>
      </p>
      <p v-for="(n, i) in data?.notices" :key="i">
        {{ n.kind }} · {{ n.company }} · {{ n.title }} · {{ n.at }}
      </p>
    </div>
  </details>
</template>
