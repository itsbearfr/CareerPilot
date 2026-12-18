import { createRouter, createWebHashHistory } from 'vue-router'
import OverviewPage from '@/features/overview/OverviewPage.vue'
const results = () => import('@/features/opportunities/SearchPage.vue')
const planner = () => import('@/features/planner/PlannerPage.vue')
export const router = createRouter({
  history: createWebHashHistory(),
  routes: [
    { path: '/', component: OverviewPage, name: 'Overview' },
    { path: '/discover', component: results, name: 'Discover' },
    { path: '/saved', component: results, name: 'Saved' },
    { path: '/applications', component: planner, name: 'Applications' },
    { path: '/calendar', component: planner, name: 'Calendar' },
    { path: '/:pathMatch(.*)*', redirect: '/' },
  ],
  scrollBehavior: () => ({ top: 0 }),
})
router.afterEach((to) => {
  document.title = String(to.name) + ' · CareerPilot demo'
})
