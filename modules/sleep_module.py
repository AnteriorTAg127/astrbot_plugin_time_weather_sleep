"""
睡眠困倦模块

提供困倦指数管理、睡眠状态机和梦境生成功能。
"""

import random
from datetime import datetime, timedelta
from enum import Enum
from typing import Any

from astrbot.api import logger
from astrbot.core.platform.astr_message_event import current_message_event


def parse_optional_datetime(value: Any) -> datetime | None:
    """
    Parse a persisted ISO datetime string into a naive datetime.

    Args:
        value: datetime instance, ISO 8601 string, or None.

    Returns:
        Naive datetime in local time, or None when absent or invalid.
    """
    if isinstance(value, datetime):
        return value.replace(tzinfo=None) if value.tzinfo else value
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    return parsed.replace(tzinfo=None) if parsed.tzinfo else parsed


def _datetime_to_iso(value: Any) -> str | None:
    """Serialize a datetime to ISO 8601 for JSON persistence."""
    return value.isoformat() if isinstance(value, datetime) else None


def state_is_sleeping(sleep_state: Any) -> bool:
    """Return whether a persisted sleep_state value represents active sleep."""
    return sleep_state in (
        SleepState.SLEEPING,
        SleepState.NAPPING,
        "sleeping",
        "napping",
    )


def _restore_sleep_timeline(value: Any) -> list[dict[str, Any]]:
    """Normalize persisted stage values into SleepStage enum members.

    Args:
        value: Timeline loaded from JSON, with string or enum stage values.

    Returns:
        Timeline entries whose ``stage`` values are SleepStage members.
    """
    if not isinstance(value, list):
        return []
    timeline = []
    for entry in value:
        if not isinstance(entry, dict):
            continue
        stage = entry.get("stage")
        if isinstance(stage, str):
            try:
                stage = SleepStage(stage)
            except ValueError:
                continue
        elif not isinstance(stage, SleepStage):
            continue
        timeline.append({**entry, "stage": stage})
    return timeline


class NightmareConfig:
    """噩梦配置"""

    def __init__(self, config: dict[str, Any] | None = None):
        """
        初始化噩梦配置

        Args:
            config: 配置字典，包含 weather_nightmare_coefficients,
                nightmare_check_interval, nightmare_base_probability
        """
        if config is None:
            config = {}

        # 天气对应的噩梦系数
        self.weather_nightmare_coefficients = config.get(
            "weather_nightmare_coefficients",
            {
                "晴": 1.0,
                "多云": 1.0,
                "阴": 1.5,
                "小雨": 1.5,
                "中雨": 1.2,
                "暴雨": 2.0,
                "雪": 1.0,
                "雷阵雨": 2.0,
                "雾": 1.3,
            },
        )

        # 检查间隔（分钟）
        self.check_interval = config.get("nightmare_check_interval", 15)

        # 基础噩梦概率
        self.base_nightmare_prob = config.get("nightmare_base_probability", 0.1)


