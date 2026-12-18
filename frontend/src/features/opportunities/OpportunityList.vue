<script setup lang="ts">
import type { Opportunity } from '@/types/demo'
import OpportunityCard from './OpportunityCard.vue'
defineProps<{ roles: Opportunity[] }>()
</script>
<template>
  <div class="role-list"><OpportunityCard v-for="role in roles" :key="role.id" :role="role" /></div>
</template>
