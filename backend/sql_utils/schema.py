from tortoise import fields
from tortoise.models import Model

"""
以下三种数据结构为保存到数据库中的结构，分别为“用户”、“房间”、“详单”
"""


class User(Model):
    id = fields.IntField(pk=True, auto_increment=True)
    name = fields.CharField(max_length=255)
    identity_card = fields.CharField(max_length=18)
    room_number = fields.IntField()  # Not null
    check_in_time = fields.DatetimeField(auto_now_add=True)
    check_out_time = fields.DatetimeField(null=True)
    AC_bill = fields.FloatField(null=True)
    Accommodation_bill = fields.FloatField(null=True)
    dining_bill = fields.FloatField(null=True, default=0.0)  # 餐饮费用
    deposit = fields.FloatField(null=True, default=0.0)  # 押金


class Room(Model):
    room_number = fields.IntField(pk=True)
    status = fields.CharField(max_length=10)  # available, occupied
    speed = fields.CharField(max_length=10, null=True)  # high, medium, low, 允许为空
    temperature = fields.CharField(max_length=5, null=True)  # 允许为空
    Accommodation_bill = fields.FloatField(null=True)
    mode = fields.CharField(max_length=10, null=True)  # warm or cold


class DetailedRecord(Model):
    id = fields.IntField(pk=True, auto_increment=True)
    user_name = fields.CharField(max_length=255)
    room_number = fields.IntField()
    serving_speed = fields.CharField(max_length=10)  # high, medium, low
    target_temp = fields.CharField(max_length=10, null=True)  # 目标温度
    request_time = fields.DatetimeField()
    start_time = fields.DatetimeField(null=True)
    end_time = fields.DatetimeField(null=True)
    duration = fields.IntField(null=True)
    amount = fields.FloatField()
    Fee_rate = fields.FloatField()
    event = fields.CharField(max_length=50)  # turn_on, turn_off, change_temp, reach_target_temperature, change_speed, scheduled, dispatch_in

