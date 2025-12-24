from typing import Deque
import datetime
from collections import deque
import asyncio
import threading
import time
import math
from decimal import Decimal
from tortoise.functions import Sum
from loguru import logger
import pandas as pd

from scheduler.schedule_struct import (
    ScheduleItem,
    ScheduleTask
)
from scheduler.schedule_cache import ScheduleCache
from sql_utils import DetailedRecord, User, Room

"""
主线程函数，用于处理包括 1.空调操作  2.空调调度  3.空调回温  4.数据库写入

"""


class schedule:
    """
    调度对象， 包含 服务队列 和 等待队列， 用于实现调度。其中 ，
    find_earliest_in_queue 函数用途为 从等待队列选出最适合移入服务队列的对象，从服务队列中选择最适合移入等待队列的对象
    waiting_queue_to_serving_queue 函数用途为 将服务队列中的对象移入等待队列，将等待队列中的对象移入服务队列
    query_serving_queue 函数用途为 查询并展示服务队列与等待队列
    """
    def __init__(self):
        self.serving_queue = [] * 3
        self.waiting_queue = [] * 5

    def find_earliest_in_queue(self, state: str):
        """
        找出waiting_queue中风速最大的，其中等待最早的
        找出serving_queue中风速最小的，其中服务最早的
        :param state:
        :return:
        """
        max_speed_in_waiting = 0
        max_room_in_waiting = None
        min_speed_in_serving = 4
        min_room_in_serving = None
        earliest_time = datetime.datetime(9999, 12, 31, 23, 59, 59)

        match state:
            case 'waiting':
                for item in self.waiting_queue:
                    item_speed = schedule_items_dict[str(item)].now_speed
                    item_speed_level = mapping_dict[item_speed]
                    if item_speed_level > max_speed_in_waiting:
                        max_speed_in_waiting = item_speed_level
                        max_room_in_waiting = item
                max_speed_in_waiting_list = list(filter(lambda x: x == max_speed_in_waiting, self.waiting_queue))
                if len(max_speed_in_waiting_list) > 1:
                    for item in max_speed_in_waiting_list:
                        if item.waiting_start_time < earliest_time:
                            earliest_time = item.waiting_start_time
                            max_room_in_waiting = item
                return max_room_in_waiting, max_speed_in_waiting

            case 'serving':
                for item1 in self.serving_queue:
                    item1_speed = schedule_items_dict[str(item1)].now_speed
                    item1_speed_level = mapping_dict[item1_speed]
                    if item1_speed_level < min_speed_in_serving:
                        min_speed_in_serving = item1_speed_level
                        min_room_in_serving = item1
                min_speed_in_serving_list = list(filter(lambda x: x == min_speed_in_serving, self.serving_queue))
                if len(min_speed_in_serving_list) > 1:
                    for item in min_speed_in_serving_list:
                        if item.serving_start_time < earliest_time:
                            earliest_time = item.serving_start_time
                            min_room_in_serving = item
                return min_room_in_serving, min_speed_in_serving

            case _:
                return False

    async def waiting_queue_to_serving_queue(self, waiting_room, *serving_room):
        """
        若当前服务队列不满，则只需输入waiting_room,将等待队列中的对象移入服务队列
        若当前服务队列已满，则需输入waiting_room与serving_room，将等待队列中的对象移入服务队列，同时将服务队列中的对象加入等待队列
        :param waiting_room:
        :param serving_room:
        :return:
        """
        if serving_room:
            serving_room = serving_room[0]
            self.serving_queue = list(filter(lambda x: x != serving_room, self.serving_queue))
            schedule_items_dict[serving_room].serving_end_time = datetime.datetime.now().replace(
                microsecond=0)
            schedule_items_dict[serving_room].waiting_start_time = datetime.datetime.now().replace(
                microsecond=0)
            await add_record(schedule_items_dict[serving_room], "scheduled")
            self.waiting_queue.append(serving_room)
            schedule_items_dict[serving_room].state = 'waiting'

        self.waiting_queue = list(filter(lambda x: x != waiting_room, self.waiting_queue))
        schedule_items_dict[waiting_room].state = "running"
        schedule_items_dict[waiting_room].waiting_end_time = datetime.datetime.now().replace(microsecond=0)
        schedule_items_dict[waiting_room].serving_start_time = datetime.datetime.now().replace(microsecond=0)
        self.serving_queue.append(waiting_room)

    def query_serving_queue(self):
        logger.debug(
            f"Serving queue: {self.serving_queue}, Waiting queue: {self.waiting_queue}")
        return 0


schedule_task_queue: Deque[ScheduleTask] = deque([])  # 任务队列，将由handle_task_queue()处理其中任务，包括 开空调、调温、调风、关空调
task_queue_lock = threading.Lock()  # 任务锁
stop_event = threading.Event()

schedule_items_dict = {}  # 服务对象字典，其中key为room_number，value为ScheduleItem对象

