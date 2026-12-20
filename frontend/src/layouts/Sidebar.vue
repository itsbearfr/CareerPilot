<script setup lang="ts">
import {
  Building2,
  LayoutGrid,
  ClipboardList,
  Compass,
  Bookmark,
  CalendarDays,
  Layers3,
  Settings2,
  Sparkles,
  ChevronsUpDown,
} from '@lucide/vue'
import { useRouter } from 'vue-router'
import { useWorkspace } from '@/stores/workspace'
import { connected } from '@/api/local'
import BrandMark from '@/components/BrandMark.vue'
import ThemeSwitcher from '@/components/ThemeSwitcher.vue'
defineProps<{ name: string }>()
const store = useWorkspace()
const router = useRouter()
function navigate(section: 'settings' | 'profile', event: MouseEvent) {
  // WebKit does not focus a button on pointer activation. Give the
  // native dialog a return target before opening it.
  if (event.currentTarget instanceof HTMLElement) event.currentTarget.focus({ preventScroll: true })
  if (!connected) {
    store.open(section)
    return
  }
  store.close()
  void router.push('/' + section)
}
const links = [
  { name: 'Overview', icon: LayoutGrid, to: '/' },
  { name: 'Discover', icon: Compass, to: '/discover' },
  ...(connected ? [{ name: 'Companies', icon: Building2, to: '/companies' }] : []),
  { name: 'Saved', icon: Bookmark, to: '/saved' },
  { name: 'Applications', icon: Layers3, to: '/applications' },
  { name: 'Calendar', icon: CalendarDays, to: '/calendar' },
  ...(connected ? [{ name: 'Review desk', icon: ClipboardList, to: '/desk' }] : []),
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
        tabindex="0"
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
        @click="navigate('settings', $event)"
      >
        <Settings2 :size="19" /><span>Settings</span>
      </button>
      <button class="profile-link" title="Profile menu" @click="navigate('profile', $event)">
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
