<script setup lang="ts">
import { ref } from 'vue'
import { type Profile, type Save, copy, split } from './types'
const props = defineProps<{ profile: Profile; windows: boolean; save: Save }>()
const rows = ref(copy(props.profile.windows))
const prefs = ref(copy(props.profile.preferences))
const lists = [
  'target_roles',
  'industries',
  'technologies',
  'cities',
  'countries',
  'preferred_companies',
  'company_types',
  'company_sizes',
  'funding_stages',
  'excluded_roles',
  'excluded_companies',
  'excluded_locations',
  'geographic_restrictions',
]
const labels: Record<string, string> = {
  technologies: 'Preferred skills',
  amount: 'Minimum compensation',
  track: 'Career track',
  joining_date: 'Start date',
}
const modes = ['remote', 'hybrid', 'onsite']
const text = ref(Object.fromEntries(lists.map((k) => [k, (prefs.value[k] as string[]).join(', ')])))
const places = ref(rows.value.map((w) => w.locations.join(', ')))
function add() {
  rows.value.push({ track: '', locations: [], confirmed: false })
  places.value.push('')
}
function remove(i: number) {
  rows.value.splice(i, 1)
  places.value.splice(i, 1)
}
function submit() {
  if (props.windows)
    return props.save('availability', 'PUT', {
      windows: rows.value.map((w, i) => ({
        ...w,
        locations: split(places.value[i] || ''),
        start: w.start || null,
        end: w.end || null,
        duration_months: w.duration_months || null,
        max_hours_per_week: w.max_hours_per_week || null,
        max_hours_per_day: w.max_hours_per_day || null,
        work_mode: w.work_mode || null,
      })),
    })
  const settings = { ...prefs.value }
  for (const key of lists) settings[key] = split(text.value[key] || '')
  for (const key of Object.keys(settings)) if (settings[key] === '') settings[key] = null
  return props.save('preferences', 'PUT', { preferences: settings })
}
</script>
<template>
  <form @submit.prevent="submit" class="studio">
    <template v-if="windows">
      <div class="bar">
        <h2>Availability windows</h2>
        <button type="button" :disabled="rows.length >= 32" @click="add">Add window</button>
      </div>
      <p class="hint">
        Use a track identifier such as summer_2027 or a custom lower-case identifier. Up to 32 windows.
      </p>
      <div class="glass studio" v-for="(w, i) in rows" :key="i">
        <div class="bar">
          <h3>Window {{ i + 1 }}</h3>
          <button type="button" @click="remove(i)">Remove window</button>
        </div>
        <div class="fields">
          <label
            >Track ID<input required v-model="w.track" maxlength="64" pattern="[a-z][a-z0-9_\-]*"
          /></label>
          <label>Start<input type="date" v-model="w.start" /></label
          ><label>End<input type="date" v-model="w.end" :min="w.start || undefined" /></label>
          <label
            >Months<input type="number" min="1" max="60" v-model.number="w.duration_months"
          /></label>
          <label
            >Hours per week<input
              type="number"
              step="any"
              min="0.1"
              max="168"
              v-model.number="w.max_hours_per_week" /></label
          ><label
            >Hours per day<input
              type="number"
              min="0.1"
              step="any"
              max="24"
              v-model.number="w.max_hours_per_day"
          /></label>
          <label
            >Work mode<select v-model="w.work_mode">
              <option :value="null">Any</option>
              <option v-for="mode in modes" :key="mode">{{ mode }}</option>
            </select></label
          >
          <label>Locations, comma separated<input v-model="places[i]" /></label>
        </div>
        <label class="consent"
          ><input type="checkbox" v-model="w.confirmed" /> Confirm this availability</label
        >
      </div>
      <button class="primary">Save windows</button></template
    >
    <template v-else>
      <div class="glass studio">
        <h2>Search preferences</h2>
        <p class="hint">Use commas between entries. These guide discovery and confer no permissions.</p>
        <div class="fields">
          <label v-for="k in lists" :key="k"
            >{{ labels[k] || k.replaceAll('_', ' ') }}<input v-model="text[k]"
          /></label>
        </div>
        <div class="cluster">
          <label class="consent" v-for="mode in modes" :key="mode"
            ><input type="checkbox" v-model="prefs.modes" :value="mode" />{{ mode }}</label
          >
        </div>
        <div class="fields">
          <label>Career track<input v-model="prefs.track" maxlength="64" /></label>
          <label>Start date<input type="date" v-model="prefs.joining_date" /></label>
          <label
            >Duration in months<input
              type="number"
              min="1"
              max="60"
              v-model.number="prefs.duration_months"
          /></label>
          <label
            >Weekly hours<input type="number" min="1" max="168" v-model.number="prefs.weekly_hours"
          /></label>
          <label
            >Minimum compensation<input type="number" min="0" step=".01" v-model="prefs.amount"
          /></label>
          <label
            >Currency<input v-model="prefs.currency" maxlength="3" placeholder="INR" pattern="[A-Z]{3}"
          /></label>
          <label
            >Period<select v-model="prefs.period">
              <option :value="null">Unspecified</option>
              <option v-for="p in ['hour', 'day', 'week', 'month', 'year', 'total']" :key="p">
                {{ p }}
              </option>
            </select></label
          >
          <label
            >Unpaid roles<select v-model="prefs.unpaid">
              <option v-for="option in ['include', 'exclude', 'review']" :key="option">
                {{ option }}
              </option>
            </select></label
          >
        </div>
        <label class="consent"><input type="checkbox" v-model="prefs.paid_only" />Paid only</label>
      </div>
      <button class="primary">Save preferences</button></template
    >
  </form>
</template>
