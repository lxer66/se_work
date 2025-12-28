import threading
import datetime

from scheduler.schedule_struct import Schedule_cache_item


class ScheduleCache:
    """
    前端缓存管理类。
    作用：
    - 使用 Schedule_cache_item 对象缓存房间/用户的实时状态，避免频繁访问数据库。
    - 支持多线程并发访问，所有操作均加锁，保证线程安全。
    - 提供添加、查询、更新温度/风速/费用/服务段费用等接口，供主线程与前端调用。
    详见各方法注释。
    """

    def __init__(self):
        """
        初始化缓存字典和线程锁。
        served_clients: 以 user_name 为 key，Schedule_cache_item 为 value。
        lock: 线程锁，保证并发安全。
        """
        self.served_clients = {}
        self.lock = threading.Lock()

    def add_client(self, room_number_str, user_name, temperature, check_in_time, deposit: float = 0.0):
        """
        添加新客户到缓存。
        若房间号未被缓存，则创建 Schedule_cache_item 并加入 served_clients。
        """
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
        """
        判断指定用户是否在缓存中。
        """
        with self.lock:
            return user_name in self.served_clients.keys()

    def update_temperature(self, user_name, temperature):
        """
        更新指定用户的当前温度。
        """
        with self.lock:
            if user_name in self.served_clients:
                self.served_clients[user_name].temperature = str(temperature)
            else:
                return "当前客户不存在"

    def update_speed(self, user_name, speed):
        """
        更新指定用户的当前风速。
        """
        with self.lock:
            if user_name in self.served_clients:
                self.served_clients[user_name].speed = speed
            else:
                return "当前客户不存在"

    def update_current_bill(self, user_name, current_bill):
        """
        更新指定用户的当前费用。
        """
        with self.lock:
            if user_name in self.served_clients:
                self.served_clients[user_name].current_bill = current_bill
            else:
                return "当前客户不存在"

    def update_current_segment_cost(self, user_name, current_segment_cost):
        """
        更新当前服务阶段的费用（用于前端实时显示）。
        """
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
