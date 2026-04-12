"""
天气系统模块

提供虚拟天气系统和天气到情绪的映射功能，支持LLM生成风格指令。
"""

import random
from datetime import date, datetime, timedelta
from typing import Any

from astrbot.api import logger


class WeatherModule:
    """天气系统模块，处理虚拟天气和情绪映射"""

    DEFAULT_WEATHER_CHAIN = ["晴", "多云", "阴", "小雨", "中雨", "暴雨"]
    SPECIAL_WEATHERS = ["雪", "雷阵雨", "雾"]

    DEFAULT_EMOTION_MAP = {
        "晴": {"vitality": 85, "tenderness": 20, "extraversion": 30, "introspection": 0, "emotion": "愉悦", "default_style_template": "你感到充满活力，说话轻快、主动、多用感叹句。"},
        "多云": {"vitality": 60, "tenderness": 0, "extraversion": 0, "introspection": 0, "emotion": "平静", "default_style_template": "你感到平静，说话平和、以陈述句为主。"},
        "阴": {"vitality": 40, "tenderness": -10, "extraversion": -20, "introspection": 20, "emotion": "惆怅", "default_style_template": "你感到有些惆怅，语速放慢、避免大笑。"},
        "小雨": {"vitality": 30, "tenderness": 30, "extraversion": -40, "introspection": 40, "emotion": "伤感", "default_style_template": "你有些伤感，多用省略号、回忆性词汇。"},
        "中雨": {"vitality": 20, "tenderness": 10, "extraversion": -50, "introspection": 50, "emotion": "忧郁", "default_style_template": "你感到忧郁，句子变短、频繁停顿。"},
        "暴雨": {"vitality": 15, "tenderness": -30, "extraversion": -60, "introspection": 60, "emotion": "焦躁", "default_style_template": "你感到焦躁，句子破碎、语气急促。"},
        "雪": {"vitality": 50, "tenderness": 40, "extraversion": -30, "introspection": 30, "emotion": "宁静", "default_style_template": "你感到宁静，使用长句、安静的表达。"},
        "雷阵雨": {"vitality": 25, "tenderness": -20, "extraversion": -40, "introspection": 20, "emotion": "紧张", "default_style_template": "你感到紧张，说话急促、保持警觉。"},
        "雾": {"vitality": 35, "tenderness": 10, "extraversion": -30, "introspection": 20, "emotion": "朦胧", "default_style_template": "你感到朦胧，说话带有梦幻感。"},
    }

    DEFAULT_WEATHER_COEFFICIENTS = {
        "晴": 0.8, "多云": 0.9, "阴": 1.0, "小雨": 1.1,
        "中雨": 1.2, "暴雨": 1.3, "雪": 0.9, "雷阵雨": 1.2, "雾": 1.0,
    }

    def __init__(self, config: dict[str, Any], data_manager=None):
        """
        初始化天气系统模块

        Args:
            config: 模块配置字典
            data_manager: 数据管理器实例
        """
        self.config = config
        self.data_manager = data_manager
        self.weather_chain = config.get("weather_chain", self.DEFAULT_WEATHER_CHAIN)
        self.special_weathers = config.get("special_weathers", self.SPECIAL_WEATHERS)
        self.initial_weather = config.get("initial_weather", "晴")
        self.max_changes_per_day = config.get("max_changes_per_day", 4)
        self.prob_min = config.get("change_probability_min", 0.05)
        self.prob_max = config.get("change_probability_max", 0.15)
        self.consecutive_same_threshold = config.get("consecutive_same_threshold", 3)
        self.night_probability_multiplier = config.get("night_probability_multiplier", 0.5)
        self.night_hours = config.get("night_hours", [0, 1, 2, 3, 4])
        self.heavy_rain_cooldown_hours = config.get("heavy_rain_cooldown_hours", 2)
        self.special_weather_trigger_probability = config.get("special_weather_trigger_probability", 0.05)
        self.heavy_rain_restricted_targets = config.get("heavy_rain_restricted_targets", ["阴", "小雨"])
        self.enable_emotion = config.get("enable_emotion_mapping", True)
        self.enable_style = config.get("enable_style_instruction", True)
        self.emotion_map = config.get("emotion_mapping", self.DEFAULT_EMOTION_MAP)
        self.weather_coefficients = config.get("weather_coefficients", self.DEFAULT_WEATHER_COEFFICIENTS)

        self.enable_llm_style = config.get("enable_llm_style", True)
        self.llm_style_cache_ttl = config.get("llm_style_cache_ttl_hours", 24)
        self.llm_style_system_prompt = config.get("llm_style_system_prompt", "")
        self.llm_style_user_prompt_template = config.get("llm_style_user_prompt_template", "")
        self.style_rules = config.get("style_instruction_rules", {})

        # 系统提示词模板
        self.system_prompt_templates = config.get("system_prompt_templates", {
            "weather_template": "当前天气：{weather}。",
            "emotion_template": "你感到{emotion}。",
            "full_template": "{weather_desc}{emotion_desc}{style_desc}",
            "separator": "\n"
        })

        self._session_states: dict[str, dict[str, Any]] = {}
        self._llm_style_cache: dict[str, tuple[str, datetime]] = {}
        self._context = None

        self._load_all_sessions()

    def set_context(self, context):
        """设置 AstrBot 上下文，用于调用 LLM"""
        self._context = context

    def _load_all_sessions(self):
        """从数据管理器加载所有会话天气状态"""
        if not self.data_manager:
            return
        try:
            for session_id in self.data_manager.get_all_session_ids():
                data = self.data_manager.get_session_data(session_id)
                if "weather_state" in data:
                    weather_data = data.get("weather_state", {})
                    last_change_date_str = weather_data.get("last_change_date")
                    last_change_date = date.today()
                    if last_change_date_str:
                        try:
                            last_change_date = datetime.fromisoformat(last_change_date_str).date()
                        except Exception:
                            pass

                    last_heavy_rain_time = None
                    heavy_rain_str = weather_data.get("last_heavy_rain_time")
                    if heavy_rain_str:
                        try:
                            last_heavy_rain_time = datetime.fromisoformat(heavy_rain_str)
                        except Exception:
                            pass

                    self._session_states[session_id] = {
                        "current_weather": weather_data.get("current_weather", self.initial_weather),
                        "changes_today": weather_data.get("changes_today", 0),
                        "last_change_date": last_change_date,
                        "consecutive_same": weather_data.get("consecutive_same", 0),
                        "last_heavy_rain_time": last_heavy_rain_time,
                    }
                    logger.debug(f"[WeatherModule] 已加载会话 {session_id} 的天气状态")
        except Exception as e:
            logger.error(f"[WeatherModule] 加载会话天气状态时出错: {e}")

    def _get_session_state(self, session_id: str) -> dict[str, Any]:
        """获取会话的天气状态"""
        if session_id not in self._session_states:
            loaded = self._load_session_from_file(session_id)
            if not loaded:
                self._session_states[session_id] = {
                    "current_weather": self.initial_weather,
                    "changes_today": 0,
                    "last_change_date": date.today(),
                    "consecutive_same": 0,
                    "last_heavy_rain_time": None,
                }
                logger.debug(f"[WeatherModule] 创建新会话天气状态: {session_id}")
        return self._session_states[session_id]

    def _load_session_from_file(self, session_id: str) -> bool:
        """从文件加载单个会话天气状态"""
        if not self.data_manager:
            return False
        try:
            data = self.data_manager.get_session_data(session_id)
            weather_data = data.get("weather_state", {})
            if "current_weather" in weather_data:
                last_change_date_str = weather_data.get("last_change_date")
                last_change_date = date.today()
                if last_change_date_str:
                    try:
                        last_change_date = datetime.fromisoformat(last_change_date_str).date()
                    except Exception:
                        pass

                last_heavy_rain_time = None
                heavy_rain_str = weather_data.get("last_heavy_rain_time")
                if heavy_rain_str:
                    try:
                        last_heavy_rain_time = datetime.fromisoformat(heavy_rain_str)
                    except Exception:
                        pass

                self._session_states[session_id] = {
                    "current_weather": weather_data.get("current_weather", self.initial_weather),
                    "changes_today": weather_data.get("changes_today", 0),
                    "last_change_date": last_change_date,
                    "consecutive_same": weather_data.get("consecutive_same", 0),
                    "last_heavy_rain_time": last_heavy_rain_time,
                }
                logger.debug(f"[WeatherModule] 从文件加载会话 {session_id} 天气: {weather_data.get('current_weather')}")
                return True
        except Exception as e:
            logger.error(f"[WeatherModule] 加载会话 {session_id} 天气状态时出错: {e}")
        return False

    def _save_session_state_to_file(self, session_id: str):
        """保存会话天气状态到数据管理器"""
        if not self.data_manager:
            return
        try:
            state = self._session_states.get(session_id, {})
            last_change_date = state.get("last_change_date")
            last_change_date_str = last_change_date.isoformat() if last_change_date else None

            last_heavy_rain_time = state.get("last_heavy_rain_time")
            heavy_rain_str = last_heavy_rain_time.isoformat() if last_heavy_rain_time else None

            weather_data = {
                "current_weather": state.get("current_weather", self.initial_weather),
                "changes_today": state.get("changes_today", 0),
                "last_change_date": last_change_date_str,
                "consecutive_same": state.get("consecutive_same", 0),
                "last_heavy_rain_time": heavy_rain_str,
            }
            self.data_manager.update_session_data(session_id, "weather_state", weather_data)
            logger.debug(f"[WeatherModule] 已保存会话 {session_id} 的天气状态")
        except Exception as e:
            logger.error(f"[WeatherModule] 保存会话 {session_id} 天气状态时出错: {e}")

    def _save_session_state(self, session_id: str, state: dict[str, Any]):
        """保存会话的天气状态"""
        self._session_states[session_id] = state
        self._save_session_state_to_file(session_id)

    def get_current_weather(self, session_id: str) -> str:
        """获取当前天气"""
        state = self._get_session_state(session_id)
        return state["current_weather"]

    async def set_weather(self, session_id: str, weather: str) -> bool:
        """
        手动设置天气（仅管理员可用）

        Args:
            session_id: 会话 ID
            weather: 天气名称

        Returns:
            是否设置成功
        """
        if weather not in self.emotion_map:
            return False

        state = self._get_session_state(session_id)
        old_weather = state["current_weather"]
        state["current_weather"] = weather
        state["consecutive_same"] = 0

        if weather == "暴雨":
            state["last_heavy_rain_time"] = datetime.now()

        self._save_session_state(session_id, state)

        if old_weather != weather:
            self._invalidate_style_cache(weather)
            logger.info(f"[WeatherModule] 管理员设置天气：{old_weather} -> {weather}")
            await self._generate_and_cache_style_on_change(weather)

        return True

    async def _generate_and_cache_style_on_change(self, weather: str):
        """
        天气变化时生成并缓存 LLM 风格指令

        Args:
            weather: 新天气名称
        """
        if not self.enable_llm_style:
            logger.debug(f"[WeatherModule] LLM 风格生成已禁用，使用默认风格 for {weather}")
            return

        if not self._context:
            logger.warning("[WeatherModule] 未设置上下文，无法调用 LLM")
            return

        try:
            provider_id = self.config.get("llm_provider", "")
            if not provider_id:
                default_provider = self._context.get_using_provider()
                if default_provider:
                    provider_id = default_provider.meta().id

            if not provider_id:
                logger.warning("[WeatherModule] 未找到可用的 LLM 提供商")
                return

            emotion = self.get_emotion_params(weather)
            vitality = emotion.get("vitality", 60)
            extraversion = emotion.get("extraversion", 0)

            if extraversion > 20:
                personality_tendency = "外向，愿意主动分享和表达"
            elif extraversion < -20:
                personality_tendency = "内省，多使用'我记得''我总觉得'等表达"
            else:
                personality_tendency = "中性，以平和的态度交流"

            user_prompt = self.llm_style_user_prompt_template.format(
                weather=weather,
                emotion=emotion.get("emotion", "平静"),
                vitality=vitality,
                personality_tendency=personality_tendency
            )

            response = await self._context.llm_generate(
                chat_provider_id=provider_id,
                prompt=user_prompt,
                system_prompt=self.llm_style_system_prompt
            )

            if response and response.completion_text:
                style = response.completion_text.strip()
                self._cache_style(weather, style)
                logger.info(f"[WeatherModule] LLM 生成风格指令 for {weather}: {style[:50]}...")
            else:
                logger.warning(f"[WeatherModule] LLM 未返回有效响应 for {weather}")

        except Exception as e:
            logger.error(f"[WeatherModule] 调用 LLM 生成风格指令时出错：{e}")

    def _invalidate_style_cache(self, weather: str = None):
        """使风格缓存失效"""
        if weather:
            self._llm_style_cache.pop(weather, None)
        else:
            self._llm_style_cache.clear()

    def _is_style_cache_valid(self, weather: str) -> bool:
        """检查风格缓存是否有效"""
        if weather not in self._llm_style_cache:
            return False

        _, cached_time = self._llm_style_cache[weather]
        elapsed = datetime.now() - cached_time
        return elapsed < timedelta(hours=self.llm_style_cache_ttl)

    def _get_cached_style(self, weather: str) -> str | None:
        """获取缓存的风格指令"""
        if self._is_style_cache_valid(weather):
            style, _ = self._llm_style_cache[weather]
            return style
        return None

    def _cache_style(self, weather: str, style: str):
        """缓存风格指令"""
        self._llm_style_cache[weather] = (style, datetime.now())

    async def generate_llm_style(self, weather: str) -> str:
        """
        调用LLM生成天气相关的风格指令

        Args:
            weather: 天气名称

        Returns:
            生成的风格指令字符串
        """
        if not self.enable_llm_style:
            return ""

        cached_style = self._get_cached_style(weather)
        if cached_style:
            logger.debug(f"[WeatherModule] 使用缓存的风格指令 for {weather}")
            return cached_style

        if not self._context:
            logger.warning("[WeatherModule] 未设置上下文，无法调用LLM，使用默认风格")
            return self.generate_style_instruction(weather)

        emotion = self.get_emotion_params(weather)
        vitality = emotion.get("vitality", 60)
        extraversion = emotion.get("extraversion", 0)

        if extraversion > 20:
            personality_tendency = "外向，愿意主动分享和表达"
        elif extraversion < -20:
            personality_tendency = "内省，多使用'我记得''我总觉得'等表达"
        else:
            personality_tendency = "中性，以平和的态度交流"

        user_prompt = self.llm_style_user_prompt_template.format(
            weather=weather,
            emotion=emotion.get("emotion", "平静"),
            vitality=vitality,
            personality_tendency=personality_tendency
        )

        try:
            provider_id = self.config.get("llm_provider", "")
            if not provider_id:
                default_provider = self._context.get_using_provider()
                if default_provider:
                    provider_id = default_provider.meta().id

            if not provider_id:
                logger.warning("[WeatherModule] 未找到可用的LLM提供商，使用默认风格")
                return self.generate_style_instruction(weather)

            response = await self._context.llm_generate(
                chat_provider_id=provider_id,
                prompt=user_prompt,
                system_prompt=self.llm_style_system_prompt
            )

            if response and response.completion_text:
                style = response.completion_text.strip()
                self._cache_style(weather, style)
                logger.info(f"[WeatherModule] LLM生成风格指令 for {weather}: {style[:50]}...")
                return style
            else:
                logger.warning("[WeatherModule] LLM未返回有效响应，使用默认风格")
                return self.generate_style_instruction(weather)

        except Exception as e:
            logger.error(f"[WeatherModule] 调用LLM生成风格指令时出错: {e}")
            return self.generate_style_instruction(weather)

    def update_weather(
        self, session_id: str, dt: datetime | None = None
    ) -> tuple[str, bool]:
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

        current_date = date.today()
        if state["last_change_date"] != current_date:
            state["changes_today"] = 0
            state["last_change_date"] = current_date
            state["consecutive_same"] = 0

        if state["changes_today"] >= self.max_changes_per_day:
            return state["current_weather"], False

        prob = random.uniform(self.prob_min, self.prob_max)

        if state["consecutive_same"] >= self.consecutive_same_threshold:
            prob *= 2

        if dt.hour in self.night_hours:
            prob *= self.night_probability_multiplier

        if random.random() > prob:
            state["consecutive_same"] += 1
            self._save_session_state(session_id, state)
            return state["current_weather"], False

        new_weather = self._select_new_weather(state["current_weather"], state, dt)

        if new_weather == state["current_weather"]:
            state["consecutive_same"] += 1
        else:
            old_weather = state["current_weather"]
            state["current_weather"] = new_weather
            state["changes_today"] += 1
            state["consecutive_same"] = 0

            if new_weather == "暴雨":
                state["last_heavy_rain_time"] = datetime.now()

            self._invalidate_style_cache(new_weather)
            logger.info(f"[WeatherModule] 天气自动变化：{old_weather} -> {new_weather}")

            import asyncio
            asyncio.create_task(self._generate_and_cache_style_on_change(new_weather))

        self._save_session_state(session_id, state)
        return new_weather, new_weather != state["current_weather"] or state["consecutive_same"] == 0

    def _select_new_weather(
        self, current: str, state: dict[str, Any], dt: datetime
    ) -> str:
        """根据当前天气选择新天气"""
        if state["last_heavy_rain_time"] is not None:
            time_since_heavy_rain = (
                datetime.now() - state["last_heavy_rain_time"]
            ).total_seconds() / 3600
            if time_since_heavy_rain < self.heavy_rain_cooldown_hours:
                return random.choice(self.heavy_rain_restricted_targets)

        if current in self.weather_chain:
            idx = self.weather_chain.index(current)
            candidates = []

            if idx > 0:
                candidates.append(self.weather_chain[idx - 1])
            if idx < len(self.weather_chain) - 1:
                candidates.append(self.weather_chain[idx + 1])

            if random.random() < self.special_weather_trigger_probability:
                candidates.extend(self.special_weathers)

            if candidates:
                return random.choice(candidates)

        if current in self.special_weathers:
            return random.choice(self.weather_chain)

        return current

    def get_emotion_params(self, weather: str) -> dict[str, Any]:
        """获取天气对应的情绪参数"""
        return self.emotion_map.get(weather, self.emotion_map.get("晴", {
            "vitality": 60, "tenderness": 0, "extraversion": 0,
            "introspection": 0, "emotion": "平静", "default_style_template": "你感到平静，说话平和。"
        }))

    def get_weather_coefficient(self, weather: str) -> float:
        """获取天气系数（用于困倦计算）"""
        return self.weather_coefficients.get(weather, 1.0)

    def generate_style_instruction(self, weather: str) -> str:
        """
        生成默认风格指令（基于配置）

        Args:
            weather: 天气名称

        Returns:
            风格指令字符串
        """
        if not self.enable_style:
            return ""

        emotion = self.get_emotion_params(weather)
        default_template = emotion.get("default_style_template", "你感到平静。")

        vitality = emotion.get("vitality", 60)
        extraversion = emotion.get("extraversion", 0)
        emotion_name = emotion.get("emotion", "平静")

        instructions = [default_template]

        if self.style_rules:
            vitality_rules = self.style_rules.get("vitality_thresholds", {})
            if vitality >= 70 and "high" in vitality_rules:
                instructions.append(vitality_rules["high"].get("template", ""))
            elif vitality >= 40 and "medium" in vitality_rules:
                instructions.append(vitality_rules["medium"].get("template", ""))
            elif vitality >= 20 and "low" in vitality_rules:
                instructions.append(vitality_rules["low"].get("template", ""))
            elif "very_low" in vitality_rules:
                instructions.append(vitality_rules["very_low"].get("template", ""))

            extraversion_rules = self.style_rules.get("extraversion_rules", {})
            if extraversion > 20 and "outgoing" in extraversion_rules:
                instructions.append(extraversion_rules["outgoing"].get("template", ""))
            elif extraversion < -20 and "introverted" in extraversion_rules:
                instructions.append(extraversion_rules["introverted"].get("template", ""))

            emotion_keywords = self.style_rules.get("emotion_keywords", {})
            if emotion_name in emotion_keywords:
                keywords = emotion_keywords[emotion_name]
                if isinstance(keywords, list):
                    instructions.append("".join(keywords))
                else:
                    instructions.append(str(keywords))

        return "\n".join(filter(None, instructions))

    async def get_style_instruction(self, weather: str) -> str:
        """
        获取风格指令（直接使用缓存或默认风格）

        Args:
            weather: 天气名称

        Returns:
            风格指令字符串
        """
        if self.enable_llm_style and self._context:
            cached_style = self._get_cached_style(weather)
            if cached_style:
                return cached_style

        return self.generate_style_instruction(weather)

    def generate_weather_prompt(self, session_id: str) -> str:
        """
        生成天气相关的提示词

        Args:
            session_id: 会话ID

        Returns:
            天气提示词字符串
        """
        weather = self.get_current_weather(session_id)
        templates = self.system_prompt_templates
        separator = templates.get("separator", "\n")

        prompt_parts = []

        # 天气描述
        weather_template = templates.get("weather_template", "当前天气：{weather}。")
        prompt_parts.append(weather_template.format(weather=weather))

        # 情绪描述
        if self.enable_emotion:
            emotion = self.get_emotion_params(weather)
            emotion_template = templates.get("emotion_template", "你感到{emotion}。")
            prompt_parts.append(emotion_template.format(emotion=emotion["emotion"]))

        return separator.join(prompt_parts)

    async def generate_weather_prompt_with_style(self, session_id: str) -> str:
        """
        生成包含LLM风格指令的天气提示词

        Args:
            session_id: 会话ID

        Returns:
            天气提示词字符串
        """
        weather = self.get_current_weather(session_id)
        templates = self.system_prompt_templates
        separator = templates.get("separator", "\n")

        prompt_parts = []

        # 天气描述
        weather_template = templates.get("weather_template", "当前天气：{weather}。")
        prompt_parts.append(weather_template.format(weather=weather))

        # 情绪描述
        if self.enable_emotion:
            emotion = self.get_emotion_params(weather)
            emotion_template = templates.get("emotion_template", "你感到{emotion}。")
            prompt_parts.append(emotion_template.format(emotion=emotion["emotion"]))

        # 风格指令
        if self.enable_style:
            style = await self.get_style_instruction(weather)
            if style:
                prompt_parts.append(style)

        return separator.join(prompt_parts)

    def get_session_weather_info(self, session_id: str) -> dict[str, Any]:
        """获取会话的天气信息"""
        weather = self.get_current_weather(session_id)
        state = self._get_session_state(session_id)

        return {
            "current_weather": weather,
            "emotion": self.get_emotion_params(weather),
            "changes_today": state["changes_today"],
            "weather_coefficient": self.get_weather_coefficient(weather),
        }
