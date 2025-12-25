<template>
  <div class="container">
    <div
      v-for="room in rooms"
      :key="room.id"
      class="card room-card"
      v-loading="room.loading"
    >
      <div class="room-header">
        <div class="room-title">房间 {{ room.id }}</div>
        <div class="room-nav">
          <el-button class="nav-btn" @click="changeDay(room.id, -1)">&lt;</el-button>
          <div class="room-date">{{ room.date }}</div>
          <el-button class="nav-btn" @click="changeDay(room.id, +1)">&gt;</el-button>
        </div>
      </div>

      <div class="room-body">
        <div class="metric">
          <div class="label">空调总费用</div>
          <div class="value">￥{{ room.data.total_fee }}</div>
        </div>
        <div class="metric">
          <div class="label">服务时长(分钟)</div>
          <div class="value">{{ room.data.total_duration_minutes }}</div>
        </div>
        <div class="metric">
          <div class="label">调度次数</div>
          <div class="value">{{ room.data.dispatch_count }}</div>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup>
import { onMounted, reactive } from 'vue'
import request from '@/utils/request'
import { ElMessage } from 'element-plus'

const ROOM_IDS = ['101', '102', '103', '104', '105']

const rooms = reactive(
  ROOM_IDS.map((id) => ({
    id,
    date: '',
    loading: false,
    data: {
      total_fee: '0.00',
      total_duration_minutes: 0,
      dispatch_count: 0,
    },
  }))
)

const dailyCache = new Map()

const formatDate = (d) => {
  const year = d.getFullYear()
  const month = String(d.getMonth() + 1).padStart(2, '0')
  const day = String(d.getDate()).padStart(2, '0')
  return `${year}-${month}-${day}`
}

const addDays = (dateStr, delta) => {
  const d = new Date(`${dateStr}T00:00:00`)
  d.setDate(d.getDate() + delta)
  return formatDate(d)
}

const fetchDaily = async (dateStr) => {
  if (dailyCache.has(dateStr)) {
    return dailyCache.get(dateStr)
  }
  const res = await request.get('/report/daily', { params: { date: dateStr } })
  const map = {}
  for (const id of ROOM_IDS) {
    map[id] = {
      total_fee: '0.00',
      total_duration_minutes: 0,
      dispatch_count: 0,
    }
  }
  for (const item of res || []) {
    const roomId = String(item.room)
    if (!map[roomId]) continue
    map[roomId] = {
      total_fee: Number(item.total_fee || 0).toFixed(2),
      total_duration_minutes: Math.round((item.total_duration || 0) / 60),
      dispatch_count: item.dispatch_count || 0,
    }
  }
  dailyCache.set(dateStr, map)
  return map
}

const refreshRoom = async (roomId) => {
  const room = rooms.find((r) => r.id === roomId)
  if (!room) return

  room.loading = true
  try {
    const daily = await fetchDaily(room.date)
    room.data = daily[roomId] || {
      total_fee: '0.00',
      total_duration_minutes: 0,
      dispatch_count: 0,
    }
  } catch (e) {
    console.error(e)
    ElMessage.error('加载日报表失败')
  } finally {
    room.loading = false
  }
}

const changeDay = async (roomId, delta) => {
  const room = rooms.find((r) => r.id === roomId)
  if (!room || !room.date) return
  room.date = addDays(room.date, delta)
  await refreshRoom(roomId)
}

onMounted(async () => {
  const today = formatDate(new Date())
  for (const room of rooms) {
    room.date = today
  }
  await Promise.all(rooms.map((r) => refreshRoom(r.id)))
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

.room-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 12px;
}

.room-title {
  font-size: 18px;
  font-weight: 700;
  color: #222;
}

.room-nav {
  display: flex;
  align-items: center;
  gap: 10px;
}

.nav-btn {
  padding: 0 10px;
}

.room-date {
  min-width: 110px;
  text-align: center;
  color: #333;
  font-size: 14px;
}

.room-body {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 12px;
}

.metric {
  background: #f8f8ff;
  border-radius: 12px;
  padding: 12px;
}

.label {
  color: #666;
  font-size: 13px;
}

.value {
  margin-top: 6px;
  color: #111;
  font-size: 18px;
  font-weight: 700;
}
</style>