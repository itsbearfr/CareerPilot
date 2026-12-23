<script setup lang="ts">
import { ref, watch } from 'vue'
import { useQuery } from '@tanstack/vue-query'
import { api } from '@/api/local'
import { useLocal } from './useLocal'
defineProps<{ roleKey: string }>()
type Rule = {
  zone: string
  cadence: string
  hour: number
  minute: number
  steps: string[]
  spec: { mode: string; amount: number | null; limit: number; lookback: number; after: string | null }
  capacity: number
  expires_days: number
}
type Row = { company: string; reasons: string[] }
type Preview = {
  stamp: string
  next: string
  history_missing: boolean
  content: string[]
  review: Row[]
  excluded: Row[]
}
const { run, busy, issue } = useLocal()
const { data } = useQuery({
  queryKey: ['aurora', 'rules'],
  queryFn: ({ signal }) =>
    api<{
      automations?: boolean
      templates: Record<string, string[]>
      rules: Record<string, { revision: number; rule: Rule; status: string; audit: unknown[] }>
      runs: { id: string; at: string; items: number }[]
    }>('/rules', 'GET', undefined, signal),
  gcTime: 0,
})
const prompt = ref(
    'Every weekday at 8 AM India time, find remote AI and backend internships open to students in India graduating in 2028. Require at least ₹25,000 per month. Exclude companies I contacted in the last 30 days. Prepare drafts for my best five matches and let me review them.',
  ),
  uid = ref(''),
  preview = ref<Preview>(),
  rule = ref<Rule>(),
  notice = ref('')
watch(rule, () => (preview.value = undefined), { deep: true, flush: 'sync' })
async function interpret() {
  uid.value = ''
  rule.value = await run<Rule>('/rules', { action: 'compile', prompt: prompt.value }, 'POST', false)
}
function start(label: string, steps: string[]) {
  uid.value = ''
  rule.value = {
    steps,
    zone: 'UTC',
    cadence: label.startsWith('Weekly') ? 'weekly' : 'weekday',
    hour: 8,
    minute: 0,
    capacity: 5,
    expires_days: 30,
    spec: {
      mode: '',
      amount: null,
      limit: 10,
      lookback: 0,
      after:
        label === 'Recently posted'
          ? new Date(Date.now() - 7 * 86400000).toISOString().slice(0, 10)
          : null,
    },
  }
}
function revise(id: string, r: Rule) {
  uid.value = id
  rule.value = JSON.parse(JSON.stringify(r))
}
async function act(action: string, id = uid.value) {
  notice.value = ''
  const result = await run<Preview>(
    '/rules',
    {
      action,
      uid: id,
      rule: ['save', 'preview'].includes(action) ? rule.value : null,
      stamp: preview.value?.stamp ?? '',
    },
    'POST',
    action !== 'preview',
  )
  if (!result) return
  if (action === 'preview') {
    preview.value = result
    return
  }
  notice.value = 'Local record updated. No schedules enabled.'
  preview.value = undefined
  rule.value = undefined
  uid.value = ''
}
</script>
<template>
  <article class="glass studio">
    <h2>Automation builder</h2>
    <RouterLink v-if="data?.automations" to="/automations">Open Automations</RouterLink>
    <p>Simulations only. No background timer, sending, or application access.</p>
    <label>Describe a weekday draft review<textarea v-model="prompt" rows="5"></textarea></label>
    <button :disabled="busy" @click="interpret">Interpret request</button>
    <div class="cluster">
      <button
        v-for="(steps, label) in data?.templates"
        :key="label"
        @click="start(String(label), steps)"
      >
        {{ label }}
      </button>
    </div>
    <form v-if="rule" class="studio" @submit.prevent="act('preview')">
      <label
        >Steps<select v-model="rule.steps">
          <option v-for="steps in data?.templates" :key="steps.join()" :value="steps">
            {{ steps.join(' → ') }}
          </option>
        </select></label
      >
      <label>Timezone<input v-model="rule.zone" required /></label>
      <label
        >Frequency<select v-model="rule.cadence">
          <option v-for="item in ['weekday', 'daily', 'weekly']" :key="item">{{ item }}</option>
        </select></label
      >
      <div class="cluster">
        <label>Hour<input v-model.number="rule.hour" type="number" min="0" max="23" /></label
        ><label>Minute<input v-model.number="rule.minute" type="number" min="0" max="59" /></label>
        <label>Capacity<input v-model.number="rule.capacity" type="number" min="1" max="20" /></label
        ><label
          >Expires in days<input v-model.number="rule.expires_days" type="number" min="1" max="90"
        /></label>
        <label>Contact lookback<input v-model.number="rule.spec.lookback" type="number" /></label
        ><label>Result limit<input v-model.number="rule.spec.limit" type="number" max="50" /></label>
      </div>
      <label
        >Work mode<select v-model="rule.spec.mode">
          <option value="">Any</option>
          <option>remote</option>
          <option>hybrid</option>
          <option>onsite</option>
        </select></label
      >
      <details>
        <summary>Interpreted filters</summary>
        <pre>{{ JSON.stringify(rule.spec, null, 2) }}</pre>
      </details>
      <button :disabled="busy">Preview rule</button>
    </form>
    <section v-if="preview">
      <p>Next example · {{ preview.next }} · UTC</p>
      <p v-if="preview.history_missing">Contact history unavailable. Affected drafts held.</p>
      <pre v-for="line in preview.content" :key="line">{{ line }}</pre>
      <p v-if="!preview.content.length">No output for the current inputs.</p>
      <p
        v-for="item in [...preview.review, ...preview.excluded]"
        :key="item.company + item.reasons.join()"
      >
        {{ item.company }} · {{ item.reasons.join(', ') }}
      </p>
      <button :disabled="busy" @click="act('save')">Save inactive</button>
    </section>
    <p role="status">{{ issue || notice }}</p>
    <h3>Saved rules</h3>
    <section v-for="(r, id) in data?.rules" :key="id">
      <p>
        {{ r.rule.steps.join(' → ') }} · v{{ r.revision }} · {{ r.status }} · {{ r.rule.zone }} ·
        {{ r.audit.length }} changes
      </p>
      <div v-if="r.status !== 'cancelled'" class="cluster">
        <button @click="revise(String(id), r.rule)">Revise</button>
        <button
          v-for="a in r.status === 'paused' ? ['resume', 'cancel'] : ['simulate', 'pause', 'cancel']"
          :key="a"
          :disabled="busy"
          @click="act(a, String(id))"
        >
          {{ a }}
        </button>
      </div>
    </section>
    <p v-for="r in data?.runs" :key="r.id">Simulated · {{ r.at }} · {{ r.items }} outputs · 0 sends</p>
  </article>
</template>
