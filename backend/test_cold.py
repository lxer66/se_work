import requests
import time
import asyncio


test_case_steps = [
    # step 0:
    ("101", "power_on"),

    # step 1:
    [
        ("101", "set_temp", 18),
        ("102", "power_on"),
        ("105", "power_on"),
    ],
    # step2:
    ("103", "power_on"),
    # step3:
    [
        ("102", "set_temp", 19),
        ("104", "power_on"),
    ],
    # step4:
    ("105", "set_temp", 22),
    # step5:
    ("101", "set_wind_speed", "high"),
    # step6:
    ("102", "power_off"),
    # step7:
    [
        ("102", "power_on"),
        ("105", "set_wind_speed", "high"),
    ],
    # step8:无操作
    [],
    # step9:
    [
        ("101", "set_temp", 22),
        ("104", "set_temp", 18),
        ("104", "set_wind_speed", "high"),
    ],
    # step10:
    [],
    # step11:
    ("102", "set_temp", 22),
    # step12:
    ("105", "set_wind_speed", "low"),
    # step13:no operation
    [],
    # step14:
    [
        ("101", "power_off"),
        ("103", "set_temp", 24),
        ("103", "set_wind_speed", "low"),
    ],
    # step15:
    [
        ("105", "set_temp", 20),
        ("105", "set_wind_speed", "high"),
    ],
    # step16:
    ("102", "power_off"),
    # step17:
    ("103", "set_wind_speed", "high"),
    # step18:
    [
        ("101", "power_on"),
        ("104", "set_temp", 20),
        ("104", "set_wind_speed", "medium"),
    ],
    # step19:
    ("102", "power_on"),
    # step20:
    ("105", "set_temp", 25),
    # step21:
    [],
    # step22:
    ("103", "power_off"),
    # step23:
    ("105", "power_off"),
    # step24:
    ("101", "power_off"),
    # step25:
    [
        ("104", "power_off"),
        ("102", "power_off"),
    ],
]


async def execute_test_step(room_id, operation, *params):
    last_digit = int(room_id[-1]) - 1  # 获取最后一位，转换为整数，减一
    name = 'test' + str(last_digit)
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


async def run_test_cases():
    # 开始记录
    requests.get('http://127.0.0.1:8000/start_recording')
    print("已开始记录时间步")
    
    # 等待1秒，确保记录开始
    time.sleep(1)
    
    step = 0  # 当前步骤
    max_steps = len(test_case_steps)  # 测试用例的步骤总数
    
    while step < max_steps:
        # 先等待10秒，让调度线程记录当前状态
        time.sleep(10)
        
        current_step = test_case_steps[step]
        
        # 然后执行操作
        if current_step is not None:
            if isinstance(current_step, list):  # 如果当前步骤是一个列表，遍历执行所有操作
                for sub_step in current_step:
                    room_id, operation, *params = sub_step
                    await execute_test_step(room_id, operation, *params)
            else:  # 如果当前步骤只有一个操作，直接执行
                room_id, operation, *params = current_step
                await execute_test_step(room_id, operation, *params)
        
        print(f"Step {step} executed")
        step += 1
    
    # 最后再等待10秒，让最后一个操作的效果被记录
    time.sleep(10)
    
    # 停止记录
    requests.get('http://127.0.0.1:8000/stop_recording')
    print("已停止记录时间步")
    
    # 导出Excel
    requests.get('http://127.0.0.1:8000/export_schedule_records')
    print("已导出调度记录")


if __name__ == '__main__':
    for index in range(5):
        name = "test" + str(index)
        requests.get(f'http://127.0.0.1:8000/login/{name}/cold')  # 传递 mode 参数
    asyncio.run(run_test_cases())