last_step_time: datetime.datetime = None

cold_limit = [18, 28]   # 制冷上下限
warm_limit = [18, 25]   # 制热上下限
init_temp = {}   # 房间内初始温度列表
last_target_temp = {}  # 保存每个房间上次设置的目标温度
last_speed = {}  # 保存每个房间上次设置的风速
accumulated_bill = {}  # 保存每个房间的累积费用（不随关机清零）
last_step_temp = {}  # 保存每个房间上一个时间步的温度
last_step_state = {}  # 保存每个房间上一个时间步的运行状态(running/waiting/free)

mapping_dict = {'low': 1, 'medium': 2, 'high': 3}    # 风速优先级比较字典
bill_rate = {'low': 0.33, 'medium': 0.5, 'high': 1}  # 风速费率字典

# 风速对应的温度变化速率（每10秒变化的温度）
temp_change_rate = {'low': 0.33, 'medium': 0.5, 'high': 1.0}

time_slot = 10   # 时间片轮转调度中的等待时间，严格按10s时间片

scheduler = schedule()  # 调度器实例
schedule_cache = ScheduleCache()  # 缓存实例

# 时间步记录列表
step_records = []  # 用于记录每个时间步的状态
current_step = 0  # 当前时间步计数器
is_recording = False  # 是否正在记录的标志

# 测试同步信号控制
test_sync_mode = False  # 是否开启测试文件与调度器的同步
step_ready_event = threading.Event()  # 用于向测试文件发送“下一步可读”信号
test_step_counter = 0  # 记录已经完成的时间步编号（与调度步保持一致）


def add_task_to_queue(task: ScheduleTask):
    """
    添加任务到任务队列
    :param task:
    :return:
    """
    with task_queue_lock:  # 加锁
        schedule_task_queue.append(task)  # 添加任务到队列


def enable_test_sync():
    """开启测试同步模式，并清空步进信号。"""
    global test_sync_mode, test_step_counter
    test_sync_mode = True
    test_step_counter = 0
    step_ready_event.clear()


def disable_test_sync():
    """关闭测试同步模式并清空信号。"""
    global test_sync_mode
    test_sync_mode = False
    step_ready_event.clear()


def wait_for_step_signal(timeout: float = 30.0):
    """阻塞等待调度器完成一步后发出的信号。"""
    signaled = step_ready_event.wait(timeout)
    if not signaled:
        return None
    step_ready_event.clear()
    return test_step_counter


async def wait_for_step_signal_async(timeout: float = 30.0):
    """异步封装，便于在FastAPI端等待同步信号。"""
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(None, wait_for_step_signal, timeout)


async def add_record(item: ScheduleItem, event: str, *params):
    """
    持久化到数据库中的函数
    主要是记录到DetailedRecord表中
    创建详单条件为： 关机、调风、被调度出服务队列、达到目标温度
    :param item:
    :param event:
    :param params:
    :return:
    """
    room_number = item.room_number
    serving_speed = item.now_speed
    user = await User.filter(room_number=room_number).first()
    if user:
        user_name = user.name
        if params:   # 对于不在服务队列中但却请求的服务对象，创建以下详单，称为空详单
            await DetailedRecord.create(user_name=user_name,
                                        room_number=room_number,
                                        serving_speed=serving_speed,
                                        request_time=item.request_time,
                                        start_time=None,
                                        end_time=None,
                                        duration=None,
                                        amount=0.00,
                                        Fee_rate=0.00,
                                        event=event)
            return
        # 对于其他情况，生成以下详单
        raw_duration = item.serving_end_time - item.serving_start_time
        duration_seconds = int(math.ceil(raw_duration.total_seconds() / 10) * 10) if raw_duration else 0
        amount = (duration_seconds / 10) * bill_rate[serving_speed]
        await DetailedRecord.create(user_name=user_name,
                                    room_number=room_number,
                                    serving_speed=serving_speed,
                                    request_time=item.request_time,
                                    start_time=item.serving_start_time,
                                    end_time=item.serving_end_time,
                        duration=duration_seconds,
                        amount=amount,
                                    Fee_rate=bill_rate[serving_speed],
                                    event=event)
        return
    else:
        logger.error(f"room_number: {room_number} not found in User table.")


