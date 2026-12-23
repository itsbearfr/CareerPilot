<script setup lang="ts">
import { ref, watch } from 'vue'
import { useLocal } from './useLocal'

type Problem = { line: number; reason: string }
type Review = {
  fingerprint: string
  batch: {
    jobs: Array<{
      application_url: string
      location?: string
      amount?: number
      period?: string
      currency?: string
      work_mode?: string
    }>
  }
  preview: Array<{ title: string; company: string; possibleDuplicate: boolean }>
  errors: Problem[]
}
const emit = defineEmits<{ recorded: [] }>()
const { run, store, issue, busy } = useLocal()
const source = ref('manual')
const board = ref('csv')
const text = ref('')
const problems = ref<Problem[]>([])
const review = ref<Review>()
const loading = ref(false)
const notice = ref('')
let revision = 0
watch(
  [text, source, board, () => store.versions?.version],
  () => {
    revision++
    review.value = undefined
    problems.value = []
    notice.value = ''
    issue.value = ''
  },
  { flush: 'sync' },
)

async function upload(e: Event) {
  const input = e.target as HTMLInputElement
  const file = input.files?.[0]
  if (!file) return
  input.value = ''
  loading.value = true
  text.value = ''
  review.value = undefined
  try {
    if (file.size > 65536) throw new Error()
    text.value = new window.TextDecoder('utf-8', { fatal: true }).decode(await file.arrayBuffer())
    notice.value = 'File loaded for local review.'
  } catch {
    issue.value = 'Choose a UTF-8 CSV file up to 64 KiB.'
  } finally {
    loading.value = false
  }
}
async function preview() {
  const stamp = revision
  const value = await run<Review>(
    '/sources/csv',
    { text: text.value, board: board.value, source: source.value },
    'POST',
    false,
  )
  if (!value || stamp !== revision) return
  problems.value = value.errors
  if (!value.errors.length) review.value = value
}
async function confirmImport() {
  const selected = review.value
  if (!selected) return
  const value = await run<{ confirmed: boolean }>('/sources', {
    batch: selected.batch,
    confirm: selected.fingerprint,
  })
  if (value?.confirmed) {
    text.value = ''
    notice.value = 'Reviewed CSV recorded. Open Discover to search the catalogue.'
    emit('recorded')
  } else review.value = undefined
}
</script>
<template>
  <details class="csv-import">
    <summary>Import listings from CSV</summary>
    <div class="studio">
      <p>
        Use permitted public listings only. Choose up to 50 rows in a UTF-8 file, 64 KiB maximum. No
        links will be opened.
      </p>
      <div class="bar">
        <label
          >CSV source<select v-model="source" :disabled="busy">
            <option
              v-for="label in [
                'manual',
                'university',
                'startup',
                'career_page',
                'job_alert',
                'github_tracker',
                'greenhouse',
                'lever',
                'ashby',
                'freehire',
              ]"
              :key="label"
              :value="label"
            >
              {{ label }}
            </option>
          </select></label
        >
        <label>Board reference<input v-model.trim="board" maxlength="80" :disabled="busy" /></label>
      </div>
      <label
        >Choose CSV<input
          type="file"
          accept=".csv,text/csv"
          :disabled="busy || loading"
          @change="upload"
      /></label>
      <label
        >CSV text<textarea
          v-model="text"
          :disabled="loading || busy"
          rows="4"
          placeholder="company,title,application_url"
          spellcheck="false"
        />
      </label>
      <details>
        <summary>Column guide</summary>
        <p>
          Start with company, title and application_url. Use public HTTPS links without query parameters.
          Quote fields containing commas.
        </p>
        <p>
          Optional columns include location, description, external_id, work_mode, industry, company_type,
          duration_months, posted_at and deadline. Use YYYY-MM-DD dates. Separate required_skills,
          countries or graduates with a vertical bar.
        </p>
        <p>
          Provide amount, currency and period together. For example, 25000,INR,month. A CSV cannot grant
          contact permission or close a vacancy.
        </p>
      </details>
      <p v-if="issue" role="alert">{{ issue }}</p>
      <div v-if="problems.length" role="alert">
        <strong>Nothing imported. Correct these rows and preview again.</strong>
        <p v-for="error in problems" :key="error.line">Line {{ error.line }} · {{ error.reason }}</p>
      </div>
      <p role="status">{{ notice }}</p>
      <template v-if="review">
        <strong>{{ review.preview.length }} for review · {{ source }} / {{ board }}</strong>
        <article v-for="(row, i) in review.preview" :key="i">
          <strong>{{ row.title }} · {{ row.company }}</strong>
          <p>{{ review.batch.jobs[i]?.application_url }}</p>
          <p v-if="review.batch.jobs[i]?.location || review.batch.jobs[i]?.work_mode">
            {{
              [review.batch.jobs[i]?.location, review.batch.jobs[i]?.work_mode]
                .filter(Boolean)
                .join(' · ')
            }}
          </p>
          <p v-if="review.batch.jobs[i]?.amount != null">
            {{ review.batch.jobs[i]?.amount }} {{ review.batch.jobs[i]?.currency }} /
            {{ review.batch.jobs[i]?.period }}
          </p>
          <p v-else>Pay unknown</p>
          <span v-if="row.possibleDuplicate"
            >Possible duplicate. Check the URL and board reference.</span
          >
        </article>
        <div class="bar">
          <button class="primary" :disabled="busy" @click="confirmImport">Confirm CSV import</button>
          <button :disabled="busy" @click="review = undefined">Cancel review</button>
        </div>
      </template>
      <button
        v-else
        class="primary"
        :disabled="loading || busy || !text.trim() || !board"
        @click="preview"
      >
        {{ busy ? 'Checking rows…' : 'Preview CSV' }}
      </button>
    </div>
  </details>
</template>
<style scoped>
.csv-import {
  min-width: 0;
  overflow-wrap: anywhere;
}
.csv-import :is(input, textarea, select) {
  max-width: 100%;
  min-width: 0;
}
.csv-import article {
  padding-block: 0.65rem;
  border-block-end: 1px solid currentColor;
}
.csv-import article p {
  margin: 0.25rem 0;
}
</style>
