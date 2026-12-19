<script setup lang="ts">
import { ref, computed } from 'vue'
import { type Profile, type Fact, type Save, split } from './types'
const props = defineProps<{ profile: Profile; section: string; save: Save }>()
const kinds: Record<string, string[]> = {
  personal: [
    'full_name',
    'contact_email',
    'residence_country',
    'work_permission',
    'github',
    'portfolio',
  ],
  education: ['education', 'graduation_year'],
  skills: ['skill', 'certification'],
  projects: ['project'],
  experience: ['experience', 'achievement'],
}
const options = kinds[props.section] || []
const kind = ref(options[0] || ''),
  value = ref(''),
  category = ref(''),
  level = ref(''),
  description = ref(''),
  tech = ref(''),
  proof = ref(''),
  editing = ref<Fact>()
const facts = computed(() =>
  props.profile.facts.filter((f) => !options.length || options.includes(f.kind)),
)
function edit(f: Fact) {
  editing.value = f
  value.value = f.value
  kind.value = f.kind
  category.value = f.category || ''
  level.value = f.proficiency || ''
  description.value = f.project?.description || ''
  proof.value = f.project?.supporting_evidence || ''
  tech.value = f.project?.technologies?.join(', ') || ''
}
function propose() {
  const claim = {
    kind: kind.value,
    value: value.value.trim(),
    ...(kind.value === 'skill'
      ? { category: category.value || null, proficiency: level.value || null }
      : {}),
    ...(kind.value === 'project'
      ? {
          project: {
            ...editing.value?.project,
            description: description.value || null,
            technologies: split(tech.value),
            supporting_evidence: proof.value || null,
          },
        }
      : {}),
  }
  return props.save('profile', 'PUT', { claims: [claim], replaces: editing.value?.id })
}
function decide(id: string, action: string) {
  return props.save('profile/review', 'POST', { decisions: [{ id, action }] })
}
</script>
<template>
  <form v-if="options.length" class="glass studio" @submit.prevent="propose">
    <h2>{{ editing ? 'Propose a replacement' : 'Add a fact' }}</h2>
    <div class="fields">
      <label
        >Fact type<select v-model="kind" :disabled="!!editing">
          <option v-for="k in options" :value="k" :key="k">{{ k.replaceAll('_', ' ') }}</option>
        </select></label
      >
      <label
        >Value<input
          v-model="value"
          required
          :maxlength="['project', 'skill'].includes(kind) ? 160 : 1500"
          :type="
            ['portfolio', 'github'].includes(kind) ? 'url' : kind === 'contact_email' ? 'email' : 'text'
          "
      /></label>
    </div>
    <div class="fields" v-if="kind === 'skill'">
      <label>Category<input v-model="category" maxlength="100" /></label
      ><label>Proficiency<input v-model="level" maxlength="60" /></label>
    </div>
    <template v-if="kind === 'project'"
      ><label>Description<textarea v-model="description" maxlength="1500" /></label
      ><label>Technologies, comma separated<input v-model="tech" /></label
      ><label>Supporting evidence<textarea v-model="proof" maxlength="1500" /></label
    ></template>
    <button class="primary" :disabled="!value.trim()">Save proposal</button>
  </form>
  <div class="glass studio">
    <h2>{{ options.length ? 'Section facts' : 'All facts and sources' }}</h2>
    <p class="hint">Confirm only supported facts. Rejections and earlier versions stay in history.</p>
    <p v-if="!facts.length">No facts here yet.</p>
    <article class="brief-row" v-for="f in facts" :key="f.id">
      <div class="bar">
        <strong>{{ f.value }}</strong><span
          >{{ f.kind.replaceAll('_', ' ') }} · {{ f.status }} · {{ f.source }}</span
        >
      </div>
      <p v-if="f.category || f.proficiency">{{ f.category }} {{ f.proficiency }}</p>
      <blockquote v-if="f.quote">{{ f.quote }}</blockquote>
      <p v-if="f.project">
        {{ f.project.description }} · {{ f.project.technologies?.join(', ') }}
        {{ f.project.supporting_evidence }}
      </p>
      <div v-if="f.status === 'proposed'" class="cluster">
        <button class="primary" @click="decide(f.id, 'confirm')">Confirm fact</button
        ><button @click="decide(f.id, 'reject')">Reject fact</button>
      </div>
      <button
        v-else-if="options.length && ['verified', 'confirmed'].includes(f.status)"
        @click="edit(f)"
      >
        Edit fact
      </button>
    </article>
  </div>
</template>