async def update_schedule_cache():
    """
    更新缓存中的数据，共前端轮询函数使用
    :return:
    """
    for user_name in schedule_cache.served_clients.keys():
        user = await User.filter(name=user_name).first()
        if not user:
            continue
        user_room = user.room_number
        room = await Room.filter(room_number=int(user_room)).first()
        
        # 1. Calculate Cost using Temp-based logic (item.current_bill / accumulated_bill)
        # This ensures the display matches the backend's temp-diff based calculation
        current_cost = 0.0
        if str(user_room) in schedule_items_dict:
            current_cost = schedule_items_dict[str(user_room)].current_bill
        else:
            current_cost = accumulated_bill.get(str(user_room), 0.0)
            
        # 2. Calculate Duration (Sum of DetailedRecords + Current Segment)
        usage_record = await DetailedRecord.filter(room_number=int(user_room), user_name=user_name).annotate(
            total_time=Sum('duration')).first()
        
        total_seconds = 0
        if usage_record and usage_record.total_time:
            total_seconds = usage_record.total_time
            
        if str(user_room) in schedule_items_dict:
            item = schedule_items_dict[str(user_room)]
            if item.state == 'running' and item.serving_start_time:
                now = datetime.datetime.now()
                if now > item.serving_start_time:
                    current_segment_duration = (now - item.serving_start_time).total_seconds()
                    total_seconds += current_segment_duration

        schedule_cache.update_temperature(user_name, room.temperature)
        schedule_cache.update_speed(user_name, room.speed)
        schedule_cache.update_current_bill(user_name, current_cost)
        schedule_cache.update_AC_bill(user_name, current_cost)
        schedule_cache.update_Accommodation_bill(user_name, user.Accommodation_bill)
        schedule_cache.update_usage_duration(user_name, total_seconds)


