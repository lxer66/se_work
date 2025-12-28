<!--
Admin.vue
房间管理页面，支持房间信息展示、定时刷新、分页、搜索。
-->
<script setup>
// 房间管理脚本
// - 定时刷新所有房间信息
// - 支持分页、搜索、重置
<template>
  <div class="container">
    <div class="card search-bar">
      <el-input
        style="width: 300px; margin-right: 10px"
        placeholder="请输入房间号查询"
        v-model="data.searchQuery"
      ></el-input>
      <el-button type="primary" @click="handleSearch">查询</el-button>
      <el-button type="info" @click="handleReset">重置</el-button>
    </div>

    <div class="card">
      <el-table stripe :data="data.tableData" style="width: 100%;">
        <el-table-column label="房间号" prop="id" width="70"></el-table-column>
        <el-table-column label="空调状态" prop="status"></el-table-column>
        <el-table-column label="当前风速" prop="wind"></el-table-column>
        <el-table-column label="当前温度" prop="temp"></el-table-column>
        <el-table-column label="目标温度" prop="temptar"></el-table-column>
        <el-table-column label="使用时长" prop="time"></el-table-column>
        <el-table-column label="累计费用" prop="cost"></el-table-column>
      </el-table>
    </div>

    <div class="card">
      <el-pagination
        background
        layout="prev, pager, next"
        :page-size="data.pageSize"
        v-model:current-page="data.pageNum"
        v-model:page-size="data.pageSize"
        @current-change="handleCurrentChange"
        :total="data.total"
      />
    </div>
  </div>
</template>

<script setup>
import request from "@/utils/request";
import { reactive, onMounted, onBeforeUnmount, ref } from "vue";

let refreshInterval;

const totalData = ref([]);

const data = reactive({
  pageNum: 1,
  pageSize: 9,
  tableData: [],
  total: 0,
  searchQuery: '',
  searchResults: [],
  editFormVisible: false,
  currentEdit: {},
});

const loadRoomDetail = async (roomId) => {
  try {
    // 调用后端接口获取房间详细信息
    const response = await request.get(`/room_details/${roomId}`);
    if (response.error) {
      return null;  // 如果返回错误信息，则跳过
    }
    const duration = Number(response['使用时长'] || 0);
    const durationMin = Math.round(duration / 10); // 10s 为1min，四舍五入取整
    // 格式化并返回需要的数据
    return {
      id: roomId,
      status: response['空调状态'] ?? '空闲',
      wind: response['当前风速'] ?? 'None',
      temp: response['当前温度'] ?? 0,
      temptar: response['目标温度'] ?? '-',
      time: durationMin,
      cost: Number(response['累计费用'] ?? 0).toFixed(2),
    };
  } catch (error) {
    console.warn(`Failed to load details for room ${roomId}:`, error);
    return null;
  }
};

const loadAllRoomDetails = async () => {
  const roomIds = ['101', '102', '103', '104', '105'];  
  const roomDetailsPromises = roomIds.map(roomId => loadRoomDetail(roomId)); 
  const roomDetails = await Promise.all(roomDetailsPromises); 
  totalData.value = roomDetails.filter(detail => detail !== null);  
  data.total = totalData.value.length;  
  handleCurrentChange(data.pageNum); 
};

onMounted(() => {
  loadAllRoomDetails();  
  refreshInterval = setInterval(() => {
    loadAllRoomDetails(); 
  }, 1000);
});

onBeforeUnmount(() => {
  clearInterval(refreshInterval);  
});

const handleCurrentChange = (pageNum) => {
  data.pageNum = pageNum;
  const startIndex = (pageNum - 1) * data.pageSize;
  const endIndex = startIndex + data.pageSize;

  if (data.searchResults.length > 0) {
    data.tableData = data.searchResults.slice(startIndex, endIndex);  
  } else {
    data.tableData = totalData.value.slice(startIndex, endIndex);  
  }
};

const handleSearch = () => {
  if (data.searchQuery) {

    data.searchResults = totalData.value.filter((item) =>
      Object.values(item).some(value =>
        value.toString().toLowerCase().includes(data.searchQuery.toLowerCase())
      )
    );
    handleCurrentChange(1); 
  } else {
    data.searchResults = [];
    handleCurrentChange(1);
  }
};

const handleReset = () => {
  data.searchQuery = '';  
  data.searchResults = [];
  handleCurrentChange(1);  
};
</script>

<style scoped>
.container {
  padding: 20px;
  background: linear-gradient(135deg, #e0e7ff, #c7d2fe);
  border-radius: 20px;
  box-shadow: 0 15px 30px rgba(0, 0, 0, 0.1);
}

.card {
  background: #ffffff;
  border-radius: 20px;
  padding: 20px;
  margin-bottom: 20px;
  box-shadow: 0 10px 20px rgba(0, 0, 0, 0.1);
  transition: transform 0.3s ease, box-shadow 0.3s ease;
}

.card:hover {
  transform: translateY(-5px);
  box-shadow: 0 15px 25px rgba(0, 0, 0, 0.15);
}

.search-bar {
  display: flex;
  justify-content: center;
  align-items: center;
  margin-bottom: 20px;
}

.el-button {
  transition: background 0.3s ease, transform 0.3s ease;
}

.el-button:hover {
  transform: translateY(-2px);
}
</style>