<!--
Hotel_manager.vue
酒店经理日报表页面，支持日期选择、自动刷新、数据归一化。
-->
<script setup>
// 日报表脚本
// - 选择日期获取日报
// - 自动定时刷新
<template>
  <div class="container">
    <div class="card controls">
      <div class="controls-left">
        <div class="label">选择日期</div>
        <el-date-picker
          v-model="selectedDate"
          type="date"
          value-format="YYYY-MM-DD"
          format="YYYY-MM-DD"
          placeholder="请选择日期"
        />
      </div>
      <div class="controls-right">
        <el-button type="primary" @click="fetchDailyReport" :loading="loading">获取日报表</el-button>
      </div>
    </div>

    <div class="card">
      <el-table :data="tableData" style="width: 100%" v-loading="loading">
        <el-table-column prop="room" label="房间号" width="120" />
        <el-table-column prop="total_fee" label="空调总费用" />
        <el-table-column prop="total_duration_minutes" label="服务时长(分钟)" />
        <el-table-column prop="dispatch_count" label="调度次数" />
      </el-table>
    </div>
  </div>
</template>

<script setup>
import { onMounted, onBeforeUnmount, ref } from 'vue'
import request from '@/utils/request'
import { ElMessage } from 'element-plus'

const selectedDate = ref('')
const loading = ref(false)
const tableData = ref([
  { room: '101', total_fee: '0.00', total_duration_minutes: 0, dispatch_count: 0 },
  { room: '102', total_fee: '0.00', total_duration_minutes: 0, dispatch_count: 0 },
  { room: '103', total_fee: '0.00', total_duration_minutes: 0, dispatch_count: 0 },
  { room: '104', total_fee: '0.00', total_duration_minutes: 0, dispatch_count: 0 },
  { room: '105', total_fee: '0.00', total_duration_minutes: 0, dispatch_count: 0 },
])

const formatDate = (d) => {
  const year = d.getFullYear()
  const month = String(d.getMonth() + 1).padStart(2, '0')
  const day = String(d.getDate()).padStart(2, '0')
  return `${year}-${month}-${day}`
}

const normalizeRows = (rows) => {
  const base = {
    '101': { room: '101', total_fee: '0.00', total_duration_minutes: 0, dispatch_count: 0 },
    '102': { room: '102', total_fee: '0.00', total_duration_minutes: 0, dispatch_count: 0 },
    '103': { room: '103', total_fee: '0.00', total_duration_minutes: 0, dispatch_count: 0 },
    '104': { room: '104', total_fee: '0.00', total_duration_minutes: 0, dispatch_count: 0 },
    '105': { room: '105', total_fee: '0.00', total_duration_minutes: 0, dispatch_count: 0 },
  }

  for (const r of rows || []) {
    const room = String(r.room)
    if (!base[room]) continue
    base[room] = {
      room,
      total_fee: Number(r.total_fee || 0).toFixed(2),
      // 规则：10s 计 1min
      total_duration_minutes: Math.round(Number(r.total_duration || 0) / 10),
      dispatch_count: Number(r.dispatch_count || 0),
    }
  }

  return Object.values(base)
}

const fetchDailyReport = async () => {
  if (!selectedDate.value) {
    ElMessage.warning('请选择日期')
    return
  }
  loading.value = true
  try {
    const res = await request.get('/report/daily', { params: { date: selectedDate.value } })
    if (res?.status === 400) {
      ElMessage.error(res.message || '日期格式错误')
      return
    }
    tableData.value = normalizeRows(res)
  } catch (e) {
    console.error(e)
    ElMessage.error('获取日报表失败')
  } finally {
    loading.value = false
  }
}

onMounted(() => {
  selectedDate.value = formatDate(new Date())
  fetchDailyReport()
  timer = setInterval(fetchDailyReport, 1000)
})

let timer = null

onBeforeUnmount(() => {
  if (timer) clearInterval(timer)
})
</script>

<style scoped>
.container {
  padding: 20px;
  background: linear-gradient(135deg, #e0e7ff, #c7d2fe);
  border-radius: 20px;
}

.card {
  background: #ffffff;
  border-radius: 20px;
  padding: 16px;
  margin-bottom: 16px;
  box-shadow: 0 10px 20px rgba(0, 0, 0, 0.1);
}

.controls {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  gap: 16px;
}

.controls-left {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.controls-right {
  display: flex;
  align-items: center;
}

.label {
  color: #666;
  font-size: 13px;
}
</style>