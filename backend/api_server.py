from typing import Union
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from contextlib import asynccontextmanager
import uvicorn
import threading
import asyncio
import socket
from loguru import logger
import pandas as pd
import datetime

from starlette.responses import JSONResponse
from tortoise.functions import Sum
from pydantic import BaseModel

from sql_utils import (
    init_db,
    close_db,
    Room,
    User,
    DetailedRecord
)
from scheduler import (
    ScheduleTask,
    scheduler_thread_func,
    scheduler_loop,
    add_task_to_queue,
    stop_event,
    schedule_items_dict,
    schedule_cache,
    start_recording,
    stop_recording
)
import scheduler.schedule_thread as schedule_thread
from scheduler.schedule_thread import export_step_records_to_excel, last_target_temp, last_speed
import scheduler.schedule_thread as schedule_thread


@asynccontextmanager
async def lifespan(app: FastAPI):
    await init_db()
    # 使用 asyncio.create_task 代替 threading.Thread，避免多线程导致的数据库 Loop 冲突
    asyncio.create_task(scheduler_loop())
    logger.info("Scheduler task started in main loop.")
    try:
        yield
    finally:
        stop_event.set()
        # 异步任务会在 loop 停止时自动结束，或者通过 stop_event 逻辑退出
        logger.info("Scheduler task stopping...")

        await close_db()

        logger.info("DB connection closed.")
        logger.info("Server stopped gracefully.")


app = FastAPI(lifespan=lifespan)

# 跨域通信使用
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    # allow_origins=["http://172.20.10.2:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# 为每个用户设置ID
client_id = 0

# 有服务器端设置空调模式，不同模式对应不同初始温度
init_temp_cold = {
    "101": 32,
    "102": 28,
    "103": 30,
    "104": 29,
    "105": 35
}
init_temp_warm = {
    "101": 10,
    "102": 15,
    "103": 18,
    "104": 12,
    "105": 14
}
init_temp = {}

allowed_users = {
    "u1": "1",
    "u2": "2",
    "u3": "3",
    "u4": "4",
    "u5": "5",
    "test0": "test",
    "test1": "test",
    "test2": "test",
    "test3": "test",
    "test4": "test",
}

ROOM_RATE_MAP = {
    "101": 100,
    "102": 125,
    "103": 150,
    "104": 200,
    "105": 100,
}
DEPOSIT_PER_DAY = 50

# 简单的预定存储（内存版）；实际可改为数据库表
reservations = []  # {room_number:str, user:str, start:datetime, end:datetime, total_fee:float, deposit:float}


async def promote_due_reservations():
    """将已到入住时间的预定自动转为入住并从预定列表中移除。"""
    global reservations, client_id
    now = datetime.datetime.now()
    pending = []

    for r in reservations:
        # 仅处理已到入住时间的预定
        if r.get("start") and r["start"] <= now:
            room = await Room.filter(room_number=int(r["room_number"])).first()
            # 如果房间不存在或已被占用，保留预定记录以便稍后处理/人工介入
            if room is None or room.status == 'occupied':
                pending.append(r)
                continue

            client_id += 1
            accommodation_total = float(r.get("total_fee", 0.0))
            deposit_amount = float(r.get("deposit", 0.0))
            check_in_time = r.get("start")
            check_out_time = r.get("end")

            existing_user = await User.filter(name=r.get("user")).first()
            if existing_user:
                await User.filter(id=existing_user.id).update(
                    identity_card=str(client_id),
                    room_number=int(r["room_number"]),
                    check_in_time=check_in_time,
                    check_out_time=check_out_time,
                    AC_bill=0.0,
                    Accommodation_bill=accommodation_total,
                    dining_bill=0.0,
                    deposit=deposit_amount
                )
                user = await User.filter(id=existing_user.id).first()
            else:
                user = await User.create(
                    name=r.get("user"),
                    identity_card=str(client_id),
                    room_number=int(r["room_number"]),
                    check_in_time=check_in_time,
                    check_out_time=check_out_time,
                    AC_bill=0.0,
                    Accommodation_bill=accommodation_total,
                    dining_bill=0.0,
                    deposit=deposit_amount
                )

            await Room.filter(room_number=int(r["room_number"])).update(
                status='occupied',
                mode=None,
                speed=None,
                temperature="26"
            )

            schedule_thread.init_temp[str(r["room_number"])] = 26.0

            schedule_cache.add_client(
                room_number_str=str(r["room_number"]),
                user_name=user.name,
                temperature="26",
                check_in_time=check_in_time,
                deposit=deposit_amount
            )
            schedule_cache.update_Accommodation_bill(user.name, accommodation_total)
            schedule_cache.update_deposit(user.name, deposit_amount)
        else:
            pending.append(r)

    reservations = pending


class CheckInRequest(BaseModel):
    name: str
    password: str
    room_number: int
    amount: float
    stay_duration: int
    deposit: float


class ReserveRequest(BaseModel):
    name: str
    password: str
    amount: float
    room_number: int | None = None
    check_in_date: str  # 格式：YYYY-MM-DD
    check_out_date: str  # 格式：YYYY-MM-DD
    stay_duration: int
    deposit: float


@app.get("/")
def read_root():
    print("@@@@@访问了 /")
    return {"Hello": "World"}
    # return "Hello-World"


@app.get("/items/{item_id}")
def read_item(item_id: int, q: Union[str, None] = None):
    print("@@@@@访问了 /items")
    return {"item_id": item_id, "q": q}


