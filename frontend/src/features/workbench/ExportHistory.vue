<script setup lang="ts">
import JobPanel from './JobPanel.vue'
import { onMounted, ref } from 'vue'
import { useQueryClient } from '@tanstack/vue-query'
import { api, downloadDocument, message, WorkspaceError } from '@/api/local'
type Published = {
  version: string
  number: number
  role: string
  preset: string
  cv: number
  files: Record<string, { sha256: string; size: number }>
}
type Ledger = {
  versions: Published[]
  attachments: { label: string; version: string; sha256: string; package: string }[]
}
const props = defineProps<{ version?: string; binding?: string; locked?: boolean }>()
const cache = useQueryClient(),
  ledger = ref<Ledger>(),
  busy = ref(false),
  notice = ref(''),
  issue = ref('')
const path = '/studio/export'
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
        ? 'Check length, unsupported glyphs or private references. Correct the fact or shorten the selection.'
        : e instanceof WorkspaceError && e.status === 409
          ? 'Version unavailable, changed or stale. Recheck the source and saved version.'
          : message(e)
  } finally {
    busy.value = false
  }
}
async function load() {
  ledger.value = await api<Ledger>(path, 'GET')
}
onMounted(() => run(load))
function publish() {
  return run(async () => {
    const result = await api<Published>(path, 'POST', { version: props.version, binding: props.binding })
    await load()
    await cache.invalidateQueries({ queryKey: ['aurora'] })
    notice.value = 'Files ready · CV v' + result.cv + '. No attachment changed.'
  })
}
function download(v: Published, fmt: string) {
  return run(async () => {
    const file = v.files[fmt]!
    const blob = await downloadDocument(path + '/' + v.version + '/' + fmt, file.sha256)
    const link = document.createElement('a')
    link.href = window.URL.createObjectURL(blob)
    link.download = 'resume-' + v.number + '.' + fmt
    link.click()
    window.setTimeout(() => window.URL.revokeObjectURL(link.href), 1000)
    notice.value = 'Verified ' + fmt.toUpperCase() + ' download for version ' + v.number
  })
}
</script>
<template>
  <section class="studio copies">
    <h3>Private files</h3>
    <template v-if="version">
      <p>
        Export the saved preview as PDF, DOCX, LaTeX and plain text. Longer selections continue on
        another page. Omit lines and save a shorter version if needed.
      </p>
      <button
        v-if="!ledger?.versions.some((v) => v.version === version)"
        :disabled="locked || busy"
        @click="publish"
      >
        Export reviewed version
      </button>
      <JobPanel
        v-if="ledger && !ledger.versions.some((v) => v.version === version)"
        :version="version"
        :binding="binding"
        :locked="busy || locked"
        @settled="run(load)"
      />
    </template>
    <p v-if="issue" role="alert">
      {{ issue }} <button :disabled="busy" @click="run(load)">Reload files</button>
    </p>
    <p role="status">{{ busy ? 'Checking files…' : notice }}</p>
    <template v-if="ledger">
      <article
        v-for="v in ledger.versions.filter((x) => !version || version === x.version)"
        :key="v.version"
      >
        <strong>Version {{ v.number }} · {{ v.role }} · {{ v.preset }} · PDF CV v{{ v.cv }}</strong>
        <p>SHA-256 · {{ v.files.pdf?.sha256 }}</p>
        <div class="cluster">
          <button
            v-for="(_, fmt) in v.files"
            :key="fmt"
            :disabled="busy"
            @click="download(v, String(fmt))"
          >
            Download {{ String(fmt).toUpperCase() }}
          </button>
        </div>
        <p>
          To use this PDF, <RouterLink to="/outreach">open Outreach</RouterLink>, choose the exact CV and
          review the changed package.
        </p>
      </article>
      <details v-if="ledger.attachments.length">
        <summary>Attachment history</summary>
        <p v-for="(a, i) in ledger.attachments" :key="i">
          {{ a.label }} · CV {{ a.version }} · SHA-256 {{ a.sha256 }} · Package or review binding
          {{ a.package }}
        </p>
      </details>
      <p v-if="!version && !ledger.versions.length">No exported versions yet.</p>
    </template>
  </section>
</template>
<style scoped>
.copies {
  overflow-wrap: anywhere;
  min-width: 0;
}
.copies button {
  min-height: 44px;
}
</style>
