import {createRouter, createWebHistory} from 'vue-router'

const router = createRouter({
  history: createWebHistory(import.meta.env.BASE_URL),
  routes: [
    
    {
      path: '/',
      redirect: '/login', // 将默认路由重定向到 /login
    },
    {
      path: '/login',
      name: 'Login',
      component: () => import('@/views/Login.vue'), // 登录页面
    },
    {
      path: '/manager',
      name: 'Manager',
      component: () => import('@/views/Manager.vue'), // Manager 作为框架页面
      children: [
        { path: 'home', name: 'Home', component: () => import('@/views/manager/Home.vue') },
        { path: 'admin', name: 'Admin', component: () => import('@/views/manager/Admin.vue') },
        { path: 'set', name: 'Set', component: () => import('@/views/manager/Set.vue') },
        { path: 'front_desk', name: 'Front_desk', component: () => import('@/views/manager/Front_desk.vue') },
        { path: 'hotel_manager', name: 'Hotel_manager', component: () => import('@/views/manager/Hotel_manager.vue') },
      ]
    }



  ]
})

export default router
