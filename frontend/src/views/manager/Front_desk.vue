<!--
Front_desk.vue
前台服务页面，支持入住、预定、账单查询、导出、轮询刷新。
-->
<script setup>
// 前台服务脚本
// - 办理入住、预定
// - 查询/导出账单、详单
// - 轮询刷新数据
<template>
  <div class="container">
    <div class="card">
      <h3>预定入住</h3>
      <el-form :model="data.reserveForm" :rules="reserveRules" ref="reserveFormRef" label-width="90px">
        <el-form-item label="用户名" prop="username">
          <el-select v-model="data.reserveForm.username" placeholder="请选择用户">
            <el-option v-for="user in userOptions" :key="user" :label="user" :value="user" />
          </el-select>
        </el-form-item>
        <el-form-item label="密码" prop="password">
          <el-input v-model="data.reserveForm.password" placeholder="请输入密码" />
        </el-form-item>
        <el-form-item label="房间号" prop="room">
          <el-select v-model="data.reserveForm.room" placeholder="可选，留空自动分配" @change="updateReservePrice">
            <el-option v-for="room in roomOptions" :key="room" :label="room" :value="room" />
          </el-select>
        </el-form-item>
        <el-form-item label="入住日期" prop="checkInDate">
          <el-date-picker
            v-model="data.reserveForm.checkInDate"
            type="date"
            placeholder="选择入住日期"
            :disabled-date="(time) => time.getTime() < Date.now() - 8.64e7"
            style="width: 100%"
            @change="updateReservePrice"
          />
        </el-form-item>
        <el-form-item label="退房日期" prop="checkOutDate">
          <el-date-picker
            v-model="data.reserveForm.checkOutDate"
            type="date"
            placeholder="选择退房日期"
            :disabled-date="(time) => !data.reserveForm.checkInDate || time.getTime() <= data.reserveForm.checkInDate.getTime()"
            style="width: 100%"
            @change="updateReservePrice"
          />
        </el-form-item>
        <el-form-item label="每日房费" prop="amount">
          <el-input-number v-model="data.reserveForm.amount" :min="0" :step="50" />
        </el-form-item>
        <el-form-item label="押金" prop="deposit">
          <el-input-number v-model="data.reserveForm.deposit" :min="0" :step="50" />
        </el-form-item>
        <el-form-item>
          <el-button type="primary" @click="submitReserve">确认预定</el-button>
        </el-form-item>
      </el-form>
      <div class="tip-row">
        <span>预定总费用（房费）：￥{{ reserveTotalFee }}</span>
        <span>预定总押金：￥{{ reserveTotalDeposit }}</span>
      </div>
    </div>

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
          <el-select v-model="data.checkinForm.room" placeholder="请选择房间" @change="updateCheckinPrice">
            <el-option v-for="room in roomOptions" :key="room" :label="room" :value="room" />
          </el-select>
        </el-form-item>
        <el-form-item label="入住天数" prop="days">
          <el-input-number v-model="data.checkinForm.days" :min="1" @change="updateCheckinPrice" />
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
      <div class="tip-row">
        <span>入住总费用（房费）：￥{{ checkinTotalFee }}</span>
        <span>入住总押金：￥{{ checkinTotalDeposit }}</span>
      </div>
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
      <h3>当前入住信息</h3>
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
            <el-button type="primary" plain @click="handleGet(row.id)">获取详单</el-button>
            <el-button type="primary" plain @click="handleLogout(row.id)">办理退房</el-button>
            <el-button type="success" plain @click="handleGetACBill(row.id)">获取账单</el-button>
            <el-button type="success" plain @click="handleGetAccommodationBill(row.id)">获取住宿账单</el-button>
          </template>
        </el-table-column>
      </el-table>
    </div>

    <div class="card">
      <h3>预定信息（未入住展示）</h3>
      <el-table stripe :data="data.reservations" style="width: 100%;">
        <el-table-column label="用户" prop="user" width="80"></el-table-column>
        <el-table-column label="房间号" prop="room" width="90"></el-table-column>
        <el-table-column label="预定入住" prop="start"></el-table-column>
        <el-table-column label="预定退房" prop="end"></el-table-column>
        <el-table-column label="预定总费用" prop="total_fee" width="120"></el-table-column>
        <el-table-column label="预定押金" prop="deposit" width="120"></el-table-column>
        <el-table-column label="类型" width="80">
          <template #default>预定</template>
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
          <el-table-column label="目标温度" prop="target_temp"></el-table-column>
          <el-table-column label="累积费用" prop="current_cost"></el-table-column>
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

    <el-dialog
      :title="`空调账单 - ${data.selectedUserName}`"
      width="40%"
      v-model="data.acBillVisible"
      :close-on-click-modal="false"
      destroy-on-close
    >
      <div class="card">
        <el-descriptions :column="1" border>
          <el-descriptions-item label="房间号">{{ data.acBillData.房间号 }}</el-descriptions-item>
          <el-descriptions-item label="入住时间">{{ data.acBillData.入住时间 }}</el-descriptions-item>
          <el-descriptions-item label="离开时间">{{ data.acBillData.离开时间 || 'N/A' }}</el-descriptions-item>
          <el-descriptions-item label="空调总费用">￥{{ formatMoney(data.acBillData.空调总费用) }}</el-descriptions-item>
        </el-descriptions>
      </div>
      <template #footer>
        <span class="dialog-footer">
          <el-button @click="data.acBillVisible = false">返 回</el-button>
          <el-button type="primary" @click="handlePrintACBillExport()">打 印</el-button>
        </span>
      </template>
    </el-dialog>

    <el-dialog
      :title="`住宿账单 - ${data.selectedUserName}`"
      width="40%"
      v-model="data.accommodationBillVisible"
      :close-on-click-modal="false"
      destroy-on-close
    >
      <div class="card">
        <el-descriptions :column="1" border>
          <el-descriptions-item label="房间号">{{ data.accommodationBillData.房间号 }}</el-descriptions-item>
          <el-descriptions-item label="入住时间">{{ data.accommodationBillData.入住时间 }}</el-descriptions-item>
          <el-descriptions-item label="离开时间">{{ data.accommodationBillData.离开时间 || 'N/A' }}</el-descriptions-item>
          <el-descriptions-item label="住宿总费用">￥{{ formatMoney(data.accommodationBillData.住宿总费用) }}</el-descriptions-item>
          <el-descriptions-item label="押金">￥{{ formatMoney(data.accommodationBillData.押金) }}</el-descriptions-item>
          <el-descriptions-item label="餐饮总费用">￥{{ formatMoney(data.accommodationBillData.餐饮总费用) }}</el-descriptions-item>
        </el-descriptions>
      </div>
      <template #footer>
        <span class="dialog-footer">
          <el-button @click="data.accommodationBillVisible = false">返 回</el-button>
          <el-button type="primary" @click="handlePrintAccommodationBillExport()">打 印</el-button>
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
const reserveFormRef = ref();
const checkinRules = {
  username: [{ required: true, message: '请选择用户', trigger: 'change' }],
  password: [{ required: true, message: '请输入密码', trigger: 'blur' }],
  room: [{ required: true, message: '请选择房间', trigger: 'change' }],
  days: [{ type: 'number', required: true, message: '请输入入住天数', trigger: 'change' }],
  amount: [{ type: 'number', required: true, message: '请输入每日房费', trigger: 'change' }],
  deposit: [{ type: 'number', required: true, message: '请输入押金', trigger: 'change' }],
};

