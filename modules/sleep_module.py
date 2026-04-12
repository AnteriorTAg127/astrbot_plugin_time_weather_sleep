"""
睡眠困倦模块

提供困倦指数管理、睡眠状态机和梦境生成功能。
"""

import random
from datetime import datetime, timedelta
from enum import Enum
from typing import Any

from astrbot.api import logger


class SleepState(Enum):
    """睡眠状态枚举"""

    AWAKE = "awake"  # 清醒
    TRYING_SLEEP = "trying_sleep"  # 尝试入睡
    INSOMNIA = "insomnia"  # 失眠
    SLEEPING = "sleeping"  # 睡眠中
    NAPPING = "napping"  # 午睡中
    WAKING = "waking"  # 醒来中


class SleepStage(Enum):
    """睡眠阶段枚举"""

    N1 = "N1"  # 浅睡期
    N2 = "N2"  # 浅睡中期
    N3 = "N3"  # 深睡期
    REM = "REM"  # 快速眼动期


class SleepModule:
    """睡眠困倦模块，处理困倦指数和睡眠状态"""

    # 睡眠阶段敏感度（用于计算吵醒概率）
    STAGE_SENSITIVITY = {
        SleepStage.N1: 1.2,
        SleepStage.N2: 0.8,
        SleepStage.N3: 0.1,
        SleepStage.REM: 0.8,
    }

    # 睡眠阶段做梦概率
    STAGE_DREAM_PROB = {
        SleepStage.N1: 0.1,
        SleepStage.N2: 0.1,
        SleepStage.N3: 0.0,
        SleepStage.REM: 0.9,
    }

    def __init__(self, config: dict[str, Any], data_manager=None):
        """
        初始化睡眠困倦模块

        Args:
            config: 模块配置字典
            data_manager: 数据管理器实例
        """
        self.config = config
        self.data_manager = data_manager
        self.initial_tiredness = config.get("initial_tiredness", 20)
        self.sleep_threshold = config.get("sleep_threshold", 80)
        self.force_sleep_threshold = config.get("force_sleep_threshold", 120)
        self.insomnia_prob = config.get("insomnia_probability", 0.1)
        self.insomnia_prob_high = config.get("insomnia_probability_high", 0.02)

        # 睡眠窗口配置
        self.night_window = config.get(
            "night_sleep_window", {"start": "22:00", "end": "06:00"}
        )
        self.nap_window = config.get("nap_window", {"start": "13:00", "end": "15:00"})
        self.nap_duration = config.get("nap_duration_minutes", 30)
        self.max_night_sleep = config.get("max_night_sleep_hours", 9)
        self.min_night_sleep = config.get("min_night_sleep_hours", 3)

        # 唤醒配置
        self.base_wake_prob = config.get("base_wake_probability", 0.15)
        self.morning_wake_start = config.get("morning_wake_start", "06:30")

        # 梦境配置
        self.enable_dream = config.get("enable_dream_generation", True)
        self.max_dreams = config.get("max_dreams_per_night", 7)
        self.dream_prompt = config.get("dream_prompt", "")
        self.wake_summary_prompt = config.get("wake_summary_prompt", "")

        # 困倦因子配置
        self.tiredness_factors = config.get("tiredness_factors", {})

        # 会话状态存储（从文件加载）
        self._session_states: dict[str, dict[str, Any]] = {}
        self._load_all_sessions()

    def _load_all_sessions(self):
        """从数据管理器加载所有会话状态"""
        if not self.data_manager:
            return
        try:
            for session_id in self.data_manager.get_all_session_ids():
                data = self.data_manager.get_session_data(session_id)
                sleep_data = data.get("sleep_state_data", {})
                if sleep_data and "tiredness" in sleep_data:
                    # 恢复睡眠状态
                    self._session_states[session_id] = {
                        "tiredness": sleep_data.get(
                            "tiredness", self.initial_tiredness
                        ),
                        "sleep_state": SleepState(
                            sleep_data.get("sleep_state", "awake")
                        ),
                        "sleep_start_time": None,  # 不恢复时间相关状态（运行时状态）
                        "planned_wake_time": None,
                        "sleep_quality": sleep_data.get("sleep_quality", 1.0),
                        "message_queue": [],
                        "dreams": [],
                        "sleep_stage_timeline": [],
                        "consecutive_messages": 0,
                        "wake_up_grumpy": False,
                        "last_wake_time": None,
                    }
                    logger.debug(f"[SleepModule] 已加载会话 {session_id} 的状态")
        except Exception as e:
            logger.error(f"[SleepModule] 加载会话状态时出错: {e}")

    def _save_session_state_to_file(self, session_id: str):
        """保存会话状态到数据管理器"""
        if not self.data_manager:
            return
        try:
            state = self._session_states.get(session_id, {})
            # 只保存需要持久化的数据
            sleep_data = {
                "tiredness": state.get("tiredness", self.initial_tiredness),
                "sleep_state": state.get("sleep_state", SleepState.AWAKE).value,
                "sleep_quality": state.get("sleep_quality", 1.0),
            }
            self.data_manager.update_session_data(
                session_id, "sleep_state_data", sleep_data
            )
            logger.debug(f"[SleepModule] 已保存会话 {session_id} 的状态")
        except Exception as e:
            logger.error(f"[SleepModule] 保存会话状态时出错: {e}")

    def _get_session_state(self, session_id: str) -> dict[str, Any]:
        """
        获取会话的睡眠状态

        Args:
            session_id: 会话ID

        Returns:
            会话睡眠状态字典
        """
        if session_id not in self._session_states:
            # 尝试从数据管理器加载
            loaded = self._load_session_from_file(session_id)
            if not loaded:
                # 创建新状态
                self._session_states[session_id] = {
                    "tiredness": self.initial_tiredness,
                    "sleep_state": SleepState.AWAKE,
                    "sleep_start_time": None,
                    "planned_wake_time": None,
                    "sleep_quality": 1.0,
                    "message_queue": [],
                    "dreams": [],
                    "sleep_stage_timeline": [],
                    "consecutive_messages": 0,
                    "wake_up_grumpy": False,
                    "last_wake_time": None,
                }
                logger.debug(f"[SleepModule] 创建新会话状态: {session_id}")
        return self._session_states[session_id]

    def _load_session_from_file(self, session_id: str) -> bool:
        """从文件加载单个会话状态"""
        if not self.data_manager:
            return False
        try:
            data = self.data_manager.get_session_data(session_id)
            sleep_data = data.get("sleep_state_data", {})
            if "tiredness" in sleep_data:
                self._session_states[session_id] = {
                    "tiredness": sleep_data.get("tiredness", self.initial_tiredness),
                    "sleep_state": SleepState(sleep_data.get("sleep_state", "awake")),
                    "sleep_start_time": None,
                    "planned_wake_time": None,
                    "sleep_quality": sleep_data.get("sleep_quality", 1.0),
                    "message_queue": [],
                    "dreams": [],
                    "sleep_stage_timeline": [],
                    "consecutive_messages": 0,
                    "wake_up_grumpy": False,
                    "last_wake_time": None,
                }
                logger.debug(
                    f"[SleepModule] 从文件加载会话 {session_id}: 困倦={sleep_data.get('tiredness')}"
                )
                return True
        except Exception as e:
            logger.error(f"[SleepModule] 加载会话 {session_id} 时出错: {e}")
        return False

    def _save_session_state(self, session_id: str, state: dict[str, Any]):
        """
        保存会话的睡眠状态

        Args:
            session_id: 会话ID
            state: 状态字典
        """
        self._session_states[session_id] = state
        # 同时保存到文件
        self._save_session_state_to_file(session_id)

    def _parse_time(self, time_str: str) -> tuple[int, int]:
        """解析时间字符串"""
        parts = time_str.split(":")
        return int(parts[0]), int(parts[1])

    def _is_in_sleep_window(self, dt: datetime | None = None) -> tuple[bool, str]:
        """
        检查当前是否在睡眠窗口内

        Returns:
            (是否在窗口内, 窗口类型) 元组
        """
        if dt is None:
            dt = datetime.now()

        current_minutes = dt.hour * 60 + dt.minute

        # 检查夜间睡眠窗口
        night_start_h, night_start_m = self._parse_time(self.night_window["start"])
        night_end_h, night_end_m = self._parse_time(self.night_window["end"])
        night_start = night_start_h * 60 + night_start_m
        night_end = night_end_h * 60 + night_end_m

        # 处理跨午夜的情况
        if night_end < night_start:  # 跨午夜
            if current_minutes >= night_start or current_minutes <= night_end:
                return True, "night"
        else:
            if night_start <= current_minutes <= night_end:
                return True, "night"

        # 检查午睡窗口
        nap_start_h, nap_start_m = self._parse_time(self.nap_window["start"])
        nap_end_h, nap_end_m = self._parse_time(self.nap_window["end"])
        nap_start = nap_start_h * 60 + nap_start_m
        nap_end = nap_end_h * 60 + nap_end_m

        if nap_start <= current_minutes <= nap_end:
            return True, "nap"

        return False, ""

    def get_tiredness(self, session_id: str) -> int:
        """获取困倦指数"""
        state = self._get_session_state(session_id)
        return state["tiredness"]

    def set_tiredness(self, session_id: str, value: int):
        """设置困倦指数"""
        state = self._get_session_state(session_id)
        old_value = state["tiredness"]
        state["tiredness"] = max(0, min(150, value))
        self._save_session_state(session_id, state)
        logger.debug(
            f"[SleepModule] 设置困倦指数: {old_value} -> {state['tiredness']} (目标: {value})"
        )

    def update_tiredness(
        self,
        session_id: str,
        is_reply: bool = False,
        vitality: int = 60,
        weather_coefficient: float = 1.0,
        dt: datetime | None = None,
    ) -> int:
        """
        更新困倦指数

        Args:
            session_id: 会话ID
            is_reply: 是否为Bot回复
            vitality: 当前活力值
            weather_coefficient: 天气系数
            dt: 当前时间

        Returns:
            新的困倦指数
        """
        if dt is None:
            dt = datetime.now()

        state = self._get_session_state(session_id)

        # 获取时间因子
        time_factors = self.tiredness_factors.get("time_factors", {})
        time_factor = 0

        for time_range, value in time_factors.items():
            start_str, end_str = time_range.split("-")
            start_h, start_m = self._parse_time(start_str)
            end_h, end_m = self._parse_time(end_str)
            start_minutes = start_h * 60 + start_m
            end_minutes = end_h * 60 + end_m
            current_minutes = dt.hour * 60 + dt.minute

            # 处理跨午夜
            if end_minutes < start_minutes:
                if current_minutes >= start_minutes or current_minutes <= end_minutes:
                    time_factor = value
                    break
            else:
                if start_minutes <= current_minutes <= end_minutes:
                    time_factor = value
                    break

        # 回复因子
        reply_factor = (
            self.tiredness_factors.get("reply_increment", 0.5) if is_reply else 0
        )

        # 活力系数
        vitality_divisor = self.tiredness_factors.get("vitality_factor_divisor", 200)
        vitality_coefficient = 1 - (vitality / vitality_divisor)

        # 计算困倦变化
        delta_tiredness = (
            (time_factor + reply_factor) * vitality_coefficient * weather_coefficient
        )

        # 更新困倦指数
        old_value = state["tiredness"]
        state["tiredness"] = max(0, min(150, state["tiredness"] + delta_tiredness))
        self._save_session_state(session_id, state)
        logger.debug(
            f"[SleepModule] 更新困倦指数: {old_value} -> {state['tiredness']} (变化: {delta_tiredness:+.2f}, 时间因子: {time_factor}, 回复因子: {reply_factor})"
        )

        return int(state["tiredness"])

    def try_sleep(
        self, session_id: str, dt: datetime | None = None
    ) -> tuple[SleepState, str]:
        """
        尝试入睡

        Returns:
            (新状态, 描述信息) 元组
        """
        if dt is None:
            dt = datetime.now()

        state = self._get_session_state(session_id)
        tiredness = state["tiredness"]

        # 检查是否在睡眠窗口内
        in_window, window_type = self._is_in_sleep_window(dt)

        if not in_window and tiredness < self.force_sleep_threshold:
            return SleepState.AWAKE, "不在睡眠窗口内"

        # 强制睡眠检查
        if tiredness >= self.force_sleep_threshold:
            return self._enter_sleep(session_id, window_type, dt)

        # 普通入睡尝试
        if tiredness >= self.sleep_threshold:
            state["sleep_state"] = SleepState.TRYING_SLEEP
            self._save_session_state(session_id, state)

            # 计算失眠概率
            insomnia_prob = (
                self.insomnia_prob_high if tiredness >= 110 else self.insomnia_prob
            )

            if random.random() < insomnia_prob:
                # 失眠
                state["sleep_state"] = SleepState.INSOMNIA
                self._save_session_state(session_id, state)
                return SleepState.INSOMNIA, "失眠了，睡不着"
            else:
                # 成功入睡
                return self._enter_sleep(session_id, window_type, dt)

        return SleepState.AWAKE, "困倦指数不足"

    def _enter_sleep(
        self, session_id: str, sleep_type: str, dt: datetime
    ) -> tuple[SleepState, str]:
        """
        进入睡眠状态

        Args:
            session_id: 会话ID
            sleep_type: 睡眠类型 (night/nap)
            dt: 当前时间

        Returns:
            (新状态, 描述信息) 元组
        """
        state = self._get_session_state(session_id)

        state["sleep_state"] = (
            SleepState.NAPPING if sleep_type == "nap" else SleepState.SLEEPING
        )
        state["sleep_start_time"] = dt
        state["message_queue"] = []
        state["dreams"] = []
        state["consecutive_messages"] = 0

        # 计算睡眠质量和时长
        quality = self._calculate_sleep_quality(state, sleep_type)
        state["sleep_quality"] = quality

        if sleep_type == "nap":
            duration = self.nap_duration
        else:
            duration = int(8 * 60 * quality)  # 8小时 * 质量
            duration = max(
                self.min_night_sleep * 60, min(self.max_night_sleep * 60, duration)
            )

        state["planned_wake_time"] = dt + timedelta(minutes=duration)

        # 生成睡眠阶段时间轴
        state["sleep_stage_timeline"] = self._generate_sleep_timeline(
            duration, sleep_type
        )

        self._save_session_state(session_id, state)

        return state["sleep_state"], f"进入睡眠，计划睡眠{duration}分钟"

    def _calculate_sleep_quality(self, state: dict[str, Any], sleep_type: str) -> float:
        """
        计算睡眠质量

        Returns:
            质量值 (0.2 ~ 1.2)
        """
        quality = 0.8

        # 这里简化处理，实际应该根据更多因素计算
        # 如：入睡时间、困倦指数、天气、活力等

        tiredness = state["tiredness"]
        if 80 <= tiredness < 100:
            quality += 0.1
        elif tiredness >= 100:
            quality -= 0.1

        return max(0.2, min(1.2, quality))

    def _generate_sleep_timeline(
        self, duration_minutes: int, sleep_type: str
    ) -> list[dict[str, Any]]:
        """
        生成睡眠阶段时间轴

        Args:
            duration_minutes: 睡眠时长（分钟）
            sleep_type: 睡眠类型

        Returns:
            睡眠阶段列表
        """
        timeline = []
        current_time = 0

        if sleep_type == "nap":
            # 午睡无REM阶段
            timeline.append(
                {
                    "stage": SleepStage.N1,
                    "start": 0,
                    "end": min(10, duration_minutes),
                }
            )
            if duration_minutes > 10:
                timeline.append(
                    {
                        "stage": SleepStage.N2,
                        "start": 10,
                        "end": duration_minutes,
                    }
                )
        else:
            # 夜间睡眠，90分钟周期
            cycle = 0
            while current_time < duration_minutes:
                cycle_duration = min(90, duration_minutes - current_time)

                # 根据整夜阶段占比分配
                if current_time < 60:  # 0-1h
                    n3_ratio, rem_ratio = 0.3, 0.1
                elif current_time < 180:  # 1-3h
                    n3_ratio, rem_ratio = 0.5, 0.2
                elif current_time < 300:  # 3-5h
                    n3_ratio, rem_ratio = 0.2, 0.4
                elif current_time < 420:  # 5-7h
                    n3_ratio, rem_ratio = 0.05, 0.45
                else:  # 7-9h
                    n3_ratio, rem_ratio = 0.0, 0.3

                # 分配阶段时长
                n3_duration = int(cycle_duration * n3_ratio)
                rem_duration = int(cycle_duration * rem_ratio)
                n1_duration = min(
                    10, int((cycle_duration - n3_duration - rem_duration) * 0.2)
                )
                n2_duration = cycle_duration - n1_duration - n3_duration - rem_duration

                # 添加阶段
                if n1_duration > 0:
                    timeline.append(
                        {
                            "stage": SleepStage.N1,
                            "start": current_time,
                            "end": current_time + n1_duration,
                        }
                    )
                    current_time += n1_duration

                if n2_duration > 0:
                    timeline.append(
                        {
                            "stage": SleepStage.N2,
                            "start": current_time,
                            "end": current_time + n2_duration,
                        }
                    )
                    current_time += n2_duration

                if n3_duration > 0:
                    timeline.append(
                        {
                            "stage": SleepStage.N3,
                            "start": current_time,
                            "end": current_time + n3_duration,
                        }
                    )
                    current_time += n3_duration

                if rem_duration > 0:
                    timeline.append(
                        {
                            "stage": SleepStage.REM,
                            "start": current_time,
                            "end": current_time + rem_duration,
                            "dream_prob": self.STAGE_DREAM_PROB[SleepStage.REM],
                        }
                    )
                    current_time += rem_duration

                cycle += 1

        return timeline

    def get_current_sleep_stage(
        self, session_id: str, dt: datetime | None = None
    ) -> SleepStage | None:
        """
        获取当前睡眠阶段

        Args:
            session_id: 会话ID
            dt: 当前时间

        Returns:
            当前睡眠阶段
        """
        if dt is None:
            dt = datetime.now()

        state = self._get_session_state(session_id)

        if state["sleep_state"] not in [SleepState.SLEEPING, SleepState.NAPPING]:
            return None

        if state["sleep_start_time"] is None:
            return None

        elapsed = (dt - state["sleep_start_time"]).total_seconds() / 60

        for stage_info in state["sleep_stage_timeline"]:
            if stage_info["start"] <= elapsed < stage_info["end"]:
                return stage_info["stage"]

        return None

    def check_wake_up(
        self,
        session_id: str,
        message_content: str = "",
        is_consecutive: bool = False,
        dt: datetime | None = None,
    ) -> tuple[bool, str]:
        """
        检查是否应该醒来

        Args:
            session_id: 会话ID
            message_content: 消息内容
            is_consecutive: 是否为连续消息
            dt: 当前时间

        Returns:
            (是否应该醒来, 原因) 元组
        """
        if dt is None:
            dt = datetime.now()

        state = self._get_session_state(session_id)

        if state["sleep_state"] not in [SleepState.SLEEPING, SleepState.NAPPING]:
            return False, "不在睡眠状态"

        # 检查是否到达计划醒来时间
        if state["planned_wake_time"] and dt >= state["planned_wake_time"]:
            return True, "自然醒"

        # 检查是否被吵醒
        current_stage = self.get_current_sleep_stage(session_id, dt)
        if current_stage is None:
            return True, "睡眠阶段异常"

        # 计算吵醒概率
        sensitivity = self.STAGE_SENSITIVITY.get(current_stage, 0.5)

        # 消息强度因子
        intensity = 1.0
        if is_consecutive:
            state["consecutive_messages"] += 1
            if state["consecutive_messages"] == 2:
                intensity = 1.5
            elif state["consecutive_messages"] >= 3:
                intensity = 2.0
        else:
            state["consecutive_messages"] = 1

        # 检查唤醒关键词
        wake_keywords = ["醒醒", "起床", "别睡了", "快起来"]
        if any(kw in message_content for kw in wake_keywords):
            intensity = 2.5

        # 早晨加成
        morning_bonus = 0.0
        morning_h, morning_m = self._parse_time(self.morning_wake_start)
        morning_start_minutes = morning_h * 60 + morning_m
        current_minutes = dt.hour * 60 + dt.minute

        if current_minutes >= morning_start_minutes:
            morning_bonus = min((current_minutes - morning_start_minutes) / 60, 1.0)

        # 计算最终概率
        wake_prob = self.base_wake_prob * sensitivity * intensity * (1 + morning_bonus)

        if random.random() < wake_prob:
            return True, "被吵醒"

        self._save_session_state(session_id, state)
        return False, "继续睡眠"

    def wake_up(
        self, session_id: str, interrupted: bool = False, dt: datetime | None = None
    ) -> dict[str, Any]:
        """
        醒来流程

        Args:
            session_id: 会话ID
            interrupted: 是否被吵醒
            dt: 当前时间

        Returns:
            醒来信息字典
        """
        if dt is None:
            dt = datetime.now()

        state = self._get_session_state(session_id)

        sleep_duration = 0
        if state["sleep_start_time"]:
            sleep_duration = (dt - state["sleep_start_time"]).total_seconds() / 3600

        # 判断是否起床气
        grumpy = False
        current_stage = self.get_current_sleep_stage(session_id, dt)

        if current_stage == SleepStage.N3:
            grumpy = True
        elif sleep_duration < 6 and dt.hour < 6:
            grumpy = True
        elif state["sleep_quality"] < 0.4:
            grumpy = True
        elif random.random() < 0.15:
            grumpy = True

        state["wake_up_grumpy"] = grumpy

        # 收集梦境
        dreams = []
        if self.enable_dream and state["sleep_state"] == SleepState.SLEEPING:
            for stage_info in state["sleep_stage_timeline"]:
                if stage_info["stage"] == SleepStage.REM:
                    dreams.append(
                        {
                            "stage_start": stage_info["start"],
                            "content": None,  # 待生成
                        }
                    )

        state["dreams"] = dreams[: self.max_dreams]

        # 更新状态
        state["sleep_state"] = SleepState.AWAKE
        state["tiredness"] = max(10, state["tiredness"] - 50)  # 醒来降低困倦
        state["last_wake_time"] = dt

        result = {
            "sleep_duration": sleep_duration,
            "sleep_quality": state["sleep_quality"],
            "interrupted": interrupted,
            "grumpy": grumpy,
            "dreams_count": len(state["dreams"]),
            "messages_count": len(state["message_queue"]),
            "message_queue": state["message_queue"],
        }

        self._save_session_state(session_id, state)
        return result

    def queue_message(self, session_id: str, message: dict[str, Any]):
        """
        将消息加入睡眠队列

        Args:
            session_id: 会话ID
            message: 消息字典
        """
        state = self._get_session_state(session_id)
        state["message_queue"].append(message)
        self._save_session_state(session_id, state)

    def get_sleep_state(self, session_id: str) -> SleepState:
        """获取睡眠状态"""
        state = self._get_session_state(session_id)
        return state["sleep_state"]

    def is_sleeping(self, session_id: str) -> bool:
        """检查是否在睡眠中"""
        state = self.get_sleep_state(session_id)
        return state in [SleepState.SLEEPING, SleepState.NAPPING]

    def force_sleep(self, session_id: str, sleep_type: str = "night") -> bool:
        """强制进入睡眠"""
        dt = datetime.now()
        state, msg = self._enter_sleep(session_id, sleep_type, dt)
        return state in [SleepState.SLEEPING, SleepState.NAPPING]

    def force_wake(self, session_id: str) -> dict[str, Any]:
        """强制唤醒"""
        return self.wake_up(session_id, interrupted=True)

    def get_session_sleep_info(self, session_id: str) -> dict[str, Any]:
        """获取会话睡眠信息"""
        state = self._get_session_state(session_id)
        return {
            "tiredness": state["tiredness"],
            "sleep_state": state["sleep_state"].value,
            "is_sleeping": self.is_sleeping(session_id),
            "sleep_quality": state["sleep_quality"],
            "sleep_start_time": state["sleep_start_time"],
            "planned_wake_time": state["planned_wake_time"],
            "messages_queued": len(state["message_queue"]),
            "dreams": len(state["dreams"]),
        }
