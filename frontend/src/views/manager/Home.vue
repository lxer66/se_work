<template> 
  <div class="monitor">
    <!-- 空调控制器部分 -->
    <div class="card control-panel" :class="{ disabled: isSleeping }">
      <h1>空调控制器</h1>
      <div class="temperature-control">
        <label for="temp">目标温度:</label>
        <div class="temp-input">
          <input id="temp" type="number" v-model.number="targetTemp" :disabled="isSleeping" @focus="showTooltip('请输入目标温度')" @blur="hideTooltip" />
        </div>
        <span v-if="tooltipVisible" class="tooltip">{{ tooltipText }}</span>
      </div>
      <div class="speed-control">
        <label>风速选择:</label>
        <div class="speed-options">
          <i class="fas fa-wind" @click="setWindSpeed('low')" :class="{ active: windSpeed === 'low', disabled: isSleeping }" style="font-size: 20px; color: #4caf50;"></i>
          <i class="fas fa-wind" @click="setWindSpeed('medium')" :class="{ active: windSpeed === 'medium', disabled: isSleeping }" style="font-size: 24px; color: #ffeb3b;"></i>
          <i class="fas fa-wind" @click="setWindSpeed('high')" :class="{ active: windSpeed === 'high', disabled: isSleeping }" style="font-size: 28px; color: #f44336;"></i>
        </div>
      </div>
      <div class="mode-control">
        <label>空调模式:</label>
        <select v-model="acMode" @change="updateMode" :disabled="isSleeping">
          <option value="" disabled>请选择模式</option>
          <option value="cold">制冷</option>
          <option value="warm">制热</option>
        </select>
      </div>
      <div class="power-switch">
        <label for="power">空调开关:</label>
        <label class="switch">
          <input type="checkbox" id="power" v-model="isOn" :disabled="isSleeping">
          <span class="slider round"></span>
        </label>
      </div>
      <button :disabled="isSleeping" @click="updateStatus">手动更新空调状态</button>
    </div>

    <!-- 房间状态部分 -->
    <div class="card room-status">
      <h1>房间状态</h1>
      <div class="status-info">
        <div>房间ID: {{ roomId }}</div>
        <div>休眠状态:
          <label class="switch">
            <input type="checkbox" v-model="isSleeping">
            <span class="slider round"></span>
          </label>
        </div>
        <div>当前温度: {{ currentTemp.toFixed(1) }}</div>
        <div>当前风速: {{ currentWindSpeed }}</div>
        <div>累积费用: {{ cumulativeCost.toFixed(2) }}</div>
        <div>空调模式: {{ acMode ? (acMode === 'cold' ? '冷' : '热') : '未设置' }}</div>
      </div>
    </div>

    <!-- 点餐功能部分 -->
    <div class="card food-order">
      <h1>点餐服务</h1>
      <div class="food-options">
        <div class="food-item" v-for="food in foodList" :key="food.name">
          <img :src="food.img" alt="food.name" class="food-image"/>
          <div class="food-details">
            <h3>{{ food.name }}</h3>
            <p>{{ food.description }}</p>
            <p class="price">¥{{ food.price }}</p>
            <button @click="orderFood(food)">点餐</button>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>

<script>
import request from '@/utils/request.js';
import { ElMessage } from 'element-plus';
import pastaImg from '@/assets/imgs/pasta.png';
import steakImg from '@/assets/imgs/steak.png';
import friedRiceImg from '@/assets/imgs/fried_rice.png';
export default {
  data() {
    return {
      roomId: '101',
      targetTemp: 25,
      currentTemp: 32,
      windSpeed: 'medium',
      currentWindSpeed: 'medium',
      isOn: false,
      cumulativeCost: 0,
      acMode: '',
      isSleeping: false,
      tempInterval: null,
      activeUser: '',
      tooltipVisible: false,
      tooltipText: '',
      isPollingUpdate: false,

      // 食物菜单
      foodList: [
        {
          name: '意大利面',
          description: '经典的意大利面，搭配香浓番茄酱。',
          price: 35.0,
          img: pastaImg  // 使用 import 引入图片
        },
        {
          name: '牛排',
          description: '嫩滑的牛排，搭配香草黄油。',
          price: 88.0,
          img: steakImg
        },
        {
          name: '炒饭',
          description: '香喷喷的炒饭，加入新鲜蔬菜与鸡蛋。',
          price: 25.0,
          img: friedRiceImg
        }
      ]

    };
  },
  methods: {
    orderFood(food) {
      this.$message.success(`已点餐: ${food.name}`);
      // 在此处处理点餐逻辑，比如将订单信息发送给后台
    },

    // 其他空调控制的处理方法...
  }
};
</script>

<style scoped>
.monitor {
  display: flex;
  justify-content: space-around;
  align-items: flex-start;
  gap: 40px;
  padding: 40px;
  background: linear-gradient(135deg, #e0e7ff, #c7d2fe);
  border-radius: 20px;
  box-shadow: 0 15px 30px rgba(0, 0, 0, 0.1);
}

.card {
  background: #ffffff;
  border-radius: 20px;
  padding: 30px;
  width: 400px;
  box-shadow: 0 15px 30px rgba(0, 0, 0, 0.1);
  text-align: center;
  transition: transform 0.3s ease, box-shadow 0.3s ease;
}

.card:hover {
  transform: translateY(-10px);
  box-shadow: 0 20px 40px rgba(0, 0, 0, 0.15);
}

.card h1 {
  font-size: 28px;
  font-weight: bold;
  margin-bottom: 25px;
  color: #1e3a8a;
  font-family: 'Roboto', sans-serif;
}

/* 点餐功能样式 */
.card.food-order {
  background: #ffffff;
  border-radius: 20px;
  padding: 30px;
  width: 400px;
  box-shadow: 0 15px 30px rgba(0, 0, 0, 0.1);
  text-align: center;
}

.food-options {
  display: flex;
  flex-direction: column;
  gap: 20px;
}

.food-item {
  display: flex;
  justify-content: space-between;
  align-items: center;
  background-color: #f9fafb;
  border-radius: 10px;
  padding: 10px;
  box-shadow: 0 2px 5px rgba(0, 0, 0, 0.1);
}

.food-image {
  width: 80px;
  height: 80px;
  object-fit: cover;
  border-radius: 10px;
}

.food-details {
  flex: 1;
  padding-left: 10px;
  text-align: left;
}

.food-details h3 {
  margin: 0;
  font-size: 18px;
  color: #333;
}

.food-details p {
  margin: 5px 0;
  font-size: 14px;
  color: #666;
}

.price {
  font-size: 16px;
  font-weight: bold;
  color: #e34a47;
}

button {
  background: linear-gradient(135deg, #3b82f6, #60a5fa);
  color: white;
  border: none;
  padding: 8px 16px;
  border-radius: 20px;
  cursor: pointer;
  transition: background 0.3s ease, transform 0.3s ease;
}

button:hover {
  background: linear-gradient(135deg, #2563eb, #3b82f6);
  transform: translateY(-3px);
}
</style>