async def handle_task_queue():
    """
    当任务队列不为空时使用该函数，分为 开空调、调风、调温、关空调
    :return:
    """
    global schedule_task_queue, schedule_items_dict, scheduler
    # 除了打开
    with (task_queue_lock):  # 加锁
        while len(schedule_task_queue) > 0:
            task = schedule_task_queue.popleft()  # 取出任务

            room_number = str(task.room_number)
            op_type = task.op_type
            op_value = task.op_value

            match op_type:
                case 'on':
                    # 创建新的ScheduleItem对象，并添加到schedule_items_dict中
                    if room_number not in schedule_items_dict:
                        room = await Room.filter(room_number=room_number).first()
                        item = ScheduleItem(room_number=room_number,
                                            mode=op_value,
                                            state="waiting",
                                            current_temp=room.temperature,
                                            request_time=datetime.datetime.now().replace(microsecond=0)
                                            )
                        schedule_items_dict[str(room_number)] = item
                        
                        # 如果之前设置过目标温度，恢复上次的温度
                        if room_number in last_target_temp:
                            item.target_temp = last_target_temp[room_number]
                        
                        # 如果之前设置过风速，恢复上次的风速
                        if room_number in last_speed:
                            item.now_speed = last_speed[room_number]
                        else:
                            # 若无历史风速，默认中档，并立刻同步到Room/last_speed，避免前端看到None
                            item.now_speed = 'medium'
                            await Room.filter(room_number=room_number).update(speed='medium')
                            last_speed[room_number] = 'medium'
                        
                        # 恢复累积费用（如果有）
                        if room_number in accumulated_bill:
                            item.current_bill = accumulated_bill[room_number]
                        else:
                            accumulated_bill[room_number] = 0.0

                    # 对于初次开机的空调，记录其当前室温为初始温度
                    user = await User.filter(room_number=room_number).first()
                    if user.AC_bill is None:
                        init_temp[str(room_number)] = room.temperature
                    
                    # 立即更新缓存中的开关状态，确保前端能立即看到变化
                    if user:
                        schedule_cache.update_is_on(user.name, True)

                case "temperature":
                    # 首先判断请求温度是否在温控范围内，如果不在则取极限值作为目标温度
                    if room_number in schedule_items_dict:
                        if schedule_items_dict[str(room_number)].mode == 'cold':
                            if cold_limit[0] <= int(op_value) <= cold_limit[1]:
                                target_temp = op_value
                            elif cold_limit[0] > int(op_value):
                                print(f"您设定的温度过低，现为您设定为可使用的最低温度：{cold_limit[0]}℃")
                                target_temp = str(cold_limit[0])
                            elif cold_limit[1] < int(op_value):
                                print(f"您设定的温度过高，现为您设定为可使用的最高温度：{cold_limit[1]}℃")
                                target_temp = str(cold_limit[1])

                        elif schedule_items_dict[str(room_number)].mode == 'warm':
                            if warm_limit[0] <= int(op_value) <= warm_limit[1]:
                                target_temp = op_value
                            elif warm_limit[0] > int(op_value):
                                print(f"您设定的温度过低，现为您设定为可使用的最低温度：{warm_limit[0]}℃")
                                target_temp = str(warm_limit[0])
                            elif warm_limit[1] < int(op_value):
                                print(f"您设定的温度过高，现为您设定为可使用的最高温度：{warm_limit[1]}℃")
                                target_temp = str(warm_limit[1])

                        is_in_waiting = False
                        for item in scheduler.waiting_queue:
                            if item == room_number:
                                is_in_waiting = True
                        # 对于刚刚开机的空调而言，将其添加到等待队列中以进行调度，并修改服务队形的值
                        if is_in_waiting is False and schedule_items_dict[str(room_number)].state == "waiting":
                            scheduler.waiting_queue.append(room_number)
                            schedule_items_dict[str(room_number)].target_temp = target_temp
                            schedule_items_dict[str(room_number)].waiting_start_time = datetime.datetime.now().replace(
                                microsecond=0)
                        else:
                            # 对于早已开机的空调，直接修改服务对象的值
                            schedule_items_dict[str(room_number)].target_temp = target_temp
                        
                        # 保存目标温度，以便关机后再开机时使用
                        last_target_temp[room_number] = target_temp
                        
                        # 立即更新缓存中的目标温度，确保前端能立即看到变化
                        user = await User.filter(room_number=int(room_number)).first()
                        if user:
                            schedule_cache.update_target_temp(user.name, target_temp)
                    else:
                        logger.error("AC未打开，请先开空调")

                case 'speed':
                    if room_number in schedule_items_dict:
                        is_in_waiting = False
                        for item in scheduler.waiting_queue:
                            if item == room_number:
                                is_in_waiting = True
                        # 对于刚刚开机的空调，将其添加等待队列以进行调度，同时修改服务对象的值
                        if is_in_waiting is False and schedule_items_dict[str(room_number)].state == "waiting":
                            scheduler.waiting_queue.append(room_number)
                            schedule_items_dict[str(room_number)].now_speed = op_value
                            schedule_items_dict[str(room_number)].waiting_start_time = datetime.datetime.now().replace(
                                microsecond=0)
                        else:
                            # 如果在服务队列中调风，首先创建新的详单对象，后修改服务对象的值
                            if schedule_items_dict[str(room_number)].state == 'running':
                                schedule_items_dict[
                                    str(room_number)].serving_end_time = datetime.datetime.now().replace(
                                    microsecond=0)
                                await add_record(schedule_items_dict[str(room_number)], "change_speed")
                                schedule_items_dict[str(room_number)].last_speed = schedule_items_dict[
                                    str(room_number)].now_speed
                                schedule_items_dict[str(room_number)].now_speed = op_value
                                schedule_items_dict[
                                    str(room_number)].serving_start_time = datetime.datetime.now().replace(
                                    microsecond=0)
                            else:
                                # 如果不在服务队列中调风，则创建空的详单对象只修改服务对象的值
                                await add_record(schedule_items_dict[str(room_number)], "change_speed", True)
                                schedule_items_dict[str(room_number)].last_speed = schedule_items_dict[
                                    str(room_number)].now_speed
                                schedule_items_dict[str(room_number)].now_speed = op_value

                        await Room.filter(room_number=room_number).update(speed=op_value)
                        
                        # 保存风速，以便关机后再开机时使用
                        last_speed[room_number] = op_value

                    else:
                        logger.error("AC未打开，请先开空调")
                        return False

                case 'off':
                    # 若在服务队列中则删除
                    new_serving_queue = []
                    item_to_remove = None

                    for item in scheduler.serving_queue:
                        if item == room_number:
                            item_to_remove = item
                        else:
                            new_serving_queue.append(item)
                    scheduler.serving_queue[:] = new_serving_queue

                    # 若在等待队列中则删除
                    if item_to_remove is None:
                        new_waiting_queue = []
                        for item in scheduler.waiting_queue:
                            if item == room_number:
                                item_to_remove = item
                            else:
                                new_waiting_queue.append(item)
                        scheduler.waiting_queue[:] = new_waiting_queue

                    # 若在服务队列中关机，则创建正常详单；若不在，则创建空详单
                    if schedule_items_dict[str(room_number)].state == 'running':
                        schedule_items_dict[str(room_number)].serving_end_time = datetime.datetime.now().replace(
                            microsecond=0)
                        await add_record(schedule_items_dict[str(room_number)], "turn_off")
                    elif schedule_items_dict[str(room_number)].state == 'waiting':
                        await add_record(schedule_items_dict[str(room_number)], "turn_off", True)
                    elif schedule_items_dict[str(room_number)].state == 'free':
                        await add_record(schedule_items_dict[str(room_number)], "turn_off", True)
                    else:
                        logger.error("error to create DetailRecord")

                    # 每次关机都更新User下的Accommodation_bill的值，表示居住日期+1
                    user = await User.filter(room_number=int(room_number)).first()
                    room = await Room.filter(room_number=int(room_number)).first()
                    if user.Accommodation_bill is None:
                        await User.filter(room_number=int(room_number)).update(
                            Accommodation_bill=room.Accommodation_bill)
                    else:
                        await User.filter(room_number=int(room_number)).update(
                            Accommodation_bill=user.Accommodation_bill + room.Accommodation_bill)

                    await summarize_bill(int(room_number), user.name)

                    # 从服务对象字典中删去该对象前，保存目标温度、风速和累积费用
                    if str(room_number) in schedule_items_dict:
                        # 保存目标温度，以便下次开机时恢复
                        if schedule_items_dict[str(room_number)].target_temp:
                            last_target_temp[room_number] = schedule_items_dict[str(room_number)].target_temp
                        # 保存风速，以便下次开机时恢复
                        if schedule_items_dict[str(room_number)].now_speed:
                            last_speed[room_number] = schedule_items_dict[str(room_number)].now_speed
                        # 保存累积费用，不清零
                        accumulated_bill[room_number] = schedule_items_dict[str(room_number)].current_bill
                        del schedule_items_dict[str(room_number)]
                    
                    # 立即更新缓存中的开关状态，确保前端能立即看到变化
                    if user:
                        schedule_cache.update_is_on(user.name, False)

                case _:
                    logger.error(f"unknown op_type: {op_type}")


