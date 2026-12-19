<script setup lang="ts">
import {
  Building2,
  LayoutGrid,
  Compass,
  Bookmark,
  CalendarDays,
  Layers3,
  Settings2,
  Sparkles,
  ChevronsUpDown,
} from '@lucide/vue'
import { useWorkspace } from '@/stores/workspace'
import { connected } from '@/api/local'
import BrandMark from '@/components/BrandMark.vue'
import ThemeSwitcher from '@/components/ThemeSwitcher.vue'
defineProps<{ name: string }>()
const store = useWorkspace()
const links = [
  { name: 'Overview', icon: LayoutGrid, to: '/' },
  { name: 'Discover', icon: Compass, to: '/discover' },
  ...(connected ? [{ name: 'Companies', icon: Building2, to: '/companies' }] : []),
  { name: 'Saved', icon: Bookmark, to: '/saved' },
  { name: 'Applications', icon: Layers3, to: '/applications' },
  { name: 'Calendar', icon: CalendarDays, to: '/calendar' },
]
</script>
<template>
  <div class="side">
    <RouterLink to="/" aria-label="CareerPilot home" class="brand" @click="store.close"
      ><BrandMark /><span>CareerPilot</span></RouterLink
    >
    <nav aria-label="Workspace">
      <p class="nav-title">Workspace</p>
      <RouterLink
        v-for="link in links"
        :key="link.to"
        :to="link.to"
        :title="link.name"
        @click="store.close"
      >
        <component :is="link.icon" :size="19" /><span>{{ link.name }}</span>
        <span v-if="link.name === 'Saved'" class="count">{{ ' ' + store.saved.length }}</span>
      </RouterLink>
      <div class="nav-rule"></div>
      <button
        class="assistant-link"
        aria-label="AI Assistant"
        title="AI Assistant"
        @click="store.open('assistant')"
      >
        <Sparkles :size="19" /><span>AI Assistant</span>
      </button>
    </nav>
    <div class="side-bottom">
      <ThemeSwitcher />
      <button
        class="settings-link"
        title="Settings"
        aria-label="Settings"
        @click="connected ? $router.push('/settings') : store.open('settings')"
      >
        <Settings2 :size="19" /><span>Settings</span>
      </button>
      <button
        class="profile-link"
        title="Profile menu"
        @click="connected ? $router.push('/profile') : store.open('profile')"
      >
        <span class="sr-only">Profile menu</span
        ><span class="avatar">{{
          name
            .split(/\s+/)
            .slice(0, 2)
            .map((n) => n[0])
            .join('')
            .toUpperCase() || '·'
        }}</span
        ><span class="person"
          >{{ name || 'My profile'
          }}<small>{{ connected ? 'Local profile' : 'Demo profile' }}</small></span
        ><ChevronsUpDown :size="16" />
      </button>
    </div>
  </div>
</template>
