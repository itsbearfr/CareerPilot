<script setup lang="ts">
import { ref, watch, onBeforeUnmount } from 'vue'
import { useLocal } from './useLocal'

type Capture = { application_url: string; company: string; title: string; description: string }
type Preview = { fingerprint: string; preview: { possibleDuplicate: boolean }[] }
type BrowserWindow = typeof window & {
  chrome?: { runtime?: { sendMessage: (id: string, message: object) => Promise<unknown> } }
}
const emit = defineEmits<{ recorded: [] }>()
const { store, run, busy, issue } = useLocal()
const code = ref(''),
  notice = ref('')
const receiving = ref(false)
const view = ref<{ item: Capture; binding: string; duplicate: boolean }>()
let sequence = 0
function discard() {
  ++sequence
  code.value = ''
  view.value = undefined
  notice.value = ''
  receiving.value = false
}
watch(() => store.versions?.version, discard, { flush: 'sync' })
onBeforeUnmount(discard)
function batch(item: Capture) {
  return { source: 'manual', board: 'extension', jobs: [item] }
}
async function receive() {
  const pair = /^([a-p]{32})\.([a-f0-9-]{36})$/.exec(code.value.trim())
  discard()
  const stamp = sequence
  issue.value = ''
  receiving.value = true
  try {
    if (!pair) throw new Error()
    const value = await (window as BrowserWindow).chrome?.runtime?.sendMessage(pair[1]!, {
      type: 'claim',
      code: pair[2],
    })
    if (
      !value ||
      typeof value !== 'object' ||
      Object.keys(value).sort().join(',') !== 'application_url,company,description,title' ||
      !Object.values(value).every((v) => typeof v === 'string' && v.length <= 10000)
    )
      throw new Error()
    if (sequence !== stamp) return
    const item = value as Capture
    const result = await run<Preview>('/sources', { batch: batch(item) }, 'POST', false)
    if (result && sequence === stamp)
      view.value = {
        item,
        binding: result.fingerprint,
        duplicate: !!result.preview[0]?.possibleDuplicate,
      }
  } catch {
    if (sequence === stamp)
      issue.value =
        'Handoff unavailable or expired. Use the same browser and prepare a new selection, or use structured import.'
  } finally {
    if (sequence === stamp) receiving.value = false
  }
}
async function confirm() {
  const capture = view.value
  if (!capture) return
  view.value = undefined
  const result = await run<{ confirmed: boolean }>('/sources', {
    batch: batch(capture.item),
    confirm: capture.binding,
  })
  if (result?.confirmed) {
    notice.value = 'Listing saved. Review it in Discover.'
    emit('recorded')
  }
}
</script>
<template>
  <details class="extension-review">
    <summary>Receive from extension</summary>
    <div class="studio">
      <p>
        For the optional CareerPilot extension in this browser. One public listing per code. No external
        page will be opened.
      </p>
      <template v-if="!view">
        <label
          >Single-use handoff code<input
            v-model="code"
            type="password"
            maxlength="69"
            autocomplete="off"
            :disabled="receiving || busy"
        /></label>
        <button :disabled="!code.trim() || receiving || busy" @click="receive">Review selection</button>
      </template>
      <template v-else>
        <strong>{{ view.item.title }} · {{ view.item.company }}</strong>
        <p>{{ view.item.application_url }}</p>
        <p>{{ view.item.description }}</p>
        <p v-if="view.duplicate">Possible duplicate. Review the existing listing first.</p>
        <div class="bar">
          <button class="primary" :disabled="busy" @click="confirm">Save this listing</button
          ><button :disabled="busy" @click="discard">Discard selection</button>
        </div>
      </template>
      <p v-if="issue" role="alert">{{ issue }}</p>
      <p v-if="notice" role="status">{{ notice }}</p>
    </div>
  </details>
</template>
<style scoped>
.extension-review {
  min-width: 0;
  overflow-wrap: anywhere;
}
.extension-review input {
  width: 100%;
  min-width: 0;
}
.extension-review p {
  white-space: pre-wrap;
}
</style>
