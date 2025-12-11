from pydantic import BaseModel


class Config(BaseModel):
    hotel_layers: int
    room_per_layer: int


bupt_hotel_config = Config(
    hotel_layers=1,
    room_per_layer=5
)
# 记录酒店的参数，包括楼层和每层房间数，用于初始数据库