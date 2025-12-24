<template>
  <div class="container">
    <div class="card search-bar">
      <el-button type="primary" @click="fetchStatistics">获取统计报表</el-button>
    </div>

    <div class="card">
      <h3>统计报表</h3>
      <el-table stripe :data="statisticsData" style="width: 100%;">
        <el-table-column label="总空调收入" prop="total_ac_revenue" width="150"></el-table-column>
        <el-table-column label="总房费收入" prop="total_accommodation_revenue" width="150"></el-table-column>
        <el-table-column label="总收入" prop="total_hotel_revenue" width="150"></el-table-column>
        <el-table-column label="营业开始时间" prop="start_time"></el-table-column>
        <el-table-column label="营业结束时间" prop="end_time"></el-table-column>
      </el-table>
    </div>

    <!-- 其余部分保持不变 -->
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
import { reactive, ref } from "vue";
import { ElMessage } from "element-plus";

const data = reactive({
  pageNum: 1,
  pageSize: 9,
  tableData: [],
  total: 0,
  searchQuery: '',
  searchResults: [],
});

const statisticsData = ref([]); // 用于存储统计数据

const fetchStatistics = async () => {
  try {
    const response = await request.get('/export_all_bill');  // 调用导出统计数据的API
    if (response.status === 'succeed') {
      statisticsData.value = [
        {
          total_ac_revenue: response.total_ac_revenue,
          total_accommodation_revenue: response.total_accommodation_revenue,
          total_hotel_revenue: response.total_hotel_revenue,
          start_time: response.start_time,
          end_time: response.end_time,
        }
      ];
    } else {
      ElMessage.error('无法获取统计报表');
    }
  } catch (error) {
    console.error("Error fetching statistics:", error);
    ElMessage.error('获取统计报表失败');
  }
};

// 以下是你原有的代码，保持不变
const loadRoomDetail = async (roomId) => {
  try {
    const response = await request.get(`/room_details/${roomId}`);
    if (response.error) {
      return null; 
    }
    const duration = Number(response['使用时长'] || 0);
    const durationMin = Math.round(duration / 10);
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

