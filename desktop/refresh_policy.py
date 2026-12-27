"""Completion-based, per-project read-only polling policy."""
import math
DEFAULT=1800
PRESETS={'关闭':0,'30分钟':1800,'1小时':3600,'6小时':21600,'24小时':86400}
UNITS={'分钟':60,'小时':3600,'天':86400,'周':604800}
MAXIMUM=52*604800

def validate(value):
    if isinstance(value,bool) or not isinstance(value,int) or value!=0 and not 60<=value<=MAXIMUM:
        raise ValueError('刷新间隔需为1分钟至52周的整数时长')
    return value

def parse(number,unit):
    text=str(number).strip()
    if not text.isascii() or not text.isdecimal() or unit not in UNITS:raise ValueError('请输入正整数并选择时间单位')
    value=validate(int(text)*UNITS[unit])
    if not value:raise ValueError('关闭自动刷新请使用“关闭”选项')
    return value

def label(value):
    validate(value)
    for text,seconds in PRESETS.items():
        if value==seconds:return text
    for text,seconds in reversed(list(UNITS.items())):
        if value%seconds==0:return str(value//seconds)+text
    return str(value)+'秒'

def load(config):
    try:return validate(config.get('refresh_seconds',DEFAULT)),False
    except (ValueError,TypeError,AttributeError):return DEFAULT,True

def deadline(now,seconds):return now+seconds if seconds else math.inf
