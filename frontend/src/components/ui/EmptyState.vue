<script setup lang="ts">
import { SearchX } from '@lucide/vue'
defineProps<{ title: string; detail: string }>()
</script>
<template>
  <div role="status" class="empty">
    <SearchX :size="30" />
    <h2>{{ title }}</h2>
    <p>{{ detail }}</p>
    <slot />
  </div>
</template>
