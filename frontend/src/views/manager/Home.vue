<template>
  <div class="monitor">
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
  </div>
</template>

<script>
import request from '@/utils/request.js';
import { ElMessage } from 'element-plus';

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
    };
  },
  mounted() {
    this.activeUser = JSON.parse(localStorage.getItem('user')).username;
    this.fetchRoomInfo(this.activeUser);
    this.startPolling();
  },
  beforeUnmount() {
    this.stopPolling();
  },
  methods: {
    startPolling() {
      this.pollingInterval = setInterval(() => {
        this.fetchRoomInfo(this.activeUser);
      }, 1000);
    },
    stopPolling() {
      if (this.pollingInterval) {
        clearInterval(this.pollingInterval);
      }
    },
    fetchRoomInfo(userName) {
      request.get(`/room_info/${userName}`).then(response => {
        console.log(response)
        if (response) { 
          const data = response; 
          this.isPollingUpdate = true;
          this.roomId = data['房间号'] || '0';
          this.currentTemp = data['当前温度'] || 0;
          this.currentWindSpeed = data['风速'] || 'None';
          if (this.currentWindSpeed !== 'None') {
            this.windSpeed = this.currentWindSpeed;
          }
          this.cumulativeCost = data['累积费用'] || 0;
          this.acMode = data['空调模式'] || '';
          this.isOn = data['空调状态'];
          if (data['目标温度']) {
            this.targetTemp = data['目标温度'];
          }
          this.$nextTick(() => {
            this.isPollingUpdate = false;
          });
        } else {
          console.error('无效的响应数据:', response);
          ElMessage.error('获取房间信息失败。请稍后重试。');
        }
      }).catch(error => {
        console.error('获取房间信息失败:', error);
      });
    },

    updateMode() {
      if (!this.acMode) {
        return;
      }
      const userName = this.activeUser;
      request.get(`/opt/set_mode/${userName}/${this.acMode}`).then(res => {
        if (res && (res.status === 'OK' || typeof res === 'string')) {
          ElMessage.success('空调模式已更新');
        } else {
          ElMessage.error(res.message || '设置模式失败');
        }
      }).catch(error => {
        ElMessage.error('设置模式失败: ' + error.message);
      });
    },

    power_on() {
      const userName = this.activeUser;
      if (!this.acMode) {
        ElMessage.error('请先选择空调模式');
        this.isOn = false;
        return;
      }
      this.isOn = true;
      request.get(`/opt/power_on/${userName}`).then(response_on => {
        if (typeof response_on === 'string' || response_on.success) {
          ElMessage.success('空调已打开');
        } else {
          ElMessage.error('连接失败:', error);
        }
      }).catch(error => {
        ElMessage.error('打开空调失败:', error);
      });
    },
    power_off() {
      const userName = this.activeUser;
      this.isOn = false;
      request.get(`/opt/power_off/${userName}`).then(response_off => {
        if (typeof response_off === 'string' || response_off.success) {
          ElMessage.success('空调已关闭');
        } else {
          ElMessage.error('连接失败:', error);
        }
      }).catch(error => {
        ElMessage.error('关闭空调失败:', error);
      });
    },
    setTargetTemp() {
      const userName = this.activeUser;
      if (this.isOn) {
        const tartemp = this.targetTemp;
        request.get(`/opt/set_temp/${userName}/${tartemp}`).then(response_setTemp => {
          if (response_setTemp.success) {
            this.currentTemp = tartemp; // 更新当前温度
            ElMessage.success('温度设置成功');
          } else {
            ElMessage.error('连接失败：', error);
          }
        }).catch(error => {
          ElMessage.error('设置温度失败：', error);
        });
      }
    },
    setTargetWind() {
      const userName = this.activeUser;
      if (this.isOn) {
        const tarwind = this.windSpeed;
        request.get(`/opt/set_wind_speed/${userName}/${tarwind}`).then(response_setWind => {
          if (typeof response_setWind === 'string' || response_setWind.success) {
            ElMessage.success('风速设置成功');
            // 立即同步前端显示，避免轮询覆盖
            this.currentWindSpeed = tarwind;
          } else {
            ElMessage.error('连接失败：', error);
          }
        }).catch(error => {
          ElMessage.error('设置风速失败：', error);
        });
      }
    },
    showTooltip(text) {
      this.tooltipText = text;
      this.tooltipVisible = true;
    },
    hideTooltip() {
      this.tooltipVisible = false;
    },
    setWindSpeed(speed) {
      if (!this.isSleeping) {
        this.windSpeed = speed;
        this.currentWindSpeed = speed; // 立即更新前端显示的风速
        this.setTargetWind(); // 确保在设置风速时调用后端接口
        ElMessage.success(`风速设置为${speed === 'low' ? '低' : speed === 'medium' ? '中' : '高'}`);
      }
    },
  },
  watch: {
    isSleeping(newVal) {
      if (newVal) {
        this.windSpeed = 'medium';
        this.targetTemp = 28;
        this.power_off();
      }
    },
    isOn(newVal) {
      if (this.isPollingUpdate) return;
      if (newVal) {
        this.power_on();
      } else {
        this.power_off();
      }
    },
    targetTemp(newTemp, oldTemp) {
      if (this.isPollingUpdate) return;
      if (this.isOn && newTemp !== oldTemp) {
        this.setTargetTemp();
      }
    },
    windSpeed(newSpeed, oldSpeed) {
      if (this.isPollingUpdate) return;
      if (this.isOn && newSpeed !== oldSpeed) {
        this.setTargetWind();
      }
    },
  },
  computed: {
    isDisabled() {
      return this.isSleeping;
    }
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

.card div {
  font-size: 18px;
  margin-bottom: 15px;
  color: #374151;
  font-family: 'Roboto', sans-serif;
}

.temp-input, .speed-options {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 10px;
}

.temp-input i, .speed-options i {
  font-size: 24px;
  cursor: pointer;
  transition: color 0.3s ease, transform 0.1s ease;
}

.temp-input i.disabled, .speed-options i.disabled {
  color: #ccc;
  cursor: not-allowed;
}

.temp-input i:hover:not(.disabled), .speed-options i:hover:not(.disabled) {
  color: #3b82f6;
  transform: scale(1.1);
}

.speed-options i.active {
  color: #3b82f6;
}

button {
  background: linear-gradient(135deg, #3b82f6, #60a5fa);
  color: white;
  border: none;
  padding: 14px 28px;
  border-radius: 30px;
  cursor: pointer;
  transition: background 0.3s ease, transform 0.3s ease;
}

button:hover {
  background: linear-gradient(135deg, #2563eb, #3b82f6);
  transform: translateY(-3px);
}

.switch {
  position: relative;
  display: inline-block;
  width: 50px;
  height: 28px;
}

.switch input {
  opacity: 0;
  width: 0;
  height: 0;
}

.slider {
  position: absolute;
  cursor: pointer;
  top: 0;
  left: 0;
  right: 0;
  bottom: 0;
  background-color: #ccc;
  transition: .4s;
  border-radius: 28px;
}

.slider:before {
  position: absolute;
  content: "";
  height: 24px;
  width: 24px;
  left: 2px;
  bottom: 2px;
  background-color: white;
  transition: .4s;
  border-radius: 50%;
}

input:checked + .slider {
  background-color: #3b82f6;
}

input:checked + .slider:before {
  transform: translateX(22px);
}

.tooltip {
  display: inline-block;
  background-color: #333;
  color: #fff;
  padding: 5px 10px;
  border-radius: 5px;
  position: absolute;
  top: -30px;
  left: 50%;
  transform: translateX(-50%);
  font-size: 14px;
  white-space: nowrap;
  z-index: 10;
}
</style>