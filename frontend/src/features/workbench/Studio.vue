<script setup lang="ts">
import ExportHistory from './ExportHistory.vue'
import { computed, ref, watch } from 'vue'
import { useLocal } from './useLocal'
const props = defineProps<{ roleKey: string }>()
const { run, busy, issue } = useLocal()
type Review = {
  rows: { id: string; kind: string; original: string; text: string; source: string; matched: string[] }[]
  binding: string
  base: { version: number } | null
  requirements: string[]
  versions: { template: string; binding: string; at: string; selection: string[] }[]
}
const preview = ref<Review>(),
  selection = ref<string[]>([]),
  template = ref('backend')
const selected = computed(() => preview.value?.rows.filter((r) => selection.value.includes(r.id)) ?? [])
const missing = computed(
  () =>
    preview.value?.requirements.filter(
      (s) => !selected.value.some((r) => r.text.toLowerCase().includes(s.toLowerCase())),
    ) ?? [],
)
watch([() => props.roleKey, template], () => {
  preview.value = undefined
  selection.value = []
})
async function suggest() {
  const result = await run<Review>(
    '/studio',
    { key: props.roleKey, template: template.value },
    'POST',
    false,
  )
  preview.value = result
  selection.value = []
}
async function output(action: string) {
  const response = await run<{ content: string }>(
    '/studio',
    {
      action,
      key: props.roleKey,
      template: template.value,
      binding: preview.value?.binding,
      selection: selection.value,
    },
    'POST',
    action === 'save',
  )
  if (!response) return
  if (action === 'save') {
    await suggest()
    return
  }
  const link = document.createElement('a')
  const url = window.URL.createObjectURL(
    new window.Blob([Uint8Array.from(window.atob(response.content), (c) => c.charCodeAt(0))]),
  )
  link.href = url
  link.download = 'careerpilot-draft.' + action
  link.click()
  setTimeout(() => window.URL.revokeObjectURL(url), 30000)
}
</script>
<template>
  <article class="glass studio">
    <h2>Résumé studio</h2>
    <ExportHistory />
    <RouterLink :to="{ path: '/studio', query: { key: roleKey } }">Review project evidence</RouterLink>
    <p>
      Build a separate draft from facts you confirmed in My profile. Choose each line to include. Your
      base CV and existing applications stay unchanged.
    </p>
    <label
      >Focus<select v-model="template">
        <option v-for="t in ['backend', 'ml', 'ai', 'data']" :key="t" :value="t">
          {{ t.toUpperCase() }}
        </option>
      </select></label
    >
    <button :disabled="busy || !roleKey" @click="suggest">Compare evidence</button>
    <p role="status">{{ issue }}</p>
    <template v-if="preview"
      ><p>
        Base CV · {{ preview.base?.version ?? 'None' }}. Restoring a selection requires the same evidence
        and focus.
      </p>
      <button
        v-for="v in preview.versions"
        :key="v.at"
        :disabled="v.binding !== preview.binding"
        @click="selection = [...v.selection]"
      >
        Restore {{ v.template }} ·
        {{
          new Date(v.at).toLocaleString(undefined, {
            dateStyle: 'medium',
            timeStyle: 'short',
            timeZone: 'UTC',
          })
        }}
        UTC
      </button>
      <p v-if="!preview.rows.length">Confirm your facts in My profile to begin.</p>
      <label v-for="row in preview.rows" :key="row.id" class="pair">
        <span
          ><input v-model="selection" type="checkbox" :value="row.id" /> {{ row.kind }} ·
          {{ row.original }} ({{ row.source }})</span
        >
        <span
          >{{ row.text }}<small v-if="row.matched.length"> · {{ row.matched.join(', ') }}</small></span
        >
      </label>
      <p>Requirements absent from selected text · {{ missing.join(', ') || 'None recorded' }}</p>
      <h3>Plain text</h3>
      <p v-for="row in selected" :key="row.id">{{ row.kind }} | {{ row.text }}</p>
      <p>For scripts beyond the embedded PDF font, choose DOCX or LaTeX.</p>
      <div class="cluster">
        <button
          v-for="action in ['save', 'pdf', 'docx', 'tex']"
          :key="action"
          :disabled="busy || !selected.length"
          @click="output(action)"
        >
          {{ action === 'save' ? 'Save selection' : 'Download ' + action.toUpperCase() }}
        </button>
      </div>
    </template>
  </article>
</template>
<style scoped>
.pair {
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 14rem), 1fr));
  align-items: center;
  border-top: 1px solid color-mix(in srgb, currentColor 18%, transparent);
  padding-block: 0.65rem;
}
.pair input {
  min-height: 1.2rem;
  width: 1.2rem;
  vertical-align: middle;
}
</style>
