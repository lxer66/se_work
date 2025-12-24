import requests
import asyncio


test_case_steps = [
    # step 1:
    ("101", "power_on"),

    # step 2:
    [
        ("101", "set_temp", 24),
        ("102", "power_on"),
    ],
    # step3:
    ("103", "power_on"),
    # step4:
    [
        ("102", "set_temp", 25),
        ("104", "power_on"),
        ("105", "power_on")
    ],
    # step5:
    [
        ("103", "set_temp", 28),# 27->28
        ("105", "set_wind_speed", "high")
    ],
    # step6:
    ("101", "set_wind_speed", "high"),
    # step7:
    [],
    # step8:
    ("105", "set_temp", 24),
    # step9:
    [],
    # step10:
    [
        ("101", "set_temp", 22),# 28->22
        ("104", "set_temp", 21),# 28->21
        ("104", "set_wind_speed", "high")
    ],
    # step11:
    [],
    # step12:
    ("105", "set_wind_speed", "medium"),
    # step13:
    ("102", "set_wind_speed", "high"),
    # step14:
    [],
    # step15:
    [
        ("101", "power_off"),
        ("103", "set_wind_speed", "low")
    ],
    # step16:
    [],
    # step17:
    ("105", "power_off"),
    # step18:
    ("103", "set_wind_speed", "high"),
    # step19:
    [
        ("101", "power_on"),
        ("104", "set_temp", 25),
        ("104", "set_wind_speed", "medium")
    ],
    # step20:
    [],
    # step21:
    [
        ("102", "set_temp", 26),# 27->26
        ("102", "set_wind_speed", "medium"),
        ("105", "power_on")
    ],
    # step22:
    [],
    # step23:
    [],
    # step24:
    [],
    # step25:
    [
        ("101", "power_off"),
        ("103", "power_off"),
        ("105", "power_off")
    ],
    # step26:
    [
        ("102", "power_off"),
        ("104", "power_off")
    ]
]


async def execute_test_step(room_id, operation, *params):
    last_digit = int(room_id[-1])  # 获取最后一位，转换为整数
    name = 'u' + str(last_digit)
    # 根据操作类型执行相应的空调控制方法
    if operation == "power_on":
        requests.get(f'http://127.0.0.1:8000/opt/power_on/{name}')

    elif operation == "set_temp":
        # 确保提供了温度参数
        if params:
            requests.get(f'http://127.0.0.1:8000/opt/set_temp/{name}/{params[0]}')

    elif operation == "set_wind_speed":
        # 确保提供了风速参数
        if params:
            requests.get(f'http://127.0.0.1:8000/opt/set_wind_speed/{name}/{params[0]}')

    elif operation == "power_off":
        requests.get(f'http://127.0.0.1:8000/opt/power_off/{name}')

    else:  # 如果是空的操作
        print("No operation")
    print(f"Executed {operation} on room {room_id} with params {params}")


async def check_in_users(mode):
    print("开始办理入住和设置模式...")
    for i in range(1, 6):
        room_number = 100 + i
        name = f"u{i}"
        
        # 1. 办理入住
        checkin_payload = {
            "name": name,
            "password": f"{i}",
            "room_number": room_number,
            "amount": 100.0,
            "stay_duration": 1,
            "deposit": 0.0
        }
        try:
            res = requests.post('http://127.0.0.1:8000/checkin', json=checkin_payload)
            if res.status_code == 200:
                print(f"Room {room_number} ({name}) checked in successfully.")
            else:
                print(f"Failed to check in Room {room_number}: {res.text}")
        except Exception as e:
            print(f"Error checking in Room {room_number}: {e}")

        # 2. 设置模式
        try:
            res = requests.get(f'http://127.0.0.1:8000/opt/set_mode/{name}/{mode}')
            if res.status_code == 200:
                print(f"Room {room_number} mode set to {mode}.")
            else:
                print(f"Failed to set mode for Room {room_number}: {res.text}")
        except Exception as e:
            print(f"Error setting mode for Room {room_number}: {e}")
    print("入住和模式设置完成。")


async def run_test_cases():
    # 先办理入住和设置模式
    await check_in_users('warm')
    # 开启同步模式并启动记录
    requests.get('http://127.0.0.1:8000/test/start_sync')
    print("已开启测试同步模式，等待后端信号")

    step = 0  # 当前步骤
    max_steps = len(test_case_steps)  # 测试用例的步骤总数

    while step < max_steps:
        resp = requests.get('http://127.0.0.1:8000/test/wait_step', params={"timeout": 60})
        if resp.status_code != 200:
            raise RuntimeError(f"等待后端时间步信号失败: {resp.text}")
        backend_step = resp.json().get('step')
        print(f"后端完成第 {backend_step} 个时间片，执行测试步骤 {step + 1}")

        current_step = test_case_steps[step]

        if current_step:
            if isinstance(current_step, list):  # 当前步骤是多个操作
                for sub_step in current_step:
                    room_id, operation, *params = sub_step
                    await execute_test_step(room_id, operation, *params)
            else:  # 单个操作
                room_id, operation, *params = current_step
                await execute_test_step(room_id, operation, *params)

        print(f"Step {step} executed")
        step += 1

    # 再等待一次信号，确保最后一个时间片写入完成
    resp = requests.get('http://127.0.0.1:8000/test/wait_step', params={"timeout": 60})
    if resp.status_code != 200:
        raise RuntimeError(f"等待最终时间步信号失败: {resp.text}")

    # 导出Excel
    requests.get('http://127.0.0.1:8000/export_schedule_records')
    print("已导出调度记录")

    # 关闭同步模式
    requests.get('http://127.0.0.1:8000/test/stop_sync')
    print("已停止测试同步模式")


if __name__ == '__main__':
    for index in range(5):
        name = "test" + str(index)
        requests.get(f'http://127.0.0.1:8000/login/{name}/warm')  # 传递 mode 参数
    asyncio.run(run_test_cases())
