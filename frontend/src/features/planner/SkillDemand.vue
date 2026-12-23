<script setup lang="ts">
import { ref } from 'vue'
import { api, message } from '@/api/local'
type Demand = {
  total: number
  readable: number
  unknown: number
  undated: number
  sources: Record<string, number>
  start: string
  end: string
  role: string
  geo: string
  skills: {
    label: string
    count: number
    required: number
    preferred: number
    unconfirmed: boolean
    rate: number
  }[]
}
const geo = ref(''),
  role = ref(''),
  days = ref(30),
  data = ref<Demand>(),
  issue = ref(''),
  busy = ref(false)
async function load() {
  busy.value = true
  issue.value = ''
  try {
    data.value = await api<Demand>(
      '/skills?' +
        new window.URLSearchParams({ days: String(days.value), geo: geo.value, role: role.value }),
      'GET',
    )
  } catch (e) {
    issue.value = message(e)
  } finally {
    busy.value = false
  }
}
</script>
<template>
  <details class="glass studio">
    <summary>Skill demand &amp; learning priorities</summary>
    <form class="studio" @submit.prevent="load">
      <label>Location<input v-model="geo" maxlength="80" /></label
      ><label>Role title<input v-model="role" maxlength="80" /></label>
      <label>Last days<input v-model.number="days" type="number" min="1" max="366" /></label
      ><button :disabled="busy">Review skills</button>
    </form>
    <p role="status">{{ issue }}</p>
    <template v-if="data">
      <p>
        {{ data.start }} to {{ data.end }} · {{ data.geo || 'All locations' }} ·
        {{ data.role || 'All roles' }}
      </p>
      <p>
        {{ data.readable }} / {{ data.total }} readable · {{ data.unknown }} unknown ·
        {{ data.undated }} undated excluded
      </p>
      <p v-for="(n, k) in data.sources" :key="k">{{ k }} · {{ n }}</p>
      <p v-for="s in data.skills" :key="s.label">
        <strong
          >{{ s.label }} · {{ s.count }}/{{ data.readable }} ({{ Math.round(s.rate * 100) }}%)</strong
        >
        · Required {{ s.required }} · Preferred {{ s.preferred }} ·
        {{ s.unconfirmed ? 'Review or practise · missing from confirmed evidence' : 'Confirmed skill' }}
      </p>
    </template>
  </details>
</template>