# 办理入住（前台）
@app.post("/checkin")
async def frontdesk_checkin(payload: CheckInRequest, from_test: int = 0):
    """前台办理入住：选择房间、金额、时长并校验固定用户账号。"""
    global client_id

    if allowed_users.get(payload.name) != payload.password:
        return {"status": 403, "message": "Invalid user or password."}

    room = await Room.filter(room_number=payload.room_number).first()
    if room is None:
        return {"status": 404, "message": "Room not found."}
    if room.status == 'occupied':
        return {"status": 409, "message": "Room already occupied."}

    check_in_time = datetime.datetime.now().replace(microsecond=0)
    estimated_check_out = check_in_time + datetime.timedelta(days=payload.stay_duration)
    room_rate = ROOM_RATE_MAP.get(str(payload.room_number), float(payload.amount))
    accommodation_total = round(float(room_rate) * payload.stay_duration, 2)
    deposit_amount = float(DEPOSIT_PER_DAY * payload.stay_duration)

    # 测试脚本规则：仅当 from_test=1 时，u1-u5 的住宿费/押金初始为0；
    # 普通前端使用时仍按已算好的房费/押金直接入账。
    if int(from_test) == 1 and str(payload.name) in {f"u{i}" for i in range(1, 6)}:
        accommodation_total = 0.0
        deposit_amount = 0.0

    client_id += 1
    existing_user = await User.filter(name=payload.name).first()
    if existing_user:
        await User.filter(id=existing_user.id).update(
            identity_card=str(client_id),
            room_number=payload.room_number,
            check_in_time=check_in_time,
            check_out_time=estimated_check_out,
            AC_bill=0.0,
            Accommodation_bill=accommodation_total,
            dining_bill=0.0,
            deposit=deposit_amount
        )
        user = await User.filter(id=existing_user.id).first()
    else:
        user = await User.create(
            name=payload.name,
            identity_card=str(client_id),
            room_number=payload.room_number,
            check_in_time=check_in_time,
            check_out_time=estimated_check_out,
            AC_bill=0.0,
            Accommodation_bill=accommodation_total,
            dining_bill=0.0,
            deposit=deposit_amount
        )

    await Room.filter(room_number=payload.room_number).update(
        status='occupied',
        mode=None,
        speed=None,
        temperature="26"
    )

    schedule_thread.init_temp[str(payload.room_number)] = 26.0

    schedule_cache.add_client(
        room_number_str=str(payload.room_number),
        user_name=user.name,
        temperature="26",
        check_in_time=check_in_time,
        deposit=deposit_amount
    )
    schedule_cache.update_Accommodation_bill(user.name, accommodation_total)
    schedule_cache.update_deposit(user.name, deposit_amount)

    return {"status": "OK", "room": payload.room_number, "planned_check_out": estimated_check_out}


# 预定（前台）：按流程图“查询空闲房→无空房提示→分配房间→处理押金/生成凭据(返回信息)→落库/缓存”
@app.post("/reserve")
async def frontdesk_reserve(payload: ReserveRequest):
    """前台预定：不手选房间，由后端自动分配一个空闲房间。"""
    global client_id

    if allowed_users.get(payload.name) != payload.password:
        return {"status": 403, "message": "Invalid user or password."}

    # 使用前端传来的起止日期
    try:
        check_in_time = datetime.datetime.strptime(payload.check_in_date, "%Y-%m-%d").replace(microsecond=0)
        estimated_check_out = datetime.datetime.strptime(payload.check_out_date, "%Y-%m-%d").replace(hour=23, minute=59, second=59, microsecond=0)
    except ValueError:
        return {"status": 400, "message": "Invalid date format. Use YYYY-MM-DD."}
    
    days = payload.stay_duration if payload.stay_duration > 0 else max(1, (estimated_check_out - check_in_time).days)
    deposit_amount = float(DEPOSIT_PER_DAY * days)

    # 如果指定房间，按指定，否则自动挑选无冲突且当前空闲的最小房号
    if payload.room_number:
        room = await Room.filter(room_number=payload.room_number).first()
        if room is None:
            return {"status": 404, "message": "Room not found."}
        candidate_rooms = [room]
    else:
        candidate_rooms = await Room.all().order_by('room_number')

    selected_room = None
    for rm in candidate_rooms:
        conflict = False
        # 与已有预定冲突
        for r in reservations:
            if r['room_number'] == str(rm.room_number):
                if check_in_time < r['end'] and estimated_check_out > r['start']:
                    conflict = True
                    break
        if conflict:
            continue
        # 与当前入住冲突（如果当前有人且其退房时间与预定时间重叠）
        current_user = await User.filter(room_number=rm.room_number).first()
        if current_user and current_user.check_out_time:
            user_checkout = current_user.check_out_time.replace(microsecond=0) if isinstance(current_user.check_out_time, datetime.datetime) else current_user.check_out_time
            if user_checkout and user_checkout > check_in_time:
                continue
        selected_room = rm
        break

    if selected_room is None:
        return {"status": 409, "message": "No rooms available for the selected dates."}

    room_rate = ROOM_RATE_MAP.get(str(selected_room.room_number), float(payload.amount))
    accommodation_total = round(float(room_rate) * days, 2)

    # 记录预定（不占用房态，允许未到期时他人入住，只要不与预定时间段冲突）
    reservations.append({
        'room_number': str(selected_room.room_number),
        'user': payload.name,
        'start': check_in_time,
        'end': estimated_check_out,
        'total_fee': accommodation_total,
        'deposit': deposit_amount,
    })

    return {
        "status": "OK",
        "room": selected_room.room_number,
        "planned_check_out": estimated_check_out,
        "deposit": deposit_amount,
        "total_fee": accommodation_total,
    }

    client_id += 1
    existing_user = await User.filter(name=payload.name).first()
    if existing_user:
        await User.filter(id=existing_user.id).update(
            identity_card=str(client_id),
            room_number=room.room_number,
            check_in_time=check_in_time,
            check_out_time=estimated_check_out,
            AC_bill=0.0,
            Accommodation_bill=accommodation_total,
            dining_bill=0.0,
            deposit=deposit_amount
        )
        user = await User.filter(id=existing_user.id).first()
    else:
        user = await User.create(
            name=payload.name,
            identity_card=str(client_id),
            room_number=room.room_number,
            check_in_time=check_in_time,
            check_out_time=estimated_check_out,
            AC_bill=0.0,
            Accommodation_bill=accommodation_total,
            dining_bill=0.0,
            deposit=deposit_amount
        )

    await Room.filter(room_number=room.room_number).update(
        status='occupied',
        mode=None,
        speed=None,
        temperature="26"
    )

    schedule_thread.init_temp[str(room.room_number)] = 26.0

    schedule_cache.add_client(
        room_number_str=str(room.room_number),
        user_name=user.name,
        temperature="26",
        check_in_time=check_in_time,
        deposit=deposit_amount
    )
    schedule_cache.update_Accommodation_bill(user.name, accommodation_total)
    schedule_cache.update_deposit(user.name, deposit_amount)

    return {
        "status": "OK",
        "room": room.room_number,
        "planned_check_out": estimated_check_out,
        "deposit": deposit_amount,
    }


