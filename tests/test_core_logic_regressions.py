"""Regression tests for WebChat persona, pre-sleep buffer, and state persistence."""

import asyncio
import sys
import types
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest

HOST_ROOT = Path(__file__).resolve().parents[4]
if str(HOST_ROOT) not in sys.path:
    sys.path.insert(0, str(HOST_ROOT))

from astrbot.core.astr_agent_runtime.main_agent.persona import (  # noqa: E402
    CHATUI_SPECIAL_DEFAULT_PERSONA_PROMPT,
)
from astrbot.core.agent.message import TextPart  # noqa: E402
from astrbot.core.db.conversation import persistent_messages  # noqa: E402
from astrbot.core.platform.astr_message_event import AstrMessageEvent  # noqa: E402
from astrbot.core.provider.entities import ProviderRequest  # noqa: E402

from data.plugins.astrbot_plugin_time_weather_sleep.main import (  # noqa: E402
    TimeWeatherSleepPlugin,
)
from data.plugins.astrbot_plugin_time_weather_sleep.modules.sleep_module import (  # noqa: E402
    SleepModule,
    SleepState,
)
from data.plugins.astrbot_plugin_time_weather_sleep.utils.data_manager import (  # noqa: E402
    DataManager,
)


class FakeEvent:
    """Minimal AstrMessageEvent stand-in for hook-level tests."""

    def __init__(self, umo: str, text: str, sender: str = "alice", extras=None):
        self.unified_msg_origin = umo
        self.message_str = text
        self._sender = sender
        self._extras = dict(extras or {})
        self.sent = []
        self.stopped = False
        self.trace = MagicMock()

    def get_extra(self, key, default=None):
        return self._extras.get(key, default)

    def set_extra(self, key, value):
        self._extras[key] = value

    def get_sender_id(self):
        return self._sender

    def get_sender_name(self):
        return self._sender

    def get_platform_name(self):
        return "webchat"

    def is_stopped(self):
        return self.stopped

    def stop_event(self):
        self.stopped = True

    async def send(self, chain):
        self.sent.append(chain)


class FakeDataManager:
    """In-memory DataManager stand-in for persistence tests."""

    def __init__(self, sessions=None):
        self.sessions = sessions or {}

    def get_all_session_ids(self):
        return list(self.sessions)

    def get_session_data(self, session_id):
        return self.sessions.get(session_id, {})

    def update_session_data(self, session_id, key, value):
        self.sessions.setdefault(session_id, {})[key] = value


def make_plugin(monkeypatch, *, persona_manager=None, sleep_module=None):
    """Build a plugin instance without touching StarTools data directories."""
    monkeypatch.setattr(
        "data.plugins.astrbot_plugin_time_weather_sleep.main.StarTools.get_data_dir",
        lambda _name: "/tmp/tws_test_data_dir",
    )
    context = MagicMock()
    context.get_config.return_value = {"enable_plugin": True}
    if persona_manager is None:
        persona_manager = MagicMock()
        persona_manager.resolve_selected_persona = AsyncMock(
            return_value=("_chatui_default_", None, True)
        )
        persona_manager.get_persona_v3_by_id.return_value = None
    context.persona_manager = persona_manager
    plugin = TimeWeatherSleepPlugin(context=context, config={"enable_plugin": True})
    plugin._initialized = True
    if sleep_module is not None:
        plugin.sleep_module = sleep_module
    return plugin


@pytest.mark.asyncio
async def test_webchat_default_persona_prompt_is_used(monkeypatch):
    """H1: _chatui_default_ must resolve to the host WebChat default prompt."""
    persona_manager = MagicMock()
    persona_manager.resolve_selected_persona = AsyncMock(
        return_value=("_chatui_default_", None, True)
    )
    persona_manager.get_persona_v3_by_id.return_value = None
    plugin = make_plugin(monkeypatch, persona_manager=persona_manager)

    event = FakeEvent("webchat:u1", "hello", extras={"_trace_persona_id": "_chatui_default_"})
    assert await plugin._get_personality_description(event) == (
        CHATUI_SPECIAL_DEFAULT_PERSONA_PROMPT.strip()
    )
    assert "calm, patient friend" in await plugin._get_personality_description(event)

    # Core skips the special prompt when the WebChat request disables it.
    event.set_extra("enable_default_system_prompt", False)
    assert await plugin._get_personality_description(event) == ""


