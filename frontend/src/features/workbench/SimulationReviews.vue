<script setup lang="ts">
import { ref, watch } from 'vue'
import { api, message } from '@/api/local'
type Item = {
  key: string
  company: string
  title: string
  kind: string
  revision: number
  subject: string
  body: string
  recipient: string
  holds: string[]
  blocks: { text: string }[]
}
const props = defineProps<{ runId: string }>()
const items = ref<Item[]>([]),
  notice = ref(''),
  issue = ref(''),
  busy = ref(false),
  selected = ref<Item>()
const path = () => '/automations/runs/' + encodeURIComponent(props.runId) + '/reviews'
let attempt = 0
async function reload() {
  const n = ++attempt
  items.value = []
  selected.value = undefined
  busy.value = true
  issue.value = ''
  notice.value = ''
  try {
    const result = await api<{ items: Item[] }>(path(), 'GET')
    if (n === attempt) {
      items.value = result.items
      selected.value = result.items[0]
    }
  } catch (e) {
    if (n === attempt) issue.value = message(e)
  } finally {
    if (n === attempt) busy.value = false
  }
}
watch(() => props.runId, reload, { immediate: true })
function choose(item: Item) {
  selected.value = item
  notice.value = ''
}
async function save(item: Item) {
  const n = attempt
  busy.value = true
  notice.value = ''
  issue.value = ''
  const { key, revision, subject, body } = item
  try {
    const updated = await api<Item>(path(), 'POST', { key, revision, subject, body })
    if (n === attempt) {
      Object.assign(item, updated)
      notice.value = 'Saved in this simulation only.'
    }
  } catch (e) {
    if (n === attempt) issue.value = message(e)
  } finally {
    if (n === attempt) busy.value = false
  }
}
</script>
<template>
  <section class="glass studio rehearsals" aria-label="Simulation reviews">
    <h2>Simulation reviews · {{ items.length }}</h2>
    <p>Isolated workspace · Unsent · No approval or delivery</p>
    <RouterLink to="/automations">Return to Automations</RouterLink>
    <p v-if="issue" role="alert">{{ issue }} <button @click="reload">Reload queue</button></p>
    <p role="status">{{ busy ? 'Checking local reviews…' : notice }}</p>
    <div class="cluster">
      <button
        v-for="item in items"
        :key="item.key"
        :disabled="busy"
        :aria-pressed="selected?.key === item.key"
        @click="choose(item)"
      >
        {{ item.company }} · v{{ item.revision }}
      </button>
    </div>
    <article v-if="selected" class="studio">
      <h3>{{ selected.company }} · {{ selected.title }}</h3>
      <form v-if="selected.kind === 'enquiry'" class="studio" @submit.prevent="save(selected)">
        <p>Company enquiry · {{ selected.recipient }}</p>
        <label
          >Review subject<input v-model="selected.subject" :disabled="busy" required maxlength="200"
        /></label>
        <label
          >Review body<textarea
            v-model="selected.body"
            :disabled="busy"
            required
            maxlength="5000"
            rows="10"
          ></textarea>
        </label>
        <p v-for="hold in selected.holds" :key="hold">{{ hold }}</p>
        <button :disabled="busy">Save review edit</button>
      </form>
      <template v-else
        ><p>CV draft · No file created or attached</p>
        <p v-for="(block, i) in selected.blocks" :key="i">{{ block.text }}</p></template
      >
    </article>
  </section>
</template>
<style scoped>
.rehearsals {
  min-width: 0;
  overflow-wrap: anywhere;
}
button {
  min-height: 44px;
}
button[aria-pressed='true'] {
  outline: 2px solid currentColor;
}
</style>