async def change_room_temperature():
    """
    控制各个室温变换的函数
    :return:
    """
    global schedule_items_dict, init_temp, scheduler

    # 对于已关机的房间，其室温每分钟向初始室温靠近0.5℃
    all_room = await Room.all()
    for room in all_room:
        user = await User.filter(room_number=room.room_number).first()
        if (str(room.room_number) not in list(schedule_items_dict.keys()) and room.status == 'occupied' and
                user.AC_bill is not None):
            temp_difference = float(room.temperature) - float(init_temp[str(room.room_number)])
            # 如果当前温度高于初始室温
            if temp_difference > 0:
                room.temperature = str(max(float(room.temperature) - 0.5,
                                           float(init_temp[str(room.room_number)])))
                await Room.filter(room_number=room.room_number).update(temperature=room.temperature)
            # 如果当前温度低于初始室温
            elif temp_difference < 0:
                room.temperature = str(min(float(room.temperature) + 0.5,
                                           float(init_temp[str(room.room_number)])))
                await Room.filter(room_number=room.room_number).update(temperature=room.temperature)

    for item in list(schedule_items_dict.values()):
        # 根据风速获取温度变化速率
        speed = item.now_speed
        delta_temp = temp_change_rate.get(speed, 0.5)  # 默认中风速率
        
        # 对于服务中的对象，其室温向目标温度靠近
        if item.state == "running":
            if item.mode == "cold":
                new_temp = float(item.current_temp) - delta_temp
                
                # 如果新温度小于或等于目标温度
                if new_temp <= float(item.target_temp):
                    # 设置为目标温度
                    item.current_temp = item.target_temp
                    await Room.filter(room_number=int(item.room_number)).update(
                        temperature=item.target_temp)
                    
                    # 从服务队列中移除
                    if item.room_number in scheduler.serving_queue:
                        scheduler.serving_queue.remove(item.room_number)
                    
                    # 创建详单
                    item.serving_end_time = datetime.datetime.now().replace(microsecond=0)
                    await add_record(item, "reach_target_temperature")
                    
                    # 设置为free状态，等待回温1度后再次开机
                    item.state = "free"
                else:
                    # 正常降温
                    item.current_temp = str(new_temp)
                    await Room.filter(room_number=int(item.room_number)).update(
                        temperature="{:.2f}".format(new_temp))

            elif item.mode == "warm":
                new_temp = float(item.current_temp) + delta_temp
                
                # 如果新温度大于或等于目标温度
                if new_temp >= float(item.target_temp):
                    # 设置为目标温度
                    item.current_temp = item.target_temp
                    await Room.filter(room_number=int(item.room_number)).update(
                        temperature=item.target_temp)
                    
                    # 从服务队列中移除
                    if item.room_number in scheduler.serving_queue:
                        scheduler.serving_queue.remove(item.room_number)
                    
                    # 创建详单
                    item.serving_end_time = datetime.datetime.now().replace(microsecond=0)
                    await add_record(item, "reach_target_temperature")
                    
                    # 设置为free状态，等待回温1度后再次开机
                    item.state = "free"
                else:
                    # 正常升温
                    item.current_temp = str(new_temp)
                    await Room.filter(room_number=int(item.room_number)).update(
                        temperature="{:.2f}".format(new_temp))

        # 对等待中的对象，其室温每分钟向初始室温靠近0.5℃
        elif item.state == "waiting":
            if item.mode == "cold":
                if float(str(item.current_temp)) < float(init_temp[item.room_number]):
                    item.current_temp = str(float(item.current_temp) + 0.5)
                    await Room.filter(room_number=int(item.room_number)).update(
                        temperature="{:.2f}".format(float(item.current_temp)))
            elif item.mode == "warm":
                if float(str(item.current_temp)) > float(init_temp[item.room_number]):
                    item.current_temp = str(float(item.current_temp) - 0.5)
                    await Room.filter(room_number=int(item.room_number)).update(
                        temperature="{:.2f}".format(float(item.current_temp)))

        # 对已达到目标温度而进入free状态的空调，回温1度后重新请求服务
        elif item.state == "free":
            if item.mode == "cold":
                # 制冷模式：温度上升（回温）
                current = float(item.current_temp)
                target = float(item.target_temp)
                
                # 每次回温0.5度
                new_temp = current + 0.5
                item.current_temp = str(new_temp)
                await Room.filter(room_number=int(item.room_number)).update(
                    temperature="{:.2f}".format(new_temp))
                
                # 如果回温超过1度（即当前温度 >= 目标温度 + 1），重新请求服务
                if new_temp >= target + 1.0:
                    item.state = "waiting"
                    schedule_task_temp = ScheduleTask(
                        room_number=int(item.room_number),
                        op_type='temperature',
                        op_value=str(item.target_temp)
                    )
                    add_task_to_queue(schedule_task_temp)
                    logger.info(f"Room {item.room_number} 回温1度，重新请求服务")

            elif item.mode == "warm":
                # 制热模式：温度下降（回温）
                current = float(item.current_temp)
                target = float(item.target_temp)
                
                # 每次回温0.5度
                new_temp = current - 0.5
                item.current_temp = str(new_temp)
                await Room.filter(room_number=int(item.room_number)).update(
                    temperature="{:.2f}".format(new_temp))
                
                # 如果回温超过1度（即当前温度 <= 目标温度 - 1），重新请求服务
                if new_temp <= target - 1.0:
                    item.state = "waiting"
                    schedule_task_temp = ScheduleTask(
                        room_number=int(item.room_number),
                        op_type='temperature',
                        op_value=str(item.target_temp)
                    )
                    add_task_to_queue(schedule_task_temp)
                    logger.info(f"Room {item.room_number} 回温1度，重新请求服务")


