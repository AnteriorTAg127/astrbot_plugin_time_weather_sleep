"""
时间感知模块

提供模糊时间感知功能，将精确时间转换为人类化的模糊描述。
"""

from datetime import datetime
from typing import Dict, Any, Optional


class TimeModule:
    """时间感知模块，处理模糊时间描述"""

    # 默认时段映射配置
    DEFAULT_TIME_PERIODS = {
        "凌晨": {"start": "00:00", "end": "04:30"},
        "早晨": {"start": "05:00", "end": "08:30"},
        "上午": {"start": "09:00", "end": "11:30"},
        "中午": {"start": "12:00", "end": "13:30"},
        "下午": {"start": "14:00", "end": "17:30"},
        "傍晚": {"start": "18:00", "end": "19:30"},
        "晚上": {"start": "20:00", "end": "22:30"},
        "深夜": {"start": "23:00", "end": "23:30"},
    }

    # 星期映射
    WEEKDAY_MAP = ["星期一", "星期二", "星期三", "星期四", "星期五", "星期六", "星期日"]

    def __init__(self, config: Dict[str, Any]):
        """
        初始化时间感知模块

        Args:
            config: 模块配置字典
        """
        self.config = config
        self.time_rounding = config.get("time_rounding_minutes", 30)
        self.enable_date = config.get("enable_date_description", True)
        self.enable_period = config.get("enable_time_period_description", True)
        self.time_periods = config.get("custom_time_periods", self.DEFAULT_TIME_PERIODS)
        self.prompt_template = config.get(
            "prompt_template", "当前时间：{date}，{weekday}，{period}{time}左右。"
        )

    def _parse_time(self, time_str: str) -> tuple:
        """
        解析时间字符串为小时和分钟

        Args:
            time_str: 时间字符串，格式 "HH:MM"

        Returns:
            (小时, 分钟) 元组
        """
        parts = time_str.split(":")
        return int(parts[0]), int(parts[1])

    def _time_to_minutes(self, hour: int, minute: int) -> int:
        """
        将时间转换为分钟数（从0点开始）

        Args:
            hour: 小时
            minute: 分钟

        Returns:
            从0点开始的分钟数
        """
        return hour * 60 + minute

    def _get_time_period(self, dt: datetime) -> str:
        """
        根据时间获取时段描述

        Args:
            dt: 日期时间对象

        Returns:
            时段描述字符串
        """
        current_minutes = self._time_to_minutes(dt.hour, dt.minute)

        for period_name, time_range in self.time_periods.items():
            start_hour, start_min = self._parse_time(time_range["start"])
            end_hour, end_min = self._parse_time(time_range["end"])
            start_minutes = self._time_to_minutes(start_hour, start_min)
            end_minutes = self._time_to_minutes(end_hour, end_min)

            # 处理跨午夜的情况
            if end_minutes < start_minutes:
                if current_minutes >= start_minutes or current_minutes <= end_minutes:
                    return period_name
            else:
                if start_minutes <= current_minutes <= end_minutes:
                    return period_name

        return ""

    def _round_time(self, dt: datetime) -> tuple:
        """
        将时间取整到最近的粒度

        Args:
            dt: 日期时间对象

        Returns:
            (小时, 分钟描述) 元组
        """
        rounding = self.time_rounding
        total_minutes = dt.hour * 60 + dt.minute

        # 计算取整后的分钟数
        rounded_minutes = (total_minutes // rounding) * rounding
        rounded_hour = rounded_minutes // 60
        rounded_min = rounded_minutes % 60

        # 生成时间描述
        if rounded_min == 0:
            time_desc = f"{rounded_hour}点左右"
        elif rounded_min == 30:
            time_desc = f"{rounded_hour}点半左右"
        else:
            time_desc = f"{rounded_hour}点{rounded_min}分左右"

        return rounded_hour, time_desc

    def get_fuzzy_time(self, dt: Optional[datetime] = None) -> Dict[str, Any]:
        """
        获取模糊时间描述

        Args:
            dt: 日期时间对象，默认为当前时间

        Returns:
            包含模糊时间信息的字典
        """
        if dt is None:
            dt = datetime.now()

        result = {
            "date": dt.strftime("%Y年%m月%d日"),
            "weekday": self.WEEKDAY_MAP[dt.weekday()],
            "period": self._get_time_period(dt) if self.enable_period else "",
            "time": "",
            "rounded_hour": dt.hour,
            "rounded_minute": dt.minute,
        }

        # 取整时间
        rounded_hour, time_desc = self._round_time(dt)
        result["time"] = time_desc
        result["rounded_hour"] = rounded_hour

        return result

    def generate_prompt(self, dt: Optional[datetime] = None) -> str:
        """
        生成时间感知提示词

        Args:
            dt: 日期时间对象，默认为当前时间

        Returns:
            格式化的时间提示词字符串
        """
        fuzzy_time = self.get_fuzzy_time(dt)

        # 根据配置组装提示词
        parts = []

        if self.enable_date:
            parts.append(fuzzy_time["date"])
            parts.append(fuzzy_time["weekday"])

        if self.enable_period and fuzzy_time["period"]:
            parts.append(fuzzy_time["period"] + fuzzy_time["time"])

        if not parts:
            return ""

        # 使用模板格式化
        prompt = self.prompt_template.format(
            date=fuzzy_time["date"],
            weekday=fuzzy_time["weekday"],
            period=fuzzy_time["period"],
            time=fuzzy_time["time"],
        )

        return prompt

    def get_current_time_info(self) -> Dict[str, Any]:
        """
        获取当前时间信息（供其他模块使用）

        Returns:
            包含当前时间信息的字典
        """
        return self.get_fuzzy_time()

    def is_night_time(self, dt: Optional[datetime] = None) -> bool:
        """
        判断是否为夜间时间（20:00 - 06:00）

        Args:
            dt: 日期时间对象，默认为当前时间

        Returns:
            是否为夜间
        """
        if dt is None:
            dt = datetime.now()
        return dt.hour >= 20 or dt.hour < 6

    def is_morning(self, dt: Optional[datetime] = None) -> bool:
        """
        判断是否为早晨（06:00 - 12:00）

        Args:
            dt: 日期时间对象，默认为当前时间

        Returns:
            是否为早晨
        """
        if dt is None:
            dt = datetime.now()
        return 6 <= dt.hour < 12

    def is_afternoon(self, dt: Optional[datetime] = None) -> bool:
        """
        判断是否为下午（12:00 - 18:00）

        Args:
            dt: 日期时间对象，默认为当前时间

        Returns:
            是否为下午
        """
        if dt is None:
            dt = datetime.now()
        return 12 <= dt.hour < 18
