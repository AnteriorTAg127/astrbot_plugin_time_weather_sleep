"""
数据管理模块

处理插件数据的持久化存储，存储于 AstrBot data/plugin_data/{plugin_name}/ 目录下。
这是插件自己的数据管理实现。
"""

import asyncio
import json
import os
from datetime import datetime
from typing import Any

from astrbot.api import logger

from .rate_limiter import Debouncer


class DataManager:
    """
    数据管理器，统一管理插件数据的持久化存储

    数据存储路径: AstrBot/data/plugin_data/astrbot_plugin_time_weather_sleep/
    """

    DATA_FILE = "time_weather_sleep_data.json"
    SAVE_DELAY = 5.0  # 节流延迟时间（秒）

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

        # 初始化节流器，用于延迟保存
        self._save_debouncer = Debouncer(delay=self.SAVE_DELAY)
        self._pending_save = False

        # 跟踪未完成的异步保存任务
        self._pending_tasks: set[asyncio.Task] = set()

    def _ensure_data_dir(self):
        """确保数据目录存在"""
        try:
            if not os.path.exists(self.data_dir):
                os.makedirs(self.data_dir, exist_ok=True)
                logger.info(f"创建数据目录: {self.data_dir}")
        except OSError as e:
            logger.error(f"创建数据目录时出错: {e}")
        except Exception as e:
            logger.error(f"创建数据目录时发生未知错误: {e}")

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
                self._save_data_sync()
        except json.JSONDecodeError as e:
            logger.error(f"解析数据文件时出错: {e}，将创建新数据")
            self._data = {
                "sessions": {},
                "metadata": {"created_at": datetime.now().isoformat()},
            }
            self._save_data_sync()
        except OSError as e:
            logger.error(f"加载数据时出错: {e}")
            self._data = {
                "sessions": {},
                "metadata": {"created_at": datetime.now().isoformat()},
            }
        except Exception as e:
            logger.error(f"加载数据时发生未知错误: {e}")
            self._data = {
                "sessions": {},
                "metadata": {"created_at": datetime.now().isoformat()},
            }

    def _save_data_sync(self):
        """同步保存数据到文件（内部使用）"""
        try:
            # 更新最后修改时间
            if "metadata" not in self._data:
                self._data["metadata"] = {}
            self._data["metadata"]["updated_at"] = datetime.now().isoformat()

            with open(self.data_file, "w", encoding="utf-8") as f:
                json.dump(self._data, f, ensure_ascii=False, indent=2)
            self._pending_save = False
            logger.debug(f"数据已保存到 {self.data_file}")
        except OSError as e:
            logger.error(f"保存数据时出错: {e}")
        except Exception as e:
            logger.error(f"保存数据时发生未知错误: {e}")

    def _create_tracked_task(self, coro) -> asyncio.Task:
        """创建并跟踪一个异步任务，任务完成后自动移除"""
        task = asyncio.create_task(coro)
        self._pending_tasks.add(task)

        def _on_done(t):
            try:
                exc = t.exception()
                if exc:
                    logger.error(f"跟踪的异步任务发生未处理异常: {exc}")
            except (asyncio.CancelledError, asyncio.InvalidStateError):
                pass
            except Exception:
                pass
            finally:
                try:
                    self._pending_tasks.discard(t)
                except Exception:
                    pass

        task.add_done_callback(_on_done)
        return task

    async def save_data(self, immediate: bool = False):
        """
        保存数据到文件

        Args:
            immediate: 是否立即保存，否则使用节流机制延迟保存
        """
        if immediate:
            self._save_data_sync()
        else:
            self._pending_save = True
            await self._save_debouncer.call(self._save_data_sync)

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
        # 使用节流保存
        self._create_tracked_task(self.save_data(immediate=False))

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
        # 使用节流保存
        self._create_tracked_task(self.save_data(immediate=False))

    async def flush(self):
        """立即刷新所有待保存的数据"""
        # 等待所有未完成的异步保存任务
        if self._pending_tasks:
            pending = list(self._pending_tasks)
            await asyncio.gather(*pending, return_exceptions=True)
        await self._save_debouncer.flush()
        if self._pending_save:
            self._save_data_sync()

    def get_all_session_ids(self) -> list[str]:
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
            # 使用节流保存
            self._create_tracked_task(self.save_data(immediate=False))

    def clear_all_data(self):
        """清除所有数据"""
        self._data = {
            "sessions": {},
            "metadata": {"created_at": datetime.now().isoformat()},
        }
        self._save_data_sync()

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
        # 使用节流保存
        self._create_tracked_task(self.save_data(immediate=False))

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
