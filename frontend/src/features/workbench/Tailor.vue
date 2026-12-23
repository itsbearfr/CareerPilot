<script lang="ts">
// Session memory only. Never serialize private drafts into web storage.
type Row = {
  id: string
  fact: string
  field: string
  section: string
  project: string
  source: string
  original: string
  suggestion: string
  options: string[]
  reason: string
  position: number
  priority: number
}
type Decision = { id: string; action: 'accept' | 'reject' | 'edit' | 'omit'; text: string }
type Page = {
  key: string
  pasted: string
  turn: string | null
  preset: string
  hint: number
  binding: string
  role: string
  jobRevision: string
  revision: number
  base: { version: number } | null
  rows: Row[]
  choices: Decision[]
  blocks: { style: string; text: string }[]
  coverage: {
    level: string
    term: string
    status: string
    covered: boolean
    source: string
    detail: string[]
    question: string
  }[]
  assessment: { eligibility: string; fit: string[]; readiness: string; holds?: string[] }
}
type Saved = { id: string; number: number; page: Page; stale?: boolean }
const buffer = new Map<string, { page: Page; choices: Decision[]; saved?: Saved }>()
window.addEventListener('aurora-expired', () => buffer.clear())
</script>
<script setup lang="ts">
import ExportHistory from './ExportHistory.vue'
import { computed, onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import { useQueryClient } from '@tanstack/vue-query'
import { api, message, scope, WorkspaceError } from '@/api/local'
const route = useRoute(),
  cache = useQueryClient(),
  path = '/studio/draft'
const busy = ref(false),
  notice = ref(''),
  issue = ref(''),
  jd = ref(''),
  preset = ref('ai'),
  page = ref<Page>(),
  saved = ref<Saved>(),
  choices = ref<Decision[]>([]),
  undo = ref<Decision[][]>([]),
  dirty = ref(false)
const versions = ref<{ id: string; role: string; number: number; revision: number; preset: string }[]>(
  [],
)
const key = computed(() => String(route.query.key ?? '')),
  turn = computed(() => String(route.query.turn ?? '') || null)
const memory = JSON.stringify([scope, key.value, turn.value])
function copy<T>(v: T): T {
  return JSON.parse(JSON.stringify(v))
}
const entries = computed(() =>
  choices.value.map((c) => ({ choice: c, row: page.value!.rows.find((r) => r.id === c.id)! })),
)
const plain = computed(() => page.value?.blocks.map((b) => b.text).join('\n') ?? '')
const total = computed(() => page.value?.coverage.filter((c) => c.level === 'required') ?? [])
type Suggestion = {
  binding: string
  order: string[]
  cached: boolean
  reasons: { id: string; fact: string; section: string }[]
}
const advice = ref<Suggestion>()
const available = ref(false)
const proposal = computed(
  () => advice.value?.order.map((id) => entries.value.find((e) => e.row.id === id)!) ?? [],
)
async function suggestOrder() {
  const p = page.value!
  advice.value = undefined
  await run(async () => {
    try {
      const next = await api<Suggestion>(path + '/advice', 'POST', {
        key: p.key,
        pasted: p.pasted,
        turn: p.turn,
        preset: p.preset,
        hint: p.hint,
        binding: p.binding,
        choices: choices.value,
        action: 'check',
      })
      if (
        page.value !== p ||
        next.binding !== p.binding ||
        new Set(next.order).size !== choices.value.length ||
        next.order.length !== choices.value.length ||
        next.order.some((id) => !choices.value.some((c) => c.id === id))
      )
        return
      advice.value = next
      notice.value = 'Review the proposed order. The wording and current draft are unchanged.'
    } catch {
      issue.value =
        'No verified local suggestion. Check the evidence or continue manually. No change was made.'
    }
  })
}
function remember() {
  if (page.value)
    buffer.set(memory, copy({ page: page.value, choices: choices.value, saved: saved.value }))
}
function change(next: Decision[]) {
  undo.value = [...undo.value.slice(-29), copy(choices.value)]
  update(next)
}
function update(next: Decision[]) {
  advice.value = undefined
  choices.value = next
  dirty.value = true
  notice.value = 'Unsaved changes. Check the preview before saving.'
  remember()
}
function decide(i: number, action: Decision['action'], text = '') {
  const next = copy(choices.value)
  next[i] = { id: next[i]!.id, action, text }
  change(next)
}
function move(i: number, delta: number, level: 'section' | 'project' | 'bullet') {
  const rows = entries.value
  const group = (r: Row) => (level === 'section' ? r.section : level === 'project' ? r.project : r.id)
  const picked = rows[i]!.row
  const blocks = [
    ...new Set(
      rows
        .filter(
          (v) =>
            level === 'section' ||
            (level === 'project'
              ? v.row.section === picked.section
              : v.row.section === picked.section && v.row.project === picked.project),
        )
        .map((v) => group(v.row)),
    ),
  ]
  const pos = blocks.indexOf(group(picked))
  const neighbor = blocks[pos + delta]
  if (!neighbor) {
    notice.value = 'Already at the edge of this group.'
    return
  }
  const indices = rows.flatMap((v, j) => ([neighbor, group(picked)].includes(group(v.row)) ? [j] : []))
  const next = copy(choices.value)
  const reordered = indices
    .map((j) => next[j]!)
    .sort(
      (a, b) =>
        blocks.indexOf(group(page.value!.rows.find((r) => r.id === b.id)!)) -
        blocks.indexOf(group(page.value!.rows.find((r) => r.id === a.id)!)),
    )
  next.splice(indices[0]!, indices.length, ...reordered)
  change(next)
}
async function list() {
  versions.value = await api(path, 'GET')
}
function display(p: Page, prior?: Saved) {
  advice.value = undefined
  page.value = p
  choices.value = copy(p.choices)
  undo.value = []
  saved.value = prior
  dirty.value = false
  preset.value = p.preset
  jd.value = p.pasted
  remember()
}
async function run(fn: () => Promise<void>) {
  if (busy.value) return
  busy.value = true
  issue.value = ''
  notice.value = ''
  try {
    await fn()
  } catch (e) {
    issue.value =
      e instanceof WorkspaceError && e.status === 422
        ? 'Wording or order could not be verified. Use a supported option or correct the fact in the library.'
        : e instanceof WorkspaceError && e.status === 409
          ? 'Listing, profile or base changed, or this selection is unavailable. Recheck the role and evidence before starting a fresh draft.'
          : message(e)
  } finally {
    busy.value = false
  }
}
async function open(pasted = false) {
  await run(async () => {
    const p = await api<Page>(path, 'POST', {
      key: pasted ? '' : key.value,
      turn: pasted ? null : turn.value,
      pasted: pasted ? jd.value : '',
      preset: preset.value,
    })
    display(p)
    notice.value = 'Review the suggested order. Original wording is selected.'
  })
}
function review(save = false) {
  const p = page.value!
  return run(async () => {
    const args = {
      key: p.key,
      pasted: p.pasted,
      turn: p.turn,
      preset: p.preset,
      hint: p.hint,
      binding: p.binding,
      choices: choices.value,
    }
    if (save) {
      const s = await api<Saved>(path, 'POST', {
        ...args,
        action: 'save',
        previous: saved.value?.id ?? '',
      })
      display(s.page, s)
      await list()
      await cache.invalidateQueries({ queryKey: ['aurora'] })
      notice.value = 'Saved version ' + s.number
    } else {
      advice.value = undefined
      page.value = await api<Page>(path, 'POST', { ...args, action: 'check' })
      dirty.value = false
      remember()
      notice.value = 'Preview checked against confirmed evidence.'
    }
  })
}
function reopen(id: string, restore = false) {
  return run(async () => {
    const s = await api<Saved>(path, 'POST', { action: restore ? 'restore' : 'reopen', previous: id })
    display(s.page, s)
    if (restore) {
      await list()
      await cache.invalidateQueries({ queryKey: ['aurora'] })
    }
    notice.value = (restore ? 'Restored as version ' : 'Opened version ') + s.number
  })
}
async function init() {
  const last = buffer.get(memory)
  await run(list)
  try {
    available.value = (await api<{ available: boolean }>(path + '/advice', 'GET')).available
  } catch {
    available.value = false
  }
  if (issue.value) return
  if (last) {
    display(last.page, last.saved)
    update(last.choices)
  } else if (key.value) await open()
}
onMounted(init)
</script>
<template>
  <article class="glass studio tailor">
    <h2>Tailor to a role</h2>
    <fieldset :disabled="busy">
      <legend>Choose a target</legend>
      <label
        >Role preset<select v-model="preset">
          <option value="ai">AI engineering</option>
          <option value="backend">Backend / SDE</option>
          <option value="ml">Machine learning</option>
          <option value="data">Data</option>
        </select></label
      >
      <button v-if="key" @click="open()">Start from selected role</button>
      <details>
        <summary>Use a private description</summary>
        <label
          >Pasted description<textarea
            v-model="jd"
            maxlength="12000"
            placeholder="Required: Python, SQL&#10;Preferred: data pipelines"
          />
        </label>
        <button :disabled="!jd.trim()" @click="open(true)">Prepare local draft</button>
      </details>
      <details v-if="versions.length">
        <summary>Saved versions · {{ versions.length }}</summary>
        <button v-for="v in versions" :key="v.id" @click="reopen(v.id)">
          Open version {{ v.number }} · {{ v.role }} · {{ v.preset }} · revision {{ v.revision }}
        </button>
      </details>
    </fieldset>
    <p role="status">{{ busy ? 'Checking evidence…' : notice }}</p>
    <p role="alert" v-if="issue">{{ issue }}</p>
    <template v-if="page">
      <h3>{{ page.role }}</h3>
      <p>
        {{ page.preset.toUpperCase() }} · Base CV {{ page.base?.version ?? 'unselected' }} · Evidence
        revision {{ page.revision }} · Description {{ page.jobRevision.slice(0, 10) }}
      </p>
      <p v-if="saved?.stale" role="alert">
        Historical copy. The listing or source changed. Start again to use current evidence.
      </p>
      <p>
        Eligibility · {{ page.assessment.eligibility }}. Confirmed skill fit ·
        {{ page.assessment.fit.join(', ') || 'None recorded' }}. Readiness ·
        {{ page.assessment.readiness }}
      </p>
      <p v-for="hold in page.assessment.holds" :key="hold">{{ hold }}</p>
      <h4>Required coverage · {{ total.filter((t) => t.covered).length }} of {{ total.length }}</h4>
      <p v-if="dirty">Coverage and preview reflect the last checked selection.</p>
      <p v-if="!total.length">No explicit required skills found. Check the description.</p>
      <details v-for="r in page.coverage" :key="r.term">
        <summary>
          {{ r.term }} · {{ r.level }} · {{ r.status }} {{ r.covered ? '· included' : '' }}
        </summary>
        <p>{{ r.source }} · {{ r.question }}</p>
        <p v-for="d in r.detail" :key="d">{{ d }}</p>
      </details>
      <p v-if="!entries.length">Confirm facts below before building a draft.</p>
      <p v-else-if="!page.rows.some((r) => r.project && r.priority)">
        No relevant project detected. Review manually.
      </p>
      <fieldset v-if="entries.length" :disabled="busy || saved?.stale">
        <legend>Review wording and placement</legend>
        <details>
          <summary>Local AI ordering</summary>
          <p v-if="!available">No pinned local model is configured. Use the ordering controls below.</p>
          <template v-else>
            <p>
              Send the role and up to 24 selected evidence lines to the configured local model. It can
              suggest placement only. Check each source before saving.
            </p>
            <button @click="suggestOrder">Suggest evidence order</button>
            <section v-if="advice">
              <h4>Proposed placement {{ advice.cached ? '· cached' : '' }}</h4>
              <ol>
                <li v-for="{ row, choice } in proposal" :key="row.id">
                  {{ row.section }} · {{ row.original }} · {{ row.source }}
                  <strong v-if="choice.action === 'omit'">Still omitted</strong>
                  <strong v-else-if="advice.reasons.some((r) => r.id === row.id)"
                    >Selected for emphasis</strong
                  >
                </li>
              </ol>
              <button
                v-if="advice.order.some((id, i) => choices[i]?.id !== id)"
                @click="change(proposal.map((item) => item.choice))"
              >
                Apply proposed order
              </button>
              <span v-else>Your order already matches this suggestion.</span>
              <button @click="advice = undefined">Dismiss suggestion</button>
            </section>
          </template>
        </details>

        <p>
          Reject keeps the original. Omit leaves the fact in your library. Use the arrows to pin the
          order for this draft.
        </p>
        <section v-for="({ row: r, choice: c }, i) in entries" :key="c.id" class="decision">
          <div v-if="entries[i - 1]?.row.section !== r.section" class="cluster">
            <h4>{{ r.section }}</h4>
            <button @click="move(i, -1, 'section')">Section up</button
            ><button @click="move(i, 1, 'section')">Section down</button>
          </div>
          <div v-if="r.project && entries[i - 1]?.row.project !== r.project" class="cluster">
            <strong>{{ r.project }}</strong><button @click="move(i, -1, 'project')">Project up</button
            ><button @click="move(i, 1, 'project')">Project down</button>
          </div>
          <p>{{ r.field }} · {{ r.source }} · {{ r.reason }}</p>
          <div class="compare">
            <p><strong>Original</strong><br />{{ r.original }}</p>
            <p><strong>Suggestion</strong><br />{{ r.suggestion }}</p>
          </div>
          <p>
            {{ r.position !== i ? 'Moved · ' : ''
            }}{{
              c.action === 'omit'
                ? 'Omitted'
                : c.action === 'reject'
                  ? 'Original'
                  : c.action === 'edit'
                    ? 'Edited'
                    : 'Accepted'
            }}
          </p>
          <div class="cluster">
            <button @click="decide(i, 'accept')">Accept</button
            ><button @click="decide(i, 'reject')">Reject</button>
            <button @click="decide(i, 'edit', r.options.at(-1)!)">Edit</button
            ><button @click="decide(i, 'omit')">Omit</button>
            <button @click="move(i, -1, 'bullet')">Line up</button
            ><button @click="move(i, 1, 'bullet')">Line down</button>
          </div>
          <template v-if="c.action === 'edit'">
            <label
              >Edited wording<textarea
                :value="c.text"
                @change="decide(i, 'edit', ($event.target as HTMLTextAreaElement).value)"
              />
            </label>
            <p>Supported forms · {{ r.options.join(' / ') }}</p>
          </template>
        </section>
        <div class="cluster">
          <button :disabled="!undo.length" @click="update(undo.pop()!)">Undo</button>
          <button
            @click="change(page.rows.map((r) => ({ id: r.id, action: 'reject' as const, text: '' })))"
          >
            Reset
          </button>
          <button @click="review()">Check preview</button>
          <button :disabled="dirty || !page.blocks.length" @click="review(true)">Save version</button>
          <button v-if="saved" @click="reopen(saved.id, true)">Restore as new version</button>
        </div>
      </fieldset>
      <h3>Document preview</h3>
      <div class="proof">
        <p v-for="(b, i) in page.blocks" :key="i" :class="b.style">{{ b.text }}</p>
      </div>
      <ExportHistory
        v-if="saved"
        :key="saved.id"
        :version="saved.id"
        :binding="saved.page.binding"
        :locked="dirty || saved.stale || JSON.stringify(saved.page.choices) !== JSON.stringify(choices)"
      />
      <label>Plain text in reading order<textarea rows="8" readonly :value="plain" /></label>
    </template>
  </article>
</template>
<style scoped>
.tailor {
  overflow-wrap: anywhere;
}
.tailor fieldset {
  border: 0;
  padding: 0;
  margin: 1rem 0;
  min-width: 0;
}
.tailor summary,
.tailor button {
  min-height: 44px;
  padding: 0.6rem;
  white-space: normal;
  max-width: 100%;
}
.tailor .decision {
  border-top: 1px solid currentColor;
  padding: 1rem 0;
}
.compare {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 1.5rem;
}
.compare p {
  min-width: 0;
  line-height: 1.65;
}
.proof {
  padding: 1.2rem;
  background: #fff;
  color: #182733;
  border-radius: 1rem;
}
.proof p {
  color: inherit;
  line-height: 1.5;
}
.proof .heading,
.proof .project {
  font-weight: 700;
}
@media (max-width: 680px) {
  .compare {
    grid-template-columns: 1fr;
    gap: 0.5rem;
  }
}
</style>
