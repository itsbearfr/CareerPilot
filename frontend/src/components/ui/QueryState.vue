<script setup lang="ts">
import { Button } from './button'
defineProps<{ failed: boolean; issue?: string; local?: boolean }>()
defineEmits<{ retry: [] }>()
</script>
<template>
  <section v-if="failed" role="alert" class="empty">
    <h2>{{ local ? 'Workspace unavailable' : 'Demo unavailable' }}</h2>
    <p>{{ issue || 'We couldn’t load the sample data.' }}</p>
    <Button @click="$emit('retry')">Try again</Button>
  </section>
  <div v-else role="status" class="skeleton">
    <span class="sr-only">{{ local ? 'Loading local workspace' : 'Loading demo opportunities' }}</span>
    <div v-for="i in 4" :key="i"></div>
  </div>
</template>