def need_step() -> bool:
    global last_step_time
    now_time = datetime.datetime.now().replace(microsecond=0)
    if (now_time - last_step_time).total_seconds() >= 10:
        last_step_time = now_time
        return True
    else:
        return False


async def step_queue():
    """
    执行调度逻辑的函数
    :return:
    """
    global schedule_items_dict, mapping_dict, time_slot, scheduler
    # 当等待队列不空时，执行调度
    if len(scheduler.waiting_queue) > 0:
        # 如果当前服务队列不满时，直接将等待对象加入服务队列
        if len(scheduler.serving_queue) < 3:
            max_room_in_waiting, max_speed_in_waiting = scheduler.find_earliest_in_queue('waiting')

            await scheduler.waiting_queue_to_serving_queue(max_room_in_waiting)

        else:
            max_room_in_waiting, max_speed_in_waiting = scheduler.find_earliest_in_queue('waiting')
            min_room_in_serving, min_speed_in_serving = scheduler.find_earliest_in_queue('serving')
            # 若等待对象优先级大于服务对象，直接进行调换
            if max_speed_in_waiting > min_speed_in_serving:

                await scheduler.waiting_queue_to_serving_queue(max_room_in_waiting, min_room_in_serving)
            # 若等待对象优先级等于服务对象，判断等待对象的开始等待时间是否大于20秒（即现实的两分钟），若满足则进行时间片轮转调度
            elif max_speed_in_waiting == min_speed_in_serving:
                now = datetime.datetime.now().replace(microsecond=0)

                is_time_slot_ago = now - schedule_items_dict[str(max_room_in_waiting)].waiting_start_time
                if is_time_slot_ago >= datetime.timedelta(seconds=time_slot):
                    await scheduler.waiting_queue_to_serving_queue(max_room_in_waiting, min_room_in_serving)
                else:
                    return "等待"
            else:
                return "等待"
    else:
        return "无需调度"


async def summarize_bill(room_number: int, client_name: str):
    """
    根据详单数据计算空调累计费用
    :param room_number:
    :param client_name:
    :return:
    """
    result = await DetailedRecord.filter(room_number=room_number, user_name=client_name).annotate(
        total_amount=Sum('amount')).first()
    if result:
        await User.filter(room_number=room_number).update(AC_bill=result.total_amount)
        return result.total_amount
    return Decimal('0.0')