@app.get("/reservations")
async def list_reservations():
    """返回仍然有效的预定信息，供前台单独展示。"""
    await promote_due_reservations()
    now = datetime.datetime.now()
    result = []
    for r in reservations:
        if r.get("end") and r["end"] < now:
            # 过滤已过期的预定
            continue
        result.append({
            "user": r.get("user"),
            "room": r.get("room_number"),
            "start": r.get("start"),
            "end": r.get("end"),
            "total_fee": r.get("total_fee"),
            "deposit": r.get("deposit"),
        })
    return result


# 用户登录时请求
@app.get("/login/{name}")
async def login(name: str):
    """用户登录校验：仅允许已办理入住的账号进入。"""
    user = await User.filter(name=name).first()
    if user is None:
        return {"status": 404, "message": "User not checked in."}

    room = await Room.filter(room_number=user.room_number).first()
    if room is None or room.status != 'occupied':
        return {"status": 403, "message": "Room not ready."}

    if not schedule_cache.has_client(name):
        temp_value = room.temperature if room.temperature is not None else "26"
        check_in_time = user.check_in_time.replace(microsecond=0) if isinstance(user.check_in_time,
                                                                                datetime.datetime) else datetime.datetime.now().replace(microsecond=0)
        schedule_cache.add_client(
            room_number_str=str(room.room_number),
            user_name=name,
            temperature=str(temp_value),
            check_in_time=check_in_time,
            deposit=user.deposit or 0.0
        )
        if user.Accommodation_bill is not None:
            schedule_cache.update_Accommodation_bill(name, user.Accommodation_bill)
        if user.deposit is not None:
            schedule_cache.update_deposit(name, user.deposit)

    return {"status": "OK", "room": room.room_number}


# 用户界面请求
@app.get("/room_info/{name}")
async def get_room_info(name: str):
    """
    前端客户页面轮询请求,不断更新前端信息
    :param name:
    :return:
    """
    user = schedule_cache.has_client(name)
    if not user:
        return {"error": "客户不存在"}
    user_room_number = schedule_cache.served_clients[name].room_number
    if not user_room_number:
        return {"error": "该客户未分配房间"}

    # 从数据库读取该房间的 mode
    room = await Room.filter(room_number=int(user_room_number)).first()
    mode = room.mode if room else None

    # 完全从缓存获取空调状态和目标温度（用户操作时已立即更新cache，测试文件运行时调度器也会同步更新cache）
    cache_item = schedule_cache.served_clients[name]
    is_on = cache_item.is_on  # Pydantic模型，字段始终存在
    target_temp = float(cache_item.target_temp) if cache_item.target_temp else 26.0

    room_info = {
        '房间号': user_room_number,
        '当前温度': float(cache_item.temperature),
        '风速': cache_item.speed if cache_item.speed is not None else 'None',
        '当前费用': cache_item.current_bill if cache_item.current_bill is not None else 0.0,
        '累积费用': cache_item.AC_bill if cache_item.AC_bill is not None else 0.0,
        '当前阶段费用': cache_item.current_segment_cost if hasattr(cache_item, 'current_segment_cost') and cache_item.current_segment_cost is not None else 0.0,
        '空调模式': mode,
        '空调状态': is_on,
        '目标温度': target_temp,
        '餐饮费用': cache_item.dining_bill if hasattr(cache_item, 'dining_bill') else 0.0
    }
    return JSONResponse(content=room_info)


