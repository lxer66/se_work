"""
数据库工具函数。
主要功能：
- 初始化数据库（init_db）：创建表结构并初始化房间信息。
- 关闭数据库（close_db）：断开所有数据库连接。
"""
Accommodation_bill = [100, 125, 150, 200, 100]  # 住宿价格列表，对应房间编号顺序
from tortoise import Tortoise

from server_config.config import bupt_hotel_config
from sql_utils.schema import (
    Room,
    DetailedRecord
)

DATABASE_URL = "sqlite://hotel_management.db"

Accommodation_bill = [100, 125, 150, 200, 100]


async def init_db():
    """
    初始化数据库：
    - 创建数据库连接与表结构。
    - 若无房间记录，则根据酒店参数自动初始化所有房间。
    - 房间初始状态为 available，价格按 Accommodation_bill 配置。
    """
    await Tortoise.init(
        db_url=DATABASE_URL,
        modules={"models": ["sql_utils.schema"]},  # 注意路径修改
        _create_db=True  # 添加 _create_db=True,  如果数据库不存在则创建
    )
    await Tortoise.generate_schemas()

    # 初始化房间数据
    room_count = await Room.all().count()
    if room_count == 0:
        # 如果一条记录都没有，那么就要初始化所有房间
        for i in range(1, bupt_hotel_config.hotel_layers + 1):
            for j in range(1, bupt_hotel_config.room_per_layer + 1):
                room_number_int = i * 100 + j
                await Room.create(
                    room_number=room_number_int,  # int
                    status='available',  # 只有available和occupied两种状态
                    Accommodation_bill=Accommodation_bill[j-1]
                    # speed='medium',                # 只有low, medium, high三种速度
                    # temperature=26                 # 26摄氏度
                )  # 在创建的时候，不设置风速、温度


async def close_db():
    """
    关闭数据库连接。
    """
    await Tortoise.close_connections()

