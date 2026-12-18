import { createApp } from 'vue'
import { createPinia } from 'pinia'
import { VueQueryPlugin } from '@tanstack/vue-query'
import { router } from './router'
import AppShell from './layouts/AppShell.vue'
import './styles/theme.css'
import './styles/layout.css'
import './styles/dashboard.css'
import './styles/panels.css'

createApp(AppShell).use(createPinia()).use(VueQueryPlugin).use(router).mount('#app')