@pytest.mark.asyncio
async def test_named_persona_prompt_still_takes_precedence(monkeypatch):
    """H1: explicit v3 personas remain unchanged."""
    persona_manager = MagicMock()
    persona_manager.resolve_selected_persona = AsyncMock(
        return_value=("tsundere", {"name": "tsundere", "prompt": "You are tsundere."}, False)
    )
    persona_manager.get_persona_v3_by_id.return_value = {
        "name": "tsundere",
        "prompt": "You are tsundere.",
    }
    plugin = make_plugin(monkeypatch, persona_manager=persona_manager)

    event = FakeEvent("webchat:u1", "hello", extras={"_trace_persona_id": "tsundere"})
    assert await plugin._get_personality_description(event) == "You are tsundere."


@pytest.mark.asyncio
async def test_awake_buffer_is_bounded_per_session_and_handed_off(monkeypatch):
    """H2: awake turns are bounded, time-windowed, and isolated by session."""
    sleep = SleepModule({}, data_manager=None, context=None)
    plugin = make_plugin(monkeypatch, sleep_module=sleep)

    event_a = FakeEvent("webchat:alice", "first message")
    event_b = FakeEvent("webchat:bob", "bob message")
    plugin._record_pre_sleep_message(event_a.unified_msg_origin, event_a.message_str, "alice")
    plugin._record_pre_sleep_message(event_b.unified_msg_origin, event_b.message_str, "bob")
    assert len(plugin._pre_sleep_buffers["webchat:alice"]) == 1
    assert len(plugin._pre_sleep_buffers["webchat:bob"]) == 1
    assert plugin._pre_sleep_buffers["webchat:bob"][0]["content"] == "bob message"

    # Command messages and empty content are ignored.
    plugin._record_pre_sleep_message(event_a.unified_msg_origin, "/status", "alice")
    plugin._record_pre_sleep_message(event_a.unified_msg_origin, "   ", "alice")
    assert len(plugin._pre_sleep_buffers["webchat:alice"]) == 1

    # Cap on message count, per-message length, and 30-minute window.
    for idx in range(30):
        plugin._record_pre_sleep_message(
            event_a.unified_msg_origin, f"turn-{idx}-" + ("x" * 600), "alice"
        )
    buffer = plugin._pre_sleep_buffers[event_a.unified_msg_origin]
    assert len(buffer) == 20
    assert all(len(item["content"]) == 500 for item in buffer)
    assert buffer[-1]["content"].startswith("turn-29-")

    stale = datetime.now() - timedelta(minutes=31)
    buffer[0]["time"] = stale
    plugin._record_pre_sleep_message(event_a.unified_msg_origin, "fresh", "alice")
    assert all(item["time"] > stale for item in buffer)

    sleep.set_pre_sleep_messages(event_a.unified_msg_origin, plugin._consume_pre_sleep_messages(event_a.unified_msg_origin))
    assert plugin._pre_sleep_buffers.get(event_a.unified_msg_origin) is None
    assert len(sleep._get_session_state(event_a.unified_msg_origin)["pre_sleep_messages"]) == 20


@pytest.mark.asyncio
async def test_try_sleep_uses_awake_buffer_for_insomnia_and_today_events(monkeypatch):
    """H2: insomnia prompt and _build_today_events_summary see awake messages."""
    prompts = []

    async def fake_llm_generate(**kwargs):
        prompts.append(kwargs["prompt"])
        return types.SimpleNamespace(completion_text="入睡|")

    context = MagicMock()
    context.llm_generate = AsyncMock(side_effect=fake_llm_generate)
    context.get_using_provider_async = AsyncMock(
        return_value=types.SimpleNamespace(meta=lambda: types.SimpleNamespace(id="test-provider"))
    )
    sleep = SleepModule(
        {"insomnia_probability": 0.0, "insomnia_probability_high": 0.0},
        data_manager=None,
        context=context,
    )
    plugin = make_plugin(monkeypatch, sleep_module=sleep)

    event = FakeEvent(
        "webchat:alice",
        "We stayed up planning a surprise party",
        extras={"_trace_persona_id": "_chatui_default_"},
    )
    plugin._record_pre_sleep_message(event.unified_msg_origin, event.message_str, "alice")
    sleep.set_pre_sleep_messages(
        event.unified_msg_origin, plugin._consume_pre_sleep_messages(event.unified_msg_origin)
    )

    # Simulate reaching the sleep threshold in on_waiting_llm_request.
    sleep.set_tiredness(event.unified_msg_origin, 100)
    sleep._is_in_sleep_window = MagicMock(return_value=(True, "night"))
    plugin.weather_module = MagicMock()
    plugin.weather_module.update_weather.return_value = ("晴", False)
    plugin.weather_module.get_current_weather.return_value = "晴"
    plugin.weather_module.get_emotion_params.return_value = {"vitality": 60, "emotion": "平静"}
    plugin.weather_module.get_weather_coefficient.return_value = 1.0
    monkeypatch.setattr(
        "data.plugins.astrbot_plugin_time_weather_sleep.modules.sleep_module.current_message_event",
        types.SimpleNamespace(get=lambda: None),
    )

    await plugin.on_waiting_llm_request(event)

    assert event.stopped is True
    assert len(prompts) == 1
    assert "calm, patient friend" in prompts[0]
    assert "We stayed up planning a surprise party" in prompts[0]
    state = sleep._get_session_state(event.unified_msg_origin)
    assert state["sleep_state"] == SleepState.SLEEPING
    assert "alice说：We stayed up planning a surpri..." in sleep._build_today_events_summary(state)


