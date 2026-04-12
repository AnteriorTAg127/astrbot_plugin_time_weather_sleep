"""
数据管理模块

处理插件数据的持久化存储，存储于 AstrBot data/plugin_data/{plugin_name}/ 目录下。
这是插件自己的数据管理实现。
"""

import json
import os
from datetime import datetime
from typing import Any

from astrbot.api import logger


class DataManager:
    """
    数据管理器，统一管理插件数据的持久化存储

    数据存储路径: AstrBot/data/plugin_data/astrbot_plugin_time_weather_sleep/
    """

    DATA_FILE = "time_weather_sleep_data.json"

    def __init__(self, data_dir: str):
        """
        初始化数据管理器

        Args:
            data_dir: 插件数据目录路径 (AstrBot/data/plugin_data/{plugin_name}/)
        """
        self.data_dir = data_dir
        self.data_file = os.path.join(data_dir, self.DATA_FILE)
        self._data: dict[str, Any] = {}
        self._ensure_data_dir()
        self._load_data()

    def _ensure_data_dir(self):
        """确保数据目录存在"""
        try:
            if not os.path.exists(self.data_dir):
                os.makedirs(self.data_dir, exist_ok=True)
                logger.info(f"创建数据目录: {self.data_dir}")
        except Exception as e:
            logger.error(f"创建数据目录时出错: {e}")

    def _load_data(self):
        """从文件加载数据"""
        try:
            if os.path.exists(self.data_file):
                with open(self.data_file, encoding="utf-8") as f:
                    self._data = json.load(f)
                logger.info(f"已从 {self.data_file} 加载数据")
            else:
                self._data = {
                    "sessions": {},
                    "metadata": {"created_at": datetime.now().isoformat()},
                }
                logger.info("数据文件不存在，创建新数据")
                self._save_data()
        except json.JSONDecodeError as e:
            logger.error(f"解析数据文件时出错: {e}，将创建新数据")
            self._data = {
                "sessions": {},
                "metadata": {"created_at": datetime.now().isoformat()},
            }
            self._save_data()
        except Exception as e:
            logger.error(f"加载数据时出错: {e}")
            self._data = {
                "sessions": {},
                "metadata": {"created_at": datetime.now().isoformat()},
            }

    def _save_data(self):
        """保存数据到文件"""
        try:
            # 更新最后修改时间
            if "metadata" not in self._data:
                self._data["metadata"] = {}
            self._data["metadata"]["updated_at"] = datetime.now().isoformat()

            with open(self.data_file, "w", encoding="utf-8") as f:
                json.dump(self._data, f, ensure_ascii=False, indent=2)
        except Exception as e:
            logger.error(f"保存数据时出错: {e}")

    def get_session_data(self, session_id: str) -> dict[str, Any]:
        """
        获取会话数据

        Args:
            session_id: 会话ID

        Returns:
            会话数据字典
        """
        return self._data.get("sessions", {}).get(session_id, {})

    def set_session_data(self, session_id: str, data: dict[str, Any]):
        """
        设置会话数据

        Args:
            session_id: 会话ID
            data: 数据字典
        """
        if "sessions" not in self._data:
            self._data["sessions"] = {}
        self._data["sessions"][session_id] = data
        self._save_data()

    def update_session_data(self, session_id: str, key: str, value: Any):
        """
        更新会话数据的某个字段

        Args:
            session_id: 会话ID
            key: 字段名
            value: 字段值
        """
        if "sessions" not in self._data:
            self._data["sessions"] = {}
        if session_id not in self._data["sessions"]:
            self._data["sessions"][session_id] = {}
        self._data["sessions"][session_id][key] = value
        self._save_data()

    def get_all_session_ids(self) -> list:
        """
        获取所有会话ID

        Returns:
            会话ID列表
        """
        return list(self._data.get("sessions", {}).keys())

    def clear_session_data(self, session_id: str):
        """
        清除会话数据

        Args:
            session_id: 会话ID
        """
        if "sessions" in self._data and session_id in self._data["sessions"]:
            del self._data["sessions"][session_id]
            self._save_data()

    def clear_all_data(self):
        """清除所有数据"""
        self._data = {
            "sessions": {},
            "metadata": {"created_at": datetime.now().isoformat()},
        }
        self._save_data()

    def get_plugin_data(self, key: str, default: Any = None) -> Any:
        """
        获取插件级别的数据

        Args:
            key: 数据键
            default: 默认值

        Returns:
            数据值
        """
        return self._data.get(key, default)

    def set_plugin_data(self, key: str, value: Any):
        """
        设置插件级别的数据

        Args:
            key: 数据键
            value: 数据值
        """
        self._data[key] = value
        self._save_data()

    def get_data_file_path(self) -> str:
        """
        获取数据文件路径

        Returns:
            数据文件的完整路径
        """
        return self.data_file

    def get_data_dir(self) -> str:
        """
        获取数据目录路径

        Returns:
            数据目录的完整路径
        """
        return self.data_dir