const reserveRules = {
  username: [{ required: true, message: '请选择用户', trigger: 'change' }],
  password: [{ required: true, message: '请输入密码', trigger: 'blur' }],
  room: [{ required: false, message: '请选择房间', trigger: 'change' }],
  checkInDate: [{ required: true, message: '请选择入住日期', trigger: 'change' }],
  checkOutDate: [{ required: true, message: '请选择退房日期', trigger: 'change' }],
  amount: [{ type: 'number', required: true, message: '请输入每日房费', trigger: 'change' }],
  deposit: [{ type: 'number', required: true, message: '请输入押金', trigger: 'change' }],
};

const formatMoney = (v) => {
  if (v === null || v === undefined || v === '' || v === 'N/A') return '0.00';
  const n = Number(v);
  if (Number.isNaN(n)) return '0.00';
  return n.toFixed(2);
};

const totalData = ref([]);

const data = reactive({
  pageNum: 1,
  pageSize: 9,
  formVisible: false,
  acBillVisible: false,
  accommodationBillVisible: false,
  form: {},
  tableData: [],
  total: 0,
  searchQuery: '',
  searchResults: [],
  operatorData: [],
  selectedUserName: '',
  selectedRoomId: '',
  acBillData: {},
  accommodationBillData: {},
  reservations: [],
  reserveForm: {
    username: '',
    password: '',
    room: '',
    checkInDate: null,
    checkOutDate: null,
    amount: 0,
    deposit: 0,
  },
  checkinForm: {
    username: '',
    password: '',
    room: '',
    days: 1,
    amount: 0,
    deposit: 0,
  },
});

