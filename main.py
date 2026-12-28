"""
时间天气睡眠感知插件

为Bot提供拟人化的时间感知、虚拟天气系统和睡眠困倦机制。
"""

import asyncio
import copy
import re
from datetime import datetime, timedelta
from typing import Any

from astrbot.api import AstrBotConfig, logger
from astrbot.api.event import AstrMessageEvent, MessageChain, filter
from astrbot.api.message_components import Plain
from astrbot.api.provider import LLMResponse, ProviderRequest
from astrbot.api.star import Context, Star, StarTools, register
from astrbot.core.agent.message import TextPart
from astrbot.core.agent.run_context import ContextWrapper
from astrbot.core.astr_agent_context import AstrAgentContext
from astrbot.core.astr_agent_runtime.main_agent.persona import (
    CHATUI_SPECIAL_DEFAULT_PERSONA_PROMPT,
)

from .modules.sleep_module import SleepModule, SleepState
from .modules.time_module import TimeModule
from .modules.weather_module import WeatherModule
from .utils.config_manager import ConfigManager
from .utils.data_manager import DataManager
from .utils.rate_limiter import RateLimiter


@register(
    "astrbot_plugin_time_weather_sleep",
    "AnteriorTAg127",
    "时间天气睡眠感知插件 - 提供拟人化的时间感知、虚拟天气系统和睡眠困倦机制",
    "v1.1.0",
)
class TimeWeatherSleepPlugin(Star):
    """时间天气睡眠感知插件主类"""

    def __init__(self, context: Context, config: AstrBotConfig | None = None):
        """
        初始化插件

        Args:
            context: AstrBot 上下文
            config: AstrBot 注入的插件配置

        Raises:
            ValueError: No plugin config was injected by the host.
        """
        super().__init__(context)

        if config is None:
            raise ValueError(
                "AstrBot did not inject plugin config for astrbot_plugin_time_weather_sleep"
            )
        self.config_manager = ConfigManager(config)

        # 初始化数据管理器
        self.data_dir = str(StarTools.get_data_dir("astrbot_plugin_time_weather_sleep"))
        self.data_manager = DataManager(self.data_dir)

        # 初始化模块
        self.time_module: TimeModule | None = None
        self.weather_module: WeatherModule | None = None
        self.sleep_module: SleepModule | None = None

        # 初始化限流器
        self._weather_llm_limiter = RateLimiter(max_calls=5, time_window=60.0)
        self._sleep_reply_lock: dict[str, asyncio.Lock] = {}

        # 睡眠期间连续消息跟踪 (session_id -> (last_sender, last_message_time))
        self._sleep_last_message_info: dict[str, tuple[str, datetime]] = {}

        # Sleep sessions restored from disk need one recovery pass to rebuild
        # their runtime stage timeline when sleep_start_time was not persisted.
        self._restored_sleep_sessions: set[str] = set()

        # Bounded pre-sleep conversation buffer (session_id -> list of message dicts).
        # Collected while awake by on_waiting_llm_request so insomnia checks and
        # today's event summary use the actual conversation preceding sleep.
        self._pre_sleep_buffers: dict[str, list[dict[str, Any]]] = {}
        self._pre_sleep_buffer_max_messages = 20
        self._pre_sleep_buffer_max_chars = 500
        self._pre_sleep_buffer_window = timedelta(minutes=30)

        # 睡眠回复已发送标记 (session_id -> bool)，入睡提示和睡眠回复各只发一次，之后静默丢弃
        self._sleep_reply_sent: dict[str, bool] = {}

        # 待注入上下文的信息（失眠/醒来等状态），由 on_waiting_llm_request 写入，
        # 由 on_llm_request 读取并追加到用户消息上下文中
        self._pending_context_injections: dict[str, str] = {}

        # L1 持久状态块签名缓存，用于变更驱动注入
        self._last_l1_sig: dict[str, str] = {}

        # L1 注入周期跟踪
        self._last_l1_inject_time: dict[str, datetime] = {}
        self._messages_since_l1: dict[str, int] = {}

        # 初始化标志
        self._initialized = False

        logger.info("时间天气睡眠感知插件已加载")

    async def initialize(self):
        """异步初始化插件"""
        if not self.config_manager.enable_plugin:
            logger.info("插件已禁用，跳过初始化")
            return

        try:
            # 初始化时间模块
            if self.config_manager.enable_time_module:
                time_config = self.config_manager.get_time_module_config()
                self.time_module = TimeModule(time_config)
                logger.debug("时间感知模块已初始化")

            # 初始化天气模块
            if self.config_manager.enable_weather_module:
                weather_config = self.config_manager.get_weather_module_config()
                self.weather_module = WeatherModule(weather_config, self.data_manager)
                self.weather_module.set_context(self.context)
                logger.debug("天气系统模块已初始化")

            # 初始化睡眠模块
            if self.config_manager.enable_sleep_module:
                sleep_config = self.config_manager.get_sleep_module_config()
                # 合并困倦因子配置
                sleep_config["tiredness_factors"] = (
                    self.config_manager.get_tiredness_factors()
                )
                self.sleep_module = SleepModule(
                    sleep_config, self.data_manager, self.context
                )
                logger.debug("睡眠困倦模块已初始化")

            self._initialized = True
            if self.sleep_module:
                restored = {
                    session_id
                    for session_id in self.sleep_module._session_states
                    if self.sleep_module.is_sleeping(session_id)
                    and self.sleep_module._session_states[session_id].get(
                        "sleep_start_time"
                    )
                    is None
                }
                self._restored_sleep_sessions.update(restored)
            logger.info("时间天气睡眠感知插件初始化完成")

        except (ValueError, KeyError, TypeError) as e:
            logger.error(f"插件初始化配置错误: {e}")
            raise
        except Exception as e:
            logger.error(f"插件初始化失败: {e}")
            raise

    def _get_session_id(self, event: AstrMessageEvent) -> str:
        """
        获取会话ID

        Args:
            event: 消息事件

        Returns:
            会话ID
        """
        return event.unified_msg_origin

    def _get_user_id(self, event: AstrMessageEvent) -> str:
        """
        获取用户ID

        Args:
            event: 消息事件

        Returns:
            用户ID
        """
        return event.get_sender_id()

    async def _get_personality_id(self, event: AstrMessageEvent) -> str | None:
        """
        获取当前会话生效的人格ID（v4.30.5 核心写入 _trace_persona_id）

        Args:
            event: 消息事件

        Returns:
            人格ID或None
        """
        try:
            personality_id = event.get_extra("_trace_persona_id")
            if personality_id:
                return personality_id
        except (AttributeError, TypeError):
            pass

        # 请求尚未经过 apply_persona（如 on_waiting_llm_request 阶段）时，
        # 按会话有效配置解析当前人格，与核心 persona.py 保持一致。
        persona_manager = getattr(self.context, "persona_manager", None)
        if persona_manager is None:
            return None
        try:
            persona_id, _, _ = await persona_manager.resolve_selected_persona(
                umo=event.unified_msg_origin,
                platform_name=event.get_platform_name(),
            )
            return persona_id
        except Exception as e:
            logger.debug(f"解析当前人格ID失败: {e}")
            return None

    async def _get_personality_description(self, event: AstrMessageEvent) -> str:
        """
        获取当前人格的角色设定（persona["prompt"]），用于失眠判断与梦境生成

        Args:
            event: 消息事件

        Returns:
            人格设定文本，未找到时返回空字符串
        """
        persona_manager = getattr(self.context, "persona_manager", None)
        if persona_manager is None:
            return ""
        try:
            personality_id = await self._get_personality_id(event)
            (
                _,
                _,
                use_webchat_special_default,
            ) = await persona_manager.resolve_selected_persona(
                umo=event.unified_msg_origin,
                platform_name=event.get_platform_name(),
            )
            persona = persona_manager.get_persona_v3_by_id(personality_id)
            if persona:
                return persona.get("prompt") or ""

            # WebChat implicit default persona resolves to _chatui_default_ with
            # persona=None; core injects CHATUI_SPECIAL_DEFAULT_PERSONA_PROMPT
            # when enable_default_system_prompt is not False.
            if (
                use_webchat_special_default
                and personality_id == "_chatui_default_"
                and event.get_extra("enable_default_system_prompt") is not False
            ):
                return CHATUI_SPECIAL_DEFAULT_PERSONA_PROMPT.strip()
            return ""
        except (AttributeError, TypeError, KeyError) as e:
            logger.debug(f"获取角色设定失败: {e}")
            return ""

    async def _should_process(self, event: AstrMessageEvent) -> bool:
        """
        检查是否应该处理该消息

        Args:
            event: 消息事件

        Returns:
            是否应该处理
        """
        if not self._initialized:
            return False

        if not self.config_manager.enable_plugin:
            return False

        session_id = self._get_session_id(event)
        personality_id = await self._get_personality_id(event)

        # 检查人格过滤
        if not self.config_manager.is_personality_allowed(personality_id):
            if self.config_manager.debug_mode:
                logger.debug(f"人格 {personality_id} 被过滤")
            return False

        # 检查会话过滤
        if not self.config_manager.is_session_allowed(session_id):
            if self.config_manager.debug_mode:
                logger.debug(f"会话 {session_id} 被过滤")
            return False

        return True

    def _compute_l1_signature(self, session_id: str) -> str:
        """
        计算 L1 持久状态块的签名，用于变更检测

        Args:
            session_id: 会话ID

        Returns:
            签名字符串，格式: "season|weather_name|tiredness_level|grumpy_active|time_period"
        """
        season = "none"
        weather_name = "none"
        tiredness_level = "none"
        grumpy_active = "False"
        time_period = ""

        if self.weather_module:
            season = self.weather_module.get_current_season()
            weather_name = self.weather_module.get_current_weather(session_id)

        if self.sleep_module:
            tl = self.sleep_module.get_tiredness_level(session_id)
            tiredness_level = tl if tl else "none"
            is_grumpy, _ = self.sleep_module.is_grumpy_active(session_id)
            grumpy_active = str(is_grumpy)

        if self.config_manager.injection_include_time_in_l1 and self.time_module:
            time_period = self.time_module.get_fuzzy_time().get("period", "")

        sig = f"{season}|{weather_name}|{tiredness_level}|{grumpy_active}"
        if time_period:
            sig += f"|{time_period}"
        return sig

    _TWS_STATE_BLOCK_RE = re.compile(
        r"<<<TWS_STATE>>>.*?<<</TWS_STATE>>>", flags=re.DOTALL
    )
    _TWS_TAG_BLOCK_RE = re.compile(r"<<<TWS_TAG>>>.*?<<</TWS_TAG>>>", flags=re.DOTALL)
    _TWS_MARKER_BLOCK_RE = re.compile(
        r"<<<(?:TWS_STATE|TWS_TAG)>>>.*?<<</(?:TWS_STATE|TWS_TAG)>>>",
        flags=re.DOTALL,
    )

    def _strip_l1_blocks_from_contexts(self, contexts: list[dict]) -> int:
        """
        Remove stale L1 persistent state blocks from conversation contexts.

        Only removes marker-wrapped L1 segments, preserving surrounding text in
        the same message or content part. New marker blocks injected into
        ``extra_user_content_parts`` are not in ``contexts`` yet.

        Args:
            contexts: LLM request context list, modified in place.

        Returns:
            Number of valid L1 blocks removed.
        """
        removed = 0
        for ctx in contexts:
            content = ctx.get("content")
            if isinstance(content, str) and "<<<TWS_STATE>>>" in content:
                matches = list(self._TWS_STATE_BLOCK_RE.finditer(content))
                removed += len(matches)
                ctx["content"] = self._TWS_STATE_BLOCK_RE.sub("", content)
            elif isinstance(content, list):
                new_content: list = []
                for part in content:
                    text = (
                        part.get("text")
                        if isinstance(part, dict)
                        else getattr(part, "text", None)
                    )
                    if isinstance(text, str) and "<<<TWS_STATE>>>" in text:
                        matches = list(self._TWS_STATE_BLOCK_RE.finditer(text))
                        removed += len(matches)
                        text = self._TWS_STATE_BLOCK_RE.sub("", text)
                        if isinstance(part, dict):
                            part = {**part, "text": text}
                        else:
                            part = copy.copy(part)
                            part.text = text
                    new_content.append(part)
                ctx["content"] = new_content
        return removed

    def _count_valid_l1_in_contexts(self, contexts: list[dict]) -> int:
        """Count complete ``<<<TWS_STATE>>>...<<</TWS_STATE>>>`` blocks in contexts."""
        count = 0
        for ctx in contexts:
            content = ctx.get("content")
            if isinstance(content, str):
                count += len(self._TWS_STATE_BLOCK_RE.findall(content))
            elif isinstance(content, list):
                for part in content:
                    text = (
                        part.get("text")
                        if isinstance(part, dict)
                        else getattr(part, "text", None)
                    )
                    if isinstance(text, str):
                        count += len(self._TWS_STATE_BLOCK_RE.findall(text))
        return count

    @classmethod
    def _strip_marker_segments(cls, text: str) -> str:
        """Remove only TWS markers with their closing tags, keeping other text."""
        return cls._TWS_MARKER_BLOCK_RE.sub("", text)

    async def _build_l1_block(self, session_id: str) -> str:
        """
        构建 L1 持久状态块内容（不含标记）

        包含季节、天气完整描述、困倦等级、起床气（不含 remaining 计数）。
        天气 LLM 风格走限流器，限流时回退默认风格。

        Args:
            session_id: 会话ID

        Returns:
            L1 块文本内容，空串表示不注入
        """
        parts = []

        # 时段信息（最前面，若启用）
        if self.config_manager.injection_include_time_in_l1 and self.time_module:
            period = self.time_module.get_fuzzy_time().get("period", "")
            if period:
                parts.append(f"当前时段：{period}")

        # 季节提示词
        if self.weather_module:
            season_prompt = self.weather_module.generate_season_prompt()
            if season_prompt:
                parts.append(season_prompt)

        # 天气提示词（使用 LLM 风格，限流回退默认）
        if self.weather_module:
            if await self._weather_llm_limiter.acquire():
                weather_prompt = (
                    await self.weather_module.generate_weather_prompt_with_style(
                        session_id
                    )
                )
            else:
                weather_prompt = self.weather_module.generate_weather_prompt(session_id)
            if weather_prompt:
                parts.append(weather_prompt)

        # 困倦等级描述
        if self.sleep_module:
            tiredness_level = self.sleep_module.get_tiredness_level(session_id)
            if tiredness_level == "mild":
                parts.append("你感到有些困倦，说话可以稍微慢一点。")
            elif tiredness_level == "significant":
                parts.append("你感到很困，回复慵懒、偶尔打哈欠。")
            elif tiredness_level == "extreme":
                parts.append("你极度困倦，回复极短或语无伦次。")

        # 起床气描述（不含 remaining 计数）
        if self.sleep_module:
            is_grumpy, _ = self.sleep_module.is_grumpy_active(session_id)
            if is_grumpy:
                parts.append("你刚醒来还有起床气，回复带有烦躁/抱怨语气。")

        return "\n\n".join(parts)

    def _build_l2_tag(self, session_id: str, message_str: str) -> str:
        """
        构建 L2 状态名标签内容（不含标记）

        包含状态名标签、按需精确时间、一次性事件叙述。

        Args:
            session_id: 会话ID
            message_str: 用户消息文本

        Returns:
            L2 标签文本内容，空串表示不注入
        """
        parts = []

        # 状态名标签: [{时段}|{天气名}|{睡眠状态}(|起床气{remaining}轮)]
        tag_parts = []

        # 时段
        if self.time_module:
            fuzzy = self.time_module.get_fuzzy_time()
            period = fuzzy.get("period", "")
            if period:
                tag_parts.append(period)

        # 天气名
        if self.weather_module:
            weather_name = self.weather_module.get_current_weather(session_id)
            tag_parts.append(weather_name)

        # 睡眠状态
        if self.sleep_module:
            tiredness_level = self.sleep_module.get_tiredness_level(session_id)
            sleep_state_map = {
                None: "清醒",
                "mild": "微困",
                "significant": "困倦",
                "extreme": "很困",
            }
            sleep_state = sleep_state_map.get(tiredness_level, "清醒")
            tag_parts.append(sleep_state)

            # 起床气（含 remaining）
            is_grumpy, remaining = self.sleep_module.is_grumpy_active(session_id)
            if is_grumpy:
                tag_parts.append(f"起床气{remaining}轮")

        if tag_parts:
            parts.append("[" + "|".join(tag_parts) + "]")

        # 精确时间（按需）
        if self.time_module and self.time_module.contains_time_query(message_str):
            time_injection = self.time_module.get_time_injection_text()
            if time_injection:
                parts.append(time_injection)

        # 一次性事件叙述（失眠/醒来等）
        pending = self._pending_context_injections.pop(session_id, "")
        if pending:
            parts.append(pending)

        return "\n".join(parts)

    def _inject_block(
        self,
        req: ProviderRequest,
        text: str,
        marker_open: str,
        marker_close: str,
        persistent: bool = False,
    ):
        """
        将标记块注入到 req.extra_user_content_parts

        Args:
            req: LLM 请求对象
            text: 块内容文本
            marker_open: 开标记
            marker_close: 闭标记
            persistent: When True, keep the block in conversation history
        """
        part = TextPart(text=f"{marker_open}\n{text}\n{marker_close}")
        if not persistent:
            part.mark_as_temp()
        req.extra_user_content_parts.append(part)

    def _record_pre_sleep_message(
        self, session_id: str, message_content: str, sender: str
    ):
        """
        Append an awake conversation turn to the bounded pre-sleep buffer.

        Args:
            session_id: Unified message origin of the session.
            message_content: Plain text of the user message.
            sender: Display name of the sender.
        """
        content = (message_content or "").strip()
        if not content or content.startswith("/"):
            return

        now = datetime.now()
        buffer = self._pre_sleep_buffers.setdefault(session_id, [])
        cutoff = now - self._pre_sleep_buffer_window
        buffer[:] = [
            item
            for item in buffer
            if isinstance(item.get("time"), datetime) and item["time"] >= cutoff
        ]

        buffer.append(
            {
                "content": content[: self._pre_sleep_buffer_max_chars],
                "time": now,
                "sender": sender,
            }
        )
        del buffer[: -self._pre_sleep_buffer_max_messages]

    def _consume_pre_sleep_messages(self, session_id: str) -> list[dict[str, Any]]:
        """
        Take the current awake conversation buffer for handoff to SleepModule.

        Args:
            session_id: Unified message origin of the session.

        Returns:
            Copied message list, cleared from the in-memory buffer.
        """
        return self._pre_sleep_buffers.pop(session_id, [])

    def _recover_restored_sleep_session(self, session_id: str):
        """
        Rebuild sleep timing for a session restored from disk without a start time.

        Old persisted sleep_state_data omits sleep_start_time, planned_wake_time,
        and sleep_stage_timeline. Regenerate them from the current clock so the
        sleep stage machine does not force an immediate wake on the next message.

        Args:
            session_id: Unified message origin of the restored sleeping session.
        """
        if session_id not in self._restored_sleep_sessions:
            return
        self._restored_sleep_sessions.discard(session_id)
        if not self.sleep_module or not self.sleep_module.is_sleeping(session_id):
            return

        state = self.sleep_module._get_session_state(session_id)
        if state.get("sleep_start_time") is not None:
            return

        now = datetime.now()
        sleep_type = "nap" if state["sleep_state"] == SleepState.NAPPING else "night"
        quality = state.get("sleep_quality", 1.0) or 1.0
        duration = (
            self.sleep_module.nap_duration
            if sleep_type == "nap"
            else max(
                self.sleep_module.min_night_sleep * 60,
                min(
                    self.sleep_module.max_night_sleep * 60,
                    int(8 * 60 * quality),
                ),
            )
        )
        state["sleep_start_time"] = now
        state["planned_wake_time"] = now + timedelta(minutes=duration)
        state["sleep_stage_timeline"] = self.sleep_module._generate_sleep_timeline(
            duration, sleep_type
        )
        state["message_queue"] = []
        state["dreams"] = []
        self.sleep_module._save_session_state(session_id, state)
        logger.info(
            f"Recovered runtime sleep timing for session {session_id} "
            f"after restart (duration={duration}min)"
        )

    @filter.on_llm_request()
    async def on_llm_request(self, event: AstrMessageEvent, req: ProviderRequest):
        """
        在LLM请求前注入分层感知上下文

        L1 持久状态块(<<<TWS_STATE>>>): 变更驱动注入，替换旧块，持久化。
        L2 状态名标签(<<<TWS_TAG>>>): 每轮注入，标记临时不持久化，
        on_agent_done 兜底剥离旧历史中的标记。

        Args:
            event: 消息事件
            req: LLM请求对象
        """
        if not await self._should_process(event):
            return

        session_id = self._get_session_id(event)

        try:
            # 检查睡眠状态
            if self.sleep_module and self.sleep_module.is_sleeping(session_id):
                self._recover_restored_sleep_session(session_id)
                # 睡眠期间终止事件传播，阻止LLM请求
                event.stop_event()
                return

            # L1 持久状态块：变更驱动注入 + 周期强制刷新
            if (
                self.weather_module
                or self.sleep_module
                or (
                    self.time_module
                    and self.config_manager.injection_include_time_in_l1
                )
            ):
                # Replace semantics: refresh only when the state signature
                # changed or the configured interval elapsed. If history was
                # cleared (/reset or compression) and no valid L1 block remains,
                # re-inject the cached block without rebuilding it.
                has_valid_l1 = self._count_valid_l1_in_contexts(req.contexts) > 0
                sig = self._compute_l1_signature(session_id)
                # 消息计数：每轮递增
                msgs_since = self._messages_since_l1.get(session_id, 0) + 1
                self._messages_since_l1[session_id] = msgs_since

                sig_changed = sig != self._last_l1_sig.get(session_id)
                msg_interval = self.config_manager.injection_force_refresh_messages
                time_interval = self.config_manager.injection_force_refresh_minutes
                msg_reached = msg_interval > 0 and msgs_since >= msg_interval
                last_inject = self._last_l1_inject_time.get(session_id)
                time_reached = time_interval > 0 and (
                    last_inject is None
                    or (datetime.now() - last_inject).total_seconds() / 60
                    >= time_interval
                )

                if sig_changed or msg_reached or time_reached:
                    self._strip_l1_blocks_from_contexts(req.contexts)
                    should_inject_l1 = True
                else:
                    # Preserve a valid block already in history; re-inject only
                    # when history was cleared (/reset or compression).
                    should_inject_l1 = not has_valid_l1

                if should_inject_l1:
                    l1_text = await self._build_l1_block(session_id)
                    if l1_text:
                        self._inject_block(
                            req,
                            l1_text,
                            "<<<TWS_STATE>>>",
                            "<<</TWS_STATE>>>",
                            persistent=True,
                        )
                        if self.config_manager.debug_mode:
                            logger.debug(f"已注入 L1 状态块: {l1_text[:100]}...")
                    self._last_l1_sig[session_id] = sig
                    self._last_l1_inject_time[session_id] = datetime.now()
                    self._messages_since_l1[session_id] = 0

            # L2 状态名标签：每轮注入，on_agent_done 剥离
            l2_text = self._build_l2_tag(session_id, event.message_str)
            if l2_text:
                self._inject_block(req, l2_text, "<<<TWS_TAG>>>", "<<</TWS_TAG>>>")
                if self.config_manager.debug_mode:
                    logger.debug(f"已注入 L2 标签: {l2_text[:100]}...")

            # 起床气副作用：每轮递减（无论是否注入 L1/L2）
            if self.sleep_module:
                self.sleep_module.decrement_grumpy_rounds(session_id)

        except (AttributeError, KeyError, TypeError) as e:
            logger.error(f"注入系统提示词时配置错误: {e}")
        except Exception as e:
            logger.error(f"注入系统提示词时出错: {e}")

    @filter.on_waiting_llm_request()
    async def on_waiting_llm_request(self, event: AstrMessageEvent):
        """
        在等待LLM请求时处理睡眠和困倦逻辑

        Args:
            event: 消息事件
        """
        if not await self._should_process(event):
            return

        session_id = self._get_session_id(event)
        message_content = event.message_str

        # Collect awake conversation only after confirming the session is allowed
        # and not sleeping; queue_message() is for messages received during sleep.
        try:
            # 检查睡眠状态
            if self.sleep_module and self.sleep_module.is_sleeping(session_id):
                self._recover_restored_sleep_session(session_id)
                # Stop event propagation before prepare_agent_input runs.
                event.stop_event()
                # 睡眠期间的消息处理
                await self._handle_sleep_message(event, session_id, message_content)
                return

            self._record_pre_sleep_message(
                session_id, message_content, event.get_sender_name()
            )

            # 更新天气
            if self.weather_module:
                old_weather = self.weather_module.get_current_weather(session_id)
                new_weather, changed = self.weather_module.update_weather(session_id)
                if changed:
                    logger.debug(
                        f"[WeatherModule] 会话 {session_id} "
                        f"天气变化: {old_weather} -> {new_weather}"
                    )
                    if self.config_manager.debug_mode:
                        logger.debug(
                            f"会话 {session_id} "
                            f"天气变为: {new_weather}，将触发LLM风格指令生成"
                        )

            # 获取情绪参数用于困倦计算
            vitality = 60
            weather_coefficient = 1.0
            if self.weather_module:
                weather = self.weather_module.get_current_weather(session_id)
                emotion = self.weather_module.get_emotion_params(weather)
                vitality = emotion.get("vitality", 60)
                weather_coefficient = self.weather_module.get_weather_coefficient(
                    weather
                )

            # 获取情绪参数用于睡眠质量计算
            melancholy = 0
            anxiety = 0
            if self.weather_module:
                weather = self.weather_module.get_current_weather(session_id)
                emotion = self.weather_module.get_emotion_params(weather)
                melancholy = 50 if emotion.get("emotion") == "惆怅" else 0
                anxiety = 50 if emotion.get("emotion") == "焦躁" else 0

            # 更新困倦指数
            if self.sleep_module:
                tiredness = self.sleep_module.update_tiredness(
                    session_id,
                    is_reply=False,
                    vitality=vitality,
                    weather_coefficient=weather_coefficient,
                )

                # 检查是否需要尝试入睡（困倦>=100才进入睡眠）
                if tiredness >= self.sleep_module.sleep_threshold:
                    # 获取角色设定用于失眠判断
                    personality = await self._get_personality_description(event)

                    # Hand off the buffered awake conversation to SleepModule
                    # before try_sleep decides between insomnia and sleep.
                    self.sleep_module.set_pre_sleep_messages(
                        session_id, self._consume_pre_sleep_messages(session_id)
                    )

                    # 传入额外参数用于睡眠质量计算和失眠判断
                    sleep_state, msg = await self.sleep_module.try_sleep(
                        session_id,
                        weather=self.weather_module.get_current_weather(session_id)
                        if self.weather_module
                        else "晴",
                        vitality=vitality,
                        melancholy=melancholy,
                        anxiety=anxiety,
                        personality=personality,
                    )

                    if sleep_state == SleepState.INSOMNIA:
                        # 失眠了，将失眠信息注入上下文，由 LLM 自然融入回复
                        insomnia_reason = msg if msg else "失眠了，睡不着"
                        self._pending_context_injections[session_id] = (
                            f"你现在失眠了，{insomnia_reason}。请在回复中自然地体现这个状态。"
                        )
                        # 不阻止事件，继续正常对话
                        return

                    if sleep_state in [SleepState.SLEEPING, SleepState.NAPPING]:
                        # 进入睡眠，发送提示（只发送一次）
                        # 重置睡眠回复标记，确保本次睡眠可以发一次回复
                        self._sleep_reply_sent.pop(session_id, None)
                        self._pre_sleep_buffers.pop(session_id, None)
                        await event.send(
                            MessageChain([Plain("哈欠...好困，我先睡一会儿...Zzz")])
                        )
                        # 阻止后续LLM请求
                        event.stop_event()
                        return

        except (AttributeError, KeyError, TypeError) as e:
            logger.error(f"处理消息时配置错误: {e}")
        except Exception as e:
            logger.error(f"处理消息时出错: {e}")

    async def _handle_sleep_message(
        self, event: AstrMessageEvent, session_id: str, message_content: str
    ):
        """
        处理睡眠期间的消息

        Args:
            event: 消息事件
            session_id: 会话ID
            message_content: 消息内容
        """
        try:
            # 将消息加入队列
            self.sleep_module.queue_message(
                session_id,
                {
                    "content": message_content,
                    "time": datetime.now(),
                    "sender": event.get_sender_name(),
                },
            )

            # 获取当前天气用于噩梦检查
            current_weather = "晴"
            if self.weather_module:
                current_weather = self.weather_module.get_current_weather(session_id)

            # 判断是否为连续消息（同一发送者在30秒内的消息）
            current_time = datetime.now()
            sender = event.get_sender_name()
            last_info = self._sleep_last_message_info.get(session_id)
            is_consecutive = False
            if last_info:
                last_sender, last_time = last_info
                if (
                    last_sender == sender
                    and (current_time - last_time).total_seconds() < 30
                ):
                    is_consecutive = True
            self._sleep_last_message_info[session_id] = (sender, current_time)

            # 检查是否应该醒来
            should_wake, reason = self.sleep_module.check_wake_up(
                session_id,
                message_content,
                is_consecutive=is_consecutive,
                weather=current_weather,
            )

            if should_wake:
                # 获取角色设定用于梦境生成
                personality = await self._get_personality_description(event)

                # 醒来流程（异步，包含梦境生成）
                wake_info = await self.sleep_module.wake_up(
                    session_id,
                    interrupted=(reason in ["被吵醒", "噩梦惊醒"]),
                    personality=personality,
                    weather=current_weather,
                )

                # 构建醒来内部上下文（指令体，明确禁止 LLM 原样复述，防止内心话泄露）
                context_lines = []

                if wake_info["nightmare_wake"]:
                    context_lines.append("- 唤醒情境：从噩梦中惊醒，感到惊恐")
                elif wake_info["grumpy"]:
                    context_lines.append("- 唤醒情境：被吵醒，有起床气，感到烦躁")
                else:
                    context_lines.append("- 唤醒情境：刚从睡眠中自然醒来")

                if wake_info.get("message_summary"):
                    context_lines.append(
                        f"- 睡眠期间消息摘要：{wake_info['message_summary']}"
                    )

                dream = wake_info.get("dream")
                if dream:
                    dream_content = dream["content"]
                    if wake_info["nightmare_wake"] or dream.get("is_nightmare"):
                        context_lines.append(f"- 噩梦记忆：梦见{dream_content}")
                    else:
                        context_lines.append(f"- 梦境记忆：依稀记得梦到{dream_content}")
                elif (
                    wake_info.get("has_dream") is False
                    and wake_info["sleep_duration"] >= 1.5
                ):
                    context_lines.append("- 梦境记忆：睡得很沉，什么都不记得了")

                header = "【系统内部上下文】以下为角色刚醒来时的内心背景，仅供你理解角色状态，严禁在回复中直接复述、引用或转述以下任何内容："
                footer = "请以角色身份自然回复用户，将上述状态体现在语气与反应中，但不要陈述上述信息本身。"
                self._pending_context_injections[session_id] = (
                    header + "\n" + "\n".join(context_lines) + "\n" + footer
                )
                # 重置睡眠回复标记，为下次睡眠做准备
                self._sleep_reply_sent.pop(session_id, None)
            else:
                # 继续睡眠 - 使用锁避免并发回复
                await self._send_sleep_reply(event, session_id)

        except (AttributeError, KeyError, TypeError) as e:
            logger.error(f"处理睡眠消息时配置错误: {e}")
        except Exception as e:
            logger.error(f"处理睡眠消息时出错: {e}")

    async def _send_sleep_reply(self, event: AstrMessageEvent, session_id: str):
        """
        发送睡眠回复（仅发送一次，后续静默丢弃）

        Args:
            event: 消息事件
            session_id: 会话ID
        """
        # 已发送过睡眠回复，静默丢弃
        if self._sleep_reply_sent.get(session_id, False):
            return

        async with self._sleep_reply_lock.setdefault(session_id, asyncio.Lock()):
            # 双重检查
            if self._sleep_reply_sent.get(session_id, False):
                return

            self._sleep_reply_sent[session_id] = True

            # 获取随机睡眠回复
            if self.sleep_module:
                reply = self.sleep_module.get_random_sleep_reply()
            else:
                reply = "Zzz..."

            await event.send(MessageChain([Plain(reply)]))

    @filter.on_llm_response()
    async def on_llm_response(self, event: AstrMessageEvent, resp: LLMResponse):
        """
        在LLM响应后更新困倦指数或替换为睡眠回复

        Args:
            event: 消息事件
            resp: LLM响应对象
        """
        if not await self._should_process(event):
            return

        session_id = self._get_session_id(event)

        try:
            if self.sleep_module and self.sleep_module.is_sleeping(session_id):
                # 睡眠期间，替换LLM响应为睡眠提示
                resp.completion_text = self.sleep_module.get_random_sleep_reply()
                return

            if self.sleep_module:
                # 获取情绪参数
                vitality = 60
                weather_coefficient = 1.0
                if self.weather_module:
                    weather = self.weather_module.get_current_weather(session_id)
                    emotion = self.weather_module.get_emotion_params(weather)
                    vitality = emotion.get("vitality", 60)
                    weather_coefficient = self.weather_module.get_weather_coefficient(
                        weather
                    )

                # 更新困倦指数（Bot回复后）
                self.sleep_module.update_tiredness(
                    session_id,
                    is_reply=True,
                    vitality=vitality,
                    weather_coefficient=weather_coefficient,
                )

            # 防御：清理 LLM 可能复述的内部标记块（与模块开关无关，始终执行）
            if resp.completion_text:
                cleaned = self._strip_marker_segments(resp.completion_text)
                if cleaned != resp.completion_text:
                    resp.completion_text = cleaned

        except (AttributeError, KeyError, TypeError) as e:
            logger.error(f"更新困倦指数时配置错误: {e}")
        except Exception as e:
            logger.error(f"更新困倦指数时出错: {e}")

    @filter.on_agent_done()
    async def on_agent_done(
        self,
        event: AstrMessageEvent,
        run_context: ContextWrapper[AstrAgentContext],
        response: LLMResponse | None,
    ):
        """
        在 Agent 完成后剥离 L2 标签(<<<TWS_TAG>>>)与历史中的旧 L1 状态块(<<<TWS_STATE>>>)

        遍历 run_context.messages，删除/移除标记的 content part 或文本段。
        只保留当前轮最新注入的一份 <<<TWS_STATE>>> 块，不删整条 Message。

        Args:
            event: 消息事件
            run_context: Agent 运行上下文
            response: LLM 响应
        """
        seen_l1 = False
        for msg in reversed(run_context.messages):
            content = msg.content

            if isinstance(content, list):
                new_content = []
                matches = [
                    idx
                    for idx, part in enumerate(content)
                    if isinstance(
                        part.get("text")
                        if isinstance(part, dict)
                        else getattr(part, "text", None),
                        str,
                    )
                    and self._TWS_STATE_BLOCK_RE.search(
                        part["text"] if isinstance(part, dict) else part.text
                    )
                ]
                keep_idx = None if seen_l1 or not matches else matches[-1]
                for idx, part in enumerate(content):
                    text = (
                        part.get("text")
                        if isinstance(part, dict)
                        else getattr(part, "text", None)
                    )
                    if not isinstance(text, str):
                        new_content.append(part)
                        continue
                    cleaned = self._strip_marker_segments(text)
                    if idx in matches and idx == keep_idx:
                        block = self._TWS_STATE_BLOCK_RE.search(text)
                        if block is not None:
                            cleaned = (
                                self._strip_marker_segments(text[: block.start()])
                                + block.group(0)
                                + self._strip_marker_segments(text[block.end() :])
                            )
                    if cleaned:
                        if cleaned != text:
                            if isinstance(part, dict):
                                part = {**part, "text": cleaned}
                            else:
                                part = copy.copy(part)
                                part.text = cleaned
                        new_content.append(part)
                if keep_idx is not None:
                    seen_l1 = True
                if len(new_content) != len(content):
                    msg.content = new_content

            elif isinstance(content, str):
                matches = list(self._TWS_STATE_BLOCK_RE.finditer(content))
                keep = None if seen_l1 or not matches else matches[-1]
                parts = []
                last = 0
                for match in matches:
                    parts.append(
                        self._strip_marker_segments(content[last : match.start()])
                    )
                    if match is keep:
                        parts.append(match.group(0))
                    last = match.end()
                parts.append(self._strip_marker_segments(content[last:]))
                stripped = "".join(parts)
                if keep is not None:
                    seen_l1 = True
                if stripped != content:
                    msg.content = stripped

    # ==================== LLM 工具 ====================

    @filter.llm_tool(name="get_current_time")
    async def get_current_time_tool(self, event: AstrMessageEvent) -> str:
        """获取当前的精确时间。当模型在对话中需要知道准确时间时调用此工具。

        Returns:
            精确的当前时间字符串，包含日期、时间和星期。
        """
        if not self.time_module:
            return "时间模块未启用，无法获取时间。"

        try:
            accurate_time = self.time_module.get_accurate_time()
            fuzzy = self.time_module.get_fuzzy_time()
            return (
                f"当前精确时间：{accurate_time}\n"
                f"当前时段：{fuzzy['period']}，大约{fuzzy['time']}"
            )
        except Exception as e:
            logger.error(f"获取当前时间时出错: {e}")
            return f"获取时间时出错: {e}"

    # ==================== 管理员命令 ====================

    @filter.command("感知状态")
    @filter.permission_type(filter.PermissionType.ADMIN)
    async def status_command(self, event: AstrMessageEvent):
        """
        查看当前会话的感知状态

        用法: /感知状态
        """
        if not self.config_manager.enable_admin_commands:
            return

        session_id = self._get_session_id(event)
        logger.debug(f"[StatusCommand] 会话ID: {session_id}")

        try:
            status_parts = ["=== 当前会话感知状态 ==="]

            # 时间信息
            if self.time_module:
                time_info = self.time_module.get_current_time_info()
                status_parts.append(
                    f"📅 时间: {time_info['date']} {time_info['weekday']}"
                )
                status_parts.append(
                    f"⏰ 时段: {time_info['period']}{time_info['time']}"
                )

            # 天气信息
            if self.weather_module:
                weather_info = self.weather_module.get_session_weather_info(session_id)
                status_parts.append(f"🌤 天气: {weather_info['current_weather']}")
                status_parts.append(f"😊 情绪: {weather_info['emotion']['emotion']}")
                status_parts.append(f"⚡ 活力: {weather_info['emotion']['vitality']}")

            # 睡眠信息
            if self.sleep_module:
                sleep_info = self.sleep_module.get_session_sleep_info(session_id)
                logger.debug(f"[StatusCommand] 当前困倦指数: {sleep_info['tiredness']}")
                status_parts.append(f"😴 困倦指数: {sleep_info['tiredness']}")
                status_parts.append(f"💤 睡眠状态: {sleep_info['sleep_state']}")
                if sleep_info["is_sleeping"]:
                    status_parts.append(
                        f"📊 睡眠质量: {sleep_info['sleep_quality']:.2f}"
                    )
                    status_parts.append(
                        f"💬 待处理消息: {sleep_info['messages_queued']}"
                    )

            yield event.plain_result("\n".join(status_parts))

        except (AttributeError, KeyError, TypeError) as e:
            logger.error(f"获取状态时配置错误: {e}")
            yield event.plain_result(f"获取状态时出错: {e}")
        except Exception as e:
            logger.error(f"获取状态时出错: {e}")
            yield event.plain_result(f"获取状态时出错: {e}")

    @filter.command("感知设置")
    @filter.permission_type(filter.PermissionType.ADMIN)
    async def set_command(self, event: AstrMessageEvent):
        """
        设置当前会话的感知状态

        用法: /感知设置 困倦 50
              /感知设置 天气 小雨
              /感知设置 睡眠 开
              /感知设置 睡眠 关
        """
        if not self.config_manager.enable_admin_commands:
            return

        session_id = self._get_session_id(event)
        logger.debug(f"[SetCommand] 会话ID: {session_id}")

        # 解析命令参数
        args = event.message_str.split()
        if len(args) < 3:
            yield event.plain_result(
                "用法: /感知设置 <参数> <值>\n参数: 困倦/天气/睡眠"
            )
            return

        param = args[1]
        value = args[2]

        try:
            if param == "困倦":
                if not self.sleep_module:
                    yield event.plain_result("睡眠模块未启用。")
                    return
                tiredness = int(value)
                old_tiredness = self.sleep_module.get_tiredness(session_id)
                self.sleep_module.set_tiredness(session_id, tiredness)
                new_tiredness = self.sleep_module.get_tiredness(session_id)
                logger.debug(
                    f"[SetCommand] 设置困倦指数: "
                    f"{old_tiredness} -> {new_tiredness} (目标: {tiredness})"
                )
                yield event.plain_result(
                    f"已将困倦指数设置为 {tiredness} (原值: {old_tiredness})"
                )

            elif param == "天气":
                if not self.weather_module:
                    yield event.plain_result("天气模块未启用。")
                    return
                if await self.weather_module.set_weather(session_id, value):
                    yield event.plain_result(f"已将天气设置为 {value}")
                else:
                    yield event.plain_result(f"无效的天气: {value}")

            elif param == "睡眠":
                if not self.sleep_module:
                    yield event.plain_result("睡眠模块未启用。")
                    return
                if value in ["开", "on", "1", "true"]:
                    self.sleep_module.force_sleep(session_id)
                    self._sleep_reply_sent.pop(session_id, None)
                    yield event.plain_result("已进入睡眠状态")
                elif value in ["关", "off", "0", "false"]:
                    await self.sleep_module.force_wake(session_id)
                    self._sleep_reply_sent.pop(session_id, None)
                    yield event.plain_result("已强制唤醒")
                else:
                    yield event.plain_result("无效的值，请使用 开/关")

            else:
                yield event.plain_result(f"未知参数: {param}")

        except (ValueError, KeyError, TypeError) as e:
            logger.error(f"设置状态时配置错误: {e}")
            yield event.plain_result(f"设置状态时出错: {e}")
        except Exception as e:
            logger.error(f"设置状态时出错: {e}")
            yield event.plain_result(f"设置状态时出错: {e}")

    @filter.command("感知重置")
    @filter.permission_type(filter.PermissionType.ADMIN)
    async def reset_command(self, event: AstrMessageEvent):
        """
        重置当前会话的所有感知状态

        用法: /感知重置
        """
        if not self.config_manager.enable_admin_commands:
            return

        session_id = self._get_session_id(event)

        try:
            # 重置天气状态（内存和数据管理器）
            if self.weather_module:
                self.weather_module._session_states.pop(session_id, None)
                if self.data_manager:
                    self.data_manager.update_session_data(
                        session_id, "weather_state", {}
                    )

            # 重置睡眠状态（内存和数据管理器）
            if self.sleep_module:
                self.sleep_module._session_states.pop(session_id, None)
                if self.data_manager:
                    self.data_manager.update_session_data(
                        session_id, "sleep_state_data", {}
                    )

            yield event.plain_result("已重置当前会话的所有感知状态。")

        except OSError as e:
            logger.error(f"重置状态时IO错误: {e}")
            yield event.plain_result(f"重置状态时出错: {e}")
        except Exception as e:
            logger.error(f"重置状态时出错: {e}")
            yield event.plain_result(f"重置状态时出错: {e}")

    async def terminate(self):
        """插件销毁时调用"""
        # 刷新所有待保存的数据
        if self.data_manager:
            await self.data_manager.flush()
        logger.info("时间天气睡眠感知插件已卸载")
