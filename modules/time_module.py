"""
时间感知模块

提供模糊时间感知功能，将精确时间转换为人类化的模糊描述。
使用固定模板注入，不再依赖 LLM 生成描述。
同时提供精确时间查询工具和用户时间询问检测。
"""

from datetime import datetime
from typing import Any


class TimeModule:
    """时间感知模块，处理模糊时间描述"""

    # 星期映射
    WEEKDAY_MAP = ["星期一", "星期二", "星期三", "星期四", "星期五", "星期六", "星期日"]

    # 用户询问时间的关键词列表
    TIME_QUERY_KEYWORDS = [
        "现在几点了",
        "几点了",
        "当前时间",
        "现在时间",
        "现在是什么时间",
        "什么时候了",
        "几点钟",
        "现在几点",
        "当前几点",
        "what time is it",
        "current time",
        "现在几点钟",
        "现在什么时候",
        "告诉我时间",
        "现在日期",
        "今天几号",
        "今天日期",
        "今天星期几",
        "现在几点几分",
        "几点了现在",
        "请问几点",
        "问下时间",
        "报时",
        "看下时间",
        "查下时间",
    ]

    def __init__(self, config: dict[str, Any]):
        """
        初始化时间感知模块

        Args:
            config: 模块配置字典
        """
        self.config = config
        self.time_rounding = config.get("time_rounding_minutes", 30)
        self.enable_date = config.get("enable_date_in_prompt", True)
        self.enable_time = config.get("enable_time_in_prompt", True)
        self.enable_time_query_detection = config.get(
            "enable_time_query_detection", True
        )
        self.time_periods = config.get("time_periods", self._get_default_time_periods())
        self.templates = config.get("time_templates", self._get_default_templates())

    def _get_default_time_periods(self) -> dict[str, dict[str, str]]:
        """
        获取默认时间段配置

        Returns:
            默认时间段配置字典
        """
        return {
            "凌晨": {
                "start": "00:00",
                "end": "04:59",
                "template": "现在是深夜，周围一片寂静，你感到有些困倦。",
            },
            "清晨": {
                "start": "05:00",
                "end": "06:59",
                "template": "天刚蒙蒙亮，清晨的空气清新而凉爽。",
            },
            "早晨": {
                "start": "07:00",
                "end": "08:59",
                "template": "早晨的阳光洒进来，是新的一天的开始。",
            },
            "上午": {
                "start": "09:00",
                "end": "11:59",
                "template": "上午的时光，精力充沛，适合处理各种事务。",
            },
            "中午": {
                "start": "12:00",
                "end": "13:29",
                "template": "正午时分，阳光正烈，或许该休息一下了。",
            },
            "午后": {
                "start": "13:30",
                "end": "15:59",
                "template": "午后时光，容易感到有些慵懒。",
            },
            "下午": {
                "start": "16:00",
                "end": "17:59",
                "template": "下午的时间过得很快，天色开始渐渐变暗。",
            },
            "傍晚": {
                "start": "18:00",
                "end": "19:29",
                "template": "傍晚时分，夕阳西下，是一天中最惬意的时刻。",
            },
            "晚上": {
                "start": "19:30",
                "end": "22:29",
                "template": "夜幕降临，周围的灯光陆续亮起。",
            },
            "深夜": {
                "start": "22:30",
                "end": "23:59",
                "template": "夜深人静，大多数人都已进入梦乡。",
            },
        }

    def _get_default_templates(self) -> dict[str, str]:
        """
        获取默认模板配置

        Returns:
            默认模板配置字典
        """
        return {
            "date_template": "今天是{date}，{weekday}。",
            "time_template": "现在是{period}，大约{time}。",
            "full_template": "{date_desc}{time_desc}",
        }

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

    def _get_time_period(self, dt: datetime) -> dict[str, str] | None:
        """
        根据时间获取时段配置

        Args:
            dt: 日期时间对象

        Returns:
            时段配置字典，包含 name, start, end, template；如果未找到则返回 None
        """
        current_minutes = self._time_to_minutes(dt.hour, dt.minute)

        for period_name, period_config in self.time_periods.items():
            start_hour, start_min = self._parse_time(period_config["start"])
            end_hour, end_min = self._parse_time(period_config["end"])
            start_minutes = self._time_to_minutes(start_hour, start_min)
            end_minutes = self._time_to_minutes(end_hour, end_min)

            # 处理跨午夜的情况
            if end_minutes < start_minutes:
                if current_minutes >= start_minutes or current_minutes <= end_minutes:
                    return {
                        "name": period_name,
                        "start": period_config["start"],
                        "end": period_config["end"],
                        "template": period_config.get("template", ""),
                    }
            else:
                if start_minutes <= current_minutes <= end_minutes:
                    return {
                        "name": period_name,
                        "start": period_config["start"],
                        "end": period_config["end"],
                        "template": period_config.get("template", ""),
                    }

        return None

    def _round_time(self, dt: datetime) -> str:
        """
        将时间取整到最近的粒度并生成描述（四舍五入）

        Args:
            dt: 日期时间对象

        Returns:
            时间描述字符串
        """
        rounding = self.time_rounding
        total_minutes = dt.hour * 60 + dt.minute

        # 使用四舍五入
        rounded_minutes = round(total_minutes / rounding) * rounding

        # 处理跨天情况（如23:45四舍五入到0:00）
        if rounded_minutes >= 1440:  # 24 * 60
            rounded_minutes = 0

        rounded_hour = rounded_minutes // 60
        rounded_min = rounded_minutes % 60

        # 生成时间描述
        if rounded_min == 0:
            return f"{rounded_hour}点"
        elif rounded_min == 30:
            return f"{rounded_hour}点半"
        else:
            return f"{rounded_hour}点{rounded_min}分"

    def get_fuzzy_time(self, dt: datetime | None = None) -> dict[str, Any]:
        """
        获取模糊时间描述

        Args:
            dt: 日期时间对象，默认为当前时间

        Returns:
            包含模糊时间信息的字典
        """
        if dt is None:
            dt = datetime.now()

        period_info = self._get_time_period(dt)
        period_name = period_info["name"] if period_info else ""
        period_template = period_info["template"] if period_info else ""

        return {
            "date": dt.strftime("%Y年%m月%d日"),
            "weekday": self.WEEKDAY_MAP[dt.weekday()],
            "period": period_name,
            "period_template": period_template,
            "time": self._round_time(dt),
            "hour": dt.hour,
            "minute": dt.minute,
        }

    def generate_prompt(self, dt: datetime | None = None) -> str:
        """
        生成时间感知提示词（固定模板注入，不使用 LLM）

        Args:
            dt: 日期时间对象，默认为当前时间

        Returns:
            格式化的时间提示词字符串
        """
        fuzzy_time = self.get_fuzzy_time(dt)

        parts = []

        # 生成日期描述
        if self.enable_date:
            date_template = self.templates.get(
                "date_template", "今天是{date}，{weekday}。"
            )
            date_desc = date_template.format(
                date=fuzzy_time["date"],
                weekday=fuzzy_time["weekday"],
            )
            parts.append(date_desc)

        # 生成时间描述
        if self.enable_time and fuzzy_time["period"]:
            # 组合时段模板和时间信息
            period_template = fuzzy_time["period_template"]
            time_template = self.templates.get(
                "time_template", "现在是{period}，大约{time}。"
            )

            # 格式化时间描述（包含时段名称和具体时间）
            time_desc = time_template.format(
                period=fuzzy_time["period"],
                time=fuzzy_time["time"],
            )

            # 如果时段模板存在，将其与时间描述结合
            if period_template:
                time_desc = f"{time_desc}{period_template}"

            parts.append(time_desc)

        if not parts:
            return ""

        # 使用完整模板组合
        full_template = self.templates.get("full_template", "{date_desc}{time_desc}")
        date_desc = parts[0] if len(parts) > 0 else ""
        time_desc = parts[1] if len(parts) > 1 else ""

        # 如果完整模板包含占位符则替换，否则直接拼接
        if "{date_desc}" in full_template or "{time_desc}" in full_template:
            prompt = full_template.format(
                date_desc=date_desc,
                time_desc=time_desc,
            )
        else:
            prompt = " ".join(parts)

        return prompt

    def get_current_time_info(self) -> dict[str, Any]:
        """
        获取当前时间信息（供其他模块使用）

        Returns:
            包含当前时间信息的字典
        """
        return self.get_fuzzy_time()

    def is_night_time(self, dt: datetime | None = None) -> bool:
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

    def is_morning(self, dt: datetime | None = None) -> bool:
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

    def is_afternoon(self, dt: datetime | None = None) -> bool:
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

    def get_accurate_time(self, dt: datetime | None = None) -> str:
        """
        获取精确的当前时间字符串（供 LLM Tool 调用）

        Args:
            dt: 日期时间对象，默认为当前时间

        Returns:
            精确时间字符串，格式：YYYY年MM月DD日 HH:MM:SS 星期X
        """
        if dt is None:
            dt = datetime.now()
        weekday = self.WEEKDAY_MAP[dt.weekday()]
        return dt.strftime(f"%Y年%m月%d日 %H:%M:%S {weekday}")

    def contains_time_query(self, text: str) -> bool:
        """
        检测文本中是否包含询问时间的意图

        Args:
            text: 用户输入的文本

        Returns:
            是否包含时间查询意图
        """
        if not self.enable_time_query_detection:
            return False
        if not text:
            return False
        text_lower = text.lower()
        for keyword in self.TIME_QUERY_KEYWORDS:
            if keyword.lower() in text_lower:
                return True
        return False

    def get_time_injection_text(self, dt: datetime | None = None) -> str:
        """
        获取用于注入到用户消息前的时间文本

        Args:
            dt: 日期时间对象，默认为当前时间

        Returns:
            时间注入文本
        """
        if dt is None:
            dt = datetime.now()
        accurate = self.get_accurate_time(dt)
        fuzzy = self.get_fuzzy_time(dt)
        return f"[当前时间：{accurate}（{fuzzy['period']}，{fuzzy['time']}）]"

    def get_time_period_config(self) -> dict[str, dict[str, str]]:
        """
        获取当前时间段配置

        Returns:
            时间段配置字典
        """
        return self.time_periods