@pytest.mark.asyncio
async def test_sleep_messages_do_not_contaminate_pre_sleep_buffer(monkeypatch):
    """H2: messages during sleep go to message_queue, not pre_sleep_messages."""
    sleep = SleepModule({}, data_manager=None, context=None)
    plugin = make_plugin(monkeypatch, sleep_module=sleep)
    session_id = "webchat:alice"

    plugin._record_pre_sleep_message(session_id, "before sleep", "alice")
    sleep.set_pre_sleep_messages(
        session_id, plugin._consume_pre_sleep_messages(session_id)
    )
    sleep.force_sleep(session_id)

    event = FakeEvent(session_id, "are you awake?")
    plugin._get_personality_description = AsyncMock(return_value="")
    sleep.check_wake_up = MagicMock(return_value=(False, ""))
    await plugin._handle_sleep_message(event, session_id, "are you awake?")

    state = sleep._get_session_state(session_id)
    assert [m["content"] for m in state["pre_sleep_messages"]] == ["before sleep"]
    assert [m["content"] for m in state["message_queue"]] == ["are you awake?"]


@pytest.mark.asyncio
async def test_l1_state_block_persists_once_while_l2_stays_temp(monkeypatch):
    """L1: TWS_STATE survives host history sanitization; TWS_TAG stays temporary."""
    plugin = make_plugin(monkeypatch)
    plugin.weather_module = MagicMock()
    plugin.weather_module.get_current_season.return_value = "winter"
    plugin.weather_module.get_current_weather.return_value = "晴"
    plugin.weather_module.generate_season_prompt.return_value = "Season: winter"
    plugin.weather_module.generate_weather_prompt_with_style = AsyncMock(
        return_value="Weather: sunny"
    )
    plugin.sleep_module = SleepModule({}, data_manager=None, context=None)
    plugin.config_manager._config.update(
        {
            "injection_include_time_in_l1": False,
            "injection_force_refresh_messages": 0,
            "injection_force_refresh_minutes": 0,
        }
    )

    event = FakeEvent("webchat:alice", "hello")
    req = ProviderRequest(prompt="hello", contexts=[])
    await plugin.on_llm_request(event, req)

    parts = req.extra_user_content_parts
    assert len(parts) == 2
    l1, l2 = parts
    assert "<<<TWS_STATE>>>" in l1.text
    assert "<<<TWS_TAG>>>" in l2.text
    assert l1._no_save is False
    assert l2._no_save is True

    dumped = [p.model_dump_for_context() for p in parts]
    sanitized = persistent_messages([{"role": "user", "content": dumped}])
    assert len(sanitized) == 1
    assert "<<<TWS_STATE>>>" in sanitized[0]["content"][0]["text"]
    assert all("<<<TWS_TAG>>>" not in p["text"] for p in sanitized[0]["content"])

    # Second turn sees L1 in req.contexts and does not re-inject it.
    req2 = ProviderRequest(prompt="again", contexts=sanitized)
    await plugin.on_llm_request(event, req2)
    injected = [p for p in req2.extra_user_content_parts if "<<<TWS_STATE>>>" in p.text]
    assert injected == []


