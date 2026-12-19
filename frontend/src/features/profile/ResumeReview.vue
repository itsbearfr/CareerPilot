<script setup lang="ts">
import { ref, watch } from 'vue'
import { useQueryClient } from '@tanstack/vue-query'
import type { Profile, Save, Resume } from './types'
import { api, message } from '@/api/local'
const props = defineProps<{ profile: Profile; save: Save; active?: number | null }>()
const client = useQueryClient()
const chosen = ref<Resume>(),
  text = ref(''),
  error = ref(''),
  confirm = ref(false),
  busy = ref(false)
watch(chosen, async (r, _, cleanup) => {
  text.value = ''
  confirm.value = false
  error.value = ''
  if (!r) return
  const ctrl = new AbortController()
  cleanup(() => ctrl.abort())
  try {
    const doc = await api<{ text: string; sha256: string }>(
      '/api/product/assistant/documents/' + r.document_id,
      'GET',
      undefined,
      ctrl.signal,
    )
    if (!ctrl.signal.aborted && doc.sha256 === r.sha256) text.value = doc.text
  } catch {
    if (!ctrl.signal.aborted)
      error.value = 'Preview unavailable. Check the original document in the local workspace.'
  }
})
async function upload(e: Event) {
  const el = e.target as HTMLInputElement
  const file = el.files?.[0]
  el.value = ''
  if (file) await props.save('resumes?expected_version=' + props.profile.version, 'POST', file)
}
async function selectBase() {
  const row = chosen.value
  if (!row || !text.value || busy.value || !confirm.value) return
  busy.value = true
  try {
    await api('/api/product/assistant/base', 'POST', {
      document_id: row.document_id,
      sha256: row.sha256,
      reviewed_changes: true,
    })
    await client.invalidateQueries({ queryKey: ['aurora'] })
    confirm.value = false
  } catch (e) {
    error.value = message(e)
  } finally {
    busy.value = false
  }
}
</script>
<template>
  <div class="glass studio">
    <h2>Résumé library</h2>
    <p class="hint">
      Readable PDF or DOCX. Extraction creates proposals for your review. Check each fact below.
    </p>
    <label>Upload résumé<input type="file" accept=".pdf,.docx" @change="upload" /></label>
    <p v-if="error" role="alert">{{ error }}</p>
    <div class="cluster">
      <button
        v-for="r in profile.resumes"
        :key="r.version"
        :disabled="busy"
        :aria-pressed="chosen?.version === r.version"
        @click="chosen = r"
      >
        Version {{ r.version }} · {{ r.source }} · {{ new Date(r.created_at).toLocaleDateString()
        }}{{ r.version === active ? ' · Active' : '' }}
      </button>
    </div>
    <template v-if="chosen && text"
      ><h3>Extracted text · Version {{ chosen.version }}</h3>
      <pre class="document-preview" tabindex="0">{{ text }}</pre>
      <template v-if="active !== chosen.version">
        <label class="consent"
          ><input type="checkbox" v-model="confirm" />I reviewed this exact version and its changes.
          Select it for local use only. This does not approve external use or confirm profile
          facts.</label
        >
        <button :disabled="busy || !confirm" @click="selectBase">Set active local résumé</button>
      </template></template
    >
  </div>
</template>
<style>
.document-preview {
  max-height: 18rem;
  overflow: auto;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
  padding: 16px;
  border-radius: 12px;
  background: var(--quiet);
  font: inherit;
}
</style>
