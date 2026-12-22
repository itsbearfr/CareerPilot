<script setup lang="ts">
import { ref, computed, watch } from 'vue'
import { useQuery } from '@tanstack/vue-query'
import { api } from '@/api/local'
import Studio from './Studio.vue'
import Rules from './Rules.vue'
import Insights from './Insights.vue'
import Referrals from './Referrals.vue'
import { useLocal } from './useLocal'
type Item = {
  key: string
  kind: string
  company: string
  binding: string
  subject: string
  alternative: string
  body: string
  recipient: string
  source: string
  reason: string
  status: string
  holds: string[]
  claims: { text: string; source: string }[]
  attachment: { version: number; sha256: string } | null
  at?: string
}
const { data, isError, refetch } = useQuery({
  queryKey: ['aurora', 'desk'],
  queryFn: ({ signal }) =>
    api<{
      jobs: { key: string; label: string; route: string }[]
      outreach: number
      enabled: boolean
      referrals: boolean
      items: Item[]
      activeReviews: number
      inbox: Record<string, { holds: string[]; history: { kind: string; observed: string }[] }>
    }>('/desk', 'GET', undefined, signal),
  gcTime: 0,
})
const { run, busy, issue } = useLocal()
const key = ref(''),
  tab = ref('Drafts'),
  preview = ref<Item>(),
  kind = ref('enquiry'),
  filter = ref('')
