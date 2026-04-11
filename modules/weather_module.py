"""
天气系统模块

提供虚拟天气系统和天气到情绪的映射功能。
"""

import random
from datetime import datetime, date
from typing import Dict, Any, List, Optional, Tuple


class WeatherModule:
    """天气系统模块，处理虚拟天气和情绪映射"""

    # 默认天气链
    DEFAULT_WEATHER_CHAIN = ["晴", "多云", "阴", "小雨", "中雨", "暴雨"]

    # 特殊天气（可独立触发）
    SPECIAL_WEATHERS = ["雪", "雷阵雨", "雾"]

    # 默认情绪映射表
    DEFAULT_EMOTION_MAP = {
        "晴": {"vitality": 85, "tenderness": 20, "extraversion": 30, "emotion": "愉悦"},
        "多云": {"vitality": 60, "tenderness": 0, "extraversion": 0, "emotion": "平静"},
        "阴": {
            "vitality": 40,
            "tenderness": -10,
            "extraversion": -20,
            "emotion": "惆怅",
        },
        "小雨": {
            "vitality": 30,
            "tenderness": 30,
            "extraversion": -40,
            "emotion": "伤感",
        },
        "中雨": {
            "vitality": 20,
            "tenderness": 10,
            "extraversion": -50,
            "emotion": "忧郁",
        },
        "暴雨": {
            "vitality": 15,
            "tenderness": -30,
            "extraversion": -60,
            "emotion": "焦躁",
        },
        "雪": {
            "vitality": 50,
            "tenderness": 40,
            "extraversion": -30,
            "emotion": "宁静",
        },
        "雷阵雨": {
            "vitality": 25,
            "tenderness": -20,
            "extraversion": -40,
            "emotion": "紧张",
        },
        "雾": {
            "vitality": 35,
            "tenderness": 10,
            "extraversion": -30,
            "emotion": "朦胧",
        },
    }

    # 天气系数（用于困倦计算）
    WEATHER_COEFFICIENTS = {
        "晴": 0.8,
        "多云": 0.9,
        "阴": 1.0,
        "小雨": 1.1,
        "中雨": 1.2,
        "暴雨": 1.3,
        "雪": 0.9,
        "雷阵雨": 1.2,
        "雾": 1.0,
    }

    def __init__(self, config: Dict[str, Any]):
        """
        初始化天气系统模块

        Args:
            config: 模块配置字典
        """
        self.config = config
        self.weather_chain = config.get("weather_chain", self.DEFAULT_WEATHER_CHAIN)
        self.initial_weather = config.get("initial_weather", "晴")
        self.max_changes_per_day = config.get("max_changes_per_day", 4)
        self.prob_min = config.get("change_probability_min", 0.05)
        self.prob_max = config.get("change_probability_max", 0.15)
        self.enable_emotion = config.get("enable_emotion_mapping", True)
        self.enable_style = config.get("enable_style_instruction", True)
        self.emotion_map = config.get("emotion_mapping_table", self.DEFAULT_EMOTION_MAP)

        # 会话状态存储
        self._session_states: Dict[str, Dict[str, Any]] = {}

    def _get_session_state(self, session_id: str) -> Dict[str, Any]:
        """
        获取会话的天气状态

        Args:
            session_id: 会话ID

        Returns:
            会话天气状态字典
        """
        if session_id not in self._session_states:
            self._session_states[session_id] = {
                "current_weather": self.initial_weather,
                "changes_today": 0,
                "last_change_date": date.today(),
                "consecutive_same": 0,
                "last_heavy_rain_time": None,  # 暴雨后的时间记录
            }
        return self._session_states[session_id]

    def _save_session_state(self, session_id: str, state: Dict[str, Any]):
        """
        保存会话的天气状态

        Args:
            session_id: 会话ID
            state: 状态字典
        """
        self._session_states[session_id] = state

    def get_current_weather(self, session_id: str) -> str:
        """
        获取当前天气

        Args:
            session_id: 会话ID

        Returns:
            当前天气字符串
        """
        state = self._get_session_state(session_id)
        return state["current_weather"]

    def set_weather(self, session_id: str, weather: str) -> bool:
        """
        手动设置天气

        Args:
            session_id: 会话ID
            weather: 天气名称

        Returns:
            是否设置成功
        """
        if weather not in self.emotion_map:
            return False

        state = self._get_session_state(session_id)
        state["current_weather"] = weather
        state["consecutive_same"] = 0

        if weather == "暴雨":
            state["last_heavy_rain_time"] = datetime.now()

        self._save_session_state(session_id, state)
        return True

    def update_weather(
        self, session_id: str, dt: Optional[datetime] = None
    ) -> Tuple[str, bool]:
        """
        更新天气（根据概率变化）

        Args:
            session_id: 会话ID
            dt: 当前时间

        Returns:
            (新天气, 是否发生变化) 元组
        """
        if dt is None:
            dt = datetime.now()

        state = self._get_session_state(session_id)

        # 检查是否需要重置每日变化次数
        current_date = date.today()
        if state["last_change_date"] != current_date:
            state["changes_today"] = 0
            state["last_change_date"] = current_date
            state["consecutive_same"] = 0

        # 检查是否已达到每日最大变化次数
        if state["changes_today"] >= self.max_changes_per_day:
            return state["current_weather"], False

        # 计算变化概率
        prob = random.uniform(self.prob_min, self.prob_max)

        # 连续相同天气超过3次，概率翻倍
        if state["consecutive_same"] >= 3:
            prob *= 2

        # 凌晨（00:00～05:00）变化概率减半
        if 0 <= dt.hour < 5:
            prob *= 0.5

        # 判断是否变化
        if random.random() > prob:
            state["consecutive_same"] += 1
            self._save_session_state(session_id, state)
            return state["current_weather"], False

        # 选择新天气
        new_weather = self._select_new_weather(state["current_weather"], state, dt)

        # 更新状态
        if new_weather == state["current_weather"]:
            state["consecutive_same"] += 1
        else:
            state["current_weather"] = new_weather
            state["changes_today"] += 1
            state["consecutive_same"] = 0

            if new_weather == "暴雨":
                state["last_heavy_rain_time"] = datetime.now()

        self._save_session_state(session_id, state)
        return new_weather, new_weather != state["current_weather"]

    def _select_new_weather(
        self, current: str, state: Dict[str, Any], dt: datetime
    ) -> str:
        """
        根据当前天气选择新天气

        Args:
            current: 当前天气
            state: 会话状态
            dt: 当前时间

        Returns:
            新天气
        """
        # 检查暴雨后限制（2小时内只能转向阴或小雨）
        if state["last_heavy_rain_time"] is not None:
            time_since_heavy_rain = (
                datetime.now() - state["last_heavy_rain_time"]
            ).total_seconds() / 3600
            if time_since_heavy_rain < 2:
                # 只能转向阴或小雨
                candidates = ["阴", "小雨"]
                return random.choice(candidates)

        # 在天气链中找相邻天气
        if current in self.weather_chain:
            idx = self.weather_chain.index(current)
            candidates = []

            # 可以转向相邻天气
            if idx > 0:
                candidates.append(self.weather_chain[idx - 1])
            if idx < len(self.weather_chain) - 1:
                candidates.append(self.weather_chain[idx + 1])

            # 小概率触发特殊天气
            if random.random() < 0.05:  # 5%概率
                candidates.extend(self.SPECIAL_WEATHERS)

            if candidates:
                return random.choice(candidates)

        # 特殊天气转回主链
        if current in self.SPECIAL_WEATHERS:
            return random.choice(self.weather_chain)

        return current

    def get_emotion_params(self, weather: str) -> Dict[str, Any]:
        """
        获取天气对应的情绪参数

        Args:
            weather: 天气名称

        Returns:
            情绪参数字典
        """
        return self.emotion_map.get(weather, self.emotion_map["晴"])

    def get_weather_coefficient(self, weather: str) -> float:
        """
        获取天气系数（用于困倦计算）

        Args:
            weather: 天气名称

        Returns:
            天气系数
        """
        return self.WEATHER_COEFFICIENTS.get(weather, 1.0)

    def generate_style_instruction(self, weather: str) -> str:
        """
        生成风格指令

        Args:
            weather: 天气名称

        Returns:
            风格指令字符串
        """
        if not self.enable_style:
            return ""

        emotion = self.get_emotion_params(weather)
        vitality = emotion.get("vitality", 60)
        extraversion = emotion.get("extraversion", 0)
        emotion_name = emotion.get("emotion", "平静")

        instructions = []

        # 根据活力值生成指令
        if vitality >= 70:
            instructions.append("你感到充满活力，说话轻快、主动、多用感叹句")
        elif vitality >= 40:
            instructions.append("你感到平静，说话平和、以陈述句为主")
        elif vitality >= 20:
            instructions.append("你感到有些疲惫，说话语速放慢、句子变短")
        else:
            instructions.append("你感到非常疲惫，说话句子破碎、频繁停顿")

        # 根据内外向生成指令
        if extraversion > 20:
            instructions.append("你比较外向，愿意主动分享和表达")
        elif extraversion < -20:
            instructions.append("你比较内省，多使用'我记得''我总觉得'等表达")

        # 根据情绪生成指令
        if emotion_name in ["愉悦"]:
            instructions.append("你心情愉悦，积极联想")
        elif emotion_name in ["惆怅", "伤感", "忧郁"]:
            instructions.append("你有些惆怅，语气轻柔，多用省略号")
        elif emotion_name in ["焦躁", "紧张"]:
            instructions.append("你有些焦躁，语气急促，频繁反问")
        elif emotion_name in ["宁静"]:
            instructions.append("你感到宁静，使用长句、安静的表达")

        return "\n".join(instructions)

    def generate_weather_prompt(self, session_id: str) -> str:
        """
        生成天气相关的提示词

        Args:
            session_id: 会话ID

        Returns:
            天气提示词字符串
        """
        weather = self.get_current_weather(session_id)

        prompt_parts = [f"当前天气：{weather}。"]

        if self.enable_emotion:
            emotion = self.get_emotion_params(weather)
            prompt_parts.append(f"你感到{emotion['emotion']}。")

        if self.enable_style:
            style = self.generate_style_instruction(weather)
            if style:
                prompt_parts.append(style)

        return "\n".join(prompt_parts)

    def get_session_weather_info(self, session_id: str) -> Dict[str, Any]:
        """
        获取会话的天气信息

        Args:
            session_id: 会话ID

        Returns:
            天气信息字典
        """
        weather = self.get_current_weather(session_id)
        state = self._get_session_state(session_id)

        return {
            "current_weather": weather,
            "emotion": self.get_emotion_params(weather),
            "changes_today": state["changes_today"],
            "weather_coefficient": self.get_weather_coefficient(weather),
        }