@app.get("/room_details/{room_id}")
async def get_room_details(room_id: str):
    """
    前端空调管理员及酒店经理页面轮询请求，返回各个房间具体信息
    :param room_id:
    :return:
    """
    user = None
    for item in schedule_cache.served_clients.values():
        if item.room_number == room_id:
            user = item
            break
    if user is not None:
        if str(room_id) in schedule_items_dict.keys():
            ac = schedule_items_dict[str(room_id)]
            details = {
                "空调状态": ac.state,
                "当前风速": ac.now_speed,
                "当前温度": ac.current_temp,
                "目标温度": ac.target_temp,
                "使用时长": user.usage_duration,  # 使用时长（秒）
                "累计费用": user.AC_bill
            }
            return details
        else:
            return {"error": "空调未打开"}
    else:
        return {"error": "没有找到指定房间号的房间"}


@app.get("/opt/set_mode/{name}/{mode}")
async def set_mode(name: str, mode: str):
    """用户登录后选择空调模式。"""
    if mode not in ['cold', 'warm']:
        return {"status": 400, "message": "Invalid mode. Use 'cold' or 'warm'."}

    user = await User.filter(name=name).first()
    if user is None:
        return {"status": 404, "message": "User not found."}

    room_number = user.room_number
    room = await Room.filter(room_number=room_number).first()
    if room is None:
        return {"status": 404, "message": "Room not found."}

    temp_source = init_temp_cold if mode == 'cold' else init_temp_warm
    temp_value = str(temp_source.get(str(room_number), 26))

    await Room.filter(room_number=room_number).update(mode=mode, temperature=temp_value)

    schedule_thread.init_temp[str(room_number)] = float(temp_value)

    if not schedule_cache.has_client(name):
        check_in_time = user.check_in_time.replace(microsecond=0) if isinstance(user.check_in_time,
                                                                                datetime.datetime) else datetime.datetime.now().replace(microsecond=0)
        schedule_cache.add_client(
            room_number_str=str(room_number),
            user_name=name,
            temperature=temp_value,
            check_in_time=check_in_time
        )
    else:
        schedule_cache.update_temperature(name, temp_value)

    return {"status": "OK", "mode": mode, "temperature": temp_value}


@app.get("/opt/power_on/{name}")
async def turn_on(name):
    """
    前端用户界面开空调请求,向schedule_thread中的handle_task_queue函数发出"on","speed","temperature"三个请求
    :param name:
    :return:
    """
    user = await User.filter(name=name).first()
    if user:
        room_number = user.room_number
        if not room_number:
            print("请先入住")
        else:
            # 从数据库读取该房间的 mode
            room = await Room.filter(room_number=room_number).first()
            mode = room.mode if room else None

            if not mode:
                return {"status": 400, "message": "请先设置空调模式"}
            
            schedule_task_turn_on = ScheduleTask(
                room_number=room_number,
                op_type='on',
                op_value=mode
            )
            
            # 检查是否有保存的风速，如果有则使用，否则使用默认值
            room_number_str = str(room_number)
            if room_number_str in last_speed and last_speed[room_number_str]:
                # 使用上次保存的风速
                speed_value = last_speed[room_number_str]
            else:
                # 使用默认风速
                speed_value = 'medium'
            
            schedule_task_speed = ScheduleTask(
                room_number=room_number,
                op_type='speed',
                op_value=speed_value
            )
            
            # 检查是否有保存的目标温度，如果有则使用，否则使用默认值
            if room_number_str in last_target_temp and last_target_temp[room_number_str]:
                # 使用上次保存的温度
                target_temp = last_target_temp[room_number_str]
            else:
                # 使用默认温度
                if mode == 'cold':
                    target_temp = '25'
                else:
                    target_temp = '23'
            
            schedule_task_temp = ScheduleTask(
                room_number=room_number,
                op_type='temperature',
                op_value=target_temp
            )

            add_task_to_queue(schedule_task_turn_on)
            add_task_to_queue(schedule_task_speed)
            add_task_to_queue(schedule_task_temp)

            # 立即更新缓存，避免前端轮询时看到旧值
            schedule_cache.update_speed(name, speed_value)
            schedule_cache.update_is_on(name, True)
            schedule_cache.update_target_temp(name, target_temp)

            return {"success": True}
    else:
        print("没有这个客户")


@app.get("/opt/power_off/{name}")
async def turn_off(name, from_test: int = 0):
    """
    前端用户页面关空调请求，向schedule_thread中的handle_task_queue函数发出“off”请求
    :param name:
    :return:
    """
    user = await User.filter(name=name).first()
    if user:
        room_number = user.room_number
        if not room_number:
            print("请先入住")
        else:
            schedule_task_off = ScheduleTask(
                room_number=room_number,
                op_type='off',
                op_value='test' if int(from_test) == 1 else 'null'
            )
            add_task_to_queue(schedule_task_off)
            # 立即更新缓存中的开关状态
            schedule_cache.update_is_on(name, False)
            return {"success": True}
    else:
        print("没有这个客户")


@app.get("/opt/set_temp/{name}/{temp}")
async def set_temperature(name, temp):
    """
    前端用户页面调节目标温度请求，向schedule_thread中的handle_task_queue函数发出“temperature”请求
    :param name:
    :param temp:
    :return:
    """
    user = await User.filter(name=name).first()
    if user:
        room_number = user.room_number
        if not room_number:
            print("请先入住")
        else:
            target_temperature = temp

            schedule_task_temp = ScheduleTask(
                room_number=room_number,
                op_type='temperature',
                op_value=str(target_temperature)
            )

            add_task_to_queue(schedule_task_temp)
            # 立即更新缓存中的目标温度
            schedule_cache.update_target_temp(name, target_temperature)
            logger.info("status:OK")
            return {"success": True}
    else:
        print("没有这个客户")


