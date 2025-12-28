from pydantic import BaseModel
import datetime

"""
本文件定义了调度与计费核心结构体：
1. ScheduleItem（服务对象）：
    - 代表一个房间的空调服务实例，记录当前温度、目标温度、风速、费用、服务/等待时间等。
    - 在用户开机时创建，关机时释放。
    - 负责温度变化、费用累加、详单分段等核心数据。
2. ScheduleTask（任务对象）：
    - 代表一次空调操作请求（如开关机、调温、调风）。
    - 由前端请求转化，供调度主线程处理。
3. Schedule_cache_item（缓存对象）：
    - 供前端实时展示与数据库写入使用，缓存房间/用户的实时状态与账单。
    - 包含当前服务段费用、押金、餐饮等辅助信息。
注释已详细说明各字段含义及结构用途。
"""

class ScheduleItem(BaseModel):
    """
    服务对象：代表一个房间的空调服务实例。
    字段说明：
    - room_number: 房间号
    - mode: 当前模式（制冷/制热）
    - state: 当前状态（running=服务中, waiting=等待, free=空闲）
    - current_temp: 当前温度
    - current_bill: 当前费用（本阶段费用，累计费用见数据库User表）
    - target_temp: 目标温度
    - now_speed: 当前风速（high/medium/low）
    - last_speed: 上一次风速
    - serving_start_time/serving_end_time: 服务段起止时间
    - waiting_start_time/waiting_end_time: 等待段起止时间
    - request_time: 本次请求时间
    用于调度、温度变化、费用计算、详单分段等核心流程。
    """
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
    """
    任务对象：代表一次空调操作请求。
    字段说明：
    - room_number: 房间号
    - op_type: 操作类型（on=开机, temperature=调温, speed=调风, off=关机）
    - op_value: 操作值（模式/新温度/风速）
    用于主线程任务队列，由前端请求转化。
    """
    room_number: int
    op_type: str  # on, temperature, speed, off
    op_value: str  # mode(cold or warm) or [new_temperature] or [high, medium, low]


class Schedule_cache_item(BaseModel):
    """
    缓存对象：用于前端实时展示与数据库写入。
    字段说明：
    - room_number: 房间号
    - user_name: 用户名
    - temperature: 当前温度
    - speed: 当前风速
    - current_bill: 当前费用
    - AC_bill: 空调费用
    - Accommodation_bill: 住宿费用
    - check_in_time/check_out_time: 入住/退房时间
    - usage_duration: 使用时长
    - is_on: 空调开关状态
    - target_temp: 目标温度
    - dining_bill: 餐饮费用
    - deposit: 押金
    - current_segment_cost: 当前服务段费用（用于前端实时显示）
    """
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


