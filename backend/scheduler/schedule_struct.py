from pydantic import BaseModel
import datetime

"""
本文件定义了在schedule_thread.py中要用到的结构：
ScheduleItem: 表示服务对象，在用户打开空调时被创建，在用户关闭空调时被释放
ScheduleTask: 表示请求对象，服务器运行时接收到空调操作的request请求后，将相关请求以该结构发送给处理请求的函数
Schedule_cache_item: 表示缓存对象，缓存前端需要的、需要存入数据库的部分信息
"""

# 服务对象
class ScheduleItem(BaseModel):
    room_number: str
    mode: str  # 制热和制冷、
    state: str  # running, waiting, free
    current_temp: str
    current_bill: float = 0.00  # 当前费用在这里，累积费用在数据库User里

    target_temp: str = None
    now_speed: str = None  # high, medium, low
    last_speed: str = None  # high, medium, low
    serving_start_time: datetime.datetime = None
    serving_end_time: datetime.datetime = None
    waiting_start_time: datetime.datetime = None
    waiting_end_time: datetime.datetime = None
    request_time: datetime.datetime = None


class ScheduleTask(BaseModel):
    room_number: int
    op_type: str  # on, temperature, speed, off
    op_value: str  # mode(cold or warm) or [new_temperature] or [high, medium, low]


class Schedule_cache_item(BaseModel):
    room_number: str
    user_name: str
    temperature: str
    speed: str = None
    current_bill: float = None
    AC_bill: float = None
    Accommodation_bill: float = None
    check_in_time: datetime.datetime
    check_out_time: datetime.datetime = None
    usage_duration: datetime.timedelta = None
    is_on: bool = False  # 空调开关状态
    target_temp: str = None  # 目标温度
    dining_bill: float = 0.0  # 餐饮费用
    deposit: float = 0.0  # 押金
    # 当前服务段（阶段）产生的费用（用于前端实时显示）
    current_segment_cost: float = 0.0


