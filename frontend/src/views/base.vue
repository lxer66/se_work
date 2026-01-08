<!--
Manager.vue
主界面布局，包含头部、侧边栏、内容区。
根据用户角色动态控制菜单权限。
-->
<script setup>
// 主界面脚本
// - 读取用户角色，动态控制菜单项
// - 提供登出功能
<template>
  <div class="app-container">
    <header class="app-header">
      <div class="logo-section">
        <img src="@/assets/imgs/logo.png" alt="Logo" class="logo" />
        <h1 class="app-title">酒店空调管理系统</h1>
      </div>
      <div class="user-section">
        <img src="https://cube.elemecdn.com/3/7c/3ea6beec64369c2642b92c6726f1epng.png" alt="User Avatar" class="avatar" />
        <span class="user-role">{{ userRole }}</span>
      </div>
    </header>
    <div class="main-layout">
      <aside class="sidebar">
        <el-menu
          router
          :default-active="$route.path"
          :default-openeds="['/manager/home', '2']"
          class="menu"
        >
          <el-menu-item index="/manager/home" :class="{ 'is-disabled': !isMenuItemEnabled('用户') }" :disabled="!isMenuItemEnabled('用户')">
            <el-icon><HomeFilled /></el-icon>
            <span>房间空调</span>
          </el-menu-item>
          <el-menu-item index="/manager/admin" :class="{ 'is-disabled': !isMenuItemEnabled('空调管理员') }" :disabled="!isMenuItemEnabled('空调管理员')">
            <el-icon><Monitor /></el-icon>
            <span>空调监控</span>
          </el-menu-item>
          <el-menu-item index="/manager/set" :class="{ 'is-disabled': !isMenuItemEnabled('空调管理员') }" :disabled="!isMenuItemEnabled('空调管理员')">
            <el-icon><Platform /></el-icon>
            <span>空调设置</span>
          </el-menu-item>
          <el-menu-item index="/manager/front_desk" :class="{ 'is-disabled': !isMenuItemEnabled('前台服务员') }" :disabled="!isMenuItemEnabled('前台服务员')">
            <el-icon><User /></el-icon>
            <span>前台结账</span>
          </el-menu-item>
          <el-menu-item index="/manager/hotel_manager" :class="{ 'is-disabled': !isMenuItemEnabled('酒店经理') }" :disabled="!isMenuItemEnabled('酒店经理')">
            <el-icon><Avatar /></el-icon>
            <span>经理监管</span>
          </el-menu-item>
          <el-menu-item index="login" @click="logout">
            <el-icon><SwitchButton /></el-icon>
            <span>退出系统</span>
          </el-menu-item>
        </el-menu>
      </aside>
      <main class="content">
        <router-view />
      </main>
    </div>
  </div>
</template>

<script setup>
import { useRoute } from 'vue-router';

const $route = useRoute();
const userRole = localStorage.getItem('user-role');

const isMenuItemEnabled = (itemRole) => {
  return userRole === itemRole;
};

const logout = () => {
  location.href = '/login';
};
</script>

<style scoped>
.app-container {
  display: flex;
  flex-direction: column;
  height: 100vh;
  background-color: #f5f7fa;
}

.app-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 0 20px;
  background-color: #ffffff;
  box-shadow: 0 2px 4px rgba(0, 0, 0, 0.1);
  border-bottom: 1px solid #e0e0e0;
}

.logo-section {
  display: flex;
  align-items: center;
}

.logo {
  width: 250px; /* 调整 logo 的宽度 */
  height: 80px; /* 调整 logo 的高度 */
}

.app-title {
  font-weight: bold;
  font-size: 24px;
  margin-left: 10px;
  color: #333;
}

.user-section {
  display: flex;
  align-items: center;
}

.avatar {
  width: 40px;
  height: 40px;
  border-radius: 50%;
}

.user-role {
  margin-left: 10px;
  font-size: 16px;
  color: #555;
}

.main-layout {
  display: flex;
  flex: 1;
}

.sidebar {
  width: 220px;
  background: #ffffff;
  box-shadow: 2px 0 5px rgba(0, 0, 0, 0.1);
  border-right: 1px solid #e0e0e0;
  transition: width 0.3s;
  border-radius: 10px;
  overflow: hidden;
}

.menu {
  border: none;
  padding-top: 20px;
}

.el-menu-item {
  transition: all 0.3s ease;
  border-radius: 5px;
  margin: 5px 10px;
  padding: 10px;
  display: flex;
  align-items: center;
}

.el-menu-item.is-active {
  background-color: #11A983 !important;
  color: #ffffff !important;
}

.el-menu-item:hover {
  background-color: #e0f7f4;
  color: #11A983;
  transform: translateX(5px);
}

.is-disabled {
  color: rgb(150, 150, 150);
  cursor: not-allowed;
}

.is-disabled:hover {
  color: rgb(150, 150, 150);
  background-color: transparent;
}

.content {
  flex: 1;
  padding: 20px;
  background-color: #f8f8ff;
  overflow-y: auto;
}
</style>