import { createRouter, createWebHashHistory } from 'vue-router'
import { connected } from '@/api/local'
import OverviewPage from '@/features/overview/OverviewPage.vue'
const results = () => import('@/features/opportunities/SearchPage.vue')
const planner = () => import('@/features/planner/PlannerPage.vue')
export const router = createRouter({
  history: createWebHashHistory(),
  routes: [
    ...(connected
      ? [
          {
            path: '/profile',
            name: 'My profile',
            component: () => import('@/features/profile/ProfilePage.vue'),
          },
          {
            path: '/settings',
            name: 'Settings',
            component: () => import('@/features/profile/SettingsPage.vue'),
          },
        ]
      : []),
    { path: '/', component: OverviewPage, name: 'Overview' },
    ...(connected
      ? [
          {
            path: '/automations',
            name: 'Automations',
            component: () => import('@/features/workbench/Automations.vue'),
          },
          {
            path: '/studio',
            name: 'Résumé Studio',
            component: () => import('@/features/workbench/Library.vue'),
          },
          {
            path: '/outreach',
            name: 'Outreach',
            component: () => import('@/features/workbench/Outreach.vue'),
          },
          {
            path: '/desk',
            name: 'Review desk',
            component: () => import('@/features/workbench/Desk.vue'),
          },
          {
            path: '/companies',
            component: () => import('@/features/opportunities/CompaniesPage.vue'),
            name: 'Companies',
          },
        ]
      : []),
    { path: '/discover', component: results, name: 'Discover' },
    { path: '/saved', component: results, name: 'Saved' },
    { path: '/applications', component: planner, name: 'Applications' },
    { path: '/calendar', component: planner, name: 'Calendar' },
    { path: '/:pathMatch(.*)*', redirect: '/' },
  ],
  scrollBehavior: () => ({ top: 0 }),
})
router.afterEach((to) => {
  document.title = String(to.name) + (connected ? ' · CareerPilot' : ' · CareerPilot demo')
})