@pytest.mark.asyncio
async def test_sleep_restart_roundtrip_preserves_timeline_and_legacy_recovery(
    monkeypatch, tmp_path
):
    """L2 new saves survive reload; legacy saves without start time are recovered."""
    monkeypatch.setattr(
        "data.plugins.astrbot_plugin_time_weather_sleep.main.StarTools.get_data_dir",
        lambda _name: tmp_path,
    )
    dm = DataManager(str(tmp_path))
    sleep = SleepModule({}, data_manager=dm, context=None)
    session_id = "webchat:alice"
    sleep.force_sleep(session_id)
    original = sleep._get_session_state(session_id)
    assert original["sleep_start_time"] is not None
    assert original["planned_wake_time"] is not None
    assert original["sleep_stage_timeline"]

    reloaded = SleepModule({}, data_manager=dm, context=None)
    restored = reloaded._get_session_state(session_id)
    assert restored["sleep_start_time"] == original["sleep_start_time"]
    assert restored["planned_wake_time"] == original["planned_wake_time"]
    assert restored["sleep_stage_timeline"] == original["sleep_stage_timeline"]
    assert reloaded.get_current_sleep_stage(session_id) is not None
    assert reloaded.check_wake_up(session_id, "hello")[1] != "睡眠阶段异常"

    # Legacy persisted data: sleeping=True but no timing fields at all.
    legacy = FakeDataManager(
        {session_id: {"sleep_state_data": {"tiredness": 100, "sleep_state": "sleeping"}}}
    )
    legacy_sleep = SleepModule({}, data_manager=legacy, context=None)
    plugin = make_plugin(monkeypatch, sleep_module=legacy_sleep)
    state = legacy_sleep._get_session_state(session_id)
    assert state["sleep_start_time"] is None

    event = FakeEvent(session_id, "hello")
    plugin._get_personality_description = AsyncMock(return_value="")
    # initialize() constructs SleepModule from plugin.data_manager and detects
    # restored sleeping sessions lacking timing fields.
    plugin.data_manager = legacy
    await plugin.initialize()
    assert session_id in plugin._restored_sleep_sessions
    restored_sleep = plugin.sleep_module
    restored_sleep.check_wake_up = MagicMock(return_value=(False, "继续睡眠"))
    await plugin.on_waiting_llm_request(event)
    recovered = restored_sleep._get_session_state(session_id)
    assert recovered["sleep_start_time"] is not None
    assert recovered["planned_wake_time"] is not None
    assert recovered["sleep_stage_timeline"]
    assert restored_sleep.check_wake_up(session_id, "hello")[1] != "睡眠阶段异常"


@pytest.mark.asyncio
async def test_waiting_llm_request_stops_event_during_sleep(monkeypatch):
    """L3: stop_event() in on_waiting_llm_request prevents prepare_agent_input."""
    from astrbot.core.pipeline.context_utils import call_event_hook
    from astrbot.core.star.star_handler import EventType

    sleep = SleepModule({}, data_manager=None, context=None)
    plugin = make_plugin(monkeypatch, sleep_module=sleep)
    sleep.force_sleep("webchat:alice")
    event = FakeEvent("webchat:alice", "hello")
    plugin._restored_sleep_sessions = {"webchat:alice"}
    plugin._recover_restored_sleep_session("webchat:alice")
    sleep.check_wake_up = MagicMock(return_value=(False, "继续睡眠"))
    plugin._get_personality_description = AsyncMock(return_value="")

    # Verify host hook dispatch returns stopped when a sleeping handler calls stop_event().
    from astrbot.core.star.star_handler import star_handlers_registry

    original = star_handlers_registry.get_handlers_by_event_type

    def injected_handlers(hook_type, **kwargs):
        if hook_type == EventType.OnWaitingLLMRequestEvent:
            return [
                types.SimpleNamespace(
                    handler=plugin.on_waiting_llm_request,
                    handler_module_path="test_module",
                    handler_name="on_waiting_llm_request",
                    handler_full_name="test_module.on_waiting_llm_request",
                    event_type=hook_type,
                )
            ]
        return original(hook_type, **kwargs)

    event.plugins_name = "astrbot_plugin_time_weather_sleep"
    monkeypatch.setattr(
        star_handlers_registry, "get_handlers_by_event_type", injected_handlers
    )
    stopped_by_hook = await call_event_hook(event, EventType.OnWaitingLLMRequestEvent)
    assert stopped_by_hook is True
    assert event.is_stopped() is True