@app.get("/opt/set_wind_speed/{name}/{wind_speed}")
async def set_speed(name, wind_speed):
    """
    前端用户页面调节风速请求，向schedule_thread中的handle_task_queue函数发出“speed”请求
    :param name:
    :param wind_speed:
    :return:
    """
    user = await User.filter(name=name).first()
    if user:
        room_number = user.room_number
        if not room_number:
            print("请先入住")
        else:
            target_speed = wind_speed

            schedule_task_speed = ScheduleTask(
                room_number=room_number,
                op_type='speed',
                op_value=target_speed
            )

            add_task_to_queue(schedule_task_speed)
            logger.info("status:OK")
            # 立即刷新缓存风速，减少前端显示延迟
            schedule_cache.update_speed(name, target_speed)
            return {"success": True}
    else:
        print("没有这个客户")


class OrderDiningRequest(BaseModel):
    user_name: str
    items: list
    total_amount: float


@app.post("/opt/order_dining")
async def order_dining(payload: OrderDiningRequest):
    """
    用户订餐接口
    """
    user = await User.filter(name=payload.user_name).first()
    if not user:
        return {"success": False, "message": "用户不存在"}
    
    # 更新数据库中的餐饮费用
    if user.dining_bill is None:
        await User.filter(name=payload.user_name).update(dining_bill=payload.total_amount)
    else:
        await User.filter(name=payload.user_name).update(
            dining_bill=user.dining_bill + payload.total_amount
        )
    
    # 更新缓存
    schedule_cache.update_dining_bill(payload.user_name, 
                                     (user.dining_bill or 0) + payload.total_amount)
    
    logger.info(f"用户 {payload.user_name} 订餐成功，金额：{payload.total_amount}")
    return {"success": True, "message": "订餐成功"}


# 前台页面请求
@app.get("/all_bill")
async def get_all_bill():
    """
    前端前台营业员的轮询请求，返回用户的入住基本信息
    :return:
    """
    await promote_due_reservations()
    bills = {}
    all_users = schedule_cache.served_clients.values()
    for user in all_users:
        accommodation_bill = round(float(getattr(user, 'Accommodation_bill', 0.0) or 0.0), 2)
        deposit_amount = round(float(getattr(user, 'deposit', 0.0) or 0.0), 2)
        ac_total = round(float(getattr(user, 'AC_bill', 0.0) or 0.0), 2)
        dining_total = round(float(getattr(user, 'dining_bill', 0.0) or 0.0), 2)

        bills[user.user_name] = {
            "房间号": user.room_number,
            "入住时间": user.check_in_time,
            "离开时间": user.check_out_time,
            "空调总费用": ac_total,
            "住宿总费用": accommodation_bill,
            "餐饮总费用": dining_total,
            "押金": deposit_amount,
        }
    return bills


@app.get("/export_ac_bill/{name}")
async def export_ac_bill(name):
    """
    前端前台营业员的查空调账单请求，打印用户的空调账单到项目文件夹下
    :param name:
    :return:
    """
    user = await User.filter(name=name).first()
    if user is None:
        return "failed"

    # 与前端/all_bill展示保持一致：优先使用缓存中的累计费用（由后端算法实时更新）
    ac_total = None
    cache_item = schedule_cache.served_clients.get(name)
    if cache_item and getattr(cache_item, 'AC_bill', None) is not None:
        ac_total = float(cache_item.AC_bill)
    elif user.AC_bill is not None:
        ac_total = float(user.AC_bill)
    else:
        ac_total = 0.0
    ac_total = round(ac_total, 2)

    # 写回数据库账单（满足“可在生成输出表格最后写入账单”的要求）
    await User.filter(name=name).update(AC_bill=ac_total)
    schedule_cache.update_AC_bill(name, ac_total)
    check_in_time = user.check_in_time.replace(tzinfo=None) if isinstance(user.check_in_time,
                                                                          datetime.datetime) else None
    check_out_time = user.check_out_time.replace(tzinfo=None) if isinstance(user.check_out_time,
                                                                            datetime.datetime) else None
    bill = {
        "房间号": user.room_number,
        "入住时间": check_in_time,
        "离开时间": check_out_time,
        "空调总费用": ac_total
    }
    try:
        df = pd.DataFrame([bill])
        print(df)  # 打印DataFrame，检查数据是否已经完全导入
        df.to_excel(f"{name}_ac_bill.xlsx")  # 保存DataFrame到Excel文件
        return "succeed"
    except Exception as e:
        print("Error:", e)  # 打印错误信息，帮助定位问题
        return "failed"


