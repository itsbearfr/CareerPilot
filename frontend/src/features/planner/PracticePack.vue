<script setup lang="ts">
import { ref, watch, computed } from 'vue'
import { useRoute } from 'vue-router'
import { useLocal } from '../workbench/useLocal'
type CV = { version: number; sha256: string; id: string }
type Task = { id: string; day: string; title: string; done: boolean; paused: boolean }
type Pack = {
  summary: string
  companyEvidence: string
  project: string
  version: number
  cv?: CV
  linked: boolean
  missing: string[]
  questions: { text: string; hint: string }[]
  recruiter: string[]
  topics: { topic: string; why: string }[]
  tasks: Task[]
  attempts: { question: number; answer: string; rubric: { criterion: string; observed: boolean }[] }[]
}
type Result = {
  title: string
  stamp: string
  docs: CV[]
  linked?: CV
  pack?: Pack
  cancelled: boolean
  stale: boolean
  versions: number[]
}
import { downloadOriginal } from '@/api/local'
async function inspectCV(cv: CV) {
  try {
    const file = await downloadOriginal(cv.id, cv.sha256)
    const url = window.URL.createObjectURL(file),
      a = document.createElement('a')
    a.href = url
    a.download = 'CV-v' + cv.version + (file.type.includes('pdf') ? '.pdf' : '.docx')
    a.click()
    setTimeout(() => window.URL.revokeObjectURL(url), 1000)
  } catch {
    issue.value = 'The exact CV is unavailable.'
  }
}
const route = useRoute()
const { run, busy, issue } = useLocal()
const state = ref<Result>(),
  choice = ref(''),
  answer = ref(''),
  index = ref(0),
  task = ref<Task>()
const pack = computed(() => state.value?.pack)
const latest = computed(() => pack.value?.attempts.filter((a) => a.question === index.value).at(-1))
const params = computed(() => ({
  event: String(route.query.event || ''),
  role: String(route.query.role || ''),
  application: String(route.query.application || ''),
}))
async function act(action = 'inspect', fields: object = {}) {
  const result = await run<Result>(
    '/preparation',
    { action, ...params.value, choice: choice.value, stamp: state.value?.stamp ?? '', ...fields },
    'POST',
    action !== 'inspect',
  )
  if (result) {
    state.value = result
    task.value = undefined
    answer.value = ''
  }
}
watch(
  params,
  () => {
    state.value = undefined
    choice.value = ''
    index.value = 0
    void act()
  },
  { immediate: true },
)
function step(n: number) {
  index.value += n
  answer.value = ''
}
</script>
<template>
  <section class="glass studio pack" aria-label="Private interview preparation">
    <div class="bar">
      <h2>Prepare for interview</h2>
      <RouterLink to="/calendar">Back to agenda</RouterLink>
    </div>
    <p role="status">{{ busy ? 'Checking sources…' : '' }}</p>
    <p v-if="issue" role="alert">
      {{ issue }} Choose a current round in Calendar. <button @click="act()">Reload</button>
    </p>
    <template v-if="state">
      <h3>{{ state.title }}</h3>
      <p v-if="state.cancelled">Interview cancelled. Remaining tasks paused.</p>
      <p v-if="state.stale">
        Sources changed. Previous preparation is historical. Review and refresh before practice.
      </p>
      <p v-if="state.linked">
        Associated CV v{{ state.linked.version }} · {{ state.linked.sha256.slice(0, 16) }}
      </p>
      <label v-else
        >Historical CV link unverified. Select evidence
        <select v-model="choice">
          <option value="">Choose a version</option>
          <option v-for="doc in state.docs" :key="doc.id" :value="doc.id">
            CV v{{ doc.version }} · {{ doc.sha256.slice(0, 12) }}
          </option>
          <option value="limited">Continue with limited evidence</option>
        </select></label
      >
      <button
        v-if="!state.cancelled"
        class="primary"
        :disabled="busy || (!choice && !state.linked)"
        @click="act('generate')"
      >
        {{ pack ? 'Refresh reviewed pack' : 'Generate practice pack' }}
      </button>
      <template v-if="pack">
        <h3>Practice pack · v{{ pack.version }}</h3>
        <p>{{ pack.summary }}</p>
        <p>{{ pack.companyEvidence }}</p>
        <p v-if="pack.cv">
          CV v{{ pack.cv.version }} ·
          {{ pack.linked ? 'Historical association' : 'Selected for practice only' }} ·
          {{ pack.cv.sha256.slice(0, 16) }} <button @click="inspectCV(pack.cv)">Inspect CV</button>
        </p>
        <p v-else>Limited evidence · no CV linked</p>
        <p v-if="state.versions.length">Preserved earlier versions · {{ state.versions.join(', ') }}</p>
        <h3>Project discussion</h3>
        <p>{{ pack.project }}</p>
        <p v-for="topic in pack.topics" :key="topic.topic">
          <strong>{{ topic.topic }}</strong> · {{ topic.why }}
        </p>
        <p>Missing from confirmed skill evidence · {{ pack.missing.join(', ') || 'None identified' }}</p>
        <p v-for="q in pack.recruiter" :key="q">Ask the recruiter · {{ q }}</p>
        <h3>Preparation tasks</h3>
        <div v-for="t in pack.tasks" :key="t.id">
          <p>{{ t.day }} · {{ t.title }} · {{ t.done ? 'Complete' : t.paused ? 'Paused' : 'Open' }}</p>
          <button v-if="!state.cancelled && !state.stale && !t.paused" @click="task = { ...t }">
            Edit task
          </button>
        </div>
        <form
          v-if="task"
          class="studio"
          @submit.prevent="
            act('task', { task: task.id, title: task.title, day: task.day, done: task.done })
          "
        >
          <label>Task<input v-model="task.title" required maxlength="150" /></label
          ><label>Local date<input v-model="task.day" type="date" required /></label>
          <label><input type="checkbox" v-model="task.done" /> Completed</label
          ><button :disabled="busy">Save task</button>
        </form>
        <section v-if="!state.stale && !state.cancelled" class="studio">
          <h3>Mock practice · {{ index + 1 }} of {{ pack.questions.length }}</h3>
          <p>{{ pack.questions[index]?.text }}</p>
          <details :key="index">
            <summary>Hint</summary>
            {{ pack.questions[index]?.hint }}
          </details>
          <label>Private practice answer<textarea v-model="answer" rows="4" maxlength="4000" /></label>
          <p>
            Local checklist only. Looks for an action, reasoning and evidence words. No model or employer
            score.
          </p>
          <div class="cluster">
            <button :disabled="!index || busy" @click="step(-1)">Previous question</button>
            <button
              :disabled="busy || !answer.trim()"
              @click="act('answer', { answer, question: index })"
            >
              {{ latest ? 'Retry answer' : 'Check answer' }}
            </button>
            <button :disabled="busy || index + 1 === pack.questions.length" @click="step(1)">
              Next question
            </button>
          </div>
          <div role="status" v-if="latest">
            <p>{{ latest.answer }}</p>
            <p v-for="c in latest.rubric" :key="c.criterion">
              {{ c.criterion }} · {{ c.observed ? 'Found' : 'Try adding detail' }}
            </p>
          </div>
        </section></template
      ></template
    >
  </section>
</template>
<style scoped>
.pack {
  padding: 1rem;
  overflow-wrap: anywhere;
}
.pack select {
  max-width: 100%;
}
</style>
