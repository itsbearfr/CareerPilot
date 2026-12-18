<script setup lang="ts">
import { Button } from './button'
defineProps<{ failed: boolean }>()
defineEmits<{ retry: [] }>()
</script>
<template>
  <section v-if="failed" role="alert" class="empty">
    <h2>Demo unavailable</h2>
    <p>We couldn’t load the sample data.</p>
    <Button @click="$emit('retry')">Try again</Button>
  </section>
  <div v-else role="status" class="skeleton">
    <span class="sr-only">Loading demo opportunities</span>
    <div v-for="i in 4" :key="i"></div>
  </div>
</template>
