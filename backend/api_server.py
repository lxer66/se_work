from typing import Union
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from contextlib import asynccontextmanager
import uvicorn
import threading
import asyncio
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
    add_task_to_queue,
    stop_event,
    schedule_items_dict,
    schedule_cache,
    start_recording,
    stop_recording
)
import scheduler.schedule_thread as schedule_thread
from scheduler.schedule_thread import export_step_records_to_excel, last_target_temp, last_speed


@asynccontextmanager
async def lifespan(app: FastAPI):
    await init_db()
    sche_thread = threading.Thread(target=scheduler_thread_func)
    sche_thread.start()
    logger.info("Scheduler thread started.")
    try:
        yield
    finally:
        stop_event.set()
        sche_thread.join()
        logger.info("Scheduler thread stopped.")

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


class CheckInRequest(BaseModel):
    name: str
    password: str
    room_number: int
    amount: float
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
async def frontdesk_checkin(payload: CheckInRequest):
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
    accommodation_total = round(float(payload.amount) * payload.stay_duration, 2)
    deposit_amount = float(payload.deposit)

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
async def turn_off(name):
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
                op_value='null'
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
    bills = {}
    all_users = schedule_cache.served_clients.values()
    for user in all_users:
        bills[user.user_name] = {
            "房间号": user.room_number,
            "入住时间": user.check_in_time,
            "离开时间": user.check_out_time,
            "空调总费用": user.AC_bill,
            "住宿总费用": user.Accommodation_bill,
            "餐饮总费用": user.dining_bill if hasattr(user, 'dining_bill') else 0.0,
            "押金": user.deposit if hasattr(user, 'deposit') else 0.0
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
    check_in_time = user.check_in_time.replace(tzinfo=None) if isinstance(user.check_in_time,
                                                                          datetime.datetime) else None
    check_out_time = user.check_out_time.replace(tzinfo=None) if isinstance(user.check_out_time,
                                                                            datetime.datetime) else None
    bill = {
        "房间号": user.room_number,
        "入住时间": check_in_time,
        "离开时间": check_out_time,
        "空调总费用": user.AC_bill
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
    bill = {
        "房间号": user.room_number,
        "入住时间": check_in_time,
        "离开时间": check_out_time,
        "住宿总费用": user.Accommodation_bill
    }
    try:
        df = pd.DataFrame([bill])
        print(df)  # 打印DataFrame，检查数据是否已经完全导入
        df.to_excel(f"{name}_accommodation_bill.xlsx")  # 保存DataFrame到Excel文件
        return "succeed"
    except Exception as e:
        print("Error:", e)  # 打印错误信息，帮助定位问题
        return "failed"


@app.get("/export_all_bill")
async def export_all_bill():
    """
    前端前台营业员的查所有账单请求，打印所有用户的所有账单到项目文件下
    :return:
    """
    bills = []
    all_users = await User.all()
    for user in all_users:
        check_in_time = user.check_in_time.replace(tzinfo=None) if isinstance(user.check_in_time,
                                                                              datetime.datetime) else None
        check_out_time = user.check_out_time.replace(tzinfo=None) if isinstance(user.check_out_time,
                                                                                datetime.datetime) else None
        bill = {
            "房间号": user.room_number,
            "入住时间": check_in_time,
            "离开时间": check_out_time,
            "空调总费用": user.AC_bill,
            "住宿总费用": user.Accommodation_bill,
            "餐饮总费用": user.dining_bill if user.dining_bill else 0.0,
            "押金": user.deposit if hasattr(user, 'deposit') else 0.0
        }
        bills.append(bill)
    try:
        df = pd.DataFrame(bills)
        print(df)  # 打印DataFrame，检查数据是否已经完全导入
        df.to_excel("all_bill.xlsx")  # 保存DataFrame到Excel文件
        return "succeed"
    except Exception as e:
        print("Error:", e)  # 打印错误信息，帮助定位问题
        return "failed"


@app.get("/ach_commits/{name}")
async def get_ach_commits(name):
    """
    前端前台营业员的查空调详单请求，返回用户的空调详单
    :param name:
    :return:
    """
    ach_commits = []
    all_detail = await DetailedRecord.filter(user_name=name)
    for detail in all_detail:
        ach_commit = {
            '房间号': detail.room_number,
            '请求时间': detail.request_time,
            '服务开始时间': detail.start_time,
            '服务结束时间': detail.end_time,
            '服务时长': detail.duration,
            '当前费用': detail.amount,
            '费率': detail.Fee_rate,
            '风速': detail.serving_speed,
            '操作': detail.event,
            '操作时间': detail.end_time,
            '额外参数': 'N/A'
        }
        ach_commits.append(ach_commit)
    return ach_commits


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
    uvicorn.run(app, host='127.0.0.1', port=8000)
    # uvicorn.run(app, host='172.20.10.9', port=8000)
