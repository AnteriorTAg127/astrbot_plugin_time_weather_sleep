"""
配置管理模块

处理插件配置的加载、验证和访问。
"""

from typing import Dict, Any, List, Optional
from astrbot.api import logger


class ConfigManager:
    """配置管理器，统一管理插件配置"""

    def __init__(self, config: Dict[str, Any]):
        """
        初始化配置管理器

        Args:
            config: 从 AstrBot 加载的配置字典
        """
        self._config = config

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
    def personality_whitelist(self) -> List[str]:
        """人格白名单"""
        return self._config.get("whitelist_personalities", [])

    @property
    def personality_blacklist(self) -> List[str]:
        """人格黑名单"""
        return self._config.get("blacklist_personalities", [])

    def is_personality_allowed(self, personality_id: Optional[str]) -> bool:
        """
        检查人格是否允许使用插件

        Args:
            personality_id: 人格ID

        Returns:
            是否允许
        """
        if self.personality_filter_mode == "disabled":
            return True

        if not personality_id:
            # 如果没有人格ID，黑名单模式下允许，白名单模式下不允许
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
    def session_whitelist(self) -> List[str]:
        """会话白名单"""
        return self._config.get("whitelist_sessions", [])

    @property
    def session_blacklist(self) -> List[str]:
        """会话黑名单"""
        return self._config.get("blacklist_sessions", [])

    def is_session_allowed(self, session_id: str) -> bool:
        """
        检查会话是否允许使用插件

        Args:
            session_id: 会话ID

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

    # ==================== 模块配置 ====================

    def get_time_module_config(self) -> Dict[str, Any]:
        """获取时间模块配置"""
        return {
            "llm_provider": self._config.get("time_module_provider", ""),
            "time_rounding_minutes": self._config.get("time_rounding_minutes", 30),
            "enable_date_description": True,
            "enable_time_period_description": True,
        }

    def get_weather_module_config(self) -> Dict[str, Any]:
        """获取天气模块配置"""
        return {
            "llm_provider": self._config.get("weather_module_provider", ""),
            "initial_weather": self._config.get("initial_weather", "晴"),
            "max_changes_per_day": 4,
            "change_probability_min": 0.05,
            "change_probability_max": 0.15,
            "enable_emotion_mapping": True,
            "enable_style_instruction": True,
        }

    def get_sleep_module_config(self) -> Dict[str, Any]:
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

    def get_tiredness_factors(self) -> Dict[str, Any]:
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

    def get_time_module_provider(self) -> str:
        """获取时间模块 LLM 提供商"""
        return self._config.get("time_module_provider", "")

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

    def get_raw_config(self) -> Dict[str, Any]:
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
