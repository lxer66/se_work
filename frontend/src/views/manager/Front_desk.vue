<template>
  <div class="container">
    <div class="card">
      <h3>办理入住</h3>
      <el-form :model="data.checkinForm" :rules="checkinRules" ref="checkinFormRef" label-width="90px">
        <el-form-item label="用户名" prop="username">
          <el-select v-model="data.checkinForm.username" placeholder="请选择用户">
            <el-option v-for="user in userOptions" :key="user" :label="user" :value="user" />
          </el-select>
        </el-form-item>
        <el-form-item label="密码" prop="password">
          <el-input v-model="data.checkinForm.password" placeholder="请输入密码" />
        </el-form-item>
        <el-form-item label="房间号" prop="room">
          <el-select v-model="data.checkinForm.room" placeholder="请选择房间">
            <el-option v-for="room in roomOptions" :key="room" :label="room" :value="room" />
          </el-select>
        </el-form-item>
        <el-form-item label="入住天数" prop="days">
          <el-input-number v-model="data.checkinForm.days" :min="1" />
        </el-form-item>
        <el-form-item label="每日房费" prop="amount">
          <el-input-number v-model="data.checkinForm.amount" :min="0" :step="50" />
        </el-form-item>
        <el-form-item label="押金" prop="deposit">
          <el-input-number v-model="data.checkinForm.deposit" :min="0" :step="50" />
        </el-form-item>
        <el-form-item>
          <el-button type="primary" @click="submitCheckin">确认入住</el-button>
        </el-form-item>
      </el-form>
    </div>

    <div class="card search-bar">
      <el-input
        style="width: 500px; margin-right: 10px"
        placeholder="请输入房间号查询"
        v-model="data.searchQuery"
      ></el-input>
      <el-button type="primary" @click="handleSearch">查询</el-button>
      <el-button type="info" @click="handleReset">重置</el-button>
    </div>

    <div class="card">
      <el-table stripe :data="data.tableData" style="width: 100%;">
        <el-table-column label="用户" prop="id" width="70"></el-table-column>
        <el-table-column label="房间号" prop="room" width="90"></el-table-column>
        <el-table-column label="入住时间" prop="in_time"></el-table-column>
        <el-table-column label="离开时间" prop="out_time"></el-table-column>
        <el-table-column label="空调总费用" prop="ac_cost" width="100"></el-table-column>
        <el-table-column label="住宿总费用" prop="accommodation_cost" width="100"></el-table-column>
        <el-table-column label="餐饮总费用" prop="dining_cost" width="100"></el-table-column>
        <el-table-column label="押金" prop="deposit" width="90"></el-table-column>

        <el-table-column label="操作" align="center" width="500">
          <template #default="{ row }">
            <el-button type="primary" plain @click="handleGet(row.room)">获取详单</el-button>
            <el-button type="primary" plain @click="handleLogout(row.id)">办理退房</el-button>
            <el-button type="success" plain @click="handlePrintACBill(row.id)">打印空调账单</el-button>
            <el-button type="success" plain @click="handlePrintAccommodationBill(row.id)">打印住宿账单</el-button>
            <el-button type="warning" plain @click="handlePrintAllBills">打印全部账单</el-button>
          </template>
        </el-table-column>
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

    <el-dialog
      :title="`详单信息 - 房间号: ${data.selectedRoomId}`"
      width="60%"
      v-model="data.formVisible"
      :close-on-click-modal="false"
      destroy-on-close
    >
      <div class="card">
        <el-table stripe :data="data.operatorData" style="width: 100%;">
          <el-table-column label="房间号" prop="room" width="70"></el-table-column>
          <el-table-column label="请求时间" prop="request_time"></el-table-column>
          <el-table-column label="服务开始时间" prop="start_time"></el-table-column>
          <el-table-column label="服务结束时间" prop="end_time"></el-table-column>
          <el-table-column label="服务时长" prop="duration"></el-table-column>
          <el-table-column label="风速" prop="wind_speed"></el-table-column>
          <el-table-column label="当前费用" prop="current_cost"></el-table-column>
          <el-table-column label="费率" prop="Fee_rate"></el-table-column>
          <el-table-column label="操作" prop="operation"></el-table-column>
          <el-table-column label="操作时间" prop="operation_time"></el-table-column>
          <el-table-column label="额外参数" prop="extra_param"></el-table-column>
          
        </el-table>
      </div>
      <template #footer>
        <span class="dialog-footer">
          <el-button @click="data.formVisible = false">返 回</el-button>
          <el-button type="primary" @click="handlePrint()">打 印</el-button>
        </span>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import request from "@/utils/request";
import { reactive, onMounted, onUnmounted, ref } from "vue";
import { ElMessage, ElMessageBox } from "element-plus";

request.get('/').then(res => {
  console.log(res)
})

const userOptions = ['u1', 'u2', 'u3', 'u4', 'u5'];
const roomOptions = ['101', '102', '103', '104', '105'];
const checkinFormRef = ref();
const checkinRules = {
  username: [{ required: true, message: '请选择用户', trigger: 'change' }],
  password: [{ required: true, message: '请输入密码', trigger: 'blur' }],
  room: [{ required: true, message: '请选择房间', trigger: 'change' }],
  days: [{ type: 'number', required: true, message: '请输入入住天数', trigger: 'change' }],
  amount: [{ type: 'number', required: true, message: '请输入每日房费', trigger: 'change' }],
  deposit: [{ type: 'number', required: true, message: '请输入押金', trigger: 'change' }],
};

const totalData = ref([]);

