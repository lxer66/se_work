from tortoise import fields
from tortoise.models import Model

"""
数据库结构定义文件。
包含三大 ORM 模型：
1. User（用户）：记录入住用户的身份、房间、账单、押金、餐饮等信息。
2. Room（房间）：记录房间状态、价格、温度、风速、模式等。
3. DetailedRecord（详单）：记录每次服务段的详单，包括房间、用户、风速、目标温度、费用、事件类型等。
每个字段均有详细注释，便于理解数据库结构与业务映射。
"""


class User(Model):
    """
    用户表：记录每个入住用户的基本信息与账单。
    字段说明：
    - id: 主键，自增
    - name: 用户名
    - identity_card: 身份证号
    - room_number: 入住房间号
    - check_in_time/check_out_time: 入住/退房时间
    - AC_bill: 空调费用
    - Accommodation_bill: 住宿费用
    - dining_bill: 餐饮费用
    - deposit: 押金
    """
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
    """
    房间表：记录每个房间的状态与属性。
    字段说明：
    - room_number: 房间号（主键）
    - status: 房间状态（available/occupied）
    - speed: 当前风速
    - temperature: 当前温度
    - Accommodation_bill: 住宿价格
    - mode: 当前模式（warm/cold）
    """
    room_number = fields.IntField(pk=True)
    status = fields.CharField(max_length=10)  # available, occupied
    speed = fields.CharField(max_length=10, null=True)  # high, medium, low, 允许为空
    temperature = fields.CharField(max_length=5, null=True)  # 允许为空
    Accommodation_bill = fields.FloatField(null=True)
    mode = fields.CharField(max_length=10, null=True)  # warm or cold


class DetailedRecord(Model):
    """
    详单表：记录每次服务段的详单信息。
    字段说明：
    - id: 主键，自增
    - user_name: 用户名
    - room_number: 房间号
    - serving_speed: 服务风速
    - target_temp: 目标温度
    - request_time: 请求时间
    - start_time/end_time: 服务段起止时间
    - duration: 服务时长（秒）
    - amount: 该段费用
    - Fee_rate: 费率
    - event: 事件类型（开关机、调温、调风、调度等）
    """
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

