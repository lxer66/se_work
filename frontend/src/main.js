// main.js
// 前端入口文件，初始化 Vue 应用。
// 主要功能：
// - 挂载 App 根组件
// - 注册路由、ElementPlus 组件库及中文包
// - 注册全局图标组件

import '@fortawesome/fontawesome-free/css/all.css';
import { createApp } from 'vue'
import App from './App.vue'
import router from './router'
import ElementPlus from 'element-plus'
import zhCn from 'element-plus/dist/locale/zh-cn.mjs'
import * as ElementPlusIconsVue from '@element-plus/icons-vue'

import '@/assets/css/global.css'

const app = createApp(App) // 创建 Vue 应用实例


// 注册路由和 ElementPlus 组件库
app.use(router)
app.use(ElementPlus, {
    locale: zhCn,
})
app.mount('#app') // 挂载到页面

// 全局注册 ElementPlus 图标组件
for (const [key, component] of Object.entries(ElementPlusIconsVue)) {
    app.component(key, component)
}