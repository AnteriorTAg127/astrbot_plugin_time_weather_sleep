"""
数据管理模块

处理插件数据的持久化存储，存储于 AstrBot data/plugin_data/{plugin_name}/ 目录下。
这是插件自己的数据管理实现。
"""

import asyncio
import json
import os
import shutil
import tempfile
from datetime import UTC, datetime
from enum import Enum
from typing import Any

from astrbot.api import logger

from .rate_limiter import Debouncer


def _json_default(value: Any) -> Any:
    """Serialize datetime and Enum values that appear in persisted plugin state.

    Args:
        value: Object encountered by ``json.dump`` that is not JSON-native.

    Returns:
        A JSON-native representation.

    Raises:
        TypeError: The object has no supported serialization.
    """
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, Enum):
        return value.value
    raise TypeError(f"Object of type {type(value).__name__} is not JSON serializable")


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
        self._load_failed = False
        self._ensure_data_dir()
        self._cleanup_temp_files()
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

    def _new_data(self) -> dict[str, Any]:
        """Build an empty data structure with creation metadata."""
        return {
            "sessions": {},
            "metadata": {"created_at": datetime.now().isoformat()},
        }

    def _cleanup_temp_files(self) -> None:
        """Remove leftover atomic-write temp files from an earlier crash."""
        prefix = f".{self.DATA_FILE}."
        try:
            for name in os.listdir(self.data_dir):
                if name.startswith(prefix) and name.endswith(".tmp"):
                    try:
                        os.unlink(os.path.join(self.data_dir, name))
                    except OSError as e:
                        logger.warning(f"清理临时文件 {name} 失败: {e}")
        except OSError as e:
            logger.error(f"扫描临时文件失败: {e}")

    def _backup_corrupt_file(self) -> str | None:
        """Move a corrupt data file aside so its bytes remain recoverable.

        Returns:
            Path of the backup, or None when no backup could be created.
        """
        stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
        backup_path = f"{self.data_file}.corrupt.{stamp}"
        try:
            os.replace(self.data_file, backup_path)
            return backup_path
        except OSError as e:
            logger.error(f"备份损坏的数据文件失败: {e}")
            try:
                shutil.copy2(self.data_file, backup_path)
                return backup_path
            except OSError as copy_err:
                logger.error(f"复制损坏的数据文件也失败: {copy_err}")
                return None

    def _load_data(self):
        """从文件加载数据"""
        try:
            if os.path.exists(self.data_file):
                with open(self.data_file, encoding="utf-8") as f:
                    loaded = json.load(f)
                if not isinstance(loaded, dict):
                    raise ValueError("数据文件根节点不是对象")
                self._data = loaded
                logger.info(f"已从 {self.data_file} 加载数据")
            else:
                self._data = self._new_data()
                logger.info("数据文件不存在，创建新数据")
                self._save_data_sync()
        except (json.JSONDecodeError, ValueError) as e:
            backup_path = self._backup_corrupt_file()
            self._load_failed = backup_path is None
            logger.error(
                f"解析数据文件时出错: {e}，已备份到 {backup_path}，将创建新数据"
            )
            self._data = self._new_data()
        except OSError as e:
            # Unreadable original data must never be replaced by an empty
            # snapshot on the next save.
            self._load_failed = True
            logger.error(f"加载数据时出错: {e}，已禁止覆盖原文件")
            self._data = self._new_data()
        except Exception as e:
            self._load_failed = True
            logger.error(f"加载数据时发生未知错误: {e}，已禁止覆盖原文件")
            self._data = self._new_data()

    def _save_data_sync(self):
        """同步保存数据到文件（内部使用）"""
        try:
            # 更新最后修改时间
            if not isinstance(self._data, dict):
                raise TypeError("数据根节点不是对象")
            if "metadata" not in self._data:
                self._data["metadata"] = {}
            self._data["metadata"]["updated_at"] = datetime.now().isoformat()

            payload = json.dumps(
                self._data,
                ensure_ascii=False,
                indent=2,
                default=_json_default,
            )
            # Back up and unlink the unreadable original before a new write;
            # otherwise os.replace could still succeed on an unreadable file.
            if self._load_failed:
                backup_path = self._backup_corrupt_file()
                if not backup_path:
                    logger.error("无法移除不可读的原始数据文件，拒绝写入以避免数据丢失")
                    return
                self._load_failed = False
                logger.warning(f"已备份不可读的原始数据文件到 {backup_path}")
            # Write to a temporary file in the same directory and replace
            # atomically so serialization or I/O errors never truncate the
            # existing data file.
            fd, tmp_path = tempfile.mkstemp(
                prefix=f".{self.DATA_FILE}.", suffix=".tmp", dir=self.data_dir
            )
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as f:
                    f.write(payload)
                    f.flush()
                    os.fsync(f.fileno())
                os.replace(tmp_path, self.data_file)
                self._load_failed = False
            except BaseException:
                try:
                    os.unlink(tmp_path)
                except OSError:
                    pass
                raise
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

            async def _debounced_save() -> None:
                self._save_data_sync()

            await self._save_debouncer.call(_debounced_save)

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
        while self._pending_tasks:
            pending = list(self._pending_tasks)
            await asyncio.gather(*pending, return_exceptions=True)
        await self._save_debouncer.flush()
        if self._pending_save:
            self._save_data_sync()
        self._pending_save = False

    def cleanup_temp_files(self) -> None:
        """Public entry point to remove leftover atomic-write temp files."""
        self._cleanup_temp_files()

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
        self._data = self._new_data()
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
