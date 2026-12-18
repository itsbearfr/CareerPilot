<script setup lang="ts">
defineProps<{ tone?: 'good' | 'info' | 'warn' }>()
</script>
<template>
  <span class="badge" :data-tone="tone"><slot /></span>
</template>
