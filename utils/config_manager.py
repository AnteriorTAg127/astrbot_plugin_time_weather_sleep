"""
配置管理模块

处理插件配置的加载、验证和访问。
"""

import json
import os
from typing import Any

from astrbot.api import logger
from astrbot.core.utils.astrbot_path import get_astrbot_data_path


class ConfigManager:
    """配置管理器，统一管理插件配置"""

    def __init__(self, config: dict[str, Any]):
        """
        初始化配置管理器

        Args:
            config: 从 AstrBot 加载的配置字典
        """
        self._config = config
        self._load_config_from_file()

    def _load_config_from_file(self):
        """从配置文件加载缺失的配置项"""
        try:
            config_path = os.path.join(
                get_astrbot_data_path(),
                "config",
                "astrbot_plugin_time_weather_sleep_config.json",
            )
            if os.path.exists(config_path):
                with open(config_path, encoding="utf-8-sig") as f:
                    file_config = json.load(f)

                for key, value in file_config.items():
                    self._config[key] = value
                    logger.debug(f"从配置文件加载配置项: {key} = {value}")

                # 调试：记录 time_config 加载情况
                if "time_config" in file_config:
                    logger.info("[ConfigLoad] 从文件加载 time_config 成功")

                # 调试：记录 weather_config 加载情况
                if "weather_config" in file_config:
                    logger.info("[ConfigLoad] 从文件加载 weather_config 成功")
        except Exception as e:
            logger.warning(f"从配置文件加载配置时出错: {e}")

    # ==================== 全局设置 ====================

    @property
    def enable_plugin(self) -> bool:
        """插件总开关"""
        return self._config.get("enable_plugin", True)

    @property
    def debug_mode(self) -> bool:
        """调试模式"""
        return self._config.get("debug_mode", False)

    # ==================== 模块开关 ====================

    @property
    def enable_time_module(self) -> bool:
        """时间模块开关"""
        return self._config.get("enable_time_module", True)

    @property
    def enable_weather_module(self) -> bool:
        """天气模块开关"""
        return self._config.get("enable_weather_module", True)

    @property
    def enable_sleep_module(self) -> bool:
        """睡眠模块开关"""
        return self._config.get("enable_sleep_module", True)

    # ==================== 人格过滤 ====================

    @property
    def personality_filter_mode(self) -> str:
        """人格过滤模式"""
        return self._config.get("personality_filter_mode", "disabled")

    @property
    def personality_whitelist(self) -> list[str]:
        """人格白名单"""
        return self._config.get("whitelist_personalities", [])

    @property
    def personality_blacklist(self) -> list[str]:
        """人格黑名单"""
        return self._config.get("blacklist_personalities", [])

    def is_personality_allowed(self, personality_id: str | None) -> bool:
        """
        检查人格是否允许使用插件

        Args:
            personality_id: 人格 ID

        Returns:
            是否允许
        """
        if self.personality_filter_mode == "disabled":
            return True

        if not personality_id:
            # 如果没有人格 ID，黑名单模式下允许，白名单模式下不允许
            return self.personality_filter_mode == "blacklist"

        if self.personality_filter_mode == "whitelist":
            return personality_id in self.personality_whitelist

        if self.personality_filter_mode == "blacklist":
            return personality_id not in self.personality_blacklist

        return True

    # ==================== 会话过滤 ====================

    @property
    def session_filter_mode(self) -> str:
        """会话过滤模式"""
        return self._config.get("session_filter_mode", "disabled")

    @property
    def session_whitelist(self) -> list[str]:
        """会话白名单"""
        return self._config.get("whitelist_sessions", [])

    @property
    def session_blacklist(self) -> list[str]:
        """会话黑名单"""
        return self._config.get("blacklist_sessions", [])

    def is_session_allowed(self, session_id: str) -> bool:
        """
        检查会话是否允许使用插件

        Args:
            session_id: 会话 ID

        Returns:
            是否允许
        """
        if self.session_filter_mode == "disabled":
            return True

        if self.session_filter_mode == "whitelist":
            return session_id in self.session_whitelist

        if self.session_filter_mode == "blacklist":
            return session_id not in self.session_blacklist

        return True

    # ==================== 辅助方法 ====================

    def _parse_json_config(self, key: str, default: dict[str, Any]) -> dict[str, Any]:
        """
        解析 JSON 字符串配置项

        Args:
            key: 配置键
            default: 默认值

        Returns:
            解析后的字典
        """
        value = self._config.get(key)

        if not value:
            return default

        # 如果已经是字典，直接返回
        if isinstance(value, dict):
            return {**default, **value}

        # 如果是字符串，尝试解析 JSON
        if isinstance(value, str):
            try:
                parsed = json.loads(value)
                if isinstance(parsed, dict):
                    return {**default, **parsed}
                return default
            except json.JSONDecodeError as e:
                logger.warning(f"配置项 {key} 的 JSON 格式无效：{e}，使用默认值")
                return default

        return default

    # ==================== 模块配置 ====================

    def get_time_module_config(self) -> dict[str, Any]:
        """
        获取时间模块配置

        Returns:
            时间模块配置字典，包含时间段划分和模板配置
        """
        # 获取默认时间段配置
        default_periods = {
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

        # 获取默认模板配置
        default_templates = {
            "date_template": "今天是{date}，{weekday}。",
            "time_template": "现在是{period}，大约{time}。",
            "full_template": "{date_desc}{time_desc}",
        }

        # 从 time_config 中读取配置（支持 JSON 字符串）
        time_config = self._parse_json_config("time_config", {})

        # 从 time_config 中提取 time_periods 和 time_templates
        user_periods = time_config.get("time_periods", {})
        user_templates = time_config.get("time_templates", {})

        # 合并配置（用户配置覆盖默认配置）
        time_periods = {**default_periods, **user_periods}
        time_templates = {**default_templates, **user_templates}

        # 调试：记录实际使用的模板
        logger.info(f"[TimeConfig] 使用的 time_template: {time_templates.get('time_template', '默认')}")

        return {
            "time_rounding_minutes": self._config.get("time_rounding_minutes", 30),
            "enable_date_in_prompt": self._config.get("enable_date_in_prompt", True),
            "enable_time_in_prompt": self._config.get("enable_time_in_prompt", True),
            "time_periods": time_periods,
            "time_templates": time_templates,
        }

    def get_weather_module_config(self) -> dict[str, Any]:
        """获取天气模块配置"""
        from ..modules.weather_module import WeatherModule

        # 默认配置
        default_chain = {"main_chain": WeatherModule.DEFAULT_WEATHER_CHAIN, "special_weathers": WeatherModule.SPECIAL_WEATHERS}
        default_rules = {
            "max_changes_per_day": 4,
            "change_probability_min": 0.05,
            "change_probability_max": 0.15,
            "consecutive_same_threshold": 3,
            "night_probability_multiplier": 0.5,
            "night_hours": [0, 1, 2, 3, 4],
            "heavy_rain_cooldown_hours": 2,
            "special_weather_trigger_probability": 0.05,
            "heavy_rain_restricted_targets": ["阴", "小雨"],
        }
        default_templates = {
            "weather_template": "当前天气：{weather}。",
            "emotion_template": "你感到{emotion}。",
            "separator": "\n",
        }
        default_llm_style = {
            "system_prompt": "你是一位语言风格设计专家。根据天气和情绪参数，设计独特的说话风格指令。指令应当具体、可执行，且能明显区分不同情绪状态。避免使用套话，注重语言特征的独特性。",
            "user_prompt_template": "请根据以下参数设计说话风格（30-60字）：\n\n【天气】{weather}\n【情绪】{emotion}\n【活力值】{vitality}/100\n【性格倾向】{personality_tendency}\n\n【设计要求】\n1. 语气：根据活力值调整（高活力=轻快/活泼，低活力=慵懒/沉重）\n2. 句式：根据情绪选择（愉悦=感叹句/短句，忧郁=长句/省略号，焦躁=破碎句/反问）\n3. 用词：体现情绪特征（宁静=柔和词汇，紧张=尖锐词汇，伤感=诗意词汇）\n4. 节奏：根据活力值调整语速（高活力=快速连贯，低活力=缓慢停顿）\n5. 绝对禁止：使用'我记得''我总觉得'等固定表达\n6. 必须：使用具体的语言特征描述，而非抽象概念\n\n直接输出风格指令，不要解释。",
        }

        # 解析各个独立配置项
        weather_chain = self._parse_json_config("weather_chain_config", default_chain)
        weather_rules = self._parse_json_config("weather_rules_config", default_rules)
        emotion_mapping = self._parse_json_config("emotion_mapping_config", WeatherModule.DEFAULT_EMOTION_MAP)
        weather_coefficients = self._parse_json_config("weather_coefficients_config", WeatherModule.DEFAULT_WEATHER_COEFFICIENTS)
        system_prompt_templates = self._parse_json_config("weather_prompt_templates", default_templates)
        llm_style_config = self._parse_json_config("llm_style_config", default_llm_style)

        main_chain = weather_chain.get("main_chain", WeatherModule.DEFAULT_WEATHER_CHAIN)
        special_weathers = weather_chain.get("special_weathers", WeatherModule.SPECIAL_WEATHERS)

        # 调试：记录实际使用的配置
        logger.info(f"[WeatherConfig] 使用 emotion_mapping 键: {list(emotion_mapping.keys())}")
        logger.info(f"[WeatherConfig] 使用 weather_chain: {main_chain}")

        return {
            "llm_provider": self._config.get("weather_module_provider", ""),
            "initial_weather": self._config.get("initial_weather", "晴"),
            "max_changes_per_day": weather_rules.get("max_changes_per_day", 4),
            "change_probability_min": weather_rules.get("change_probability_min", 0.05),
            "change_probability_max": weather_rules.get("change_probability_max", 0.15),
            "consecutive_same_threshold": weather_rules.get("consecutive_same_threshold", 3),
            "night_probability_multiplier": weather_rules.get("night_probability_multiplier", 0.5),
            "night_hours": weather_rules.get("night_hours", [0, 1, 2, 3, 4]),
            "heavy_rain_cooldown_hours": weather_rules.get("heavy_rain_cooldown_hours", 2),
            "special_weather_trigger_probability": weather_rules.get("special_weather_trigger_probability", 0.05),
            "heavy_rain_restricted_targets": weather_rules.get("heavy_rain_restricted_targets", ["阴", "小雨"]),
            "enable_emotion_mapping": True,
            "enable_style_instruction": True,
            "weather_chain": main_chain,
            "special_weathers": special_weathers,
            "emotion_mapping": emotion_mapping,
            "weather_coefficients": weather_coefficients,
            "system_prompt_templates": system_prompt_templates,
            "enable_llm_style": self._config.get("weather_enable_llm_style", True),
            "llm_style_cache_ttl_hours": self._config.get("weather_llm_style_cache_ttl", 24),
            "llm_style_system_prompt": llm_style_config.get("system_prompt", ""),
            "llm_style_user_prompt_template": llm_style_config.get("user_prompt_template", ""),
            "style_instruction_rules": {},
        }

    def get_sleep_module_config(self) -> dict[str, Any]:
        """获取睡眠模块配置"""
        return {
            "llm_provider": self._config.get("sleep_module_provider", ""),
            "initial_tiredness": self._config.get("initial_tiredness", 20),
            "sleep_threshold": self._config.get("sleep_threshold", 80),
            "force_sleep_threshold": 120,
            "insomnia_probability": 0.1,
            "insomnia_probability_high": 0.02,
            "enable_dream_generation": True,
            "max_dreams_per_night": 7,
        }

    def get_tiredness_factors(self) -> dict[str, Any]:
        """获取困倦因子配置"""
        return {
            "time_factors": {
                "20:00-23:59": 3,
                "00:00-02:59": 2,
                "03:00-05:59": 1,
                "06:00-11:59": -2,
                "13:00-15:59": 1,
                "16:00-19:59": -1,
            },
            "reply_increment": 0.5,
            "vitality_factor_divisor": 200,
        }

    # ==================== LLM 提供商配置 ====================

    def get_weather_module_provider(self) -> str:
        """获取天气模块 LLM 提供商"""
        return self._config.get("weather_module_provider", "")

    def get_sleep_module_provider(self) -> str:
        """获取睡眠模块 LLM 提供商"""
        return self._config.get("sleep_module_provider", "")

    # ==================== 管理员命令配置 ====================

    @property
    def enable_admin_commands(self) -> bool:
        """是否启用管理员命令"""
        return self._config.get("enable_admin_commands", True)

    # ==================== 完整配置访问 ====================

    def get_raw_config(self) -> dict[str, Any]:
        """获取原始配置字典"""
        return self._config

    def get_config_value(self, key: str, default: Any = None) -> Any:
        """
        获取配置值

        Args:
            key: 配置键
            default: 默认值

        Returns:
            配置值
        """
        return self._config.get(key, default)