const tabs = computed(() => [
  'Drafts',
  'Studio',
  'Rules',
  'Insights',
  ...(data.value?.referrals ? ['Referrals'] : []),
])
const inputs = ref({ recipient: '', source: '', reason: '', subject: '', body: '' })
const options = computed(() =>
  data.value?.jobs.filter(
    (j) => j.key === key.value || j.label.toLowerCase().includes(filter.value.toLowerCase()),
  ),
)
watch(
  [key, kind],
  () => {
    inputs.value = { recipient: '', source: '', reason: '', subject: '', body: '' }
    preview.value = undefined
  },
  { flush: 'sync' },
)
watch(
  inputs,
  () => {
    preview.value = undefined
  },
  { deep: true, flush: 'sync' },
)
function amend(d: Item) {
  key.value = d.key
  kind.value = d.kind
  inputs.value = {
    recipient: d.recipient,
    source: d.source,
    reason: d.reason,
    subject: d.subject,
    body: d.body,
  }
}
async function submit(action: string, id = key.value) {
  const args = {
    action,
    kind: kind.value,
    key: id,
    ...inputs.value,
    binding: preview.value?.binding ?? '',
  }
  const item = await run<Item>('/desk', args, 'POST', action !== 'preview')
  if (item) preview.value = action === 'preview' ? item : undefined
}
</script>
<template>
  <section class="inner-page studio desk">
    <h1>Review desk</h1>
    <p class="hint">
      Private workspace · Local previews only. Sending and scheduling are unavailable here.
    </p>
    <div v-if="isError" role="alert">
      Workspace unavailable. <button @click="refetch()">Try again</button>
    </div>
    <template v-if="data">
      <div class="cluster">
        <button v-for="label in tabs" :key="label" :aria-pressed="tab === label" @click="tab = label">
          {{ label }}
        </button>
      </div>
      <div v-if="tab !== 'Rules' && tab !== 'Referrals'" class="glass studio">
        <label>Filter roles<input v-model="filter" type="search" /></label>
        <label
          >Selected opportunity<select v-model="key">
            <option value="">Choose a listing</option>
            <option v-for="j in options" :key="j.key" :value="j.key">
              {{ j.label }} · {{ j.route }}
            </option>
          </select></label
        >
      </div>
      <Studio v-if="tab === 'Studio'" :role-key="key.startsWith('watch-') ? '' : key" />
      <Rules v-if="tab === 'Rules'" :role-key="key.startsWith('watch-') ? '' : key" />
      <Insights v-if="tab === 'Insights'" :role-key="key.startsWith('watch-') ? '' : key" />
      <Referrals v-if="tab === 'Referrals'" :role-key="key.startsWith('watch-') ? '' : key" />
      <p v-if="key.startsWith('watch-')">
        Watched company · general enquiries only. Select a role for CV or interview preparation.
      </p>
      <template v-if="tab === 'Drafts'">
        <article class="glass studio">
          <h2>Prepare a draft</h2>
          <p>
            Portal-only roles support cover letters. Applications by email need an explicit invitation in
            the listing.
          </p>
          <label
            >Purpose<select v-model="kind">
              <option value="enquiry">General enquiry</option>
              <option value="application">Invited email application</option>
              <option value="cover">Cover letter</option>
            </select></label
          >
          <label
            v-for="(label, k) in {
              recipient: 'Proposed recipient',
              source: 'Contact source',
              reason: 'Reason for contact',
              subject: 'Subject override',
            }"
            :key="k"
            >{{ label }}<input v-model="inputs[k]"
          /></label>
          <label
            >Body override<textarea
              v-model="inputs.body"
              rows="4"
              placeholder="Leave blank for a factual template"
            ></textarea>
          </label>
          <button :disabled="busy || !key" @click="submit('preview')">Preview draft</button>
          <p role="status">{{ issue }}</p>
          <div v-if="preview">
            <h3>{{ preview.subject }}</h3>
            <p>Alternative · {{ preview.alternative }}</p>
            <pre>{{ preview.body }}</pre>
            <p v-for="c in preview.claims" :key="c.text">{{ c.source }} · {{ c.text }}</p>
            <p v-if="preview.attachment">
              CV {{ preview.attachment.version }} · {{ preview.attachment.sha256 }}
            </p>
            <p>{{ preview.holds.join(' ') }}</p>
            <button @click="amend(preview)">Edit text</button>
            <button :disabled="busy" @click="submit('keep')">Keep in review queue</button>
          </div>
        </article>
        <h2>Review queue · {{ data.activeReviews }}</h2>
        <RouterLink v-if="data.enabled" to="/outreach"
          >Open Outreach · {{ data.outreach }} saved</RouterLink
        >
        <p class="hint">All pending draft reviews. Paused drafts remain visible below.</p>
        <details v-for="d in data.items" :key="d.key" class="glass studio">
          <summary>{{ d.company }} · {{ d.status }} · {{ d.subject }}</summary>
          <p>{{ d.at }} · {{ d.recipient || 'No recipient' }} · {{ d.source }} · {{ d.reason }}</p>
          <pre>{{ d.body }}</pre>
          <p>{{ d.attachment?.sha256 }}</p>
          <p>{{ d.holds.join(' ') }}</p>
          <button @click="amend(d)">Revise</button
          ><button :disabled="busy || d.status === 'paused'" @click="submit('pause', d.key)">
            Pause
          </button>
        </details>
        <h2>Inbox</h2>
        <p class="hint">Monitoring disconnected. Reply status is unknown.</p>
        <article v-for="(thread, id) in data.inbox" :key="id">
          <p>{{ thread.holds.join(', ') }}</p>
          <p v-for="e in thread.history" :key="e.observed">{{ e.kind }} · {{ e.observed }}</p>
        </article>
      </template>
    </template>
  </section>
</template>
<style>
.desk {
  overflow-wrap: anywhere;
}
.desk label {
  display: grid;
  gap: 0.3rem;
  min-width: 0;
}
.desk :is(input, textarea, select, button, summary) {
  border: 1px solid color-mix(in srgb, currentColor 35%, transparent);
  padding: 0.65rem;
  border-radius: 0.8rem;
  color: inherit;
  background: transparent;
  max-width: 100%;
  min-width: 0;
  min-height: 44px;
}
.desk :is(button, summary) {
  cursor: pointer;
}
.desk button:hover,
.desk button[aria-pressed='true'] {
  background: color-mix(in srgb, currentColor 10%, transparent);
}
.desk button:disabled {
  opacity: 0.55;
  cursor: default;
}
.desk pre {
  white-space: pre-wrap;
  font: inherit;
}
.desk option {
  background: Canvas;
  color: CanvasText;
}
</style>
