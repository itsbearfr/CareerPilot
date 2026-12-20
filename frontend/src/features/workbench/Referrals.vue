<script setup lang="ts">
import { ref } from 'vue'
import { api } from '@/api/local'
import { useQuery } from '@tanstack/vue-query'
import { useLocal } from './useLocal'
defineProps<{ roleKey: string }>()
type Contact = {
  key: string
  company: string
  alias: string
  consent: boolean
  body: string
  reminder: string
  roles: string[]
}
const { run, busy, issue } = useLocal()
const { data } = useQuery({
  queryKey: ['aurora', 'referrals'],
  queryFn: ({ signal }) => api<Contact[]>('/referrals', 'GET', undefined, signal),
  gcTime: 0,
})
const alias = ref(''),
  company = ref(''),
  reference = ref(''),
  consent = ref(false),
  body = ref(''),
  reminder = ref(''),
  key = ref('')
async function record() {
  if (
    await run('/referrals', {
      action: 'record',
      alias: alias.value,
      company: company.value,
      reference: reference.value,
      consent: consent.value,
    })
  ) {
    alias.value = company.value = reference.value = ''
    consent.value = false
  }
}
function revise(c: Contact) {
  key.value = c.key
  body.value = c.body
  reminder.value = c.reminder
}
async function change(id: string, action: string) {
  if (await run('/referrals', { action, key: id, body: body.value, reminder: reminder.value }))
    key.value = ''
}
</script>
<template>
  <article class="glass studio">
    <h2>Private referrals</h2>
    <p>Keep only contacts who volunteered for referrals. No messages leave this workspace.</p>
    <form class="studio" @submit.prevent="record">
      <label>Contact alias<input v-model="alias" required /></label>
      <label>Company<input v-model="company" required /></label>
      <label>How consent was provided<input v-model="reference" required /></label>
      <label
        ><input v-model="consent" type="checkbox" required />This person volunteered for referrals</label
      ><button :disabled="busy || !consent">Record consent</button>
    </form>
    <p role="alert">{{ issue }}</p>
    <section v-for="c in data" :key="c.key">
      <h3>{{ c.alias }} · {{ c.company }}</h3>
      <template v-if="c.consent"
        ><p>{{ c.roles.join(', ') || 'No matching roles' }} · {{ c.reminder }}</p>
        <pre>{{ c.body }}</pre>
        <button @click="revise(c)">Edit referral</button
        ><button :disabled="busy" @click="change(c.key, 'opt_out')">Record opt-out</button>
        <template v-if="key === c.key"
          ><label
            >Draft<textarea
              v-model="body"
              placeholder="Leave blank for a suggested referral request"
            ></textarea>
          </label>
          <label>Reminder<input v-model="reminder" type="date" /></label>
          <button :disabled="busy" @click="change(c.key, 'draft')">Save privately</button></template
        ></template
      >
      <p v-else>Opted out</p>
    </section>
  </article>
</template>
