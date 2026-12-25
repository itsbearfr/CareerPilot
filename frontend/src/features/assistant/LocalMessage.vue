<script setup lang="ts">
import { ref } from 'vue'
import { api, stamp } from '@/api/local'
import { useConversation, type Citation, type Message } from '@/stores/conversation'
const props = defineProps<{ turn: Message; zone: string; latest: boolean; outreach?: boolean }>()
defineEmits<{ ask: [value: string] }>()
const chat = useConversation()
const record = ref<{
  title: string
  company: string
  description: string
  pay: string
  location: string
  skills: string[]
  revision: string
}>()
const expanded = ref<Record<string, boolean>>({ matches: true })
function toggle(event: Event, name: string) {
  expanded.value[name] =
    event.currentTarget instanceof window.HTMLElement && event.currentTarget.hasAttribute('open')
}
const selected = ref('')
const issue = ref('')
const readable = (s: string) => s.replaceAll('_', ' ')
async function evidence(c: Citation) {
  selected.value = c.key
  issue.value = ''
  record.value = undefined
  const thread = chat.thread
  try {
    const response = await api<NonNullable<typeof record.value>>(
      '/assistant/evidence?' + new window.URLSearchParams({ turn: props.turn.id ?? '', key: c.key }),
      'GET',
    )
    if (thread === chat.thread && selected.value === c.key) record.value = response
  } catch {
    if (selected.value === c.key) issue.value = 'This evidence changed or is unavailable. Search again.'
  }
}
function choose(c: Citation) {
  chat.context = { kind: 'role', key: c.key, label: c.title + ' · ' + c.company }
  chat.cleared = false
}
function profile() {
  chat.opened = false
}
const destinations = new Map([
  ['automations', 'Automations'],
  ['desk', 'Review desk'],
  ['discover', 'Discover'],
  ['applications', 'Applications'],
  ['profile', 'Profile'],
  ['saved', 'Saved'],
  ['calendar', 'Calendar'],
])
const copied = ref('')
async function copy(text: string) {
  try {
    await window.navigator.clipboard.writeText(text)
    copied.value = 'Copied'
  } catch {
    copied.value = 'Select the text to copy manually.'
  }
}
</script>
<template>
  <article>
    <p class="question">{{ turn.question }}</p>
    <div class="message-meta">
      <strong>{{ turn.kind }}</strong>
      <time v-if="turn.at" :datetime="turn.at">{{
        stamp(turn.at, zone, { dateStyle: 'medium', timeStyle: 'short' })
      }}</time>
    </div>
    <p v-for="update in turn.updates" :key="update.key" class="reference">
      Listing updated · {{ update.title }}. This answer uses an earlier version. Review the current
      listing in Discover.
    </p>
    <p class="reference" v-if="turn.context">{{ turn.context.kind }} · {{ turn.context.label }}</p>
    <strong v-if="turn.steps?.some((s) => s.tool === 'fit' && s.status === 'complete')"
      >Eligibility and evidence gaps</strong
    >
    <!-- Only plain text, line breaks, bullets and strong emphasis. No HTML or links. -->
    <div v-for="(line, i) in turn.text.split('\n')" :key="i" class="line">
      <template v-for="(part, j) in line.replace(/^[-*] /, '• ').split(/(\*\*[^*]+\*\*)/g)" :key="j"
        ><strong v-if="j % 2">{{ part.slice(2, -2) }}</strong
        ><template v-else>{{ part }}</template></template
      >
    </div>
    <details v-if="turn.steps?.length" class="reference">
      <summary>Local tools · {{ turn.outcome }}</summary>
      <ol>
        <li v-for="step in turn.steps" :key="step.tool">
          {{ readable(step.tool) }} · {{ step.status }}
        </li>
      </ol>
    </details>
    <RouterLink
      v-if="turn.handoff && destinations.has(turn.handoff)"
      :to="{
        path: '/' + turn.handoff,
        query:
          turn.handoff === 'automations'
            ? { turn: turn.id }
            : turn.handoff === 'calendar' && turn.context?.kind === 'role'
              ? { prepare: '1', role: turn.context.key }
              : turn.handoff === 'calendar' && turn.context?.kind === 'application'
                ? { prepare: '1', application: turn.context.key }
                : {},
      }"
      @click="profile"
    >
      Open {{ destinations.get(turn.handoff) }}
    </RouterLink>
    <section v-if="turn.groups" class="results" role="group" aria-label="Search evidence">
      <p>Page {{ turn.page }} · Inference only · Verify availability</p>
      <details
        v-for="(items, name) in turn.groups"
        :key="name"
        :open="expanded[name]"
        @toggle="toggle($event, name)"
      >
        <summary>
          {{ name === 'review' ? 'Missing evidence' : name === 'excluded' ? 'Excluded' : 'Matches' }} ·
          {{ turn.totals?.[name] }}
        </summary>
        <ol v-if="expanded[name]">
          <li v-for="item in items" :key="item.key" class="reference">
            <strong>{{ item.title }} · {{ item.company }}</strong>
            <p>{{ item.pay }} · {{ readable(item.eligibility) }}</p>
            <p>{{ item.python ? 'Mentions Python' : 'No Python mention found' }}</p>
            <p>{{ item.reasons.map(readable).join(' · ') }}</p>
            <details>
              <summary>Fit and readiness</summary>
              <p>
                Skill overlap {{ item.technical ?? 'unknown' }} · Project signals {{ item.projects }}
              </p>
              <p>{{ item.preference.join(' · ') || 'No preference overlap recorded' }}</p>
              <p>Priority {{ item.priority }} · {{ readable(item.readiness) }}</p>
            </details>
          </li>
        </ol>
      </details>
    </section>
    <ul v-else-if="turn.kind === 'Recommendation'">
      <li v-for="(row, i) in turn.rows" :key="i" class="reference">
        <strong>{{ row[0] }}</strong>
        <p>{{ row.slice(1).filter(Boolean).join(' · ') }}</p>
      </li>
    </ul>
    <table v-else-if="turn.rows.length" :aria-label="turn.kind + ' details'">
      <tbody>
        <tr v-for="(row, i) in turn.rows" :key="i">
          <th scope="row">{{ row[0] }}</th>
          <td v-for="(cell, j) in row.slice(1)" :key="j">{{ cell ?? 'Not recorded' }}</td>
        </tr>
      </tbody>
    </table>
    <details v-if="turn.filters && !turn.groups">
      <summary>Active search filters</summary>
      <p v-for="(value, k) in turn.filters" :key="k">{{ readable(String(k)) }} · {{ value }}</p>
    </details>
    <details
      v-if="turn.sources?.length || turn.profileEvidence"
      class="evidence"
      @toggle="toggle($event, 'sources')"
    >
      <summary>Check evidence</summary>
      <template v-if="expanded.sources">
        <div v-for="source in turn.sources" :key="source.key" class="reference">
          <p>{{ source.label }} · {{ source.at || 'Date unknown' }} · {{ source.revision }}</p>
          <button :disabled="chat.busy" @click="evidence(source)">
            View {{ source.title }} · {{ source.company }}
          </button>
          <template v-if="selected === source.key">
            <p v-if="issue" role="alert">{{ issue }}</p>
            <article v-else-if="record">
              <strong>{{ record.title }} · {{ record.company }}</strong>
              <p>{{ record.location }} · {{ record.pay }}</p>
              <p>{{ record.description }}</p>
              <p>{{ record.skills?.join(' · ') }}</p>
              <button :disabled="chat.busy" @click="choose(source)">Use this role</button>
              <button @click="selected = ''">Back to conversation</button>
            </article>
            <p v-else role="status">Reading local evidence…</p>
          </template>
        </div>
        <p v-if="turn.profileVersion">Profile version {{ turn.profileVersion }}</p>
        <p v-for="fact in turn.profileEvidence" :key="fact.id">
          {{ fact.label }} · {{ fact.status }} · {{ fact.source }}
        </p>
        <RouterLink to="/profile" @click="profile">Review profile evidence</RouterLink>
      </template>
    </details>
    <div class="actions" v-if="latest && turn.filters">
      <button
        v-for="prompt in ['Undo filter', 'Reset filters', 'Next page']"
        :key="prompt"
        :disabled="chat.busy"
        @click="$emit('ask', prompt)"
      >
        {{ prompt }}
      </button>
    </div>
    <p v-if="turn.binding" class="reference">
      Preview {{ turn.binding.slice(0, 12) }} · Historical copy. Recheck before use.
    </p>
    <RouterLink
      v-if="turn.local && turn.binding && turn.id && turn.context?.kind === 'role'"
      :to="{ path: '/studio', query: { key: turn.context.key, turn: turn.id } }"
      @click="profile"
      >Open in Résumé Studio</RouterLink
    >
    <section class="draft" v-if="turn.draft">
      <strong>Unsent draft · {{ turn.draft.company }}</strong>
      <p>To · {{ turn.draft.recipient || 'Unverified recipient' }}</p>
      <p>Subject · {{ turn.draft.subject }}</p>
      <p class="letter">{{ turn.draft.body }}</p>
      <p>
        Résumé · {{ turn.draft.resume ? 'Selected #' + turn.draft.resume : 'None selected' }} · No
        attachment
      </p>
      <strong>Exact approval required · Sending disabled</strong>
      <p v-if="outreach && turn.local && turn.id && turn.context?.kind === 'role'">
        <RouterLink
          :to="{ path: '/outreach', query: { key: turn.context.key, turn: turn.id } }"
          @click="profile"
          >Open in Outreach</RouterLink
        >
      </p>
    </section>
    <div class="message-meta">
      <span>{{ turn.source || 'Original conversation' }}</span><button
        @click="copy(turn.draft?.body ?? turn.text)"
      >
        Copy {{ turn.draft ? 'draft' : 'response' }}</button
      ><span role="status">{{ copied }}</span>
    </div>
  </article>
