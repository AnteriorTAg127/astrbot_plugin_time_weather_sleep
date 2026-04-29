"""
时间天气睡眠感知插件

为Bot提供拟人化的时间感知、虚拟天气系统和睡眠困倦机制。
"""

import asyncio
from datetime import datetime

from astrbot.api import logger
from astrbot.api.event import AstrMessageEvent, MessageChain, filter
from astrbot.api.message_components import Plain
from astrbot.api.provider import LLMResponse, ProviderRequest
from astrbot.api.star import Context, Star, StarTools, register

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

    def __init__(self, context: Context):
        """
        初始化插件

        Args:
            context: AstrBot 上下文
        """
        super().__init__(context)

        # 获取配置
        config = context.get_config()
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
        self._sleep_reply_pending: dict[str, bool] = {}

        # 睡眠期间连续消息跟踪 (session_id -> (last_sender, last_message_time))
        self._sleep_last_message_info: dict[str, tuple[str, datetime]] = {}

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

    def _get_personality_id(self, event: AstrMessageEvent) -> str | None:
        """
        获取当前人格ID

        Args:
            event: 消息事件

        Returns:
            人格ID或None
        """
        # 从上下文中获取人格信息
        try:
            # 尝试从上下文中获取当前人格
            if hasattr(event, "extra") and event.extra:
                return event.extra.get("personality_id")
        except (AttributeError, TypeError):
            pass
        return None

    def _should_process(self, event: AstrMessageEvent) -> bool:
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
        personality_id = self._get_personality_id(event)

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

    @filter.on_llm_request()
    async def on_llm_request(self, event: AstrMessageEvent, req: ProviderRequest):
        """
        在LLM请求前注入系统提示词

        Args:
            event: 消息事件
            req: LLM请求对象
        """
        if not self._should_process(event):
            return

        session_id = self._get_session_id(event)

        try:
            # 检查睡眠状态
            if self.sleep_module and self.sleep_module.is_sleeping(session_id):
                # 睡眠期间终止事件传播，阻止LLM请求
                event.stop_event()
                return

            # 构建动态提示词
            dynamic_prompts = []

            # 时间感知提示词
            if self.time_module:
                time_prompt = self.time_module.generate_prompt()
                if time_prompt:
                    dynamic_prompts.append(time_prompt)

                # 检测用户是否在询问时间，如果是则在用户消息前注入精确时间
                message_str = event.message_str
                if self.time_module.contains_time_query(message_str):
                    time_injection = self.time_module.get_time_injection_text()
                    if req.prompt:
                        req.prompt = f"{time_injection}\n{req.prompt}"
                    else:
                        # 如果 prompt 为空，尝试修改 contexts 中最后一条 user 消息
                        for i in range(len(req.contexts) - 1, -1, -1):
                            ctx = req.contexts[i]
                            if ctx.get("role") == "user":
                                content = ctx.get("content", "")
                                if isinstance(content, str):
                                    req.contexts[i]["content"] = (
                                        f"{time_injection}\n{content}"
                                    )
                                break
                    if self.config_manager.debug_mode:
                        logger.debug(
                            f"检测到时间询问，已注入时间: {time_injection[:80]}..."
                        )

            # 季节提示词
            if self.weather_module:
                season_prompt = self.weather_module.generate_season_prompt()
                if season_prompt:
                    dynamic_prompts.append(season_prompt)

            # 天气提示词（使用LLM生成风格指令）
            if self.weather_module:
                # 限流检查
                if await self._weather_llm_limiter.acquire():
                    weather_prompt = (
                        await self.weather_module.generate_weather_prompt_with_style(
                            session_id
                        )
                    )
                    if weather_prompt:
                        dynamic_prompts.append(weather_prompt)
                else:
                    # 限流时使用默认风格
                    weather_prompt = self.weather_module.generate_weather_prompt(
                        session_id
                    )
                    if weather_prompt:
                        dynamic_prompts.append(weather_prompt)

            # 困倦状态提示词（只在跨越阈值时注入，避免破坏缓存）
            if self.sleep_module:
                tiredness_level = self.sleep_module.get_tiredness_level(session_id)

                if tiredness_level == "mild":
                    dynamic_prompts.append("你感到有些困倦，说话可以稍微慢一点。")
                elif tiredness_level == "significant":
                    dynamic_prompts.append("你感到很困，回复慵懒、偶尔打哈欠。")
                elif tiredness_level == "extreme":
                    dynamic_prompts.append("你极度困倦，回复极短或语无伦次。")

            # 起床气效果提示词
            if self.sleep_module:
                is_grumpy, remaining = self.sleep_module.is_grumpy_active(session_id)
                if is_grumpy:
                    vitality_penalty = self.sleep_module.grumpy_vitality_penalty
                    attack_bonus = self.sleep_module.grumpy_attack_bonus
                    dynamic_prompts.append(
                        f"你刚醒来还有起床气（剩余{remaining}轮对话），回复带有烦躁/抱怨语气，活力-{vitality_penalty}，攻击倾向+{attack_bonus}。"
                    )
                    # 减少剩余轮数
                    self.sleep_module.decrement_grumpy_rounds(session_id)

            # 注入系统提示词
            if dynamic_prompts:
                prompt_text = "\n\n".join(dynamic_prompts)
                req.system_prompt += "\n\n" + prompt_text

                if self.config_manager.debug_mode:
                    logger.debug(f"已注入动态提示词: {prompt_text[:100]}...")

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
        if not self._should_process(event):
            return

        session_id = self._get_session_id(event)
        message_content = event.message_str

        try:
            # 检查睡眠状态
            if self.sleep_module and self.sleep_module.is_sleeping(session_id):
                # 睡眠期间的消息处理
                await self._handle_sleep_message(event, session_id, message_content)
                return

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
                    personality = ""
                    try:
                        if hasattr(event, "extra") and event.extra:
                            personality = event.extra.get("personality_description", "")
                    except (AttributeError, TypeError):
                        pass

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
                        # 失眠了，发送失眠提示
                        insomnia_reply = msg if msg else "有点睡不着..."
                        await event.send(MessageChain([Plain(insomnia_reply)]))
                        # 不阻止事件，继续正常对话
                        return

                    if sleep_state in [SleepState.SLEEPING, SleepState.NAPPING]:
                        # 进入睡眠，发送提示（只发送一次）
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
                personality = ""
                try:
                    if hasattr(event, "extra") and event.extra:
                        personality = event.extra.get("personality_description", "")
                except (AttributeError, TypeError):
                    pass

                # 醒来流程（异步，包含梦境生成）
                wake_info = await self.sleep_module.wake_up(
                    session_id,
                    interrupted=(reason in ["被吵醒", "噩梦惊醒"]),
                    personality=personality,
                    weather=current_weather,
                )

                # 构建醒来回复
                reply_parts = []

                # 根据醒来原因和起床气构建回复
                if wake_info["nightmare_wake"]:
                    reply_parts.append("啊！（惊恐地坐起）...刚才的噩梦...")
                elif wake_info["grumpy"]:
                    reply_parts.append("啧...才几点啊...（揉眼睛）")
                else:
                    reply_parts.append("嗯...我醒了...")

                # 添加消息总结
                if wake_info.get("message_summary"):
                    reply_parts.append(f"{wake_info['message_summary']}")

                # 添加梦境回忆（只模糊记得最后一个梦）
                dream = wake_info.get("dream")
                if dream:
                    dream_content = dream["content"]
                    if wake_info["nightmare_wake"] or dream.get("is_nightmare"):
                        # 噩梦
                        reply_parts.append(f"我梦见...{dream_content}...吓死我了...")
                    else:
                        # 正常梦境，模糊记得
                        reply_parts.append(f"我依稀记得梦到{dream_content}")
                elif (
                    wake_info.get("has_dream") is False
                    and wake_info["sleep_duration"] >= 1.5
                ):
                    # 睡够了时间但没有梦（或记不清了）
                    reply_parts.append("睡得好沉，什么都不记得了...")

                await event.send(MessageChain([Plain(" ".join(reply_parts))]))
            else:
                # 继续睡眠 - 使用锁避免并发回复
                await self._send_sleep_reply(event, session_id)

        except (AttributeError, KeyError, TypeError) as e:
            logger.error(f"处理睡眠消息时配置错误: {e}")
        except Exception as e:
            logger.error(f"处理睡眠消息时出错: {e}")

    async def _send_sleep_reply(self, event: AstrMessageEvent, session_id: str):
        """
        发送睡眠回复（带锁避免并发刷屏）

        Args:
            event: 消息事件
            session_id: 会话ID
        """
        # 初始化锁
        if session_id not in self._sleep_reply_lock:
            self._sleep_reply_lock[session_id] = asyncio.Lock()
            self._sleep_reply_pending[session_id] = False

        # 如果已经有待处理的回复，跳过
        if self._sleep_reply_pending.get(session_id, False):
            return

        async with self._sleep_reply_lock[session_id]:
            # 双重检查
            if self._sleep_reply_pending.get(session_id, False):
                return

            self._sleep_reply_pending[session_id] = True

            try:
                # 获取随机睡眠回复
                if self.sleep_module:
                    reply = self.sleep_module.get_random_sleep_reply()
                else:
                    reply = "Zzz..."

                await event.send(MessageChain([Plain(reply)]))

                # 延迟重置标志，避免短时间内多次回复
                await asyncio.sleep(2.0)
            finally:
                self._sleep_reply_pending[session_id] = False

    @filter.on_llm_response()
    async def on_llm_response(self, event: AstrMessageEvent, resp: LLMResponse):
        """
        在LLM响应后更新困倦指数或替换为睡眠回复

        Args:
            event: 消息事件
            resp: LLM响应对象
        """
        if not self._should_process(event):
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

        except (AttributeError, KeyError, TypeError) as e:
            logger.error(f"更新困倦指数时配置错误: {e}")
        except Exception as e:
            logger.error(f"更新困倦指数时出错: {e}")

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
                    yield event.plain_result("已进入睡眠状态")
                elif value in ["关", "off", "0", "false"]:
                    await self.sleep_module.force_wake(session_id)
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