@app.get("/export_accommodation_bill/{name}")
async def export_accommodation_bill(name):
    """
    前端前台营业员的查住宿账单请求，打印用户的住宿账单到项目文件夹下
    :param name:
    :return:
    """
    user = await User.filter(name=name).first()
    check_in_time = user.check_in_time.replace(tzinfo=None) if isinstance(user.check_in_time,
                                                                          datetime.datetime) else None
    check_out_time = user.check_out_time.replace(tzinfo=None) if isinstance(user.check_out_time,
                                                                            datetime.datetime) else None
    cache_item = schedule_cache.served_clients.get(name)
    accommodation_bill = None
    deposit_amount = None
    if cache_item:
        accommodation_bill = getattr(cache_item, 'Accommodation_bill', None)
        deposit_amount = getattr(cache_item, 'deposit', None)

    accommodation_bill = float(accommodation_bill if accommodation_bill is not None else (user.Accommodation_bill or 0.0))
    deposit_amount = float(deposit_amount if deposit_amount is not None else (user.deposit or 0.0))
    accommodation_bill = round(accommodation_bill, 2)
    deposit_amount = round(deposit_amount, 2)

    bill = {
        "房间号": user.room_number,
        "入住时间": check_in_time,
        "离开时间": check_out_time,
        "住宿总费用": accommodation_bill,
        "押金": deposit_amount,
    }
    try:
        df = pd.DataFrame([bill])
        print(df)  # 打印DataFrame，检查数据是否已经完全导入
        df.to_excel(f"{name}_accommodation_bill.xlsx")  # 保存DataFrame到Excel文件
        return "succeed"
    except Exception as e:
        print("Error:", e)  # 打印错误信息，帮助定位问题
        return "failed"




@app.get("/report/daily")
async def daily_report(date: str | None = None):
    """按房间汇总空调日报：总费用、服务时长、调度次数。

    注意：这里的“天”按业务口径切分：一次关机(turn_off)视为一天结束，下一次开机为下一天开始。
    前端仍用 YYYY-MM-DD 选择，但其含义是：
    - 找到详单最早的一天作为 base_date
    - 选择的 date 对应第 (date - base_date + 1) 天
    """
    await promote_due_reservations()
    try:
        target_date = datetime.datetime.strptime(date, "%Y-%m-%d").date() if date else datetime.date.today()
    except ValueError:
        return {"status": 400, "message": "Invalid date format, use YYYY-MM-DD."}

    # 计算“第几天”：以详单最早日期为第1天
    first_detail = await DetailedRecord.all().order_by('request_time', 'id').first()
    if first_detail and isinstance(first_detail.request_time, datetime.datetime):
        base_date = first_detail.request_time.replace(tzinfo=None).date()
    else:
        base_date = target_date

    day_index = (target_date - base_date).days + 1
    if day_index < 1:
        day_index = 1

    # 固定返回5个房间，便于前端表格稳定展示
    rooms = ["101", "102", "103", "104", "105"]
    agg = {room: {"room": room, "total_fee": 0.0, "total_duration": 0, "dispatch_count": 0} for room in rooms}

    # 只基于详单计算日报（不改详单内容）：
    # - dispatch_in：计调度次数
    # - change_speed/scheduled/reach_target_temperature/turn_off：计费用与时长（段费用/段时长）
    allowed_fee_events = {"change_speed", "scheduled", "reach_target_temperature", "turn_off"}

    details = await DetailedRecord.filter(room_number__in=[101, 102, 103, 104, 105]).order_by('request_time', 'id')

    # 每个房间的“天编号”：遇到 turn_off 后 +1
    room_day = {room: 1 for room in rooms}

    for d in details:
        room = str(d.room_number)
        if room not in room_day:
            room_day[room] = 1
            agg.setdefault(room, {"room": room, "total_fee": 0.0, "total_duration": 0, "dispatch_count": 0})

        current_day = room_day[room]

        # 当前选中的“第几天”才参与汇总
        if current_day == day_index:
            if d.event == 'dispatch_in':
                agg[room]["dispatch_count"] += 1
            elif d.event in allowed_fee_events:
                agg[room]["total_fee"] += float(d.amount or 0.0)
                agg[room]["total_duration"] += int(d.duration or 0)

        # 关机视为当天结束：关机这条记录属于当天，之后才进入下一天
        if d.event == 'turn_off':
            room_day[room] = current_day + 1

    return sorted(agg.values(), key=lambda x: x["room"])


@app.get("/report/daily/export")
async def export_daily_report(date: str | None = None):
    """导出按房间的空调日报表到Excel。"""
    result = await daily_report(date)
    if isinstance(result, dict) and result.get("status") == 400:
        return result
    try:
        df = pd.DataFrame(result)
        target_date = date if date else datetime.date.today().strftime("%Y-%m-%d")
        df.to_excel(f"daily_report_{target_date}.xlsx", index=False)
        return "succeed"
    except Exception as e:
        print("Error:", e)
        return "failed"


@app.get("/ach_commits/{name}")
async def get_ach_commits(name):
    """
    前端前台营业员的查空调详单请求，返回用户的空调详单
    :param name:
    :return:
    """
    ach_commits = []

    event_to_operation = {
        "change_speed": "调风",
        "scheduled": "中断",
        "reach_target_temperature": "达温停止",
        "turn_off": "关机",
    }

    allowed_events = set(event_to_operation.keys())
    all_detail = await DetailedRecord.filter(user_name=name, event__in=list(allowed_events)).order_by('id')

    cumulative = 0.0
    for detail in all_detail:
        op = event_to_operation.get(detail.event, detail.event)

        # 段详单：每条记录 amount 都是“这一段的费用”
        cumulative += float(detail.amount or 0.0)

        operation_time = detail.end_time or detail.request_time
        ach_commit = {
            '房间号': detail.room_number,
            '请求时间': detail.request_time,
            '服务开始时间': detail.start_time,
            '服务结束时间': detail.end_time,
            '服务时长': detail.duration,
            '累积费用': round(float(cumulative), 2),
            '费率': round(float(detail.Fee_rate or 0.0), 2),
            '风速': detail.serving_speed,
            '目标温度': detail.target_temp,
            '操作': op,
            '操作时间': operation_time,
            '额外参数': 'N/A'
        }
        ach_commits.append(ach_commit)

    return ach_commits