</template>
<style scoped>
summary,
button {
  min-height: 36px;
  cursor: pointer;
  padding: 6px 4px;
}
summary {
  font-weight: 600;
}
.actions {
  display: flex;
  gap: 6px;
  flex-wrap: wrap;
}
.evidence button,
.actions button,
a {
  color: var(--accent);
  overflow-wrap: anywhere;
}
.results ol {
  padding-inline-start: 20px;
}

article {
  padding: 16px 0;
  border-bottom: 1px solid var(--line);
  line-height: 1.65;
}
.question,
.draft,
.reference {
  border-radius: var(--radius);
  padding: 12px 16px;
  margin-bottom: 12px;
}
.question {
  background: var(--active);
  margin-left: auto;
  width: fit-content;
  max-width: 90%;
  white-space: pre-wrap;
}
.reference,
.draft {
  border: 1px solid var(--edge);
  background: var(--field);
}
.draft {
  margin-top: 12px;
}
.letter {
  white-space: pre-wrap;
  margin: 12px 0;
}
.line {
  min-height: 0.8em;
}
.message-meta {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 4px 12px;
  color: var(--muted);
  font-size: var(--small);
  margin: 6px 0;
}
strong,
.message-meta button {
  color: var(--accent);
}
table {
  margin-block: 12px;
  width: 100%;
  text-align: left;
}
th,
td {
  padding: 6px;
  border-bottom: 1px solid var(--line);
}
</style>
