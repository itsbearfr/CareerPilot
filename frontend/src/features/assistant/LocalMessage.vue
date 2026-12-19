<script setup lang="ts">
import { ref } from 'vue'
import { stamp } from '@/api/local'
import type { Message } from '@/stores/conversation'
defineProps<{ turn: Message; zone: string }>()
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
    <p class="reference" v-if="turn.context">{{ turn.context.kind }} · {{ turn.context.label }}</p>
    <!-- Only plain text, line breaks, bullets and strong emphasis. No HTML or links. -->
    <div v-for="(line, i) in turn.text.split('\n')" :key="i" class="line">
      <template v-for="(part, j) in line.replace(/^[-*] /, '• ').split(/(\*\*[^*]+\*\*)/g)" :key="j"
        ><strong v-if="j % 2">{{ part.slice(2, -2) }}</strong
        ><template v-else>{{ part }}</template></template
      >
    </div>
    <ul v-if="turn.kind === 'Recommendation'">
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
