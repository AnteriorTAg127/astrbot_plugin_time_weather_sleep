"""Regression tests for H1 WebChat persona prompt and H2 pre-sleep buffer."""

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
from astrbot.core.platform.astr_message_event import AstrMessageEvent  # noqa: E402

from data.plugins.astrbot_plugin_time_weather_sleep.main import (  # noqa: E402
    TimeWeatherSleepPlugin,
)
from data.plugins.astrbot_plugin_time_weather_sleep.modules.sleep_module import (  # noqa: E402
    SleepModule,
    SleepState,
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
