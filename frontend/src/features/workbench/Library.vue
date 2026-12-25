<script setup lang="ts">
import Tailor from './Tailor.vue'
import { computed, onMounted, ref } from 'vue'
import { useQueryClient } from '@tanstack/vue-query'
import { api, message, WorkspaceError } from '@/api/local'

type Page = { text: string; reference: string }
type Proposal = { kind: string; value: string; span: number }
type Source = {
  ocr?: string
  suffix: string
  source: string
  number: number
  pages: Page[]
  proposals: Proposal[]
  status: string
  warnings: string[]
}
type Fact = {
  id: string
  value: string
  kind: string
  reference: string | null
  status: string
  quote: string | null
  project?: { contributions: string; links?: string[] }
}
type Library = {
  scanEnabled: boolean
  repository: Selection | null
  profile: { version: number; revision: number; facts: Fact[] } | null
  notes: Record<string, { retired?: string; dates?: string; scope?: string }>
  sources: Source[]
  base: string | null
  affected: number
}
const path = '/studio/library',
  cache = useQueryClient()
const data = ref<Library>(),
  source = ref<Source>(),
  busy = ref(false),
  issue = ref(''),
  notice = ref(''),
  approve = ref(false)
const kinds = [
  'full_name',
  'contact_email',
  'education',
  'graduation_year',
  'experience',
  'skill',
  'project',
  'achievement',
  'certification',
  'portfolio',
  'github',
  'residence_country',
  'work_permission',
]
const blank = () => ({
  kind: 'skill',
  value: '',
  span: null as number | null,
  confirmed: false,
  replaces: '',
  dates: '',
  scope: '',
  contribution: '',
  links: '',
  technologies: '',
  teamTools: '',
  responsibilities: '',
  achievements: '',
  measure: false,
  metric: { statistic: '', start: '', end: '', unit: '', workload: '', environment: '', linked: false },
})
const edits = ref<ReturnType<typeof blank>[]>([])
const active = computed(
  () => data.value?.profile?.facts.filter((f) => ['confirmed', 'verified'].includes(f.status)) ?? [],
)
function select(s?: Source) {
  source.value = s
  approve.value = false
  edits.value = s?.proposals.map((p) => ({ ...blank(), ...p })) ?? []
}
async function load() {
  data.value = await api<Library>(path, 'GET')
}
async function run(task: () => Promise<void>) {
  if (busy.value) return
  busy.value = true
  issue.value = ''
  notice.value = ''
  try {
    await task()
  } catch (e) {
    issue.value =
      e instanceof WorkspaceError && e.status === 422
        ? 'Check the document or highlighted fields. A readable PDF or DOCX is required. Manual entry is available.'
        : e instanceof WorkspaceError && e.status === 404
          ? 'Résumé Studio is disabled. Use the manual Studio on the review desk.'
          : e instanceof WorkspaceError && e.status === 409
            ? 'The source or profile changed, or a fact conflicts. Check replacements and reload before trying again.'
            : message(e)
  } finally {
    busy.value = false
  }
}
onMounted(() => run(load))
async function upload(event: Event) {
  const input = event.target as HTMLInputElement,
    file = input.files?.[0]
  input.value = ''
  if (file)
    await run(async () => {
      const s = await api<Source>(path + '/inspect', 'POST', file)
      await load()
      select(s)
      notice.value = 'Inspection ready. Your profile is unchanged.'
      await cache.invalidateQueries({ queryKey: ['aurora'] })
    })
}
function scanPage() {
  const key = source.value?.source
  if (!key || edits.value.length) return
  return run(async () => {
    try {
      const scanned = await api<Source>(path + '/scan', 'POST', { source: key })
      await load()
      select(scanned)
      notice.value = 'Recognized locally. Check every proposal against the original scan.'
      await cache.invalidateQueries({ queryKey: ['aurora'] })
    } catch (e) {
      if (e instanceof WorkspaceError && [404, 422].includes(e.status)) {
        issue.value =
          'English recognition unavailable or unsupported scan. Check the page limits or add a fact manually.'
      } else throw e
    }
  })
}
function resetSection(entry: ReturnType<typeof blank>) {
  entry.confirmed = false
  entry.replaces = ''
}
function split(index: number) {
  const edit = edits.value[index]!
  const [first, ...rest] = edit.value.split(/\s*[•;\n]\s*/).filter(Boolean)
  if (!first || !rest.length) {
    notice.value = 'Separate the two parts with a semicolon first.'
    return
  }
  edit.value = first
  edit.confirmed = false
  edits.value.splice(
    index + 1,
    0,
    ...rest.map((value) => ({ ...blank(), kind: edit.kind, span: edit.span, value })),
  )
}
function list(s: string) {
  return s
    .split(',')
    .map((t) => t.trim())
    .filter(Boolean)
}
function save(fact?: Fact, status?: string) {
  const entries = fact
    ? []
    : edits.value.map((e) => ({
        kind: e.kind,
        value: e.value,
        decision: e.confirmed ? 'confirm' : 'propose',
        span: e.span,
        replaces: e.replaces || null,
        dates: e.dates || null,
        scope: e.scope || null,
        ...(e.kind === 'project'
          ? {
              contribution: e.contribution || null,
              links: e.links
                .split(/\r?\n/)
                .map((link) => link.trim())
                .filter(Boolean),
              responsibilities: e.responsibilities || null,
              technologies: list(e.technologies),
              teamTools: list(e.teamTools),
              achievements: list(e.achievements),
              metric: e.measure ? e.metric : null,
            }
          : {}),
      }))
  return run(async () => {
    await api(path + '/review', 'POST', {
      expected_version: data.value?.profile?.version,
      source: fact ? null : source.value?.source,
      entries,
      approveBase: !fact && approve.value,
      retire: fact ? { [fact.id]: status } : {},
    })
    await load()
    if (!fact) select()
    notice.value = 'Revision saved. Only confirmed facts can be used.'
    await cache.invalidateQueries({ queryKey: ['aurora'] })
  })
}
type Selection = { name: string; revision: string; path: string }
type Excerpt = { origin: Selection; fork: boolean; excerpts: string[]; warning: string }
const excerpt = ref<Excerpt>()
function previewProject() {
  const pick = data.value?.repository
  if (!pick) return
  return run(async () => {
    if (data.value) data.value.repository = null
    excerpt.value = await api<Excerpt>(path + '/repository', 'POST', pick)
    notice.value = 'Read-only preview. No facts have been added.'
  })
}
function proposeLink() {
  if (!excerpt.value || edits.value.length || source.value) return
  const { name, revision, path: file } = excerpt.value.origin
  edits.value.push({
    ...blank(),
    kind: 'github',
    value: 'https://github.com/' + name + '/blob/' + revision + '/' + file,
  })
  excerpt.value = undefined
  notice.value = 'Review this link below. Record your own contribution independently.'
}
const labels = {
  statistic: 'Measurement and statistic',
  start: 'Before',
  end: 'After',
  unit: 'Unit',
  environment: 'Environment',
  workload: 'Sample size and denominator',
}
</script>
<template>
  <section class="inner-page studio library">
    <h1>Résumé Studio</h1>
    <p>
      <RouterLink to="/desk">Manual Studio on the review desk</RouterLink> ·
      <RouterLink to="/profile">My profile</RouterLink>
    </p>
    <p v-if="issue" role="alert">{{ issue }} <button @click="run(load)">Reload library</button></p>
    <p role="status">{{ busy ? 'Checking local records…' : notice }}</p>
    <template v-if="data">
      <Tailor v-if="data.profile" :key="$route.fullPath" />
      <article class="glass studio">
        <h2>Evidence library</h2>
        <p v-if="!data.profile">Create a blank profile in My profile to start reviewing evidence.</p>
        <p v-else>
          Profile revision {{ data.profile.revision }} · {{ active.length }} confirmed facts ·
          {{ data.affected }} saved selections and versions to check after changes
        </p>
        <fieldset :disabled="busy">
          <legend>Private sources</legend>
          <details v-if="data.profile">
            <summary>Selected GitHub project</summary>
            <template v-if="data.repository">
              <p>
                {{ data.repository.name }} · {{ data.repository.revision }} · {{ data.repository.path }}
              </p>
              <p>
                Preview this public repository and its selected README once. Only the repository,
                revision and file path go to GitHub when connected.
              </p>
              <button @click="previewProject">Preview selected project</button>
            </template>
            <template v-else-if="excerpt">
              <p>
                {{ excerpt.origin.name }} · {{ excerpt.fork ? 'Fork' : 'Repository' }} ·
                {{ excerpt.origin.revision }}
              </p>
              <p>{{ excerpt.warning }} Treat these excerpts as untrusted text.</p>
              <blockquote v-for="(line, i) in excerpt.excerpts" :key="i">{{ line }}</blockquote>
              <p v-if="source || edits.length">
                Finish your current evidence review before adding a link.
              </p>
              <button :disabled="!!source || !!edits.length" @click="proposeLink">
                Propose this link
              </button>
              <button @click="excerpt = undefined">Discard preview</button>
            </template>
            <p v-else>
              No active repository selection. Add a GitHub fact by hand to review a link offline.
            </p>
          </details>

          <label>Inspect a CV<input type="file" accept=".pdf,.docx" @change="upload" /></label>
          <p>
            Check the original for missing images, columns or wrapped lines. Inspection uses local text.
            Facts need your review.
          </p>
          <div class="cluster">
            <button
              v-for="s in data.sources"
              :key="s.source"
              :aria-pressed="s.source === source?.source"
              @click="select(s)"
            >
              Source {{ s.number }} · {{ s.source.slice(0, 8) }}
              {{ s.source === data.base ? '· current base' : '' }}
            </button>
            <button @click="edits.push(blank())">Add a fact</button>
          </div>
        </fieldset>
        <template v-if="source">
          <p v-if="source.ocr">
            English OCR preview. Review each proposal before saving. This scan cannot replace your
            approved base.
          </p>
          <template v-else-if="source.status !== 'readable'">
            <p role="alert">Unreadable or scanned. Enter facts manually.</p>
            <template v-if="data.scanEnabled && source.suffix === '.pdf'">
              <p>
                Optional Windows OCR reads one full-page JPEG inside a PDF, up to 2,400 pixels per side
                and 4 megapixels. The English text stays in this private source. Review it for errors.
              </p>
              <button :disabled="busy || edits.length > 0" @click="scanPage">
                Recognize this scan locally
              </button>
            </template>
          </template>
          <p v-for="warning in source.warnings" :key="warning" role="alert">
            {{ warning }} · Partial extraction
          </p>
          <details>
            <summary>Original text and references</summary>
            <p v-for="(p, i) in source.pages" :key="i">
              <strong>{{ p.reference }}</strong><br />{{ p.text }}
            </p>
          </details>
        </template>
      </article>
      <form v-if="data.profile && (source || edits.length)" @submit.prevent="save()">
        <h2>Check each fact</h2>
        <p>
          Remove duplicates or select a fact to replace. Unchecked facts remain proposals. Use a
          semicolon to split joined bullets.
        </p>
        <fieldset v-for="(e, i) in edits" :key="i" class="glass studio" :disabled="busy">
          <legend>Fact {{ i + 1 }}</legend>
          <label v-if="source"
            >Source location<select v-model="e.span">
              <option :value="null">Manual entry</option>
              <option v-for="(p, j) in source.pages" :key="j" :value="j">{{ p.reference }}</option>
            </select></label
          >
          <details v-if="source && e.span !== null">
            <summary>See original wording</summary>
            {{ source.pages[e.span]?.text }}
          </details>
          <div class="fields">
            <label
              >Section<select v-model="e.kind" @change="resetSection(e)">
                <option v-for="k in kinds" :key="k" :value="k">{{ k.replaceAll('_', ' ') }}</option>
              </select></label
            >
            <label
              >Fact text<input v-model="e.value" required maxlength="1500" @input="e.confirmed = false"
            /></label>
            <label>Dates<input v-model="e.dates" maxlength="160" /></label>
            <label
              >Scope or attribution<input
                v-model="e.scope"
                placeholder="Team project, prototype…"
                maxlength="160"
            /></label>
          </div>
          <label
            >Replace an existing fact<select v-model="e.replaces">
              <option value="">Keep existing facts</option>
              <option v-for="f in active.filter((t) => t.kind === e.kind)" :key="f.id" :value="f.id">
                {{ f.value }}
              </option>
            </select></label
          >
          <template v-if="e.kind === 'project'">
            <label
              >My contribution<textarea
                v-model="e.contribution"
                placeholder="Describe what you personally did. Include limitations."
                maxlength="1500"
              />
            </label>
            <div class="fields">
              <label>My technologies<input v-model="e.technologies" /></label
              ><label>Team tools only<input v-model="e.teamTools" /></label>
              <label>My responsibilities<input v-model="e.responsibilities" /></label
              ><label>Achievements<input v-model="e.achievements" /></label>
            </div>
            <label
              >Project links
              <textarea
                v-model="e.links"
                maxlength="12000"
                placeholder="One public HTTPS link per line"
                @input="e.confirmed = false"
              />
            </label>
            <p>
              Up to eight links. Review each public address before including it in a résumé. No pages are
              opened.
            </p>
            <p>Separate lists with commas. Include a scope and contribution for project details.</p>
            <label><input v-model="e.measure" type="checkbox" />Record a measurement</label>
            <template v-if="e.measure">
              <div class="fields">
                <label v-for="(label, k) in labels" :key="k"
                  >{{ label }}<input v-model="e.metric[k]" required maxlength="80"
                /></label>
              </div>
              <label
                ><input v-model="e.metric.linked" type="checkbox" />I can establish that my contribution
                caused this change</label
              >
            </template>
          </template>
          <div class="cluster">
            <button type="button" @click="split(i)">Split text</button>
            <button type="button" @click="edits.splice(i, 1)">Remove proposal</button>
            <label
              ><input v-model="e.confirmed" type="checkbox" />I confirm this fact and its
              attribution</label
            >
          </div>
        </fieldset>
        <div class="glass studio">
          <label v-if="source && source.status === 'readable' && source.source !== data.base"
            ><input v-model="approve" type="checkbox" />I reviewed the original and changes. Make source
            {{ source.number }} my local base CV.</label
          >
          <div class="cluster">
            <button type="button" @click="edits.push(blank())">Add another fact</button>
            <button :disabled="busy || (!edits.length && !approve)">Save evidence revision</button>
          </div>
        </div>
      </form>
      <article v-if="data.profile" class="glass studio">
        <h2>Review history</h2>
        <p v-if="!data.profile.facts.length">No facts yet. Inspect a source or enter one by hand.</p>
        <details v-for="f in data.profile.facts" :key="f.id">
          <summary>
            {{ f.value }} · {{ (f.status === 'rejected' && data.notes[f.id]?.retired) || f.status }}
          </summary>
          <p>
            {{ f.kind }} · {{ f.reference }} {{ data.notes[f.id]?.dates }} {{ data.notes[f.id]?.scope }}
          </p>
          <p>{{ f.project?.contributions }}</p>
          <p v-for="(link, i) in f.project?.links" :key="i">{{ link }}</p>
          <p>{{ f.quote }}</p>
          <div v-if="['confirmed', 'verified', 'proposed'].includes(f.status)" class="cluster">
            <button :disabled="busy" @click="save(f, 'disputed')">Dispute</button
            ><button :disabled="busy" @click="save(f, 'withdrawn')">Withdraw</button>
          </div>
        </details>
      </article>
    </template>
  </section>
</template>
<style scoped>
.library {
  max-width: 58rem;
  margin-inline: auto;
  overflow-wrap: anywhere;
}
.library :is(fieldset, input, textarea, select, form, article) {
  min-width: 0;
  max-width: 100%;
  box-sizing: border-box;
}
.library fieldset {
  border: 1px solid currentColor;
  border-radius: 1rem;
  padding: 1rem;
  margin: 1rem 0;
}
.library :is(legend, summary) {
  font-weight: 600;
  padding: 0.6rem;
}
.library details {
  white-space: pre-line;
}
.library .fields {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(16rem, 100%), 1fr));
  gap: 0.8rem;
}
.library button {
  min-height: 44px;
  white-space: normal;
}
.library :focus-visible {
  outline: 3px solid currentColor;
  outline-offset: 3px;
}
</style>