const data = reactive({
  pageNum: 1,
  pageSize: 9,
  formVisible: false,
  form: {},
  tableData: [],
  total: 0,
  searchQuery: '',
  searchResults: [],
  operatorData: [],
  selectedUserName: '',
  checkinForm: {
    username: '',
    password: '',
    room: '',
    days: 1,
    amount: 0,
    deposit: 0,
  },
});

const submitCheckin = () => {
  checkinFormRef.value.validate(async (valid) => {
    if (!valid) {
      return;
    }
    try {
      const response = await request.post('/checkin', {
        name: data.checkinForm.username,
        password: data.checkinForm.password,
        room_number: Number(data.checkinForm.room),
        amount: data.checkinForm.amount,
        stay_duration: data.checkinForm.days,
        deposit: data.checkinForm.deposit,
      });

      if (response && response.status === 'OK') {
        ElMessage.success('办理入住成功');
        fetchAllBills();
        data.checkinForm.password = '';
      } else {
        ElMessage.error(response.message || '办理入住失败');
      }
    } catch (error) {
      console.error('Error during check-in:', error);
      ElMessage.error('办理入住失败');
    }
  });
};

const fetchAllBills = async () => {
  try {
    const response = await request.get('/all_bill');
    const bills = response; // 获取所有账单数据
    const formattedBills = Object.entries(bills).map(([userName, value]) => ({
      id: userName,  
      room: value['房间号'],  // 房间号
      in_time: value['入住时间'],  // 入住时间
      out_time: value['离开时间'] || 'N/A',  // 离开时间，如果没有则为 'N/A'
      ac_cost: value['空调总费用'] || 'N/A',  // 空调费用，如果没有则为 'N/A'
      accommodation_cost: value['住宿总费用'] || 'N/A',  // 住宿费用，如果没有则为 'N/A'
      dining_cost: value['餐饮总费用'] || 0,  // 餐饮费用
      deposit: value['押金'] || 0  // 押金
    }));
    totalData.value = formattedBills;  // 更新表格数据
    handleCurrentChange(data.pageNum);  // 刷新当前页的数据
  } catch (error) {
    console.error('Error fetching bills:', error);
  }
};

onMounted(() => {
  fetchAllBills();
  const interval = setInterval(fetchAllBills, 5000);

  onUnmounted(() => {
    clearInterval(interval);
  });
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

const fetchDetail = async (userName) => {
  try {
    const response = await request.get(`/ach_commits/${userName}`);
    const detailData = response;
    data.operatorData = detailData.map(item => ({
      room: item['房间号'],               // 房间号
      current_cost: item['当前费用'],        // 当前费用
      Fee_rate: item['费率'],
      wind_speed: item['风速'],             // 风速
      operation: item['操作'],             // 操作
      operation_time: item['操作时间'],     // 操作时间
      extra_param: item['额外参数'] || 'N/A', // 额外参数，若没有则为 'N/A'
      request_time: item['请求时间'],       // 请求时间
      start_time: item['服务开始时间'],     // 服务开始时间
      end_time: item['服务结束时间'],       // 服务结束时间
      duration: item['服务时长'],           // 服务时长
    }));
  } catch (error) {
    console.error('Error fetching detail:', error);
  }
};

const handlePrintACBill = async (userName) => {
  try {
    const response = await request.get(`/export_ac_bill/${userName}`);
    if (response === "succeed") {
      ElMessageBox.alert('空调账单打印成功', '信息', {
        confirmButtonText: '确定'
      });
    } else {
      ElMessageBox.alert('空调账单打印失败', '错误', {
        confirmButtonText: '确定'
      });
    }
  } catch (error) {
    console.error('Error during printing AC bill:', error);
    ElMessageBox.alert('空调账单打印失败', '错误', {
      confirmButtonText: '确定'
    });
  }
};

// 打印住宿账单
const handlePrintAccommodationBill = async (userName) => {
  try {
    const response = await request.get(`/export_accommodation_bill/${userName}`);
    if (response === "succeed") {
      ElMessageBox.alert('住宿账单打印成功', '信息', {
        confirmButtonText: '确定'
      });
    } else {
      ElMessageBox.alert('住宿账单打印失败', '错误', {
        confirmButtonText: '确定'
      });
    }
  } catch (error) {
    console.error('Error during printing accommodation bill:', error);
    ElMessageBox.alert('住宿账单打印失败', '错误', {
      confirmButtonText: '确定'
    });
  }
};

const handlePrintAllBills = async () => {
  try {
    await request.get("/export_all_bill");
    ElMessageBox.alert('全部账单打印完毕', '信息', {
      confirmButtonText: '确定'
    });
  } catch (error) {
    console.error('Error during printing all bills:', error);
  }
};

const handleGet = (roomId) => {
  const userBill = data.tableData.find(bill => bill.room === roomId);
  if (userBill) {
    const userName = userBill.id;
    data.selectedUserName = userBill.id;
    fetchDetail(userName);
    data.selectedRoomId = roomId;
    data.formVisible = true;
  } else {
    console.error('No user found for room:', roomId);
  }
};

const handlePrint = async () => {
  if (data.selectedUserName) {
    try {
      await request.get(`/export_ach_commits/${data.selectedUserName}`);
      ElMessageBox.alert('打印完毕', '信息', {
        confirmButtonText: '确定'
      });
    } catch (error) {
      console.error('Error during printing:', error);
    }
  } else {
    console.error('No username selected for printing');
  }
};

const handleLogout = async (username) => {
  try {
    await request.get(`/logout/${username}`);
    ElMessage.success('退房办理完成');
    fetchAllBills();
  } catch (error) {
    console.error('Error during logout:', error);
  }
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

.dialog-footer {
  display: flex;
  justify-content: flex-end;
  padding: 10px 0;
}
</style>