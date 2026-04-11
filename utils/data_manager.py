"""
数据管理模块

处理插件数据的持久化存储，存储于 AstrBot data 目录下。
"""

import json
import os
from typing import Dict, Any, Optional
from datetime import datetime
from astrbot.api import logger


class DataManager:
    """数据管理器，统一管理插件数据的持久化存储"""

    DATA_FILE = "time_weather_sleep_data.json"

    def __init__(self, data_dir: str):
        """
        初始化数据管理器

        Args:
            data_dir: AstrBot data 目录路径
        """
        self.data_dir = data_dir
        self.data_file = os.path.join(data_dir, self.DATA_FILE)
        self._data: Dict[str, Any] = {}
        self._load_data()

    def _load_data(self):
        """从文件加载数据"""
        try:
            if os.path.exists(self.data_file):
                with open(self.data_file, "r", encoding="utf-8") as f:
                    self._data = json.load(f)
                logger.info(f"已从 {self.data_file} 加载数据")
            else:
                self._data = {}
                logger.info("数据文件不存在，创建新数据")
        except Exception as e:
            logger.error(f"加载数据时出错: {e}")
            self._data = {}

    def _save_data(self):
        """保存数据到文件"""
        try:
            with open(self.data_file, "w", encoding="utf-8") as f:
                json.dump(self._data, f, ensure_ascii=False, indent=2)
        except Exception as e:
            logger.error(f"保存数据时出错: {e}")

    def get_session_data(self, session_id: str) -> Dict[str, Any]:
        """
        获取会话数据

        Args:
            session_id: 会话ID

        Returns:
            会话数据字典
        """
        return self._data.get("sessions", {}).get(session_id, {})

    def set_session_data(self, session_id: str, data: Dict[str, Any]):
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
        self._data = {}
        self._save_data()