const reserveTotalFee = ref(0);
const reserveTotalDeposit = ref(0);
const checkinTotalFee = ref(0);
const checkinTotalDeposit = ref(0);

const ROOM_RATE_MAP = {
  '101': 100,
  '102': 125,
  '103': 150,
  '104': 200,
  '105': 100,
};

const updateReservePrice = () => {
  if (!data.reserveForm.checkInDate || !data.reserveForm.checkOutDate) return;
  const checkIn = new Date(data.reserveForm.checkInDate);
  const checkOut = new Date(data.reserveForm.checkOutDate);
  const days = Math.ceil((checkOut - checkIn) / (1000 * 60 * 60 * 24));
  if (days <= 0) return;
  const roomRate = ROOM_RATE_MAP[data.reserveForm.room] || 0;
  if (roomRate) {
    data.reserveForm.amount = roomRate;
  }
  const totalDeposit = 50 * days;
  reserveTotalDeposit.value = totalDeposit;
  data.reserveForm.deposit = totalDeposit;
  reserveTotalFee.value = roomRate * days;
};

const updateCheckinPrice = () => {
  const days = data.checkinForm.days > 0 ? data.checkinForm.days : 1;
  const roomRate = ROOM_RATE_MAP[data.checkinForm.room] || 0;
  if (roomRate) {
    data.checkinForm.amount = roomRate;
  }
  const totalDeposit = 50 * days;
  data.checkinForm.deposit = totalDeposit;
  checkinTotalDeposit.value = totalDeposit;
  checkinTotalFee.value = roomRate * days;
};