async def record_step_status():
    """
    记录当前时间步的所有房间状态和队列情况
    :return:
    """
    global current_step, step_records, is_recording, last_step_temp, last_step_state
    
    # 移除 is_recording 的判断，始终进行费用计算
    # if not is_recording:
    #     return
    
    if is_recording:
        current_step += 1
    
    # 为每个房间创建一条记录
    for room_num in ['101', '102', '103', '104', '105']:
        record = {}
        if is_recording and current_step > 0:
            record = {
                '时间(min)': current_step,
                '房间号': room_num
            }
        
        # 从数据库获取房间信息
        room = await Room.filter(room_number=int(room_num)).first()
        current_temp = float(room.temperature) if room and room.temperature is not None else None
        
        # 检查房间是否有服务对象
        if room_num in schedule_items_dict:
            item = schedule_items_dict[room_num]
            
            # 先计算费用(如果有上一步温度记录)
            # 关键:只有当**上一步**空调在运行(state='running')时才计算费用
            if room_num in last_step_temp and room_num in last_step_state and current_temp is not None:
                last_temp = last_step_temp[room_num]
                last_state = last_step_state[room_num]
                # 检查上一步空调是否在运行
                if last_state == 'running':
                    # 温度变化 = |当前温度 - 上一步温度|
                    temp_diff = abs(current_temp - last_temp)
                    # 费用 = 温度变化(1℃=1元)
                    step_cost = temp_diff
                    # 累加到当前费用
                    item.current_bill = item.current_bill + step_cost
                    # 更新累积费用字典
                    accumulated_bill[room_num] = item.current_bill
            
            if is_recording and current_step > 0:
                # 记录当前状态
                record['当前温度'] = current_temp
                record['目标温度'] = item.target_temp if item.target_temp else None
                record['风速'] = item.now_speed if item.now_speed else None
                record['费用'] = round(item.current_bill, 2) if item.current_bill else 0.0
            
            # 注意:last_step_state已在step()开始时保存,这里不需要再保存
        else:
            # 房间关机或未开机
            # ⭐ 如果上一步是running,需要计算最后一段的费用(关机前的最后10秒)
            if room_num in last_step_state and last_step_state[room_num] == 'running':
                if room_num in last_step_temp and current_temp is not None:
                    last_temp = last_step_temp[room_num]
                    temp_diff = abs(current_temp - last_temp)
                    step_cost = temp_diff
                    
                    # 累加到accumulated_bill(因为item已被删除)
                    if room_num in accumulated_bill:
                        accumulated_bill[room_num] += step_cost
                    else:
                        accumulated_bill[room_num] = step_cost
            
            if is_recording and current_step > 0:
                # 即使没有空调对象，也要记录房间的当前状态
                record['当前温度'] = current_temp
                # 如果有保存的上次目标温度，也记录下来（虽然空调已关）
                record['目标温度'] = last_target_temp.get(room_num, None)
                record['风速'] = None
                # 关机后也显示累积费用
                record['费用'] = round(accumulated_bill.get(room_num, 0.0), 2)
            
            # 清除上一步状态记录,避免重复计费
            if room_num in last_step_state:
                del last_step_state[room_num]
        
        # 更新上一步温度(为下一次计算做准备)
        # 重要:无论是否计算费用,都要更新温度记录
        if current_temp is not None:
            last_step_temp[room_num] = current_temp
        
        if is_recording and current_step > 0:
            step_records.append(record)
    
    if is_recording and current_step > 0:
        # 记录服务队列和等待队列
        serving_queue_str = ', '.join(scheduler.serving_queue) if scheduler.serving_queue else '空'
        waiting_queue_str = ', '.join(scheduler.waiting_queue) if scheduler.waiting_queue else '空'
        
        # 添加队列信息到最后一条记录
        if step_records:
            step_records[-1]['服务队列'] = serving_queue_str
            step_records[-1]['等待队列'] = waiting_queue_str
        
        logger.info(f"Step {current_step} recorded: Serving={serving_queue_str}, Waiting={waiting_queue_str}")


