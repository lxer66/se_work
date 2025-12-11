from typing import Deque
import datetime
from collections import deque
import asyncio
import threading
from decimal import Decimal
from tortoise.functions import Sum
from loguru import logger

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

mapping_dict = {'low': 1, 'medium': 2, 'high': 3}    # 风速优先级比较字典
bill_rate = {'low': 0.33, 'medium': 0.5, 'high': 1}  # 风速费率字典

# 风速对应的温度变化速率（每10秒变化的温度）
temp_change_rate = {'low': 0.33, 'medium': 0.5, 'high': 1.0}

time_slot = 15   # 时间片轮转调度中的等待时间，只要大于，小于20均可

scheduler = schedule()  # 调度器实例
schedule_cache = ScheduleCache()  # 缓存实例


def add_task_to_queue(task: ScheduleTask):
    """
    添加任务到任务队列
    :param task:
    :return:
    """
    with task_queue_lock:  # 加锁
        schedule_task_queue.append(task)  # 添加任务到队列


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
        duration = item.serving_end_time - item.serving_start_time
        await DetailedRecord.create(user_name=user_name,
                                    room_number=room_number,
                                    serving_speed=serving_speed,
                                    request_time=item.request_time,
                                    start_time=item.serving_start_time,
                                    end_time=item.serving_end_time,
                                    duration=duration.total_seconds(),
                                    amount=round(duration.total_seconds() / 10) * bill_rate[serving_speed],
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
        user_room = user.room_number
        room = await Room.filter(room_number=int(user_room)).first()
        if str(user_room) in schedule_items_dict.keys():
            current_bill = schedule_items_dict[str(user_room)].current_bill
        else:
            current_bill = None
        usage_duration = await DetailedRecord.filter(room_number=int(user_room), user_name=user_name).annotate(
            total_time=Sum('duration')).first()

        schedule_cache.update_temperature(user_name, room.temperature)
        schedule_cache.update_speed(user_name, room.speed)
        schedule_cache.update_current_bill(user_name, current_bill)
        schedule_cache.update_AC_bill(user_name, user.AC_bill)
        schedule_cache.update_Accommodation_bill(user_name, user.Accommodation_bill)
        schedule_cache.update_usage_duration(user_name, usage_duration.total_time)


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

                    # 对于初次开机的空调，记录其当前室温为初始温度
                    user = await User.filter(room_number=room_number).first()
                    if user.AC_bill is None:
                        init_temp[str(room_number)] = room.temperature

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

                    # 从服务对象字典中删去该对象
                    if room_number in schedule_items_dict:
                        del schedule_items_dict[room_number]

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
        
        # 对于服务中的对象，其室温向目标温度靠近；若达到目标温度，创建详单，设空调状态为free，从服务队列中移除
        if item.state == "running":
            if list(schedule_items_dict.values())[0].mode == "cold":
                item.current_temp = str(float(item.current_temp) - delta_temp)
                await Room.filter(room_number=int(item.room_number)).update(
                    temperature="{:.2f}".format(float(item.current_temp)))

                if float(str(item.current_temp)) <= float(str(item.target_temp)):
                    scheduler.serving_queue.remove(item.room_number)
                    item.serving_end_time = datetime.datetime.now().replace(microsecond=0)
                    await add_record(item, "reach_target_temperature")
                    item.state = "free"

            elif list(schedule_items_dict.values())[0].mode == "warm":
                item.current_temp = str(float(item.current_temp) + delta_temp)
                await Room.filter(room_number=int(item.room_number)).update(
                    temperature="{:.2f}".format(float(item.current_temp)))

                if float(str(item.current_temp)) >= float(str(item.target_temp)):
                    scheduler.serving_queue.remove(item.room_number)
                    item.serving_end_time = datetime.datetime.now().replace(microsecond=0)
                    await add_record(item, "reach_target_temperature")
                    item.state = "free"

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

        # 对已达到目标温度而进入free状态的空调，其室温每分钟向初始室温靠近0.5℃;若达到初始室温，则重新请求空调
        elif item.state == "free":
            if item.mode == "cold":
                item.current_temp = str(float(item.current_temp) + 0.5)

                await Room.filter(room_number=int(item.room_number)).update(
                    temperature="{:.2f}".format(float(item.current_temp)))

                if float(str(item.current_temp)) >= float(init_temp[item.room_number]):
                    item.state = "running"
                    schedule_task_temp = ScheduleTask(
                        room_number=item.room_number,
                        op_type='temperature',
                        op_value=str(item.target_temp)
                    )
                    add_task_to_queue(schedule_task_temp)

            elif item.mode == "warm":
                item.current_temp = str(float(item.current_temp) - 0.5)

                await Room.filter(room_number=int(item.room_number)).update(
                    temperature="{:.2f}".format(float(item.current_temp)))

                if float(str(item.current_temp)) <= float(init_temp[item.room_number]):
                    item.state = "running"
                    schedule_task_temp = ScheduleTask(
                        room_number=item.room_number,
                        op_type='temperature',
                        op_value=str(item.target_temp)
                    )
                    add_task_to_queue(schedule_task_temp)


def need_step() -> bool:
    global last_step_time
    now_time = datetime.datetime.now().replace(microsecond=0)
    if (now_time - last_step_time).total_seconds() >= 1:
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


def calculate_current_bill():
    """
    计算空调当前费用
    :return:
    """
    for item in list(schedule_items_dict.values()):
        if item.state == 'running':
            speed = item.now_speed
            item.current_bill = item.current_bill + bill_rate[speed]


async def step():
    await change_room_temperature()

    await handle_task_queue()

    await step_queue()

    await step_queue()

    tasks = []
    for item in list(schedule_items_dict.keys()):
        user = await User.filter(room_number=int(item)).first()
        if user:  # 检查用户是否存在
            tasks.append(summarize_bill(int(item), user.name))
    results = await asyncio.gather(*tasks)

    calculate_current_bill()

    await update_schedule_cache()

    scheduler.query_serving_queue()


def scheduler_thread_func():
    global last_step_time
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    last_step_time = datetime.datetime.now()

    try:
        while not stop_event.is_set():
            signal = need_step()
            if signal:
                loop.run_until_complete(step())
            else:
                loop.run_until_complete(asyncio.sleep(10))
    finally:
        loop.close()