class DreamGenerator:
    """梦境生成器"""

    def __init__(self, config: dict[str, Any]):
        self.config = config
        # 单个梦境生成模板（模糊记得的最后一个梦）
        self.single_dream_prompt_template = config.get(
            "single_dream_prompt_template",
            """请为角色生成一个模糊的梦境片段（这是醒来后模糊记得的最后一个梦）。

【角色人格特质】
{personality}

【今天发生的事情/对话记忆】
{today_events}

【睡眠期间天气】{weather}

【睡眠质量】{quality}/1.2
【是否为噩梦】{is_nightmare}

【梦境生成要求】
1. 梦境必须体现角色的人格特质（如温柔的人会梦到温馨场景，焦虑的人会梦到追赶/迷失）
2. 梦境应融入今天发生的事情或对话元素，但以扭曲、象征的方式呈现
3. 梦境描述20-40字，模糊、片段化、像真实记忆
4. 体现"模糊记得"的感觉，不要完整清晰的故事
5. 天气影响梦境氛围（雨天=潮湿/阴暗/被困，晴天=明亮/自由/飞翔）
6. 睡眠质量低时梦境更混乱、不连贯、跳跃
7. 如果是噩梦，包含轻微的惊恐或不安感，与角色恐惧相关

【示例】
温柔型角色："梦见在花海中抱着一只小猫，阳光很暖..."
活泼型角色："梦见在云端奔跑，笑声回荡在彩虹之间..."
内向型角色："梦见在图书馆迷路，书架无限延伸..."
焦虑型角色："梦见赶不上火车，行李箱怎么也关不上..."

【输出格式】
直接输出梦境描述，不要解释，不要加前缀。""",
        )

    def build_single_dream_prompt(
        self,
        personality: str,
        weather: str,
        today_events: str,
        quality: float,
        is_nightmare: bool = False,
    ) -> str:
        """构建单个梦境生成prompt（模糊记得的最后一个梦）"""
        return self.single_dream_prompt_template.format(
            personality=personality or "一个普通的AI助手",
            weather=weather,
            today_events=today_events or "今天没有特别的事情发生",
            quality=f"{quality:.2f}",
            is_nightmare="是" if is_nightmare else "否",
        )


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

    # 睡眠回复随机选项
    SLEEP_REPLIES = [
        "Zzz...",
        "呼...",
        "嗯...",
        "别吵...",
        "嘘...",
        "（翻身）",
        "（咂嘴）",
    ]

    def __init__(self, config: dict[str, Any], data_manager=None, context=None):
        """
        初始化睡眠困倦模块

        Args:
            config: 模块配置字典
            data_manager: 数据管理器实例
            context: AstrBot上下文，用于调用LLM
        """
        self.config = config
        self.data_manager = data_manager
        self.context = context
        self.initial_tiredness = config.get("initial_tiredness", 20)
        self.sleep_threshold = config.get("sleep_threshold", 100)
        self.force_sleep_threshold = config.get("force_sleep_threshold", 120)
        self.insomnia_prob = config.get("insomnia_probability", 0.1)
        self.insomnia_prob_high = config.get("insomnia_probability_high", 0.02)

        # 醒来困倦恢复配置
        self.wake_tiredness_reduction = config.get("wake_tiredness_reduction", 50)
        self.wake_tiredness_reduction_interrupted = config.get(
            "wake_tiredness_reduction_interrupted", 20
        )

        # 困倦等级阈值配置
        self.tiredness_thresholds = config.get(
            "tiredness_thresholds",
            {
                "mild": 50,
                "significant": 80,
                "extreme": 100,
            },
        )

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
        self.dream_generator = DreamGenerator(config)

        # 噩梦配置
        self.nightmare_config = NightmareConfig(config)

        # 消息总结配置
        self.wake_summary_prompt_template = config.get(
            "wake_summary_prompt_template",
            """请总结以下睡眠期间收到的消息（最后10条）：

{messages}

请用一句话简要总结用户的意图或内容，20-30字。直接输出总结，不要解释。""",
        )

        # 困倦因子配置
        self.tiredness_factors = config.get("tiredness_factors", {})

        # 起床气配置
        self.grumpy_duration_rounds = config.get("grumpy_duration_rounds", 3)
        self.grumpy_vitality_penalty = config.get("grumpy_vitality_penalty", 20)
        self.grumpy_attack_bonus = config.get("grumpy_attack_bonus", 30)
        self.grumpy_random_probability = config.get("grumpy_random_probability", 0.15)

        # 失眠判断Prompt模板
        self.insomnia_check_prompt_template = config.get(
            "insomnia_check_prompt_template",
            """请根据以下信息判断角色是否会失眠。

【角色设定】
{personality}

【当前状态】
- 困倦指数: {tiredness}/150
- 当前天气: {weather}

【最近对话历史】
{history}

【判断标准】
失眠可能原因：
1. 对话中提到了令人兴奋/焦虑/担忧的事情
2. 天气因素（如雷雨、闷热）
3. 角色性格容易多想、焦虑
4. 有未完成的心事或牵挂
5. 虽然困倦但大脑仍处于活跃状态

【输出格式】
请严格按以下格式输出：
"失眠|原因描述" 或 "入睡|"

示例：
- "失眠|刚才的对话让我太兴奋了，脑子里一直在想"
- "失眠|外面在打雷，我有点害怕"
- "入睡|"

请直接输出结果，不要解释。""",
        )

        # LLM提供商
        self.llm_provider = config.get("llm_provider", "")

        # 会话状态存储（从文件加载）
        self._session_states: dict[str, dict[str, Any]] = {}
        self._load_all_sessions()

    def set_context(self, context):
        """设置 AstrBot 上下文"""
        self.context = context

    def _load_all_sessions(self):
        """从数据管理器加载所有会话状态"""
        if not self.data_manager:
            return
        try:
            session_ids = self.data_manager.get_all_session_ids()
        except (OSError, ValueError) as e:
            logger.error(f"[SleepModule] 读取会话列表时出错: {e}")
            return
        except Exception as e:
            logger.error(f"[SleepModule] 读取会话列表时发生未知错误: {e}")
            return
        for session_id in session_ids:
            try:
                data = self.data_manager.get_session_data(session_id)
                sleep_data = data.get("sleep_state_data", {})
                if sleep_data and "tiredness" in sleep_data:
                    # 恢复睡眠状态
                    state = {
                        "tiredness": sleep_data.get(
                            "tiredness", self.initial_tiredness
                        ),
                        "sleep_state": SleepState(
                            sleep_data.get("sleep_state", "awake")
                        ),
                        "sleep_start_time": parse_optional_datetime(
                            sleep_data.get("sleep_start_time")
                        ),
                        "planned_wake_time": parse_optional_datetime(
                            sleep_data.get("planned_wake_time")
                        ),
                        "sleep_quality": sleep_data.get("sleep_quality", 1.0),
                        "message_queue": [],
                        "dreams": [],
                        "sleep_stage_timeline": (
                            _restore_sleep_timeline(
                                sleep_data.get("sleep_stage_timeline")
                            )
                            if state_is_sleeping(sleep_data.get("sleep_state", "awake"))
                            else []
                        ),
                        "consecutive_messages": 0,
                        "wake_up_grumpy": False,
                        "last_wake_time": None,
                        "pre_sleep_messages": sleep_data.get(
                            "pre_sleep_messages", []
                        ),  # 恢复入睡前消息记录
                    }
                    # 计算困倦等级
                    self._update_tiredness_level(state)
                    self._session_states[session_id] = state
                    logger.debug(f"[SleepModule] 已加载会话 {session_id} 的状态")
            except (OSError, ValueError, KeyError) as e:
                logger.error(f"[SleepModule] 加载会话 {session_id} 时出错: {e}")
            except Exception as e:
                logger.error(f"[SleepModule] 加载会话 {session_id} 时发生未知错误: {e}")

    def _save_session_state_to_file(self, session_id: str):
        """保存会话状态到数据管理器"""
        if not self.data_manager:
            return
        try:
            state = self._session_states.get(session_id, {})
            # 只保存需要持久化的数据
            pre_sleep_messages = [
                {
                    **message,
                    "time": (
                        message["time"].isoformat()
                        if isinstance(message.get("time"), datetime)
                        else message.get("time")
                    ),
                }
                if isinstance(message, dict) and "time" in message
                else message
                for message in state.get("pre_sleep_messages", [])[-20:]
            ]
            sleep_data = {
                "tiredness": state.get("tiredness", self.initial_tiredness),
                "sleep_state": state.get("sleep_state", SleepState.AWAKE).value,
                "sleep_quality": state.get("sleep_quality", 1.0),
                "pre_sleep_messages": pre_sleep_messages,
            }
            if state.get("sleep_state") in [SleepState.SLEEPING, SleepState.NAPPING]:
                sleep_data["sleep_start_time"] = _datetime_to_iso(
                    state.get("sleep_start_time")
                )
                sleep_data["planned_wake_time"] = _datetime_to_iso(
                    state.get("planned_wake_time")
                )
                sleep_data["sleep_stage_timeline"] = [
                    {**entry, "stage": entry["stage"].value}
                    if isinstance(entry, dict) and isinstance(entry.get("stage"), Enum)
                    else entry
                    for entry in state.get("sleep_stage_timeline", [])
                ]
            self.data_manager.update_session_data(
                session_id, "sleep_state_data", sleep_data
            )
            logger.debug(f"[SleepModule] 已保存会话 {session_id} 的状态")
        except OSError as e:
            logger.error(f"[SleepModule] 保存会话状态时出错: {e}")
        except Exception as e:
            logger.error(f"[SleepModule] 保存会话状态时发生未知错误: {e}")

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
                state = {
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
                    "pre_sleep_messages": [],  # 入睡前的消息记录
                }
                # 计算困倦等级
                self._update_tiredness_level(state)
                self._session_states[session_id] = state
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
                state = {
                    "tiredness": sleep_data.get("tiredness", self.initial_tiredness),
                    "sleep_state": SleepState(sleep_data.get("sleep_state", "awake")),
                    "sleep_start_time": parse_optional_datetime(
                        sleep_data.get("sleep_start_time")
                    ),
                    "planned_wake_time": parse_optional_datetime(
                        sleep_data.get("planned_wake_time")
                    ),
                    "sleep_quality": sleep_data.get("sleep_quality", 1.0),
                    "message_queue": [],
                    "dreams": [],
                    "sleep_stage_timeline": (
                        _restore_sleep_timeline(sleep_data.get("sleep_stage_timeline"))
                        if state_is_sleeping(sleep_data.get("sleep_state", "awake"))
                        else []
                    ),
                    "consecutive_messages": 0,
                    "wake_up_grumpy": False,
                    "last_wake_time": None,
                    "pre_sleep_messages": sleep_data.get(
                        "pre_sleep_messages", []
                    ),  # 恢复入睡前消息记录
                }
                # 计算困倦等级
                self._update_tiredness_level(state)
                self._session_states[session_id] = state
                logger.debug(
                    f"[SleepModule] 从文件加载会话 {session_id}: "
                    f"困倦={sleep_data.get('tiredness')}"
                )
                return True
        except (ValueError, KeyError) as e:
            logger.error(f"[SleepModule] 加载会话 {session_id} 时数据解析错误: {e}")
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
        # 更新困倦等级
        self._update_tiredness_level(state)
        self._save_session_state(session_id, state)
        logger.debug(
            f"[SleepModule] 设置困倦指数: "
            f"{old_value} -> {state['tiredness']} (目标: {value})"
        )

    def _update_tiredness_level(self, state: dict[str, Any]):
        """
        更新困倦等级（用于缓存友好的提示词注入）

        等级划分（可配置）：
        - None: 清醒 (< mild_threshold)
        - mild: 轻度困倦 (mild_threshold ~ significant_threshold-1)
        - significant: 显著困倦 (significant_threshold ~ extreme_threshold-1)
        - extreme: 极度困倦 (>= extreme_threshold)
        """
        tiredness = state["tiredness"]
        old_level = state.get("tiredness_level")

        mild_threshold = self.tiredness_thresholds.get("mild", 50)
        significant_threshold = self.tiredness_thresholds.get("significant", 80)
        extreme_threshold = self.tiredness_thresholds.get("extreme", 100)

        if tiredness < mild_threshold:
            new_level = None
        elif tiredness < significant_threshold:
            new_level = "mild"
        elif tiredness < extreme_threshold:
            new_level = "significant"
        else:
            new_level = "extreme"

        state["tiredness_level"] = new_level

        # 记录等级变化日志
        if old_level != new_level and new_level is not None:
            logger.debug(f"[SleepModule] 困倦等级变化: {old_level} -> {new_level}")

    def get_tiredness_level(self, session_id: str) -> str | None:
        """
        获取困倦等级（用于提示词注入）

        Returns:
            困倦等级: None(清醒), "mild", "significant", "extreme"
        """
        state = self._get_session_state(session_id)
        return state.get("tiredness_level")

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
        # 更新困倦等级
        self._update_tiredness_level(state)
        self._save_session_state(session_id, state)
        logger.debug(
            f"[SleepModule] 更新困倦指数: {old_value} -> {state['tiredness']} "
            f"(变化: {delta_tiredness:+.2f}, "
            f"时间因子: {time_factor}, 回复因子: {reply_factor})"
        )

        return int(state["tiredness"])

    async def try_sleep(
        self,
        session_id: str,
        dt: datetime | None = None,
        weather: str = "晴",
        vitality: int = 60,
        melancholy: int = 0,
        anxiety: int = 0,
        personality: str = "",
    ) -> tuple[SleepState, str]:
        """
        尝试入睡（使用LLM判断失眠）

        Args:
            session_id: 会话ID
            dt: 当前时间
            weather: 当前天气
            vitality: 活力值
            melancholy: 惆怅值
            anxiety: 焦虑值
            personality: 角色设定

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
            # 如果不在任何睡眠窗口，默认使用夜间睡眠
            effective_sleep_type = window_type if window_type else "night"
            return self._enter_sleep(
                session_id,
                effective_sleep_type,
                dt,
                weather,
                vitality,
                melancholy,
                anxiety,
            )

        # 普通入睡尝试
        if tiredness >= self.sleep_threshold:
            state["sleep_state"] = SleepState.TRYING_SLEEP
            self._save_session_state(session_id, state)

            # 使用LLM判断失眠
            is_insomnia, insomnia_reason = await self._check_insomnia_with_llm(
                session_id, personality, weather, tiredness
            )

            if is_insomnia:
                # 失眠
                state["sleep_state"] = SleepState.INSOMNIA
                self._save_session_state(session_id, state)
                return SleepState.INSOMNIA, insomnia_reason or "失眠了，睡不着"
            else:
                # 成功入睡
                return self._enter_sleep(
                    session_id, window_type, dt, weather, vitality, melancholy, anxiety
                )

        return SleepState.AWAKE, "困倦指数不足"

    async def _check_insomnia_with_llm(
        self,
        session_id: str,
        personality: str,
        weather: str,
        tiredness: int,
    ) -> tuple[bool, str]:
        """
        使用LLM判断是否会失眠

        Args:
            session_id: 会话ID
            personality: 角色设定
            weather: 当前天气
            tiredness: 困倦指数

        Returns:
            (是否失眠, 失眠原因描述) 元组
        """
        if not self.context:
            # 无LLM时回退到随机概率
            insomnia_prob = (
                self.insomnia_prob_high if tiredness >= 110 else self.insomnia_prob
            )
            if random.random() < insomnia_prob:
                return True, ""
            return False, ""

        try:
            # 获取最近对话历史（使用入睡前消息，而非睡眠期间的消息队列）
            state = self._get_session_state(session_id)
            messages = state.get("pre_sleep_messages", [])

            # 构建对话历史摘要
            history_summary = "无近期对话"
            if messages:
                recent_msgs = messages[-10:] if len(messages) > 10 else messages
                history_lines = []
                for msg in recent_msgs:
                    sender = msg.get("sender", "用户")
                    content = msg.get("content", "")
                    history_lines.append(f"{sender}: {content}")
                history_summary = "\n".join(history_lines)

            # 构建Prompt
            prompt = self.insomnia_check_prompt_template.format(
                personality=personality or "一个普通的AI助手",
                weather=weather,
                tiredness=tiredness,
                history=history_summary,
            )

            # 获取LLM提供商
            provider_id = self.llm_provider
            if not provider_id:
                event = current_message_event.get()
                umo = (
                    event.unified_msg_origin
                    if event is not None and event._execution_active
                    else session_id
                )
                default_provider = await self.context.get_using_provider_async(umo=umo)
                if default_provider:
                    provider_id = default_provider.meta().id

            if not provider_id:
                # 回退到随机概率
                insomnia_prob = (
                    self.insomnia_prob_high if tiredness >= 110 else self.insomnia_prob
                )
                if random.random() < insomnia_prob:
                    return True, ""
                return False, ""

            # 调用LLM
            response = await self.context.llm_generate(
                chat_provider_id=provider_id,
                prompt=prompt,
            )

            if response and response.completion_text:
                result_text = response.completion_text.strip()

                # 解析结果
                # 格式: "失眠/入睡|原因描述"
                if "|" in result_text:
                    result, reason = result_text.split("|", 1)
                else:
                    result = result_text
                    reason = ""

                result = result.strip()
                reason = reason.strip()

                if "失眠" in result:
                    logger.debug(f"[SleepModule] LLM判断失眠: {reason}")
                    return True, reason
                else:
                    logger.debug("[SleepModule] LLM判断可以入睡")
                    return False, ""

        except (RuntimeError, ConnectionError, TimeoutError) as e:
            logger.error(f"[SleepModule] LLM判断失眠时网络/运行时错误: {e}")
        except Exception as e:
            logger.error(f"[SleepModule] LLM判断失眠时出错: {e}")

        # 出错时回退到随机概率
        insomnia_prob = (
            self.insomnia_prob_high if tiredness >= 110 else self.insomnia_prob
        )
        if random.random() < insomnia_prob:
            return True, ""
        return False, ""

    def _enter_sleep(
        self,
        session_id: str,
        sleep_type: str,
        dt: datetime,
        weather: str = "晴",
        vitality: int = 60,
        melancholy: int = 0,
        anxiety: int = 0,
    ) -> tuple[SleepState, str]:
        """
        进入睡眠状态

        Args:
            session_id: 会话ID
            sleep_type: 睡眠类型 (night/nap)
            dt: 当前时间
            weather: 当前天气
            vitality: 活力值
            melancholy: 惆怅值
            anxiety: 焦虑值

        Returns:
            (新状态, 描述信息) 元组
        """
        state = self._get_session_state(session_id)

        # 保存入睡前的消息记录（用于梦境生成）
        pre_sleep_messages = state.get("pre_sleep_messages", []).copy()

        state["sleep_state"] = (
            SleepState.NAPPING if sleep_type == "nap" else SleepState.SLEEPING
        )
        state["sleep_start_time"] = dt
        state["message_queue"] = []  # 清空消息队列，用于存储睡眠期间的消息
        state["pre_sleep_messages"] = pre_sleep_messages  # 保存入睡前的消息
        state["dreams"] = []
        state["consecutive_messages"] = 0
        state["wake_up_grumpy"] = False
        state["grumpy_remaining_rounds"] = 0  # 起床气剩余轮数
        state["last_nightmare_check"] = None  # 上次噩梦检查时间

        # 计算睡眠质量（完整版）
        quality = self._calculate_sleep_quality(
            state, sleep_type, dt, weather, vitality, melancholy, anxiety
        )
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

    def _calculate_sleep_quality(
        self,
        state: dict[str, Any],
        sleep_type: str,
        sleep_start_time: datetime,
        weather: str = "晴",
        vitality: int = 60,
        melancholy: int = 0,
        anxiety: int = 0,
    ) -> float:
        """
        计算睡眠质量（完整版）

        Args:
            state: 会话状态
            sleep_type: 睡眠类型 (night/nap)
            sleep_start_time: 入睡时间
            weather: 当前天气
            vitality: 活力值
            melancholy: 惆怅值
            anxiety: 焦虑值

        Returns:
            质量值 (0.2 ~ 1.2)
        """
        quality = 0.8

        # 1. 入睡时间修正
        sleep_hour = sleep_start_time.hour + sleep_start_time.minute / 60
        if 22.0 <= sleep_hour <= 24.0 or 0.0 <= sleep_hour <= 2.0:
            # 22:00-02:00 最佳入睡时间
            quality += 0.2
        else:
            quality -= 0.2

        # 2. 困倦指数修正
        tiredness = state["tiredness"]
        if 80 <= tiredness < 100:
            quality += 0.1
        elif tiredness >= 100:
            quality -= 0.1

        # 3. 天气修正
        weather_quality_map = {
            "晴": 0.1,
            "多云": 0.0,
            "阴": -0.1,
            "小雨": -0.1,
            "中雨": 0.0,
            "暴雨": -0.2,
            "雪": 0.1,
            "雷阵雨": -0.2,
            "雾": 0.0,
        }
        quality += weather_quality_map.get(weather, 0.0)

        # 4. 活力修正
        if vitality > 70:
            quality += 0.1
        elif vitality < 30:
            quality -= 0.1

        # 5. 情绪修正
        if melancholy > 50:
            quality -= 0.1
        if anxiety > 50:
            quality -= 0.2

        return max(0.2, min(1.2, quality))

    def update_sleep_quality_on_interrupt(self, session_id: str):
        """
        被吵醒时降低睡眠质量

        Args:
            session_id: 会话ID
        """
        state = self._get_session_state(session_id)
        state["sleep_quality"] = max(0.2, state["sleep_quality"] - 0.1)
        self._save_session_state(session_id, state)
        logger.debug(
            f"[SleepModule] 会话 {session_id} "
            f"被吵醒，睡眠质量降至 {state['sleep_quality']:.2f}"
        )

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
        weather: str = "晴",
    ) -> tuple[bool, str]:
        """
        检查是否应该醒来（包含噩梦惊醒检查）

        Args:
            session_id: 会话ID
            message_content: 消息内容
            is_consecutive: 是否为连续消息
            dt: 当前时间
            weather: 当前天气（用于噩梦计算）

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

        # 检查噩梦惊醒（仅REM阶段）
        current_stage = self.get_current_sleep_stage(session_id, dt)
        if current_stage == SleepStage.REM:
            nightmare_result = self._check_nightmare(session_id, dt, weather)
            if nightmare_result:
                return True, "噩梦惊醒"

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
            # 被吵醒，降低睡眠质量
            self.update_sleep_quality_on_interrupt(session_id)
            return True, "被吵醒"

        self._save_session_state(session_id, state)
        return False, "继续睡眠"

    def _check_nightmare(self, session_id: str, dt: datetime, weather: str) -> bool:
        """
        检查是否噩梦惊醒

        Args:
            session_id: 会话ID
            dt: 当前时间
            weather: 当前天气

        Returns:
            是否噩梦惊醒
        """
        state = self._get_session_state(session_id)

        # 检查是否到了检查间隔
        last_check = state.get("last_nightmare_check")
        if last_check:
            elapsed = (dt - last_check).total_seconds() / 60
            if elapsed < self.nightmare_config.check_interval:
                return False

        state["last_nightmare_check"] = dt

        # 计算噩梦概率
        quality = state.get("sleep_quality", 1.0)
        weather_coeff = self.nightmare_config.weather_nightmare_coefficients.get(
            weather, 1.0
        )

        # 噩梦概率 = 基础概率 * (1 - 睡眠质量) * 天气系数
        nightmare_prob = (
            self.nightmare_config.base_nightmare_prob * (1 - quality) * weather_coeff
        )

        if random.random() < nightmare_prob:
            state["nightmare_wake"] = True
            self._save_session_state(session_id, state)
            logger.debug(f"[SleepModule] 会话 {session_id} 噩梦惊醒")
            return True

        self._save_session_state(session_id, state)
        return False

    async def wake_up(
        self,
        session_id: str,
        interrupted: bool = False,
        dt: datetime | None = None,
        personality: str = "",
        weather: str = "晴",
    ) -> dict[str, Any]:
        """
        醒来流程（包含梦境生成和消息总结）

        Args:
            session_id: 会话ID
            interrupted: 是否被吵醒
            dt: 当前时间
            personality: 角色设定（用于梦境生成）
            weather: 睡眠期间天气（用于梦境生成）

        Returns:
            醒来信息字典
        """
        if dt is None:
            dt = datetime.now()

        state = self._get_session_state(session_id)

        sleep_duration = 0
        if state["sleep_start_time"]:
            sleep_duration = (dt - state["sleep_start_time"]).total_seconds() / 3600

        # 检查是否噩梦惊醒
        nightmare_wake = state.get("nightmare_wake", False)

        # 判断是否起床气
        grumpy = False
        current_stage = self.get_current_sleep_stage(session_id, dt)

        if current_stage == SleepStage.N3:
            grumpy = True
        elif sleep_duration < 6 and dt.hour < 6:
            grumpy = True
        elif state["sleep_quality"] < 0.4:
            grumpy = True
        elif random.random() < self.grumpy_random_probability:
            grumpy = True

        state["wake_up_grumpy"] = grumpy
        state["grumpy_remaining_rounds"] = (
            self.grumpy_duration_rounds if grumpy else 0
        )  # 起床气持续轮数

        # 检查是否经过至少一个完整的睡眠周期（90分钟）
        sleep_duration_minutes = 0
        if state["sleep_start_time"]:
            sleep_duration_minutes = (
                dt - state["sleep_start_time"]
            ).total_seconds() / 60

        # 生成梦境（使用LLM）：只生成一个，且必须至少经过一个睡眠周期
        dream = None
        if (
            self.enable_dream
            and self.context
            and state["sleep_state"] == SleepState.SLEEPING
            and sleep_duration_minutes >= 90  # 至少一个完整睡眠周期
        ):
            dream = await self._generate_single_dream(
                session_id, personality, weather, state["sleep_quality"], nightmare_wake
            )

        state["dream"] = dream

        # 总结消息（使用LLM）
        message_summary = ""
        if state["message_queue"] and self.context:
            message_summary = await self._summarize_messages(session_id)

        # 更新状态
        state["sleep_state"] = SleepState.AWAKE
        # 根据是否被打断使用不同的困倦恢复量
        if interrupted:
            reduction = self.wake_tiredness_reduction_interrupted
        else:
            reduction = self.wake_tiredness_reduction
        state["tiredness"] = max(10, state["tiredness"] - reduction)
        state["last_wake_time"] = dt
        state["nightmare_wake"] = False  # 重置噩梦标记

        result = {
            "sleep_duration": sleep_duration,
            "sleep_quality": state["sleep_quality"],
            "interrupted": interrupted,
            "grumpy": grumpy,
            "nightmare_wake": nightmare_wake,
            "dream": dream,
            "has_dream": dream is not None,
            "messages_count": len(state["message_queue"]),
            "message_queue": state["message_queue"],
            "message_summary": message_summary,
        }

        self._save_session_state(session_id, state)
        return result

    async def _generate_single_dream(
        self,
        session_id: str,
        personality: str,
        weather: str,
        quality: float,
        is_nightmare: bool = False,
    ) -> dict[str, Any] | None:
        """
        使用LLM生成单个梦境（模糊记得的最后一个梦）

        Args:
            session_id: 会话ID
            personality: 角色设定
            weather: 睡眠期间天气
            quality: 睡眠质量
            is_nightmare: 是否为噩梦

        Returns:
            梦境字典或None
        """
        if not self.context:
            return None

        try:
            # 获取今天发生的事情（从入睡前的消息记录中提取）
            state = self._get_session_state(session_id)
            today_events = self._build_today_events_summary(state)

            # 构建prompt（只生成一个梦境）
            prompt = self.dream_generator.build_single_dream_prompt(
                personality=personality or "一个普通的AI助手",
                weather=weather,
                today_events=today_events,
                quality=quality,
                is_nightmare=is_nightmare,
            )

            # 获取LLM提供商
            provider_id = self.llm_provider
            if not provider_id:
                event = current_message_event.get()
                umo = (
                    event.unified_msg_origin
                    if event is not None and event._execution_active
                    else session_id
                )
                default_provider = await self.context.get_using_provider_async(umo=umo)
                if default_provider:
                    provider_id = default_provider.meta().id

            if not provider_id:
                logger.warning("[SleepModule] 未找到可用的LLM提供商")
                return None

            # 调用LLM生成梦境
            response = await self.context.llm_generate(
                chat_provider_id=provider_id,
                prompt=prompt,
            )

            if response and response.completion_text:
                dream_content = response.completion_text.strip()
                # 检测是否为噩梦
                is_dream_nightmare = (
                    is_nightmare
                    or "[噩梦]" in dream_content
                    or "噩梦" in dream_content[:10]
                )
                # 清理标记
                dream_content = (
                    dream_content.replace("[噩梦]", "")
                    .replace("噩梦：", "")
                    .replace("噩梦:", "")
                    .strip()
                )

                if dream_content:
                    logger.debug(f"[SleepModule] 生成梦境: {dream_content[:30]}...")
                    return {
                        "content": dream_content,
                        "is_nightmare": is_dream_nightmare,
                    }
            else:
                logger.warning("[SleepModule] LLM未返回梦境")

        except (RuntimeError, ConnectionError, TimeoutError) as e:
            logger.error(f"[SleepModule] 生成梦境时网络/运行时错误: {e}")
        except Exception as e:
            logger.error(f"[SleepModule] 生成梦境时出错: {e}")

        return None

    def _build_today_events_summary(self, state: dict[str, Any]) -> str:
        """
        构建今天发生的事情摘要

        从入睡前的消息记录中提取对话内容，构建事件摘要
        （不再使用睡眠期间的消息队列，避免时间错乱）

        Args:
            state: 会话状态

        Returns:
            今天发生的事情摘要
        """
        # 使用入睡前的消息记录，而非睡眠期间的消息队列
        messages = state.get("pre_sleep_messages", [])
        if not messages:
            return "今天没有特别的对话"

        # 收集所有消息内容（最多20条，避免过长）
        all_msgs = messages[-20:] if len(messages) > 20 else messages

        # 构建事件描述
        events = []
        for msg in all_msgs:
            sender = msg.get("sender", "用户")
            content = msg.get("content", "")
            # 过滤掉太短的和系统消息
            if len(content) > 5 and not content.startswith("/"):
                # 截取前30字
                short_content = content[:30] + "..." if len(content) > 30 else content
                events.append(f"{sender}说：{short_content}")

        if not events:
            return "今天没有特别的对话"

        # 合并成摘要（最多10条，避免过长）
        summary = "\n".join(events[-10:])
        return summary

    async def _summarize_messages(self, session_id: str) -> str:
        """
        使用LLM总结睡眠期间的消息

        Args:
            session_id: 会话ID

        Returns:
            消息总结
        """
        if not self.context:
            return ""

        try:
            state = self._get_session_state(session_id)
            messages = state.get("message_queue", [])

            if not messages:
                return ""

            # 取最后10条消息
            recent_msgs = messages[-10:] if len(messages) > 10 else messages
            msg_text = "\n".join(
                [
                    f"{i + 1}. {m.get('sender', '用户')}: {m.get('content', '')}"
                    for i, m in enumerate(recent_msgs)
                ]
            )

            prompt = self.wake_summary_prompt_template.format(messages=msg_text)

            # 获取LLM提供商
            provider_id = self.llm_provider
            if not provider_id:
                event = current_message_event.get()
                umo = (
                    event.unified_msg_origin
                    if event is not None and event._execution_active
                    else session_id
                )
                default_provider = await self.context.get_using_provider_async(umo=umo)
                if default_provider:
                    provider_id = default_provider.meta().id

            if not provider_id:
                return ""

            response = await self.context.llm_generate(
                chat_provider_id=provider_id,
                prompt=prompt,
            )

            if response and response.completion_text:
                summary = response.completion_text.strip()
                logger.debug(f"[SleepModule] 消息总结: {summary}")
                return summary

        except (RuntimeError, ConnectionError, TimeoutError) as e:
            logger.error(f"[SleepModule] 总结消息时网络/运行时错误: {e}")
        except Exception as e:
            logger.error(f"[SleepModule] 总结消息时出错: {e}")

        return ""

    def decrement_grumpy_rounds(self, session_id: str) -> int:
        """
        减少起床气剩余轮数

        Args:
            session_id: 会话ID

        Returns:
            剩余轮数
        """
        state = self._get_session_state(session_id)
        remaining = state.get("grumpy_remaining_rounds", 0)
        if remaining > 0:
            remaining -= 1
            state["grumpy_remaining_rounds"] = remaining
            if remaining == 0:
                state["wake_up_grumpy"] = False
            self._save_session_state(session_id, state)
        return remaining

    def is_grumpy_active(self, session_id: str) -> tuple[bool, int]:
        """
        检查起床气是否生效

        Args:
            session_id: 会话ID

        Returns:
            (是否生效, 剩余轮数) 元组
        """
        state = self._get_session_state(session_id)
        remaining = state.get("grumpy_remaining_rounds", 0)
        return remaining > 0, remaining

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

    def set_pre_sleep_messages(self, session_id: str, messages: list[dict[str, Any]]):
        """
        Store the awake conversation buffer captured before trying to sleep.

        Args:
            session_id: 会话ID
            messages: Bounded message dicts collected while awake
        """
        state = self._get_session_state(session_id)
        state["pre_sleep_messages"] = messages[-20:]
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
        if self.is_sleeping(session_id):
            return True  # 已经在睡眠中
        dt = datetime.now()
        state, msg = self._enter_sleep(session_id, sleep_type, dt)
        return state in [SleepState.SLEEPING, SleepState.NAPPING]

    async def force_wake(self, session_id: str) -> dict[str, Any]:
        """强制唤醒"""
        if not self.is_sleeping(session_id):
            return {
                "sleep_duration": 0,
                "sleep_quality": 0,
                "interrupted": True,
                "grumpy": False,
                "nightmare_wake": False,
                "dream": None,
                "has_dream": False,
                "messages_count": 0,
                "message_queue": [],
                "message_summary": "",
            }
        return await self.wake_up(session_id, interrupted=True)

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

    def get_random_sleep_reply(self) -> str:
        """
        获取随机的睡眠回复

        Returns:
            随机睡眠回复字符串
        """
        return random.choice(self.SLEEP_REPLIES)