const submitReserve = () => {
  reserveFormRef.value.validate(async (valid) => {
    if (!valid) {
      return;
    }
    try {
      // 计算入住天数
      const checkIn = new Date(data.reserveForm.checkInDate);
      const checkOut = new Date(data.reserveForm.checkOutDate);
      const days = Math.ceil((checkOut - checkIn) / (1000 * 60 * 60 * 24));
      
      const response = await request.post('/reserve', {
        name: data.reserveForm.username,
        password: data.reserveForm.password,
        amount: data.reserveForm.amount,
        room_number: data.reserveForm.room ? Number(data.reserveForm.room) : null,
        check_in_date: checkIn.toISOString().split('T')[0],
        check_out_date: checkOut.toISOString().split('T')[0],
        stay_duration: days,
        deposit: data.reserveForm.deposit,
      });

      if (response && response.status === 'OK') {
        ElMessage.success(`预定成功，房间号：${response.room}，总费用：${response.total_fee}，押金：${response.deposit}`);
        fetchAllBills();
        fetchReservations();
        data.reserveForm.password = '';
        data.reserveForm.room = '';
        data.reserveForm.checkInDate = null;
        data.reserveForm.checkOutDate = null;
        data.reserveForm.amount = 0;
        data.reserveForm.deposit = 0;
        reserveTotalFee.value = 0;
        reserveTotalDeposit.value = 0;
      } else {
        ElMessage.error(response.message || '预定失败');
      }
    } catch (error) {
      console.error('Error during reservation:', error);
      ElMessage.error('预定失败');
    }
  });
};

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
        fetchReservations();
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
      ac_cost: formatMoney(value['空调总费用']),
      accommodation_cost: formatMoney(value['住宿总费用']),
      dining_cost: formatMoney(value['餐饮总费用']),
      deposit: formatMoney(value['押金']),
    }));
    totalData.value = formattedBills;  // 更新表格数据
    handleCurrentChange(data.pageNum);  // 刷新当前页的数据
  } catch (error) {
    console.error('Error fetching bills:', error);
  }
};

const fetchReservations = async () => {
  try {
    const res = await request.get('/reservations');
    data.reservations = (res || []).map(item => ({
      user: item.user,
      room: item.room,
      start: item.start,
      end: item.end,
      total_fee: item.total_fee,
      deposit: item.deposit,
    }));
  } catch (error) {
    console.error('Error fetching reservations:', error);
  }
};

let intervalId;

onMounted(() => {
  fetchAllBills();
  fetchReservations();
  updateCheckinPrice();
  intervalId = setInterval(() => {
    fetchAllBills();
    fetchReservations();
  }, 5000);
});

onUnmounted(() => {
  if (intervalId) {
    clearInterval(intervalId);
  }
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
      current_cost: formatMoney(item['累积费用'] ?? item['当前费用']),        // 累积费用（兼容旧字段）
      Fee_rate: formatMoney(item['费率']),
      wind_speed: item['风速'],             // 风速
      target_temp: item['目标温度'] || 'N/A', // 目标温度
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

const handlePrintACBillExport = async () => {
  try {
    const response = await request.get(`/export_ac_bill/${data.selectedUserName}`);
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

const handleGetACBill = async (userName) => {
  try {
    const response = await request.get(`/get_ac_bill/${userName}`);
    if (response && !response.error) {
      data.acBillData = response;
      data.selectedUserName = userName;
      data.acBillVisible = true;
    } else {
      ElMessage.error(response.error || '获取空调账单失败');
    }
  } catch (error) {
    console.error('Error fetching AC bill:', error);
    ElMessage.error('获取空调账单失败');
  }
};

const handlePrintAccommodationBillExport = async () => {
  try {
    const response = await request.get(`/export_accommodation_bill/${data.selectedUserName}`);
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

const handleGetAccommodationBill = async (userName) => {
  try {
    const response = await request.get(`/get_accommodation_bill/${userName}`);
    if (response && !response.error) {
      data.accommodationBillData = response;
      data.selectedUserName = userName;
      data.accommodationBillVisible = true;
    } else {
      ElMessage.error(response.error || '获取住宿账单失败');
    }
  } catch (error) {
    console.error('Error fetching accommodation bill:', error);
    ElMessage.error('获取住宿账单失败');
  }
};

const handleGet = (userName) => {
  const userBill = data.tableData.find(bill => bill.id === userName);
  if (userBill) {
    data.selectedUserName = userName;
    data.selectedRoomId = userBill.room;
    fetchDetail(userName);
    data.formVisible = true;
  } else {
    console.error('No user found:', userName);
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

.tip-row {
  display: flex;
  gap: 16px;
  margin-top: 12px;
  color: #333;
  font-weight: 600;
}
</style>