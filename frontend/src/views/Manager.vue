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

              <div class="report-card">
                <div class="report-header">
                  <div>
                    <h3>空调日报表（按房间）</h3>
                    <p class="sub">统计：空调总费用 / 服务时长 / 调度次数</p>
                  </div>
                  <div class="controls">
                    <el-date-picker
                      v-model="reportDate"
                      type="date"
                      placeholder="选择日期"
                      value-format="YYYY-MM-DD"
                      style="width: 170px"
                    />
                    <el-button type="primary" @click="fetchReport" :loading="loading">刷新</el-button>
                    <el-button type="success" @click="printReport" :loading="exporting">打印日报表</el-button>
                  </div>
                </div>
                <el-table :data="reportData" stripe style="width: 100%" v-loading="loading">
                  <el-table-column label="房间号" prop="room" width="100" />
                  <el-table-column label="空调总费用" prop="total_fee" width="140" />
                  <el-table-column label="服务时长(分钟)" prop="total_duration_minutes" width="160" />
                  <el-table-column label="调度次数" prop="dispatch_count" width="140" />
                </el-table>
              </div>
      </main>
    </div>
  </div>
</template>

<script setup>
import { useRoute } from 'vue-router';
      import { computed, ref, onMounted } from 'vue';
      import { ElMessage } from 'element-plus';
      import request from '@/utils/request';

const $route = useRoute();
const userRole = localStorage.getItem('user-role');

const isMenuItemEnabled = (itemRole) => {
  return userRole === itemRole;
};

const logout = () => {
  location.href = '/login';
};

const reportDate = ref('');
const reportData = ref([]);
const loading = ref(false);
const exporting = ref(false);

const fetchReport = async () => {
  loading.value = true;
  try {
    const params = reportDate.value ? { params: { date: reportDate.value } } : {};
    const res = await request.get('/report/daily', params);
    reportData.value = (res || []).map(item => ({
      room: item.room,
      total_fee: Number(item.total_fee || 0).toFixed(2),
      total_duration_minutes: Math.round((item.total_duration || 0) / 60),
      dispatch_count: item.dispatch_count || 0,
    }));
  } catch (e) {
    console.error(e);
    ElMessage.error('加载日报表失败');
  } finally {
    loading.value = false;
  }
};

const printReport = async () => {
  exporting.value = true;
  try {
    const params = reportDate.value ? { params: { date: reportDate.value } } : {};
    const res = await request.get('/report/daily/export', params);
    if (res === 'succeed') {
      ElMessage.success('日报表已导出到服务器');
    } else {
      ElMessage.error('导出失败');
    }
  } catch (e) {
    console.error(e);
    ElMessage.error('导出失败');
  } finally {
    exporting.value = false;
  }
};

onMounted(() => {
  const today = new Date();
  reportDate.value = today.toISOString().split('T')[0];
  fetchReport();
});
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

.report-card {
  margin-top: 20px;
  background: #fff;
  border-radius: 16px;
  padding: 16px;
  box-shadow: 0 8px 20px rgba(0, 0, 0, 0.08);
}

.report-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 12px;
}

.report-header h3 {
  margin: 0;
  font-size: 18px;
  color: #222;
}

.sub {
  margin: 2px 0 0 0;
  color: #666;
  font-size: 13px;
}

.controls {
  display: flex;
  align-items: center;
  gap: 10px;
}
</style>