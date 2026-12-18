<script setup lang="ts">
defineProps<{ mark: number }>()
</script>
<template>
  <span class="company-mark" :data-mark="mark" aria-hidden="true">
    <svg viewBox="0 0 40 40" width="34" height="34" fill="currentColor">
      <g v-if="mark === 0" transform="rotate(-38 20 20)">
        <path d="M6 15a15 15 0 0 1 28 0zm0 10h28a15 15 0 0 1-28 0z" />
        <rect x="1" y="17.5" width="38" height="5" rx="2.5" />
      </g>
      <path v-else-if="mark === 1" d="m3 7 11 0 6 13L27 7h10L23 34h-6Z" />
      <g v-else-if="mark === 2">
        <path
          v-for="n in 6"
          :key="n"
          :transform="'rotate(' + n * 60 + ' 20 20)'"
          d="M20 20V2q11 1 7 10Z"
        />
      </g>
      <path v-else-if="mark === 3" d="M20 1 24 15 39 20 24 25 20 39 16 25 1 20 16 15Z" />
      <path v-else-if="mark === 4" d="m20 2 8 14-8 5-8-5ZM2 29l8-13 9 6v12Zm36 0L22 35V22l9-6Z" />
      <g v-else>
        <rect x="5" y="7" width="12" height="26" rx="6" />
        <rect x="20" y="7" width="15" height="15" rx="7.5" />
        <circle cx="25" cy="29" r="5" />
      </g></svg
  ></span>
</template>