@app.get("/get_ac_bill/{name}")
async def get_ac_bill(name):
    """
    获取空调账单数据，返回结构化数据供前端对话框显示
    :param name:
    :return:
    """
    user = await User.filter(name=name).first()
    if not user:
        return {"error": "User not found"}

    # 必须保证与/all_bill中“空调总费用”一致：直接返回缓存中的累计费用
    cache_item = schedule_cache.served_clients.get(name)
    if cache_item and getattr(cache_item, 'AC_bill', None) is not None:
        ac_total = float(cache_item.AC_bill)
    else:
        ac_total = float(user.AC_bill or 0.0)
    ac_total = round(ac_total, 2)

    bill_data = {
        "房间号": user.room_number,
        "入住时间": user.check_in_time,
        "离开时间": user.check_out_time,
        "空调总费用": ac_total
    }
    return bill_data


@app.get("/get_accommodation_bill/{name}")
async def get_accommodation_bill(name):
    """
    获取住宿账单数据，返回结构化数据供前端对话框显示
    测试用户按test_days_by_user计数重算住宿费与押金
    :param name:
    :return:
    """
    user = await User.filter(name=name).first()
    if not user:
        return {"error": "User not found"}
    
    # 住宿费/押金：测试账号u1-u5只由“测试脚本关机(from_test=1)”累加
    cache_item = schedule_cache.served_clients.get(name)
    accommodation_bill = None
    deposit_amount = None
    if cache_item:
        accommodation_bill = getattr(cache_item, 'Accommodation_bill', None)
        deposit_amount = getattr(cache_item, 'deposit', None)

    accommodation_bill = float(accommodation_bill if accommodation_bill is not None else (user.Accommodation_bill or 0.0))
    deposit_amount = float(deposit_amount if deposit_amount is not None else (user.deposit or 0.0))
    dining_bill = float(user.dining_bill or 0.0)

    accommodation_bill = round(accommodation_bill, 2)
    deposit_amount = round(deposit_amount, 2)
    dining_bill = round(dining_bill, 2)

    bill_data = {
        "房间号": user.room_number,
        "入住时间": user.check_in_time,
        "离开时间": user.check_out_time,
        "住宿总费用": accommodation_bill,
        "餐饮总费用": dining_bill,
        "押金": deposit_amount,
        "测试天数": schedule_thread.get_test_days(name) if str(name) in {f"u{i}" for i in range(1, 6)} else None
    }
    return bill_data


@app.get("/export_ach_commits/{name}")
async def export_ach_commits(name):
    """
    前端前台营业员的打印空调账单请求，会打印用户的空调详单到项目文件夹下
    :param name:
    :return:
    """
    ach_commits = []
    all_detail = await DetailedRecord.filter(user_name=name)
    for detail in all_detail:
        request_time = detail.request_time.replace(tzinfo=None) if isinstance(detail.request_time,
                                                                              datetime.datetime) else None
        start_time = detail.start_time.replace(tzinfo=None) if isinstance(detail.start_time,
                                                                          datetime.datetime) else None
        end_time = detail.end_time.replace(tzinfo=None) if isinstance(detail.end_time, datetime.datetime) else None
        operation_time = detail.end_time.replace(tzinfo=None) if isinstance(detail.end_time,
                                                                            datetime.datetime) else None

        ach_commit = {
            '房间号': detail.room_number,
            '请求时间': request_time,
            '服务开始时间': start_time,
            '服务结束时间': end_time,
            '服务时长': detail.duration,
            '当前费用': detail.amount,
            '费率': detail.Fee_rate,
            '风速': detail.serving_speed,
            '目标温度': detail.target_temp,
            '操作': detail.event,
            '操作时间': operation_time,
            '额外参数': 'N/A'
        }
        ach_commits.append(ach_commit)
    try:
        df = pd.DataFrame(ach_commits)
        print(df)  # 打印DataFrame，检查数据是否已经完全导入
        df.to_excel(f"{name}_ach_commits.xlsx")  # 保存DataFrame到Excel文件
        return "succeed"
    except Exception as e:
        print("Error:", e)  # 打印错误信息，帮助定位问题
        return "failed"


