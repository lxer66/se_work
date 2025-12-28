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
主线程函数，用于处理包括：
1. 空调操作（如开关机、调温、调风等）
2. 空调调度（服务队列与等待队列的分配与轮转，详见 schedule 类）
3. 空调回温（关机后温度逐步回归初始值）
4. 数据库写入（详单、用户、房间等信息的持久化）

本文件为空调系统的调度与计费核心，涉及：
- 调度对象（服务队列、等待队列、分配/轮转）
- 服务对象（温度变化、费用计算、详单产生）
注释已详细覆盖上述核心功能，便于理解调度与计费流程。
"""


class schedule:
        """
        调度对象：负责整个空调系统的调度核心。
        主要功能：
        1. 服务队列（serving_queue）：当前正在被服务的房间，最多3个，优先级高。
        2. 等待队列（waiting_queue）：等待被调度进入服务队列的房间，长度不限。
        3. 服务对象分配与轮转：
             - find_earliest_in_queue：
                 * 在等待队列中，优先选择风速最高、等待最久的房间调入服务队列。
                 * 在服务队列中，优先选择风速最低、服务最久的房间调出。
             - waiting_queue_to_serving_queue：
                 * 实现服务队列与等待队列的对象轮转。
                 * 支持只进不出（服务队列未满）或进出配对（轮转）。
             - query_serving_queue：
                 * 查询并展示当前服务队列和等待队列的状态。
        调度策略详见各方法注释。
        """
        # 服务队列（serving_queue）：存放正在被服务的房间号，最多3个。
        # 等待队列（waiting_queue）：存放等待被服务的房间号，长度不限。
        # 轮转策略：风速优先，其次等待/服务时长，最后房间号。
        # 详单与费用相关全局变量说明：
        # accumulated_bill：每个房间的累计费用（关机不清零）
        # current_on_start_cost：每次开机时的累计费用（用于当前阶段费用计算）
        # segment_start_time/segment_start_cost：详单分段起始时间/费用
        # pending_segment_records：待写入数据库的详单段记录
        # rooms_started_segment_this_step：本时间步新开始服务段的房间集合
        # 服务对象分配相关方法：
        # find_earliest_in_queue：调度决策核心，见下方详细注释
        # waiting_queue_to_serving_queue：执行队列轮转，见下方详细注释
        # 服务对象温度变化、费用计算、详单产生相关说明：
        # 温度变化：change_room_temperature（未展示，负责每步温度变化，关机回温）
        # 费用计算：update_bills_for_step（每步根据温差累加费用，详见 step_cost 计算）
        # 详单产生：add_record/flush_pending_segment_records（详单分段写入，详见 SEGMENT_END_EVENTS）
    def __init__(self):
        # 服务队列最多 3 个；等待队列运行时不限制长度（导出表格仅展示前 2 列）
        self.serving_queue = []
        self.waiting_queue = []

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
        earliest_time = datetime.datetime.max

        match state:
            case 'waiting':
                # 1) 先按风速优先级筛选出最高优先级的候选房间
                candidates: list[str] = []
                for room_no in self.waiting_queue:
                    # 达到目标温度后的“保温等待”阶段，不参与调度
                    if temp_hold_waiting.get(str(room_no), False):
                        continue
                    item = schedule_items_dict.get(str(room_no))
                    if not item or not item.now_speed:
                        continue
                    item_speed_level = mapping_dict.get(item.now_speed, 0)
                    if item_speed_level > max_speed_in_waiting:
                        max_speed_in_waiting = item_speed_level
                        candidates = [room_no]
                    elif item_speed_level == max_speed_in_waiting:
                        candidates.append(room_no)

                if not candidates:
                    return None, 0

                # 2) 若风速相同，则选择等待时长更长(等待更久)的
                # 等待时长由 room_wait_time 在每个时间步调度前更新
                chosen = candidates[0]
                chosen_wait = int(room_wait_time.get(str(chosen), 0))
                for room_no in candidates[1:]:
                    w = int(room_wait_time.get(str(room_no), 0))
                    if w > chosen_wait:
                        chosen_wait = w
                        chosen = room_no
                    elif w == chosen_wait:
                        # 若仍相同，优先选房间号更小的
                        try:
                            if int(room_no) < int(chosen):
                                chosen = room_no
                        except Exception:
                            if str(room_no) < str(chosen):
                                chosen = room_no

                return chosen, max_speed_in_waiting

            case 'serving':
                # 1) 先按风速优先级筛选出最低优先级的候选房间
                candidates: list[str] = []
                for room_no in self.serving_queue:
                    item = schedule_items_dict.get(str(room_no))
                    if not item or not item.now_speed:
                        continue
                    item_speed_level = mapping_dict.get(item.now_speed, 4)
                    if item_speed_level < min_speed_in_serving:
                        min_speed_in_serving = item_speed_level
                        candidates = [room_no]
                    elif item_speed_level == min_speed_in_serving:
                        candidates.append(room_no)

                if not candidates:
                    return None, 4

                # 2) 若风速相同，则选择服务开始时间最早(服务最久)的
                chosen = candidates[0]
                earliest_time = schedule_items_dict.get(str(chosen)).serving_start_time or datetime.datetime.max
                for room_no in candidates[1:]:
                    item = schedule_items_dict.get(str(room_no))
                    serving_start = item.serving_start_time if item else None
                    serving_start = serving_start or datetime.datetime.max
                    if serving_start < earliest_time:
                        earliest_time = serving_start
                        chosen = room_no
                    elif serving_start == earliest_time:
                        # 若仍相同，优先选房间号更小的
                        try:
                            if int(room_no) < int(chosen):
                                chosen = room_no
                        except Exception:
                            if str(room_no) < str(chosen):
                                chosen = room_no

                return chosen, min_speed_in_serving

            case _:
                return False

    def find_longest_serving_with_speed_level(self, speed_level: int):
        """在服务队列中找出“风速级别=指定值”且“服务最久”的房间。

        规则补充：服务时长为 0 的房间不会被移出服务队列，因此这里直接排除。
        """
        chosen = None
        best_served_steps = -1
        best_start = datetime.datetime.max
        for room_no in self.serving_queue:
            item = schedule_items_dict.get(str(room_no))
            if not item or not item.now_speed:
                continue
            lvl = mapping_dict.get(item.now_speed, 0)
            if lvl != speed_level:
                continue
            served_steps = int(room_service_time.get(str(room_no), 0))
            if served_steps <= 0:
                continue
            start = item.serving_start_time or datetime.datetime.max
            if served_steps > best_served_steps:
                best_served_steps = served_steps
                best_start = start
                chosen = room_no
            elif served_steps == best_served_steps:
                if start < best_start:
                    best_start = start
                    chosen = room_no
                elif start == best_start:
                    # 若仍相同，优先选房间号更小的
                    try:
                        if int(room_no) < int(chosen):
                            chosen = room_no
                    except Exception:
                        if str(room_no) < str(chosen):
                            chosen = room_no
        return chosen

    async def waiting_queue_to_serving_queue(self, waiting_room, *serving_room):
        """
        若当前服务队列不满，则只需输入waiting_room,将等待队列中的对象移入服务队列
        若当前服务队列已满，则需输入waiting_room与serving_room，将等待队列中的对象移入服务队列，同时将服务队列中的对象加入等待队列
        :param waiting_room:
        :param serving_room:
        :return:
        """
        if not waiting_room:
            return

        # 1) 先把 waiting_room 从等待队列移除（避免中间态长度>2导致误删）
        self.waiting_queue = [x for x in self.waiting_queue if x != waiting_room]

        # 2) 如需轮转，把 serving_room 从服务队列移出并加入等待队列
        if serving_room:
            serving_room = serving_room[0]
            if serving_room in self.serving_queue:
                self.serving_queue = [x for x in self.serving_queue if x != serving_room]

            if serving_room in schedule_items_dict:
                now_ts = datetime.datetime.now().replace(microsecond=0)
                item = schedule_items_dict[serving_room]
                item.serving_end_time = now_ts
                item.waiting_start_time = now_ts
                # 被调度出服务队列（中断服务）：结束当前服务段（延迟到本step计费后落库）
                if item.state == 'running' and item.serving_start_time:
                    _enqueue_end_segment(str(serving_room), "scheduled", now_ts, now_ts)
                item.state = 'waiting'
                _clear_segment(str(serving_room))

            # 由服务队列进入等待队列：等待时长清零，从下一个时间步开始累加
            room_wait_time[str(serving_room)] = 0
            room_service_time[str(serving_room)] = 0
            temp_hold_waiting[str(serving_room)] = False
            self.waiting_queue.append(serving_room)

        # 3) waiting_room 进入服务队列
        if waiting_room in schedule_items_dict:
            schedule_items_dict[waiting_room].state = "running"
            schedule_items_dict[waiting_room].waiting_end_time = datetime.datetime.now().replace(microsecond=0)
            schedule_items_dict[waiting_room].serving_start_time = datetime.datetime.now().replace(microsecond=0)
            _start_segment(str(waiting_room), schedule_items_dict[waiting_room].serving_start_time)

            # 记录“进入服务队列”事件，用于日报统计调度次数
            try:
                now_ts = schedule_items_dict[waiting_room].serving_start_time
                user = await User.filter(room_number=int(waiting_room)).first()
                if user:
                    item = schedule_items_dict[waiting_room]
                    await DetailedRecord.create(
                        user_name=user.name,
                        room_number=int(waiting_room),
                        serving_speed=item.now_speed or 'medium',
                        target_temp=item.target_temp,
                        request_time=now_ts,
                        start_time=None,
                        end_time=None,
                        duration=0,
                        amount=0.0,
                        Fee_rate=0.0,
                        event='dispatch_in',
                    )
            except Exception:
                pass
        room_wait_time[str(waiting_room)] = 0
        room_service_time[str(waiting_room)] = 0
        temp_hold_waiting[str(waiting_room)] = False
        self.serving_queue.append(waiting_room)

        # 记录调度次数与详单
        dispatch_count[str(waiting_room)] = int(dispatch_count.get(str(waiting_room), 0)) + 1
        # 详单仅记录四类用户操作：开机/关机/调温/调风（调度入队不写入详单）

        # 等待队列运行时不限制长度（仅导出表格时显示前2列）

    async def serving_queue_to_waiting_queue(self, serving_room):
        """将服务队列中的房间移入等待队列（不做补位）。"""
        if not serving_room:
            return
        if serving_room in self.serving_queue:
            self.serving_queue = [x for x in self.serving_queue if x != serving_room]

        if serving_room in schedule_items_dict:
            now_ts = datetime.datetime.now().replace(microsecond=0)
            item = schedule_items_dict[serving_room]
            item.serving_end_time = now_ts
            item.waiting_start_time = now_ts
            # 被调度出服务队列（中断服务）：结束当前服务段（延迟到本step计费后落库）
            if item.state == 'running' and item.serving_start_time:
                _enqueue_end_segment(str(serving_room), "scheduled", now_ts, now_ts)
            _clear_segment(str(serving_room))
            item.state = 'waiting'

        room_wait_time[str(serving_room)] = 0
        room_service_time[str(serving_room)] = 0
        temp_hold_waiting[str(serving_room)] = False
        self.waiting_queue.append(serving_room)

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
current_on_start_cost = {}  # 记录每个房间本次开机时的累计费用（用于前端当前阶段费用计算）
last_step_temp = {}  # 保存每个房间上一个时间步的温度
last_step_state = {}  # 保存每个房间上一个时间步的运行状态(running/waiting/free)

# 详单（按“服务段”写入，而非每10秒写入）：
# - 仅记录“提供服务”的一段时间（风速不变且未被调出服务队列）
# - 只在：调风(运行中)、被调度调出(中断)、达温停止、关机(运行中) 时写入一条
# - 金额为“累计费用差值”，保证段金额求和可对齐账单
SEGMENT_END_EVENTS = {"change_speed", "scheduled", "reach_target_temperature", "turn_off"}
segment_start_time = {}        # room(str) -> datetime
segment_start_cost = {}        # room(str) -> float | None
segment_speed = {}             # room(str) -> str
segment_target_temp = {}       # room(str) -> str | None
pending_segment_records = []   # list[dict]
rooms_started_segment_this_step = set()  # set[str]


def _get_cumulative_cost(room_number_str: str) -> float:
    """读取后端计费算法的累计费用（与导出表格同源）。"""
    if room_number_str in schedule_items_dict:
        try:
            return float(schedule_items_dict[room_number_str].current_bill or 0.0)
        except Exception:
            return float(accumulated_bill.get(room_number_str, 0.0) or 0.0)
    return float(accumulated_bill.get(room_number_str, 0.0) or 0.0)


def _start_segment(room_number_str: str, start_ts: datetime.datetime, force: bool = False):
    if (not force) and (room_number_str in rooms_started_segment_this_step):
        return
    item = schedule_items_dict.get(room_number_str)
    segment_start_time[room_number_str] = start_ts
    # 立即记录该段的起始累计费用（使用当前后端累计费用），保证“阶段”与详单一致
    # 优先使用 accumulated_bill 中保存的累计金额（这是上一步计费后的稳定值），
    # 如果不存在再回退到 _get_cumulative_cost() 以兼容不同路径产生的值。
    try:
        if room_number_str in accumulated_bill and accumulated_bill.get(room_number_str) is not None:
            segment_start_cost[room_number_str] = float(accumulated_bill.get(room_number_str) or 0.0)
        else:
            segment_start_cost[room_number_str] = float(_get_cumulative_cost(room_number_str) or 0.0)
    except Exception:
        segment_start_cost[room_number_str] = 0.0
    segment_speed[room_number_str] = (item.now_speed if item and item.now_speed else 'medium')
    segment_target_temp[room_number_str] = (item.target_temp if item else None)
    rooms_started_segment_this_step.add(room_number_str)


def _enqueue_end_segment(room_number_str: str, event: str, request_ts: datetime.datetime, end_ts: datetime.datetime):
    if event not in SEGMENT_END_EVENTS:
        return
    if room_number_str not in segment_start_time:
        return
    pending_segment_records.append({
        "room": room_number_str,
        "event": event,
        "request_time": request_ts,
        "start_time": segment_start_time.get(room_number_str),
        "end_time": end_ts,
        "start_cost": segment_start_cost.get(room_number_str),
        "speed": segment_speed.get(room_number_str),
        "target_temp": segment_target_temp.get(room_number_str),
    })


def _clear_segment(room_number_str: str):
    segment_start_time.pop(room_number_str, None)
    segment_start_cost.pop(room_number_str, None)
    segment_speed.pop(room_number_str, None)
    segment_target_temp.pop(room_number_str, None)
    # 注意：不在此处清零 current_segment_cost。
    # current_segment_cost 改为以一次开机->关机为一个阶段，由下一次开机时清零。


async def flush_pending_segment_records():
    """必须在 record_step_status() 完成计费后调用：落库服务段详单，并补齐新段 start_cost。"""
    global pending_segment_records

    if pending_segment_records:
        to_flush = pending_segment_records
        pending_segment_records = []

        for rec in to_flush:
            room = str(rec.get('room'))
            event = rec.get('event')
            start_ts = rec.get('start_time')
            end_ts = rec.get('end_time')
            req_ts = rec.get('request_time') or end_ts or datetime.datetime.now().replace(microsecond=0)

            if not start_ts:
                continue

            user = await User.filter(room_number=int(room)).first()
            if not user:
                continue

            end_cost = _get_cumulative_cost(room)
            start_cost = rec.get('start_cost')
            if start_cost is None:
                start_cost = end_cost

            amount = round(max(0.0, float(end_cost) - float(start_cost)), 2)

            duration_seconds = None
            if start_ts and end_ts and end_ts >= start_ts:
                raw = end_ts - start_ts
                duration_seconds = int(math.ceil(raw.total_seconds() / 10) * 10) if raw.total_seconds() > 0 else 0

            # 若本段产生了费用，但 start/end 被记录为同一秒，至少展示一个计费时间片
            if (duration_seconds is None or duration_seconds == 0) and amount > 0:
                duration_seconds = 10
                if end_ts is None or end_ts <= start_ts:
                    end_ts = start_ts + datetime.timedelta(seconds=10)

            speed = rec.get('speed') or 'medium'
            target_temp = rec.get('target_temp')

            await DetailedRecord.create(
                user_name=user.name,
                room_number=int(room),
                serving_speed=speed,
                target_temp=target_temp,
                request_time=req_ts,
                start_time=start_ts,
                end_time=end_ts,
                duration=duration_seconds,
                amount=amount,
                Fee_rate=float(bill_rate.get(speed, 0.0)),
                event=event,
            )

    # 为“本步新进入服务队列”的房间补齐 start_cost（计费完成后的累计费用）
    for room in list(rooms_started_segment_this_step):
        if room in segment_start_cost and segment_start_cost[room] is None:
            segment_start_cost[room] = _get_cumulative_cost(room)
    rooms_started_segment_this_step.clear()

mapping_dict = {'low': 1, 'medium': 2, 'high': 3}    # 风速优先级比较字典
bill_rate = {'low': 0.33, 'medium': 0.5, 'high': 1}  # 风速费率字典

# 风速对应的温度变化速率（每10秒变化的温度）
temp_change_rate = {'low': 0.33, 'medium': 0.5, 'high': 1.0}

# 同风速轮转阈值：等待队列需等待 20s（对应 2 个后端 10s 时间片）才允许与服务队列同风速轮转
time_slot = 20

scheduler = schedule()  # 调度器实例
schedule_cache = ScheduleCache()  # 缓存实例

# 等待时长计数器（按“时间步”累加），用于同风速 tie-break（等待更久者优先）
ROOM_NUMBERS = ['101', '102', '103', '104', '105']
room_wait_time = {room: 0 for room in ROOM_NUMBERS}
# 记录每个时间步在“调度前”计算出的等待时长快照，用于导出表格
room_wait_time_snapshot = {room: 0 for room in ROOM_NUMBERS}

# 服务时长计数器（按“时间步”累加），用于时间片调度：服务满 20s(2步)可被轮转出服务队列
room_service_time = {room: 0 for room in ROOM_NUMBERS}
room_service_time_snapshot = {room: 0 for room in ROOM_NUMBERS}

# 累积服务时长计数器（从记录开始累计，不随轮转/离队清零），用于导出总服务时长
room_service_time_total = {room: 0 for room in ROOM_NUMBERS}
room_service_time_total_snapshot = {room: 0 for room in ROOM_NUMBERS}

# 进入服务队列次数（调度次数）
dispatch_count = {room: 0 for room in ROOM_NUMBERS}

# 测试规则（仅用于测试脚本账号 u1-u5）：
# - 住宿费/押金初始为 0
# - 仅当“测试脚本发出的关机请求”触发时（api层用 op_value='test' 标记）才计 1 天
# - 每天：住宿费 += 房间单价(101-105: 100,125,150,200,100)，押金 += 50
TEST_USERS = {f"u{i}" for i in range(1, 6)}
TEST_DEPOSIT_PER_DAY = 50.0
ROOM_DAILY_RATE_MAP = {
    '101': 100.0,
    '102': 125.0,
    '103': 150.0,
    '104': 200.0,
    '105': 100.0,
}

# 记录测试脚本“关机次数=天数”
test_off_days_by_user: dict[str, int] = {}


def is_test_user(user_name: str) -> bool:
    return str(user_name) in TEST_USERS


def get_test_days(user_name: str) -> int:
    return int(test_off_days_by_user.get(str(user_name), 0))

# 达到/超过目标温度后的“保温等待”标记：
# - 房间会立即处于 waiting 且在 waiting_queue 中（写入表格）
# - 但在回温到“偏离目标至少 1℃”之前，不参与等待队列的优先级调度/时间片调度
temp_hold_waiting = {room: False for room in ROOM_NUMBERS}


def update_wait_time_before_scheduling():
    """在每个时间步调度前更新等待/服务时长计数器（均按时间步累加）。

    等待时长规则：
    - 上一个时间步在等待队列中的房间：wait_time += 1
    - 其他（服务队列/关机/不在任何队列）：wait_time = 0

    服务时长规则：
    - 上一个时间步在服务队列中的房间：service_time += 1
    - 其他（等待队列/关机/不在任何队列）：service_time = 0
    """
    global room_wait_time, room_wait_time_snapshot, room_service_time, room_service_time_snapshot, room_service_time_total, room_service_time_total_snapshot

    # “保温等待”的房间虽然在 waiting_queue，但不参与调度，也不计入等待时长
    prev_waiting = set(
        str(x) for x in scheduler.waiting_queue
        if not temp_hold_waiting.get(str(x), False)
    )
    prev_serving = set(str(x) for x in scheduler.serving_queue)

    for room in ROOM_NUMBERS:
        if room in prev_waiting:
            room_wait_time[room] = int(room_wait_time.get(room, 0)) + 1
        else:
            # 包含：服务队列、关机/不在队列
            room_wait_time[room] = 0

        if room in prev_serving:
            room_service_time[room] = int(room_service_time.get(room, 0)) + 1
            room_service_time_total[room] = int(room_service_time_total.get(room, 0)) + 1
        else:
            room_service_time[room] = 0

    # 快照用于导出（不受本步调度/关机导致的清零影响）
    room_wait_time_snapshot = {room: int(room_wait_time.get(room, 0)) for room in ROOM_NUMBERS}
    room_service_time_snapshot = {room: int(room_service_time.get(room, 0)) for room in ROOM_NUMBERS}
    room_service_time_total_snapshot = {room: int(room_service_time_total.get(room, 0)) for room in ROOM_NUMBERS}

# 时间步记录列表
step_records = []  # 用于记录每个时间步的状态
current_step = 0  # 当前时间步计数器
is_recording = False  # 是否正在记录的标志

# 测试同步信号控制
test_sync_mode = False  # 是否开启测试文件与调度器的同步
step_ready_event = threading.Event()  # 用于向测试文件发送“下一步可读”信号
test_step_counter = 0  # 记录已经完成的时间步编号（与调度步保持一致）

# 测试握手：测试端“已发送完本步所有操作”的ACK
step_ack_event = threading.Event()  # 测试端确认本步操作已发送完毕
pending_step_no = None  # 后端当前等待测试端提交ACK的步号（从1开始）
acked_step_no = None  # 测试端提交的ACK步号
awaiting_step_ack = False  # 后端是否正在等待ACK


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
    global test_sync_mode, test_step_counter, pending_step_no, acked_step_no, awaiting_step_ack
    test_sync_mode = True
    test_step_counter = 0
    pending_step_no = None
    acked_step_no = None
    awaiting_step_ack = False
    step_ready_event.clear()
    step_ack_event.clear()


def disable_test_sync():
    """关闭测试同步模式并清空信号。"""
    global test_sync_mode, pending_step_no, acked_step_no, awaiting_step_ack
    test_sync_mode = False
    pending_step_no = None
    acked_step_no = None
    awaiting_step_ack = False
    step_ready_event.clear()
    step_ack_event.clear()


def wait_for_step_signal(timeout: float = 30.0):
    """阻塞等待调度器发出“允许发送下一步操作”的信号。"""
    signaled = step_ready_event.wait(timeout)
    if not signaled:
        return None
    step_ready_event.clear()
    return test_step_counter


def submit_step_ack(step_no: int):
    """测试端提交ACK：表示已发送完该步的所有操作请求。"""
    global acked_step_no
    acked_step_no = step_no
    step_ack_event.set()


def wait_for_step_ack(expected_step_no: int, timeout: float = 30.0) -> bool:
    """后端阻塞等待测试端ACK指定步号。"""
    global acked_step_no
    signaled = step_ack_event.wait(timeout)
    if not signaled:
        return False
    # 若ACK步号不匹配，视为无效，继续等待（避免偶发乱序/重复请求）
    if acked_step_no != expected_step_no:
        logger.warning(f"Ignore step ack: expected={expected_step_no}, got={acked_step_no}")
        step_ack_event.clear()
        return False
    step_ack_event.clear()
    return True


async def wait_for_step_signal_async(timeout: float = 30.0):
    """异步封装，便于在FastAPI端等待同步信号。"""
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(None, wait_for_step_signal, timeout)


async def add_record(item: ScheduleItem, event: str, *params):
    """
    持久化到数据库中的函数
    主要是记录到DetailedRecord表中
    创建详单条件为： 开机、关机、调温、调风、被调度出服务队列、达到目标温度
    :param item:
    :param event:
    :param params:
    :return:
    """
    room_number = item.room_number
    serving_speed = item.now_speed if item.now_speed else 'medium'
    target_temp = item.target_temp if hasattr(item, 'target_temp') and item.target_temp else None
    user = await User.filter(room_number=room_number).first()
    if user:
        user_name = user.name
        # 非“service”类记录仅用于标记操作/中断/达温停止等，不参与计费汇总
        amount_value = 0.0

        # params 用于强制“无服务起止/时长”（例如开机）
        force_no_service_times = bool(params)

        req_time = item.request_time or datetime.datetime.now().replace(microsecond=0)

        start_time = None
        end_time = None
        duration_seconds = None
        if (not force_no_service_times) and item.serving_start_time and item.serving_end_time:
            start_time = item.serving_start_time
            end_time = item.serving_end_time
            raw_duration = end_time - start_time
            duration_seconds = int(math.ceil(raw_duration.total_seconds() / 10) * 10) if raw_duration else 0

        await DetailedRecord.create(
            user_name=user_name,
            room_number=room_number,
            serving_speed=serving_speed,
            target_temp=target_temp,
            request_time=req_time,
            start_time=start_time,
            end_time=end_time,
            duration=duration_seconds,
            amount=amount_value,
            Fee_rate=float(bill_rate.get(serving_speed, 0.0)),
            event=event,
        )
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
        
        # 1. Calculate cumulative cost using temp-based logic (item.current_bill / accumulated_bill)
        # This is the backend累计费用（与详单保持一致）
        cumulative_cost = 0.0
        room_str = str(user_room)
        if room_str in schedule_items_dict:
            cumulative_cost = float(schedule_items_dict[room_str].current_bill or accumulated_bill.get(room_str, 0.0))
        else:
            cumulative_cost = float(accumulated_bill.get(room_str, 0.0))
            
        # 2. 统一“使用时长”逻辑，和 Hotel_manager.vue 保持一致：
        # 直接用 room_service_time_total[room]，即累计服务时长（单位：步，每步10s）
        total_seconds = 0
        room_str = str(user_room)
        if room_str in room_service_time_total:
            total_seconds = int(room_service_time_total[room_str]) * 10

        # 2. 计算当前费用：每次开关机为一个阶段（按测试脚本定义），
        # 使用 current_on_start_cost 记录开机时的累计费用：
        # - 若未记录（从未开机），显示 0
        # - 若记录存在，显示 当前累计 - 开机时累计（关机后仍保留该值，直到下次开机覆盖）
        start_cost = current_on_start_cost.get(room_str)
        if start_cost is None:
            current_segment_cost = 0.0
        else:
            current_segment_cost = round(max(0.0, float(cumulative_cost - float(start_cost))), 2)

        schedule_cache.update_temperature(user_name, room.temperature)
        schedule_cache.update_speed(user_name, room.speed)
        # 累计费用（后端累计值）
        schedule_cache.update_current_bill(user_name, cumulative_cost)
        schedule_cache.update_AC_bill(user_name, cumulative_cost)
        # 当前阶段费用（实时）
        schedule_cache.update_current_segment_cost(user_name, current_segment_cost)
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
                            # 同步到 Room，保证“开机后立刻显示/生效历史风速”
                            await Room.filter(room_number=room_number).update(speed=item.now_speed)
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

                    # 开机后应立即进入等待队列，从而在同一时间步内可被调度进入服务队列
                    if room_number in schedule_items_dict:
                        item = schedule_items_dict[str(room_number)]
                        item.state = 'waiting'
                        temp_hold_waiting[str(room_number)] = False
                        if room_number not in scheduler.waiting_queue:
                            scheduler.waiting_queue.append(room_number)
                            item.waiting_start_time = datetime.datetime.now().replace(microsecond=0)
                            room_wait_time[str(room_number)] = 0

                    # 对于初次开机的空调，记录其当前室温为初始温度
                    user = await User.filter(room_number=room_number).first()
                    if user and user.AC_bill is None:
                        # 这里用 Room 表的温度作为“初始温度”基准
                        room = await Room.filter(room_number=room_number).first()
                        if room:
                            init_temp[str(room_number)] = room.temperature
                    
                    # 立即更新缓存中的开关状态，确保前端能立即看到变化
                    if user:
                        schedule_cache.update_is_on(user.name, True)
                        # 每次开机视为新阶段：记录本次开机时的累计费用，并立即将前端当前阶段费用清零
                        try:
                            current_on_start_cost[str(room_number)] = float(accumulated_bill.get(str(room_number), 0.0))
                        except Exception:
                            current_on_start_cost[str(room_number)] = 0.0
                        schedule_cache.update_current_segment_cost(user.name, 0.0)
                    
                    # 开机时创建详单记录
                    # 开机不产生“服务段”详单（仅在提供服务并发生状态变化时写入）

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
                            # 新进入等待队列：等待时长从0开始
                            room_wait_time[str(room_number)] = 0
                        else:
                            # 对于早已开机的空调，直接修改服务对象的值
                            # 如果在服务队列中调温，首先创建新的详单对象
                            if schedule_items_dict[str(room_number)].state == 'running':
                                segment_target_temp[str(room_number)] = target_temp
                                schedule_items_dict[str(room_number)].target_temp = target_temp
                            else:
                                old_target = schedule_items_dict[str(room_number)].target_temp
                                schedule_items_dict[str(room_number)].target_temp = target_temp

                        # 规则补充：若设置目标温度时，当前温度已达到/超过目标温度
                        # 则应立即进入“保温等待”阶段：在等待队列中写入表格但不参与调度
                        item = schedule_items_dict[str(room_number)]
                        try:
                            current = float(item.current_temp)
                            target = float(target_temp)
                        except Exception:
                            current = None
                            target = None

                        reached_now = False
                        if current is not None and target is not None:
                            if item.mode == 'cold':
                                reached_now = current <= target
                            elif item.mode == 'warm':
                                reached_now = current >= target

                        if reached_now:
                            # 若正在服务，立刻退出服务队列并记一次“达到目标温度”详单
                            if item.state == 'running':
                                if item.room_number in scheduler.serving_queue:
                                    scheduler.serving_queue.remove(item.room_number)
                                now_ts = datetime.datetime.now().replace(microsecond=0)
                                item.serving_end_time = now_ts
                                # 达温停止：结束当前服务段（延迟到本step计费后落库）
                                if item.serving_start_time:
                                    _enqueue_end_segment(str(item.room_number), "reach_target_temperature", now_ts, now_ts)
                                _clear_segment(str(item.room_number))

                            # 进入保温等待：移出等待队列、不参与展示/调度，等待回温阈值后再入队
                            item.state = 'waiting'
                            scheduler.waiting_queue = [x for x in scheduler.waiting_queue if x != item.room_number]
                            temp_hold_waiting[str(item.room_number)] = True
                            item.waiting_start_time = datetime.datetime.now().replace(microsecond=0)
                            room_wait_time[str(item.room_number)] = 0
                            room_service_time[str(item.room_number)] = 0
                            # 同步 Room 表温度（保持与当前一致，格式化到2位小数）
                            await Room.filter(room_number=int(item.room_number)).update(
                                temperature="{:.2f}".format(float(item.current_temp))
                            )
                        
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
                            # 新进入等待队列：等待时长从0开始
                            room_wait_time[str(room_number)] = 0
                        else:
                            # 如果在服务队列中调风，首先创建新的详单对象，后修改服务对象的值
                            if schedule_items_dict[str(room_number)].state == 'running':
                                now_ts = datetime.datetime.now().replace(microsecond=0)
                                schedule_items_dict[str(room_number)].serving_end_time = now_ts
                                # 调风：结束当前服务段，并立即开启新段
                                if schedule_items_dict[str(room_number)].serving_start_time:
                                    _enqueue_end_segment(str(room_number), "change_speed", now_ts, now_ts)
                                _clear_segment(str(room_number))
                                schedule_items_dict[str(room_number)].last_speed = schedule_items_dict[
                                    str(room_number)].now_speed
                                schedule_items_dict[str(room_number)].now_speed = op_value
                                schedule_items_dict[str(room_number)].serving_start_time = now_ts
                                _start_segment(str(room_number), now_ts, force=True)
                            else:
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

                    # 关机：等待时长清零，保温状态清零
                    room_wait_time[str(room_number)] = 0
                    temp_hold_waiting[str(room_number)] = False

                    # 若在服务队列中关机，则创建正常详单；若不在，则创建空详单
                    if str(room_number) in schedule_items_dict:
                        item = schedule_items_dict[str(room_number)]
                        now_ts = datetime.datetime.now().replace(microsecond=0)
                        if item.state == 'running':
                            item.serving_end_time = now_ts
                            # 关机：结束当前服务段（延迟到本step计费后落库）
                            if item.serving_start_time:
                                _enqueue_end_segment(str(room_number), "turn_off", now_ts, now_ts)
                            _clear_segment(str(room_number))
                        else:
                            # waiting/free 关机：手动补一条 turn_off 记录用于日报切分天数
                            # 统一放入 pending_segment_records，确保在 flush_pending_segment_records 中按顺序落库
                            pending_segment_records.append({
                                "room": str(room_number),
                                "event": "turn_off",
                                "request_time": now_ts,
                                "start_time": now_ts,
                                "end_time": now_ts,
                                "start_cost": _get_cumulative_cost(str(room_number)),
                                "speed": item.now_speed or 'medium',
                                "target_temp": item.target_temp,
                            })
                            _clear_segment(str(room_number))

                    user = await User.filter(room_number=int(room_number)).first()
                    room = await Room.filter(room_number=int(room_number)).first()

                    # 测试账号 u1-u5：住宿费/押金初始为0，仅当“测试脚本发出的关机”才计一天
                    if user and room and is_test_user(user.name):
                        if str(op_value) == 'test':
                            # 关机次数=天数
                            test_off_days_by_user[user.name] = int(test_off_days_by_user.get(user.name, 0)) + 1

                            daily_rate = float(ROOM_DAILY_RATE_MAP.get(str(room_number), 0.0))
                            current_accommodation = float(user.Accommodation_bill or 0.0)
                            current_deposit = float(user.deposit or 0.0)

                            accommodation_total = round(current_accommodation + daily_rate, 2)
                            deposit_total = round(current_deposit + TEST_DEPOSIT_PER_DAY, 2)

                            await User.filter(room_number=int(room_number)).update(
                                Accommodation_bill=accommodation_total,
                                deposit=deposit_total,
                            )
                            schedule_cache.update_Accommodation_bill(user.name, accommodation_total)
                            schedule_cache.update_deposit(user.name, deposit_total)

                    # 非测试账号：保持原有逻辑（每次关机住宿费+1天）
                    elif user and room:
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
        # 兼容旧逻辑：free 统一视为“保温等待中的 waiting”
        if item.state == "free":
            item.state = "waiting"
            temp_hold_waiting[str(item.room_number)] = True
            if item.room_number not in scheduler.waiting_queue:
                scheduler.waiting_queue.append(item.room_number)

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
                    
                    # 从服务队列中移除，并进入保温，不加入等待队列
                    if item.room_number in scheduler.serving_queue:
                        scheduler.serving_queue.remove(item.room_number)
                    temp_hold_waiting[str(item.room_number)] = True

                    # 离开服务队列：等待时长清零
                    room_wait_time[str(item.room_number)] = 0
                    room_service_time[str(item.room_number)] = 0
                    
                    # 创建详单
                    now_ts = datetime.datetime.now().replace(microsecond=0)
                    item.serving_end_time = now_ts
                    # 达温停止：结束当前服务段（延迟到本step计费后落库）
                    if item.serving_start_time:
                        _enqueue_end_segment(str(item.room_number), "reach_target_temperature", now_ts, now_ts)
                    _clear_segment(str(item.room_number))

                    # 进入等待状态（但保温等待不参与调度）
                    item.state = "waiting"
                    item.waiting_start_time = datetime.datetime.now().replace(microsecond=0)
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
                    
                    # 从服务队列中移除，并进入保温，不加入等待队列
                    if item.room_number in scheduler.serving_queue:
                        scheduler.serving_queue.remove(item.room_number)
                    temp_hold_waiting[str(item.room_number)] = True

                    # 离开服务队列：等待时长清零
                    room_wait_time[str(item.room_number)] = 0
                    room_service_time[str(item.room_number)] = 0
                    
                    # 创建详单
                    now_ts = datetime.datetime.now().replace(microsecond=0)
                    item.serving_end_time = now_ts
                    # 达温停止：结束当前服务段（延迟到本step计费后落库）
                    if item.serving_start_time:
                        _enqueue_end_segment(str(item.room_number), "reach_target_temperature", now_ts, now_ts)
                    _clear_segment(str(item.room_number))

                    # 进入等待状态（但保温等待不参与调度）
                    item.state = "waiting"
                    item.waiting_start_time = datetime.datetime.now().replace(microsecond=0)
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

            # 保温等待：回温到“偏离目标至少 1℃”后，才允许参与调度
            # 若当前温度已偏离目标（冷模式低于、热模式高于），也需要临时退出等待队列，等回温后再参与调度
            if (not temp_hold_waiting.get(str(item.room_number), False)) and item.target_temp is not None:
                try:
                    current = float(item.current_temp)
                    target = float(item.target_temp)
                except Exception:
                    current = None
                    target = None

                if current is not None and target is not None:
                    offside = False
                    if item.mode == "cold" and current <= target:
                        offside = True
                    elif item.mode == "warm" and current >= target:
                        offside = True

                    if offside:
                        temp_hold_waiting[str(item.room_number)] = True
                        scheduler.waiting_queue = [x for x in scheduler.waiting_queue if x != item.room_number]
                        room_wait_time[str(item.room_number)] = 0
                        room_service_time[str(item.room_number)] = 0
                        item.waiting_start_time = datetime.datetime.now().replace(microsecond=0)

            if temp_hold_waiting.get(str(item.room_number), False) and item.target_temp is not None:
                try:
                    current = float(item.current_temp)
                    target = float(item.target_temp)
                except Exception:
                    current = None
                    target = None

                if current is not None and target is not None:
                    eligible = False
                    if item.mode == "cold":
                        eligible = current >= target + 1.0
                    elif item.mode == "warm":
                        eligible = current <= target - 1.0

                    if eligible:
                        temp_hold_waiting[str(item.room_number)] = False
                        # “重新加入等待队列参与调度”的时刻，从0开始计等待
                        item.waiting_start_time = datetime.datetime.now().replace(microsecond=0)
                        room_wait_time[str(item.room_number)] = 0
                        if item.room_number not in scheduler.waiting_queue:
                            scheduler.waiting_queue.append(item.room_number)
                        logger.info(f"Room {item.room_number} 回温达到阈值，开始参与等待队列调度")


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
    def pick_shortest_waiting(allowed_rooms=None, excluded_rooms=None):
        allowed = set(allowed_rooms) if allowed_rooms is not None else None
        excluded = set(excluded_rooms) if excluded_rooms is not None else set()

        candidates = []
        for room_no in scheduler.waiting_queue:
            if temp_hold_waiting.get(str(room_no), False):
                continue
            if allowed is not None and room_no not in allowed:
                continue
            if room_no in excluded:
                continue
            if str(room_no) not in schedule_items_dict:
                continue
            candidates.append(room_no)

        if not candidates:
            return None

        def key(room_no):
            w = int(room_wait_time.get(str(room_no), 0))
            item = schedule_items_dict.get(str(room_no))
            t = item.waiting_start_time if item else None
            t = t or datetime.datetime.max
            try:
                r = int(room_no)
            except Exception:
                r = str(room_no)
            return (w, t, r)

        return min(candidates, key=key)

    def pick_longest_waiting(allowed_rooms=None, excluded_rooms=None):
        """时间片调度时使用：优先选择等待时长最长者（按已更新的 room_wait_time）。"""
        allowed = set(allowed_rooms) if allowed_rooms is not None else None
        excluded = set(excluded_rooms) if excluded_rooms is not None else set()

        candidates = []
        for room_no in scheduler.waiting_queue:
            if temp_hold_waiting.get(str(room_no), False):
                continue
            if allowed is not None and room_no not in allowed:
                continue
            if room_no in excluded:
                continue
            if str(room_no) not in schedule_items_dict:
                continue
            candidates.append(room_no)

        if not candidates:
            return None

        def key(room_no):
            # 等待更久者优先；若相同，按 waiting_start_time 更早者，再按房号稳定排序
            w = int(room_wait_time.get(str(room_no), 0))
            item = schedule_items_dict.get(str(room_no))
            t = item.waiting_start_time if item else None
            t = t or datetime.datetime.max
            try:
                r = int(room_no)
            except Exception:
                r = str(room_no)
            # 这里用 -w 让 max 等待优先
            return (-w, t, r)

        return min(candidates, key=key)

    def pick_best_waiting(excluded_rooms=None):
        """补位选择：优先风速高；风速相同选等待更久（room_wait_time更大）。"""
        excluded = set(excluded_rooms) if excluded_rooms is not None else set()

        candidates = []
        for room_no in scheduler.waiting_queue:
            if temp_hold_waiting.get(str(room_no), False):
                continue
            if room_no in excluded:
                continue
            item = schedule_items_dict.get(str(room_no))
            if not item or not item.now_speed:
                continue
            candidates.append(room_no)

        if not candidates:
            return None

        def key(room_no):
            item = schedule_items_dict.get(str(room_no))
            speed_level = mapping_dict.get(item.now_speed, 0) if item and item.now_speed else 0
            waited_steps = int(room_wait_time.get(str(room_no), 0))
            t = item.waiting_start_time if item else None
            t = t or datetime.datetime.max
            try:
                r = int(room_no)
            except Exception:
                r = str(room_no)
            # 风速越高越优先；等待越久越优先；waiting_start_time 越早越优先
            return (-speed_level, -waited_steps, t, r)

        return min(candidates, key=key)

    if len(scheduler.waiting_queue) <= 0:
        return "无需调度"

    # 1) 服务队列未满：从等待队列按规则补位（先风速高，风速相同选等待更久），直至满 3 或等待队列空
    while len(scheduler.serving_queue) < 3 and len(scheduler.waiting_queue) > 0:
        next_room, _ = scheduler.find_earliest_in_queue('waiting')
        if next_room is None:
            break
        await scheduler.waiting_queue_to_serving_queue(next_room)

    # 2) 服务队列已满且仍有人等待：执行优先级/时间片调度
    if len(scheduler.waiting_queue) > 0 and len(scheduler.serving_queue) == 3:
        max_room_in_waiting, max_speed_in_waiting = scheduler.find_earliest_in_queue('waiting')
        min_room_in_serving, min_speed_in_serving = scheduler.find_earliest_in_queue('serving')

        if not max_room_in_waiting or not min_room_in_serving:
            return "等待"

        # 2.1 等待对象优先级更高：直接替换一个
        if max_speed_in_waiting > min_speed_in_serving:
            await scheduler.waiting_queue_to_serving_queue(max_room_in_waiting, min_room_in_serving)
            return

        # 2.2 同风速：时间片轮转（新规则：依据服务时长>=time_slot，可批量移出）
        if max_speed_in_waiting == min_speed_in_serving:
            # 时间片调度只有在“等待队列不空且不满足优先级调度”的情况下触发，这里已满足。

            # 触发条件 A：等待队列里最高优先级(同风速)的房间等待达到 20s(2步)
            waited_steps = int(room_wait_time.get(str(max_room_in_waiting), 0))
            if waited_steps * 10 >= time_slot:
                same_speed_serving_room = scheduler.find_longest_serving_with_speed_level(max_speed_in_waiting)
                if same_speed_serving_room is not None:
                    # 单次轮转：等待者进入服务；服务队列中“同风速且服务最久”者进入等待
                    await scheduler.waiting_queue_to_serving_queue(max_room_in_waiting, same_speed_serving_room)
                    return

            # 触发条件 B：服务队列里存在同风速且服务时长达到 20s(2步) 的房间（可多个）
            eligible_serving = []
            for room_no in list(scheduler.serving_queue):
                item = schedule_items_dict.get(str(room_no))
                if not item or not item.now_speed:
                    continue
                lvl = mapping_dict.get(item.now_speed, 0)
                if lvl != max_speed_in_waiting:
                    continue
                served_steps = int(room_service_time.get(str(room_no), 0))
                # service_time==0 的房间不会被移出服务队列
                if served_steps > 0 and served_steps * 10 >= time_slot:
                    eligible_serving.append(room_no)

            if not eligible_serving:
                return "等待"

            # 优先把服务最久的先移出（稳定一些）
            def serving_key(room_no):
                served_steps = int(room_service_time.get(str(room_no), 0))
                item = schedule_items_dict.get(str(room_no))
                start = item.serving_start_time if item else None
                start = start or datetime.datetime.max
                try:
                    r = int(room_no)
                except Exception:
                    r = str(room_no)
                return (-served_steps, start, r)

            eligible_serving.sort(key=serving_key)

            moved_out = []
            for room_no in eligible_serving:
                await scheduler.serving_queue_to_waiting_queue(room_no)
                moved_out.append(room_no)

            # 批量移出后补位：从等待队列选择“风速优先 + 等待最长”进入服务队列
            while len(scheduler.serving_queue) < 3 and len(scheduler.waiting_queue) > 0:
                next_room = pick_best_waiting(excluded_rooms=moved_out)
                if next_room is None:
                    break
                await scheduler.waiting_queue_to_serving_queue(next_room)

            return

        return "等待"


async def summarize_bill(room_number: int, client_name: str):
    """
    根据详单数据计算空调累计费用
    :param room_number:
    :param client_name:
    :return:
    """
    room_str = str(room_number)
    if room_str in schedule_items_dict:
        try:
            total = Decimal(str(round(float(schedule_items_dict[room_str].current_bill or 0.0), 2)))
        except Exception:
            total = Decimal('0.0')
    else:
        total = Decimal(str(round(float(accumulated_bill.get(room_str, 0.0) or 0.0), 2)))

    await User.filter(room_number=room_number).update(AC_bill=total)
    return total


async def update_bills_for_step():
    """
    仅计算上一个时间步到当前时间步产生的费用，并更新到 item.current_bill 或 accumulated_bill。
    必须在 change_room_temperature 之后、handle_task_queue 之前调用。
    """
    global last_step_temp, last_step_state, accumulated_bill
    for room_num in ['101', '102', '103', '104', '105']:
        room = await Room.filter(room_number=int(room_num)).first()
        current_temp = float(room.temperature) if room and room.temperature is not None else None
        
        if room_num in last_step_temp and room_num in last_step_state and current_temp is not None:
            last_temp = last_step_temp[room_num]
            last_state = last_step_state[room_num]
            if last_state == 'running':
                temp_diff = abs(current_temp - last_temp)
                step_cost = temp_diff
                if room_num in schedule_items_dict:
                    schedule_items_dict[room_num].current_bill += step_cost
                    accumulated_bill[room_num] = schedule_items_dict[room_num].current_bill
                else:
                    # 这种情况通常发生在 handle_task_queue 之后，但我们现在在它之前调用
                    accumulated_bill[room_num] = accumulated_bill.get(room_num, 0.0) + step_cost
        
        # 更新上一步温度记录，供下一个时间步使用
        if current_temp is not None:
            last_step_temp[room_num] = current_temp


async def record_step_status():
    """
    记录当前时间步的所有房间状态和队列情况。
    注意：此函数现在仅负责记录状态到 step_records，不再负责计费逻辑。
    """
    global current_step, step_records, is_recording, last_step_temp, last_step_state
    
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
            if is_recording and current_step > 0:
                # 记录当前状态
                record['当前温度'] = current_temp
                record['目标温度'] = item.target_temp if item.target_temp else None
                # 仅当房间在服务队列(运行态)时，才写入当前风速
                in_service = (item.state == 'running') and (room_num in scheduler.serving_queue)
                record['风速'] = item.now_speed if (in_service and item.now_speed) else None
                record['费用'] = round(item.current_bill, 2) if item.current_bill else 0.0
        else:
            # 房间关机或未开机
            if is_recording and current_step > 0:
                # 即使没有空调对象，也要记录房间的当前状态
                record['当前温度'] = current_temp
                # 如果有保存的上次目标温度，也记录下来（虽然空调已关）
                record['目标温度'] = last_target_temp.get(room_num, None)
                record['风速'] = None
                # 关机后也显示累积费用
                record['费用'] = round(accumulated_bill.get(room_num, 0.0), 2)
            
            # 清除上一步状态记录
            if room_num in last_step_state:
                del last_step_state[room_num]
        
        if is_recording and current_step > 0:
            step_records.append(record)
    
    if is_recording and current_step > 0:
        # 记录服务队列和等待队列
        queue_details = {
            'serving_order': list(scheduler.serving_queue),
            'waiting_order': [x for x in scheduler.waiting_queue if not temp_hold_waiting.get(str(x), False)],
            'serving': {},
            'waiting': {}
        }

        for room in queue_details['serving_order']:
            item = schedule_items_dict.get(str(room))
            queue_details['serving'][room] = {
                'service_steps': int(room_service_time_snapshot.get(str(room), 0)),
                'service_steps_total': int(room_service_time_total_snapshot.get(str(room), 0)),
                'speed': item.now_speed if item else None
            }
        for room in queue_details['waiting_order']:
            item = schedule_items_dict.get(str(room))
            queue_details['waiting'][room] = {
                'service_steps': int(room_service_time_snapshot.get(str(room), 0)),
                'service_steps_total': int(room_service_time_total_snapshot.get(str(room), 0)),
                'speed': item.now_speed if item else None
            }

        serving_queue_str = ', '.join(queue_details['serving_order']) if queue_details['serving_order'] else '空'
        waiting_queue_str = ', '.join(queue_details['waiting_order']) if queue_details['waiting_order'] else '空'
        
        # 添加队列信息到最后一条记录
        if step_records:
            step_records[-1]['服务队列'] = serving_queue_str
            step_records[-1]['等待队列'] = waiting_queue_str
            step_records[-1]['队列详情'] = queue_details

            # 追加 5 个房间的等待时长（调度前快照），用于导出表格排查 tie-break
            for room in ROOM_NUMBERS:
                step_records[-1][f'等待时长{room}'] = int(room_wait_time_snapshot.get(room, 0))

            # 追加调度次数（进入服务队列次数）
            for room in ROOM_NUMBERS:
                step_records[-1][f'调度次数{room}'] = int(dispatch_count.get(room, 0))
        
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

            # 服务队列前空一列
            row['服务队列空'] = ''

            # 初始化队列列，避免出现历史/脏值
            for i in range(1, 4):
                row[f'服务队列{i}'] = ''
            for i in range(1, 3):
                row[f'等待队列{i}'] = ''

            # 在等待队列右侧新增 5 列：输出 101~105 每步等待时长
            for room in ROOM_NUMBERS:
                row[f'等待时长{room}'] = 0

            # 在等待队列右侧新增 5 列：调度次数
            for room in ROOM_NUMBERS:
                row[f'调度次数{room}'] = 0
            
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

                    allowed_rooms = {'101', '102', '103', '104', '105'}
                    
                    # 解析服务队列(最多3个)
                    if serving_queue_str and serving_queue_str != '空':
                        serving_rooms = [s.strip() for s in serving_queue_str.split(',')]
                    else:
                        serving_rooms = []

                    # 过滤非法房间号，确保只出现101~105
                    serving_rooms = [r for r in serving_rooms if r in allowed_rooms][:3]
                    
                    # 解析等待队列(最多5个)
                    if waiting_queue_str and waiting_queue_str != '空':
                        waiting_rooms = [s.strip() for s in waiting_queue_str.split(',')]
                    else:
                        waiting_rooms = []

                    queue_detail = room_records[0].get('队列详情', {}) if room_records else {}

                    # 过滤非法房间号，确保只出现101~105
                    serving_rooms = [r for r in serving_rooms if r in allowed_rooms][:3]
                    waiting_rooms = [r for r in waiting_rooms if r in allowed_rooms][:2]

                    def fmt_queue_entry(room, role):
                        if not room:
                            return ''
                        info = queue_detail.get(role, {}).get(room, {}) if isinstance(queue_detail, dict) else {}
                        steps_total = int(info.get('service_steps_total', info.get('service_steps', 0)))
                        # 约定：后端每个时间步=10s；导出时按“10s 视为 1 分钟”换算并四舍五入
                        minutes = int(round(steps_total))
                        speed_code = {'low': 'L', 'medium': 'M', 'high': 'H'}.get(info.get('speed'), '')
                        return f"{room}/{minutes}/{speed_code}"

                    # 填充服务队列列(有几个填几个,不填空格)
                    for i, room in enumerate(serving_rooms, 1):
                        row[f'服务队列{i}'] = fmt_queue_entry(room, 'serving')
                    
                    # 填充等待队列列(有几个填几个,不填空格)
                    for i, room in enumerate(waiting_rooms, 1):
                        row[f'等待队列{i}'] = fmt_queue_entry(room, 'waiting')

                    # 填充等待时长列（从记录里读取，若缺失则保持0）
                    for room in ROOM_NUMBERS:
                        key = f'等待时长{room}'
                        if key in room_records[0]:
                            row[key] = room_records[0].get(key, 0)

                    # 填充调度次数列
                    for room in ROOM_NUMBERS:
                        key = f'调度次数{room}'
                        if key in room_records[0]:
                            row[key] = room_records[0].get(key, 0)
            
            rows.append(row)
        
        df_export = pd.DataFrame(rows)
        
        # 重新排列列的顺序，确保符合图片格式
        columns_order = ['时间(min)']
        for i in range(1, 6):
            columns_order.extend([f'房间{i}_当前', f'房间{i}_目标', f'房间{i}_风速', f'房间{i}_费用'])
        
        # 添加服务队列列(最多3个)
        columns_order.append('服务队列空')
        for i in range(1, 4):
            columns_order.append(f'服务队列{i}')
        
        # 添加等待队列列(最多5个)
        for i in range(1, 3):
            columns_order.append(f'等待队列{i}')

        # 等待队列右侧追加 5 个房间的等待时长列
        for room in ROOM_NUMBERS:
            columns_order.append(f'等待时长{room}')
        for room in ROOM_NUMBERS:
            columns_order.append(f'调度次数{room}')
        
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
    step_ack_event.clear()

    # 重置等待/服务时长计数器（按时间步）
    for room in ROOM_NUMBERS:
        room_wait_time[room] = 0
        room_wait_time_snapshot[room] = 0
        room_service_time[room] = 0
        room_service_time_snapshot[room] = 0
        room_service_time_total[room] = 0
        room_service_time_total_snapshot[room] = 0

    # 重置测试计天（仅统计测试脚本关机次数）
    test_off_days_by_user.clear()
    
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
    global last_step_state, test_step_counter, pending_step_no, awaiting_step_ack

    # 0) 调度前：按“上一步队列”规则更新等待时长计数器（用于本步调度 tie-break / 导出）
    update_wait_time_before_scheduling()
    
    # 0. 在修改任何状态之前,先保存当前所有房间的状态(作为本step的"上一步状态")
    # 这样可以确保record_step_status()中使用的是step开始前的状态,而不是change_room_temperature()修改后的状态
    for room_num, item in list(schedule_items_dict.items()):
        last_step_state[room_num] = item.state

    # 1. 先改变温度(让温度变化生效)
    await change_room_temperature()

    # 2. 计费：计算上一个时间步到当前时间步产生的费用
    # 注意：必须在 handle_task_queue 之前调用，确保关机前的最后一段费用被计入
    await update_bills_for_step()

    # 3. 处理任务队列(处理用户操作)
    await handle_task_queue()

    # 4. 执行调度
    await step_queue()

    # 5. 记录当前状态(此时温度已更新, 且操作已生效)
    await record_step_status()

    # 6. 计费完成后落库“服务段”详单
    await flush_pending_segment_records()

    # 7. 汇总账单
    tasks = []
    for item in list(schedule_items_dict.keys()):
        user = await User.filter(room_number=int(item)).first()
        if user:  # 检查用户是否存在
            tasks.append(summarize_bill(int(item), user.name))
    results = await asyncio.gather(*tasks)

    # 8. 更新缓存
    await update_schedule_cache()

    # 9. 查询队列
    scheduler.query_serving_queue()

    # 10. 通知测试脚本本轮时间步已完成，可读取下一步操作
    if test_sync_mode:
        # 当前current_step表示刚刚完成的记录步(可能为0)，下一步让测试端发送的步号应从1开始
        test_step_counter = max(current_step, 0) + 1
        pending_step_no = test_step_counter
        awaiting_step_ack = True
        step_ready_event.set()


async def scheduler_loop():
    """异步版本的调度循环，运行在主事件循环中，避免多线程导致的数据库连接/Loop冲突。"""
    try:
        while not stop_event.is_set():
            start_ts = time.time()
            # 测试同步模式：等待测试端确认“本步操作已全部发送完毕”，再开始执行下一次step()
            if test_sync_mode and awaiting_step_ack and pending_step_no is not None:
                while not stop_event.is_set():
                    # wait_for_step_ack 是阻塞的，在主循环中需用 run_in_executor
                    ok = await asyncio.get_event_loop().run_in_executor(
                        None, wait_for_step_ack, pending_step_no, 1.0
                    )
                    if ok:
                        break

            await step()
            elapsed = time.time() - start_ts
            wait_time = max(0, 10 - elapsed)
            
            # 异步等待，同时检查停止信号
            # 每秒检查一次 stop_event
            for _ in range(int(wait_time)):
                if stop_event.is_set():
                    break
                await asyncio.sleep(1)
            # 处理剩余的小数秒
            if not stop_event.is_set():
                await asyncio.sleep(wait_time % 1)
    finally:
        # 导出记录到Excel
        export_step_records_to_excel()


def scheduler_thread_func():
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)

    try:
        while not stop_event.is_set():
            start_ts = time.time()
            # 测试同步模式：等待测试端确认“本步操作已全部发送完毕”，再开始执行下一次step()
            if test_sync_mode and awaiting_step_ack and pending_step_no is not None:
                # 这里阻塞在调度线程中，不改变record/export的逻辑与步数，只是推迟step()开始
                while not stop_event.is_set():
                    ok = wait_for_step_ack(pending_step_no, timeout=1.0)
                    if ok:
                        break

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
