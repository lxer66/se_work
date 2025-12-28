import threading
import datetime

from scheduler.schedule_struct import Schedule_cache_item


class ScheduleCache:
    """
    作为缓存，使用Schedule_cache_item对象。避免前端的请求导致对数据库的直接访问。
    """

    def __init__(self):
        self.served_clients = {}
        self.lock = threading.Lock()

    def add_client(self, room_number_str, user_name, temperature, check_in_time, deposit: float = 0.0):
        with self.lock:
            if room_number_str not in self.served_clients:
                item = Schedule_cache_item(
                    room_number=room_number_str,
                    user_name=user_name,
                    temperature=str(temperature),
                    check_in_time=check_in_time,
                    deposit=deposit
                )
                self.served_clients[user_name] = item
                return True
            else:
                return False

    def has_client(self, user_name) -> bool:
        with self.lock:
            return user_name in self.served_clients.keys()

    def update_temperature(self, user_name, temperature):
        with self.lock:
            if user_name in self.served_clients:
                self.served_clients[user_name].temperature = str(temperature)
            else:
                return "当前客户不存在"

    def update_speed(self, user_name, speed):
        with self.lock:
            if user_name in self.served_clients:
                self.served_clients[user_name].speed = speed
            else:
                return "当前客户不存在"

    def update_current_bill(self, user_name, current_bill):
        with self.lock:
            if user_name in self.served_clients:
                self.served_clients[user_name].current_bill = current_bill
            else:
                return "当前客户不存在"

    def update_current_segment_cost(self, user_name, current_segment_cost):
        """更新当前服务阶段的费用（实时显示）"""
        with self.lock:
            if user_name in self.served_clients:
                self.served_clients[user_name].current_segment_cost = current_segment_cost
            else:
                return "当前客户不存在"

    def update_AC_bill(self, user_name, AC_bill):
        with self.lock:
            if user_name in self.served_clients:
                self.served_clients[user_name].AC_bill = AC_bill
            else:
                return "当前客户不存在"

    def update_Accommodation_bill(self, user_name, Accommodation_bill):
        with self.lock:
            if user_name in self.served_clients:
                self.served_clients[user_name].Accommodation_bill = Accommodation_bill
            else:
                return "当前客户不存在"

    def update_check_out_time(self, user_name, check_out_time: datetime.datetime):
        with self.lock:
            if user_name in self.served_clients:
                self.served_clients[user_name].check_out_time = check_out_time
            else:
                return "当前客户不存在"

    def update_usage_duration(self, user_name, usage_duration: datetime.timedelta):
        with self.lock:
            if user_name in self.served_clients:
                self.served_clients[user_name].usage_duration = usage_duration
            else:
                return "当前客户不存在"
    
    def get_client(self, user_name):
        """获取客户缓存信息"""
        with self.lock:
            return self.served_clients.get(user_name)
    
    def update_is_on(self, user_name, is_on: bool):
        """更新空调开关状态"""
        with self.lock:
            if user_name in self.served_clients:
                self.served_clients[user_name].is_on = is_on
            else:
                return "当前客户不存在"
    
    def update_target_temp(self, user_name, target_temp):
        """更新目标温度"""
        with self.lock:
            if user_name in self.served_clients:
                self.served_clients[user_name].target_temp = str(target_temp)
            else:
                return "当前客户不存在"
    
    def update_dining_bill(self, user_name, dining_bill):
        """更新餐饮费用"""
        with self.lock:
            if user_name in self.served_clients:
                self.served_clients[user_name].dining_bill = dining_bill
            else:
                return "当前客户不存在"

    def update_deposit(self, user_name, deposit: float):
        """更新押金"""
        with self.lock:
            if user_name in self.served_clients:
                self.served_clients[user_name].deposit = deposit
            else:
                return "当前客户不存在"
