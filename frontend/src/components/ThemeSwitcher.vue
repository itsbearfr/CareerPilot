<script setup lang="ts">
import { Moon, Sun, Monitor } from '@lucide/vue'
import { themes, useDisplay } from '@/composables/display'
const icons = { dark: Moon, light: Sun, system: Monitor }
const { theme } = useDisplay()
</script>
<template>
  <div class="switch" role="group" aria-label="Appearance">
    <button
      v-for="option in themes"
      :key="option"
      :aria-pressed="option === theme"
      :title="option + ' theme'"
      :aria-label="option + ' theme'"
      @click="theme = option"
    >
      <component :is="icons[option]" :size="16" aria-hidden="true" />
    </button>
  </div>
</template>