@app.get("/export_ach_commits")
async def export_ach_commits():
    """
    打印所有用户的所有空调详单到项目文件夹下
    :return:
    """
    ach_commits = []
    all_detail = await DetailedRecord.all()
    for detail in all_detail:
        request_time = detail.request_time.replace(tzinfo=None) if isinstance(detail.request_time,
                                                                              datetime.datetime) else None
        start_time = detail.start_time.replace(tzinfo=None) if isinstance(detail.start_time,
                                                                          datetime.datetime) else None
        end_time = detail.end_time.replace(tzinfo=None) if isinstance(detail.end_time, datetime.datetime) else None
        operation_time = detail.end_time.replace(tzinfo=None) if isinstance(detail.end_time,
                                                                            datetime.datetime) else None

        ach_commit = {
            '房间号': detail.room_number,
            '请求时间': request_time,
            '服务开始时间': start_time,
            '服务结束时间': end_time,
            '服务时长': detail.duration,
            '当前费用': detail.amount,
            '费率': detail.Fee_rate,
            '风速': detail.serving_speed,
            '目标温度': detail.target_temp,
            '操作': detail.event,
            '操作时间': operation_time,
            '额外参数': 'N/A'
        }
        ach_commits.append(ach_commit)
    try:
        df = pd.DataFrame(ach_commits)
        print(df)  # 打印DataFrame，检查数据是否已经完全导入
        df.to_excel("all_ach_commits.xlsx")  # 保存DataFrame到Excel文件
        return "succeed"
    except Exception as e:
        print("Error:", e)  # 打印错误信息，帮助定位问题
        return "failed"


@app.get("/logout/{name}")
async def guest_logout(name):
    """
    前端前台营业员的退房请求，更新数据库中User和Room的信息
    :param name:
    :return:
    """
    client_name = name
    try:
        now_time = datetime.datetime.now().replace(microsecond=0)
        user = await User.filter(name=client_name).first()
        if user is not None:
            if user.room_number in list(schedule_items_dict.keys()):
                # 如果用户没关机就退房，则主动关机
                schedule_task_off = ScheduleTask(
                    room_number=user.room_number,
                    op_type='off',
                    op_value='null'
                )
                add_task_to_queue(schedule_task_off)

            room_number = user.room_number

            result = await DetailedRecord.filter(room_number=room_number, user_name=client_name).annotate(
                total_amount=Sum('amount')).first()
            if result:
                await User.filter(room_number=room_number).update(AC_bill=result.total_amount)
                await User.filter(room_number=room_number).update(check_out_time=now_time)
                schedule_cache.update_check_out_time(user.name, now_time)

            # 需要检查房间的状态：speed和temperature必须去除，设置为空值
            await Room.filter(room_number=room_number).update(status='available', mode=None,
                                                              speed=None, temperature=None)

            # 删除缓存中的用户信息
            # if client_name in schedule_cache.served_clients:
            #     del schedule_cache.served_clients[client_name]

            return {"status": "OK"}
        else:
            return {"status": 404, "message": "Client not found, please contact admin."}
    except Exception as e:
        logger.error(f"Checkout failed: {e}")
        return {"status": 500, "message": "Checkout failed."}


@app.get("/export_schedule_records")
async def export_schedule_records():
    """
    导出调度记录到Excel文件
    :return:
    """
    try:
        export_step_records_to_excel('schedule_records.xlsx')
        return {"status": "success", "message": "调度记录已导出到 schedule_records.xlsx"}
    except Exception as e:
        logger.error(f"Export schedule records failed: {e}")
        return {"status": "error", "message": f"导出失败: {str(e)}"}


@app.get("/test/start_sync")
async def start_test_sync():
    """启动测试同步模式：由测试端发起开始信号，后端开始记录并进入握手流程。"""
    start_recording()
    schedule_thread.enable_test_sync()
    return {"status": "success", "message": "测试同步模式已开启"}


@app.get("/test/wait_step")
async def wait_step_signal(timeout: float = 40.0):
    """等待后端发出“允许发送该时间步操作”的信号。测试端收到后发送本步所有操作，随后调用 /test/step_done 确认。"""
    step_no = await schedule_thread.wait_for_step_signal_async(timeout)
    if step_no is None:
        raise HTTPException(status_code=504, detail="等待调度信号超时")
    return {"status": "ready", "step": step_no}


@app.get("/test/step_done")
async def test_step_done(step: int):
    """测试端确认：已发送完step对应时间步的所有操作；后端收到后才会开始执行下一次step()。"""
    schedule_thread.submit_step_ack(step)
    return {"status": "success", "message": "ACK received", "step": step}


@app.get("/test/stop_sync")
async def stop_test_sync():
    """关闭测试同步模式并停止记录。"""
    schedule_thread.disable_test_sync()
    stop_recording()
    return {"status": "success", "message": "测试同步模式已关闭"}


@app.get("/start_recording")
async def start_recording_endpoint():
    """
    开始记录时间步
    :return:
    """
    start_recording()
    return {"status": "success", "message": "已开始记录"}


@app.get("/stop_recording")
async def stop_recording_endpoint():
    """
    停止记录时间步
    :return:
    """
    stop_recording()
    return {"status": "success", "message": "已停止记录"}


if __name__ == '__main__':
    # 固定端口5000
    def get_local_ips():
        ips = []
        # IPv4
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.connect(('8.8.8.8', 80))
            ips.append(s.getsockname()[0])
            s.close()
        except:
            ips.append('127.0.0.1')
        # IPv6
        try:
            s = socket.socket(socket.AF_INET6, socket.SOCK_DGRAM)
            s.connect(('2001:4860:4860::8888', 80))
            ips.append(f"[{s.getsockname()[0]}]")
            s.close()
        except:
            pass
        return ips

    port = 5000
    local_ips = get_local_ips()
    print("\n" + "="*50)
    print(f"服务已启动！对外开放的地址如下：")
    for ip in local_ips:
        print(f" - http://{ip}:{port}")
    print("="*50 + "\n")

    # 使用 '0.0.0.0' 监听所有 IPv4 接口，兼容性更好
    uvicorn.run(app, host='0.0.0.0', port=port)