def export_step_records_to_excel(filename='schedule_records.xlsx'):
    """
    将记录的时间步数据导出到Excel文件
    :param filename: 输出文件名
    :return:
    """
    global step_records
    
    if not step_records:
        logger.warning("No step records to export")
        return
    
    try:
        # 重新组织数据，每个时间步一行，每个房间一组列
        # 导出时间步区间 [1, 27) —— 即最早从第1步开始，最多导出到第26步
        start_step = 1
        end_step = min(current_step, 26)
        rows = []
        for step in range(start_step, end_step + 1):
            row = {'时间(min)': step}
            
            # 为每个房间添加列，按照图片的格式：房间1, 房间2, 房间3, 房间4, 房间5
            for idx, room_num in enumerate(['101', '102', '103', '104', '105'], 1):
                room_records = [r for r in step_records if r['时间(min)'] == step and r['房间号'] == room_num]
                if room_records:
                    r = room_records[0]
                    # 使用"房间N"作为列名前缀
                    row[f'房间{idx}'] = room_num  # 可选：显示房间号
                    row[f'房间{idx}_当前'] = r['当前温度'] if r['当前温度'] is not None else ''
                    row[f'房间{idx}_目标'] = r['目标温度'] if r['目标温度'] is not None else ''
                    row[f'房间{idx}_风速'] = r['风速'] if r['风速'] is not None else ''
                    row[f'房间{idx}_费用'] = r['费用'] if r['费用'] is not None else 0.0
                else:
                    row[f'房间{idx}'] = room_num
                    row[f'房间{idx}_当前'] = ''
                    row[f'房间{idx}_目标'] = ''
                    row[f'房间{idx}_风速'] = ''
                    row[f'房间{idx}_费用'] = 0.0
                
                # 只在房间5的记录中添加队列信息
                if room_num == '105' and room_records and '服务队列' in room_records[0]:
                    serving_queue_str = room_records[0].get('服务队列', '')
                    waiting_queue_str = room_records[0].get('等待队列', '')
                    
                    # 解析服务队列(最多3个)
                    if serving_queue_str and serving_queue_str != '空':
                        serving_rooms = [s.strip() for s in serving_queue_str.split(',')]
                    else:
                        serving_rooms = []
                    
                    # 解析等待队列(最多5个)
                    if waiting_queue_str and waiting_queue_str != '空':
                        waiting_rooms = [s.strip() for s in waiting_queue_str.split(',')]
                    else:
                        waiting_rooms = []
                    
                    # 填充服务队列列(有几个填几个,不填空格)
                    for i, room in enumerate(serving_rooms, 1):
                        row[f'服务队列{i}'] = room
                    
                    # 填充等待队列列(有几个填几个,不填空格)
                    for i, room in enumerate(waiting_rooms, 1):
                        row[f'等待队列{i}'] = room
            
            rows.append(row)
        
        df_export = pd.DataFrame(rows)
        
        # 重新排列列的顺序，确保符合图片格式
        columns_order = ['时间(min)']
        for i in range(1, 6):
            columns_order.extend([f'房间{i}_当前', f'房间{i}_目标', f'房间{i}_风速', f'房间{i}_费用'])
        
        # 添加服务队列列(最多3个)
        for i in range(1, 4):
            columns_order.append(f'服务队列{i}')
        
        # 添加等待队列列(最多5个)
        for i in range(1, 6):
            columns_order.append(f'等待队列{i}')
        
        # 只保留存在的列
        columns_order = [col for col in columns_order if col in df_export.columns]
        df_export = df_export[columns_order]
        
        df_export.to_excel(filename, index=False)
        logger.info(f"Step records exported to {filename}")
        print(f"调度记录已导出到 {filename}")
    except Exception as e:
        logger.error(f"Failed to export step records: {e}")
        print(f"导出失败: {e}")
        print(f"导出失败: {e}")


def start_recording():
    """
    开始记录时间步
    """
    global is_recording, step_records, current_step, schedule_items_dict, accumulated_bill, last_step_temp, last_step_state, test_step_counter
    is_recording = True
    step_records = []  # 清空之前的记录
    current_step = -1  # 重置步数，从-1开始以便跳过第一次无意义的记录
    last_step_temp = {}  # 清空上一步温度记录
    last_step_state = {}  # 清空上一步状态记录
    test_step_counter = 0
    step_ready_event.clear()
    
    # 重置所有房间的当前费用，避免记录之前的费用累加
    for item in list(schedule_items_dict.values()):
        # 如果有累积费用，使用累积费用；否则重置为0
        if item.room_number in accumulated_bill:
            item.current_bill = accumulated_bill[item.room_number]
        else:
            item.current_bill = 0.0
    
    logger.info("Started recording step status")


def stop_recording():
    """
    停止记录时间步
    """
    global is_recording
    is_recording = False
    logger.info(f"Stopped recording step status. Total steps recorded: {current_step}")


async def step():
    global last_step_state, test_step_counter
    
    # 0. 在修改任何状态之前,先保存当前所有房间的状态(作为本step的"上一步状态")
    # 这样可以确保record_step_status()中使用的是step开始前的状态,而不是change_room_temperature()修改后的状态
    for room_num, item in list(schedule_items_dict.items()):
        last_step_state[room_num] = item.state
    
    # 1. 先改变温度(让温度变化生效)
    await change_room_temperature()

    # 2. 处理任务队列(处理用户操作)
    await handle_task_queue()

    # 3. 执行调度
    await step_queue()
    await step_queue()

    # 4. 记录当前状态(此时温度已更新,可以根据温度变化计算费用)
    await record_step_status()

    # 5. 汇总账单
    tasks = []
    for item in list(schedule_items_dict.keys()):
        user = await User.filter(room_number=int(item)).first()
        if user:  # 检查用户是否存在
            tasks.append(summarize_bill(int(item), user.name))
    results = await asyncio.gather(*tasks)

    # 6. 更新缓存
    await update_schedule_cache()

    # 7. 查询队列
    scheduler.query_serving_queue()

    # 8. 通知测试脚本本轮时间步已完成，可读取下一步操作
    if test_sync_mode:
        test_step_counter = max(current_step, 0)
        step_ready_event.set()


def scheduler_thread_func():
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)

    try:
        while not stop_event.is_set():
            start_ts = time.time()
            loop.run_until_complete(step())
            elapsed = time.time() - start_ts
            wait_time = max(0, 10 - elapsed)
            # 若收到停止信号则提前跳出
            if stop_event.wait(wait_time):
                break
    finally:
        # 导出记录到Excel
        export_step_records_to_excel()
        loop.close()
