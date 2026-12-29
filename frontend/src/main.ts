import { createApp } from 'vue'
import { createPinia } from 'pinia'
import { VueQueryPlugin } from '@tanstack/vue-query'
import { router } from './router'
import AppShell from './layouts/AppShell.vue'
import './styles/theme.css'
import './styles/layout.css'
import './styles/dashboard.css'
import './styles/panels.css'
import './styles/workspace.css'

import { restoreViews } from './composables/viewInputs'

void restoreViews().then(() =>
  createApp(AppShell)
    .use(createPinia())
    .use(VueQueryPlugin, {
      queryClientConfig: { defaultOptions: { queries: { networkMode: 'always', retry: false } } },
    })
    .use(router)
    .mount('#app'),
)
