"""Regression tests for WebChat persona, pre-sleep buffer, and state persistence."""

import importlib
import importlib.util
import json
import os
import shutil
import sys
import types
from datetime import datetime, timedelta
from enum import Enum
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest

WORKTREE_ROOT = Path(__file__).resolve().parents[1]
HOST_ROOT = WORKTREE_ROOT.parents[3]
PLUGIN_NAMESPACE_ROOT = WORKTREE_ROOT.parent
for root in (str(HOST_ROOT), str(PLUGIN_NAMESPACE_ROOT)):
    if root not in sys.path:
        sys.path.insert(0, str(root))
# Map the plugin package to this checkout, regardless of directory layout.
PLUGIN_NAME = "astrbot_plugin_time_weather_sleep"
sys.modules.pop(PLUGIN_NAME, None)
plugin_spec = importlib.util.spec_from_file_location(
    PLUGIN_NAME,
    WORKTREE_ROOT / "main.py",
    submodule_search_locations=[str(WORKTREE_ROOT)],
)
plugin_pkg = importlib.util.module_from_spec(plugin_spec)
sys.modules[PLUGIN_NAME] = plugin_pkg
plugin_spec.loader.exec_module(plugin_pkg)

from astrbot.core.agent.message import Message, TextPart, dump_messages, load_messages
from astrbot.core.astr_agent_runtime.main_agent.persona import (
    CHATUI_SPECIAL_DEFAULT_PERSONA_PROMPT,
)
from astrbot.core.conversation_mgr import ConversationManager
from astrbot.core.db.conversation import persistent_messages
from astrbot.core.db.sqlite import SQLiteDatabase
from astrbot.core.provider.entities import ProviderRequest

main = importlib.import_module(f"{PLUGIN_NAME}.main")
sleep_module_mod = importlib.import_module(f"{PLUGIN_NAME}.modules.sleep_module")
weather_module_mod = importlib.import_module(f"{PLUGIN_NAME}.modules.weather_module")
data_manager_mod = importlib.import_module(f"{PLUGIN_NAME}.utils.data_manager")

TimeWeatherSleepPlugin = main.TimeWeatherSleepPlugin
SleepModule = sleep_module_mod.SleepModule
SleepState = sleep_module_mod.SleepState
SleepStage = sleep_module_mod.SleepStage
WeatherModule = weather_module_mod.WeatherModule
DataManager = data_manager_mod.DataManager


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


def make_plugin(monkeypatch, *, persona_manager=None, sleep_module=None, tmp_path=None):
    """Build a plugin instance without touching StarTools data directories."""
    data_dir = (
        str(tmp_path)
        if tmp_path is not None
        else str(Path("/tmp") / "tws_test_data_dir")
    )
    monkeypatch.setattr(
        f"{PLUGIN_NAME}.main.StarTools.get_data_dir", lambda _name: data_dir
    )
    context = MagicMock()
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

    event = FakeEvent(
        "webchat:u1", "hello", extras={"_trace_persona_id": "_chatui_default_"}
    )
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
        return_value=(
            "tsundere",
            {"name": "tsundere", "prompt": "You are tsundere."},
            False,
        )
    )
    persona_manager.get_persona_v3_by_id.return_value = {
        "name": "tsundere",
        "prompt": "You are tsundere.",
    }
    plugin = make_plugin(monkeypatch, persona_manager=persona_manager)

    event = FakeEvent("webchat:u1", "hello", extras={"_trace_persona_id": "tsundere"})
    assert await plugin._get_personality_description(event) == "You are tsundere."


def test_missing_injected_config_fails_loudly(monkeypatch):
    """Minor: never fall back to context.get_config() global configuration."""
    monkeypatch.setattr(
        f"{PLUGIN_NAME}.main.StarTools.get_data_dir",
        lambda _name: "/tmp/tws_test_data_dir",
    )
    context = MagicMock()
    with pytest.raises(ValueError, match="did not inject plugin config"):
        TimeWeatherSleepPlugin(context=context, config=None)
    context.get_config.assert_not_called()


@pytest.mark.asyncio
async def test_awake_buffer_is_bounded_per_session_and_handed_off(monkeypatch):
    """H2: awake turns are bounded, time-windowed, and isolated by session."""
    sleep = SleepModule({}, data_manager=None, context=None)
    plugin = make_plugin(monkeypatch, sleep_module=sleep)

    event_a = FakeEvent("webchat:alice", "first message")
    event_b = FakeEvent("webchat:bob", "bob message")
    plugin._record_pre_sleep_message(
        event_a.unified_msg_origin, event_a.message_str, "alice"
    )
    plugin._record_pre_sleep_message(
        event_b.unified_msg_origin, event_b.message_str, "bob"
    )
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

    sleep.set_pre_sleep_messages(
        event_a.unified_msg_origin,
        plugin._consume_pre_sleep_messages(event_a.unified_msg_origin),
    )
    assert plugin._pre_sleep_buffers.get(event_a.unified_msg_origin) is None
    assert (
        len(sleep._get_session_state(event_a.unified_msg_origin)["pre_sleep_messages"])
        == 20
    )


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
        return_value=types.SimpleNamespace(
            meta=lambda: types.SimpleNamespace(id="test-provider")
        )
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
    plugin._record_pre_sleep_message(
        event.unified_msg_origin, event.message_str, "alice"
    )
    sleep.set_pre_sleep_messages(
        event.unified_msg_origin,
        plugin._consume_pre_sleep_messages(event.unified_msg_origin),
    )

    # Simulate reaching the sleep threshold in on_waiting_llm_request.
    sleep.set_tiredness(event.unified_msg_origin, 100)
    sleep._is_in_sleep_window = MagicMock(return_value=(True, "night"))
    plugin.weather_module = MagicMock()
    plugin.weather_module.update_weather.return_value = ("晴", False)
    plugin.weather_module.get_current_weather.return_value = "晴"
    plugin.weather_module.get_emotion_params.return_value = {
        "vitality": 60,
        "emotion": "平静",
    }
    plugin.weather_module.get_weather_coefficient.return_value = 1.0
    monkeypatch.setattr(
        f"{PLUGIN_NAME}.modules.sleep_module.current_message_event",
        types.SimpleNamespace(get=lambda: None),
    )

    await plugin.on_waiting_llm_request(event)

    assert event.stopped is True
    assert len(prompts) == 1
    assert "calm, patient friend" in prompts[0]
    assert "We stayed up planning a surprise party" in prompts[0]
    state = sleep._get_session_state(event.unified_msg_origin)
    assert state["sleep_state"] == SleepState.SLEEPING
    assert (
        "alice说：We stayed up planning a surpri..."
        in sleep._build_today_events_summary(state)
    )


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
async def test_l1_state_block_stays_temp_while_l2_stays_temp(monkeypatch):
    """Blocker 2: TWS_STATE and TWS_TAG are both masked as _no_save."""
    plugin = make_plugin(monkeypatch)
    configure_fake_modules(plugin)

    event = FakeEvent("webchat:alice", "hello")
    req = ProviderRequest(prompt="hello", contexts=[])
    await plugin.on_llm_request(event, req)

    parts = req.extra_user_content_parts
    assert len(parts) == 2
    l1, l2 = parts
    assert "<<<TWS_STATE>>>" in l1.text
    assert "<<<TWS_TAG>>>" in l2.text
    assert l1._no_save is True
    assert l2._no_save is True

    dumped = [p.model_dump_for_context() for p in parts]
    sanitized_json = json.dumps(
        persistent_messages([{"role": "user", "content": dumped}]), ensure_ascii=False
    )
    assert "<<<TWS_STATE>>>" not in sanitized_json
    assert "<<<TWS_TAG>>>" not in sanitized_json

    # Empty /reset or compacted history still receives a fresh L1 block.
    for cleared in ([], [{"role": "user", "content": "compressed summary"}]):
        req_reset = ProviderRequest(prompt="after reset", contexts=list(cleared))
        await plugin.on_llm_request(event, req_reset)
        injected = [
            p for p in req_reset.extra_user_content_parts if "<<<TWS_STATE>>>" in p.text
        ]
        assert len(injected) == 1
        assert injected[0]._no_save is True
        assert "Season: winter" in injected[0].text

    # on_agent_done leaves exactly one L1 block and strips all L2 tags.
    run_context = types.SimpleNamespace(
        messages=[
            types.SimpleNamespace(
                role="user", content=[{"type": "text", "text": "hello"}]
            ),
            types.SimpleNamespace(
                role="user",
                content=[
                    {"type": "text", "text": "<<<TWS_STATE>>>\nSeason: winter\n<<</TWS_STATE>>>"},
                    {"type": "text", "text": "<<<TWS_TAG>>>\ntag\n<<</TWS_TAG>>>"},
                ],
            ),
        ]
    )
    await plugin.on_agent_done(event, run_context, None)
    all_text = json.dumps(run_context.messages, default=str, ensure_ascii=False)
    assert all_text.count("<<<TWS_STATE>>>") == 1
    assert "<<<TWS_TAG>>>" not in all_text


def configure_fake_modules(plugin):
    """Configure deterministic fake weather/sleep modules for injection tests."""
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
        }
    )


@pytest.mark.asyncio
async def test_l1_blocks_are_replaced_not_accumulated(monkeypatch):
    """Blocker 2: legacy persisted L1 blocks are stripped before fresh injection."""
    plugin = make_plugin(monkeypatch)
    configure_fake_modules(plugin)
    event = FakeEvent("webchat:alice", "hello")

    # Legacy history contains a persisted L1 block mixed with user text.
    history = [
        {
            "role": "user",
            "content": [
                {
                    "type": "text",
                    "text": "hello <<<TWS_STATE>>>\nWeather: sunny\n<<</TWS_STATE>>> world",
                }
            ],
        }
    ]

    plugin.weather_module.get_current_weather.return_value = "暴雨"
    plugin.weather_module.generate_weather_prompt_with_style = AsyncMock(
        return_value="Weather: storm"
    )
    req2 = ProviderRequest(prompt="next", contexts=history)
    await plugin.on_llm_request(event, req2)

    assert "<<<TWS_STATE>>>" not in json.dumps(req2.contexts, ensure_ascii=False)
    assert req2.contexts[0]["content"][0]["text"] == "hello  world"
    injected = [p for p in req2.extra_user_content_parts if "<<<TWS_STATE>>>" in p.text]
    assert len(injected) == 1
    assert injected[0]._no_save is True
    assert "Weather: storm" in injected[0].text

    # Simulate on_agent_done on the assembled run_context messages: only the
    # current turn's L1 block survives, L2 tag is stripped.
    run_context = types.SimpleNamespace(
        messages=[
            types.SimpleNamespace(
                role="user",
                content=[
                    TextPart(text="old"),
                    TextPart(text="<<<TWS_STATE>>>\nWeather: sunny\n<<</TWS_STATE>>>"),
                ],
            ),
            types.SimpleNamespace(
                role="user",
                content=[
                    TextPart(text="<<<TWS_STATE>>>\nWeather: storm\n<<</TWS_STATE>>>"),
                    TextPart(text="<<<TWS_TAG>>>tag<<</TWS_TAG>>>"),
                ],
            ),
        ]
    )
    await plugin.on_agent_done(event, run_context, None)
    texts = [
        part.text
        for msg in run_context.messages
        for part in msg.content
        if isinstance(part, TextPart)
    ]
    assert texts == ["old", "<<<TWS_STATE>>>\nWeather: storm\n<<</TWS_STATE>>>"]


@pytest.mark.asyncio
async def test_on_agent_done_strips_old_l1_and_l2_from_string_content(monkeypatch):
    """Major: string-based history keeps only the newest TWS_STATE block."""
    plugin = make_plugin(monkeypatch)
    event = FakeEvent("webchat:alice", "hello")
    run_context = types.SimpleNamespace(
        messages=[
            types.SimpleNamespace(
                role="user",
                content=(
                    "before "
                    "<<<TWS_STATE>>>\nold 1\n<<</TWS_STATE>>>"
                    " middle "
                    "<<<TWS_STATE>>>\nold 2\n<<</TWS_STATE>>>"
                    " <<<TWS_TAG>>>tag1<<</TWS_TAG>>> after"
                ),
            ),
            types.SimpleNamespace(
                role="user",
                content="keep <<<TWS_STATE>>>\nnewest\n<<</TWS_STATE>>> end",
            ),
        ]
    )
    await plugin.on_agent_done(event, run_context, None)
    assert run_context.messages[0].content == "before  middle   after"
    assert (
        run_context.messages[1].content
        == "keep <<<TWS_STATE>>>\nnewest\n<<</TWS_STATE>>> end"
    )


@pytest.mark.asyncio
async def test_data_manager_disk_roundtrip_and_corrupt_backup(tmp_path):
    """Blocker: datetime/Enum state persists atomically and corrupt files are backed up."""

    class Stage(Enum):
        N1 = "N1"
        REM = "REM"

    dm = DataManager(str(tmp_path))
    dm.update_session_data(
        "webchat:alice",
        "sleep_state_data",
        {
            "pre_sleep_messages": [
                {"time": datetime(2026, 12, 27, 23, 0), "content": "hi"}
            ],
            "sleep_stage_timeline": [{"stage": Stage.N1, "start": 0, "end": 10}],
        },
    )
    await dm.save_data(immediate=True)
    await dm.flush()
    raw = tmp_path.joinpath(DataManager.DATA_FILE).read_text(encoding="utf-8")
    assert json.loads(raw)["sessions"]["webchat:alice"]["sleep_state_data"] == {
        "pre_sleep_messages": [{"time": "2026-12-27T23:00:00", "content": "hi"}],
        "sleep_stage_timeline": [{"stage": "N1", "start": 0, "end": 10}],
    }

    # A failed save (unsupported object) must leave the existing file intact.
    dm._data["sessions"]["webchat:alice"]["broken"] = object()
    dm._save_data_sync()
    assert tmp_path.joinpath(DataManager.DATA_FILE).read_text(encoding="utf-8") == raw
    assert not list(tmp_path.glob(".*.tmp"))

    # Corrupt file is preserved as a backup instead of being silently wiped.
    data_file = tmp_path / DataManager.DATA_FILE
    data_file.write_text('{"sessions": {"webchat:bob":', encoding="utf-8")
    reloaded = DataManager(str(tmp_path))
    assert reloaded.get_all_session_ids() == []
    backups = list(tmp_path.glob(f"{DataManager.DATA_FILE}.corrupt.*"))
    assert len(backups) == 1
    assert backups[0].read_text(encoding="utf-8") == '{"sessions": {"webchat:bob":'


@pytest.mark.asyncio
async def test_pre_sleep_and_timeline_survive_restart(monkeypatch, tmp_path):
    """Blocker: pre_sleep_messages and sleep_stage_timeline reload without data loss."""
    monkeypatch.setattr(
        f"{PLUGIN_NAME}.main.StarTools.get_data_dir", lambda _name: str(tmp_path)
    )
    plugin = make_plugin(monkeypatch, tmp_path=tmp_path)
    plugin.weather_module = MagicMock()
    plugin.weather_module.get_current_season.return_value = "winter"
    plugin.weather_module.get_current_weather.return_value = "晴"
    plugin.weather_module.generate_season_prompt.return_value = "Season: winter"
    await plugin.initialize()
    session_id = "webchat:alice"

    plugin._record_pre_sleep_message(session_id, "before sleep", "alice")
    plugin.sleep_module.set_pre_sleep_messages(
        session_id, plugin._consume_pre_sleep_messages(session_id)
    )
    plugin.sleep_module.force_sleep(session_id)
    await plugin.data_manager.save_data(immediate=True)
    await plugin.data_manager.flush()

    raw = json.loads(
        tmp_path.joinpath(DataManager.DATA_FILE).read_text(encoding="utf-8")
    )
    persisted = raw["sessions"][session_id]["sleep_state_data"]
    assert persisted["pre_sleep_messages"][0]["content"] == "before sleep"
    assert isinstance(persisted["pre_sleep_messages"][0]["time"], str)
    assert all(
        isinstance(item["stage"], str) for item in persisted["sleep_stage_timeline"]
    )

    # Simulate a full restart: fresh DataManager, SleepModule, and plugin.
    reloaded = make_plugin(monkeypatch, tmp_path=tmp_path)
    await reloaded.initialize()
    state = reloaded.sleep_module._get_session_state(session_id)
    assert state["sleep_state"] == SleepState.SLEEPING
    assert [m["content"] for m in state["pre_sleep_messages"]] == ["before sleep"]
    assert isinstance(state["pre_sleep_messages"][0]["time"], str)
    assert state["sleep_stage_timeline"]
    assert all(
        isinstance(item["stage"], SleepStage) for item in state["sleep_stage_timeline"]
    )
    assert reloaded.sleep_module.get_current_sleep_stage(session_id) is not None


@pytest.mark.asyncio
async def test_weather_uses_active_event_umo_for_provider_lookup(monkeypatch):
    """Minor: weather LLM provider lookup uses the active event's UMO."""
    umos = []
    context = MagicMock()
    context.get_using_provider_async = AsyncMock(
        side_effect=lambda **kwargs: (
            umos.append(kwargs.get("umo"))
            or types.SimpleNamespace(meta=lambda: types.SimpleNamespace(id="p1"))
        )
    )
    context.llm_generate = AsyncMock(
        return_value=types.SimpleNamespace(completion_text="sunny style")
    )
    weather = WeatherModule({"enable_llm_style": True}, data_manager=None)
    weather.set_context(context)

    event = FakeEvent("webchat:bob", "hello")
    monkeypatch.setattr(
        f"{PLUGIN_NAME}.modules.weather_module.current_message_event",
        types.SimpleNamespace(
            get=lambda: types.SimpleNamespace(
                _execution_active=True, unified_msg_origin=event.unified_msg_origin
            )
        ),
    )
    result = await weather.generate_llm_style("晴")
    assert umos == ["webchat:bob"]
    assert result == "sunny style"


@pytest.mark.asyncio
async def test_metadata_declares_astrbot_430_minimum():
    """Major: metadata lower bound matches the imported 4.30 APIs."""
    import yaml

    metadata = yaml.safe_load(
        (WORKTREE_ROOT / "metadata.yaml").read_text(encoding="utf-8")
    )
    assert metadata["astrbot_version"] == ">=4.30.0,<5"
    assert "AstrBot v4.30.0+ (<5)" in (WORKTREE_ROOT / "README.md").read_text(
        encoding="utf-8"
    )


@pytest.mark.asyncio
async def test_sleep_restart_roundtrip_preserves_timeline_and_legacy_recovery(
    monkeypatch, tmp_path
):
    """L2 new saves survive reload; legacy saves without start time are recovered."""
    monkeypatch.setattr(
        f"{PLUGIN_NAME}.main.StarTools.get_data_dir", lambda _name: str(tmp_path)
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
        {
            session_id: {
                "sleep_state_data": {"tiredness": 100, "sleep_state": "sleeping"}
            }
        }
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
    await dm.flush()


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

    event.plugins_name = PLUGIN_NAME
    monkeypatch.setattr(
        star_handlers_registry, "get_handlers_by_event_type", injected_handlers
    )
    stopped_by_hook = await call_event_hook(event, EventType.OnWaitingLLMRequestEvent)
    assert stopped_by_hook is True
    assert event.is_stopped() is True


@pytest.mark.asyncio
async def test_data_manager_corrupt_file_is_never_overwritten(tmp_path):
    """Round-3 blocker: corrupt JSON is backed up but original bytes stay intact."""
    data_file = tmp_path / DataManager.DATA_FILE
    original = '{"sessions": {"webchat:bob": {"tiredness": 42}}, BROKEN'
    data_file.write_text(original, encoding="utf-8")
    original_bytes = data_file.read_bytes()

    dm = DataManager(str(tmp_path))
    assert dm._load_failed is True
    dm.update_session_data("webchat:new", "note", "should not overwrite")
    await dm.save_data(immediate=True)
    await dm.flush()

    backups = list(tmp_path.glob(f"{DataManager.DATA_FILE}.corrupt.*"))
    assert len(backups) == 1
    assert backups[0].read_bytes() == original_bytes
    assert data_file.read_bytes() == original_bytes
    assert dm._load_failed is True


@pytest.mark.asyncio
async def test_data_manager_unreadable_file_is_never_overwritten(tmp_path):
    """Round-3 blocker: chmod 000 read failure keeps read-only, original untouched."""
    data_file = tmp_path / DataManager.DATA_FILE
    original = json.dumps(
        {"sessions": {"webchat:bob": {"sleep_state_data": {"tiredness": 42}}}},
        ensure_ascii=False,
    )
    data_file.write_text(original, encoding="utf-8")
    original_bytes = data_file.read_bytes()
    data_file.chmod(0)
    try:
        dm = DataManager(str(tmp_path))
        assert dm._load_failed is True
        dm.update_session_data("webchat:new", "note", "should not overwrite")
        await dm.save_data(immediate=True)
        await dm.flush()
        backups = list(tmp_path.glob(f"{DataManager.DATA_FILE}.corrupt.*"))
        # chmod 000 prevents reading for backup, but the original is still untouched.
        assert backups == []
        assert dm._load_failed is True
    finally:
        data_file.chmod(0o600)
        assert data_file.read_bytes() == original_bytes


@pytest.mark.asyncio
async def test_data_manager_blocks_write_when_backup_paths_fail(monkeypatch, tmp_path):
    """Round-3 blocker: with load failure, no write path may replace the original."""
    data_file = tmp_path / DataManager.DATA_FILE
    original = '{"sessions": {"webchat:bob": {"tiredness": 9}}}'
    data_file.write_text(original, encoding="utf-8")
    dm = DataManager(str(tmp_path))
    dm._load_failed = True
    replace = MagicMock(side_effect=AssertionError("must not replace original"))
    monkeypatch.setattr(os, "replace", replace)
    await dm.save_data(immediate=True)
    assert data_file.read_text(encoding="utf-8") == original
    replace.assert_not_called()


@pytest.mark.asyncio
async def test_l1_injection_survives_reset_compression_and_consecutive_turns(monkeypatch):
    """Blocker 2: fresh L1 every turn; reset/compression keeps it available."""
    plugin = make_plugin(monkeypatch)
    configure_fake_modules(plugin)
    event = FakeEvent("webchat:alice", "hello")

    # Turn 1: inject a fresh _no_save block.
    req1 = ProviderRequest(prompt="hello", contexts=[])
    build_spy = AsyncMock(wraps=plugin._build_l1_block)
    plugin._build_l1_block = build_spy
    await plugin.on_llm_request(event, req1)
    assert build_spy.await_count == 1
    dumped = [p.model_dump_for_context() for p in req1.extra_user_content_parts]
    history = persistent_messages(
        [{"role": "user", "content": dumped + [{"type": "text", "text": "hello"}]}]
    )


    # Turn 2 & 3: state unchanged, but L1 is rebuilt every request because it
    # is not persisted; history stays free of TWS_STATE.
    for _ in range(2):
        req = ProviderRequest(prompt="again", contexts=history)
        await plugin.on_llm_request(event, req)
        injected = [p for p in req.extra_user_content_parts if "<<<TWS_STATE>>>" in p.text]
        assert len(injected) == 1
        assert injected[0]._no_save is True
    assert build_spy.await_count == 3

    # /reset or compression clears history: must still inject a valid block.
    for cleared in ([], [{"role": "user", "content": "compressed summary"}]):
        req = ProviderRequest(prompt="after clear", contexts=list(cleared))
        await plugin.on_llm_request(event, req)
        injected = [
            p for p in req.extra_user_content_parts if "<<<TWS_STATE>>>" in p.text
        ]
        assert len(injected) == 1
        assert "Season: winter" in injected[0].text

    # Stripping from a mixed list part preserves the user's own text.
    mixed = [
        {
            "role": "user",
            "content": [
                {
                    "type": "text",
                    "text": "hello <<<TWS_STATE>>>\nstale\n<<</TWS_STATE>>> world",
                }
            ],
        }
    ]
    assert plugin._strip_l1_blocks_from_contexts(mixed) == 1
    assert mixed[0]["content"][0]["text"] == "hello  world"


@pytest.mark.asyncio
async def test_lazy_sleep_load_restores_timeline_and_isolates_bad_sessions(tmp_path):
    """Blocker 3: lazy loader restores enum stages; bad records do not abort others."""
    dm = DataManager(str(tmp_path))
    dm._data["sessions"] = {
        "webchat:bad": {"sleep_state_data": {"tiredness": "bad", "sleep_state": "NOPE"}},
        "webchat:lazy": {
            "sleep_state_data": {
                "tiredness": 30,
                "sleep_state": "sleeping",
                "sleep_stage_timeline": [
                    {"stage": "REM", "start": 0, "end": 10},
                    {"stage": "N1", "start": 10, "end": 20},
                ],
            }
        },
    }
    sleep = SleepModule({}, data_manager=dm, context=None)
    sleep._load_all_sessions()
    assert "webchat:lazy" in sleep._session_states
    timeline = sleep._session_states["webchat:lazy"]["sleep_stage_timeline"]
    assert timeline[0]["stage"] == SleepStage.REM
    assert timeline[1]["stage"] == SleepStage.N1

    # Lazy path via _get_session_state must also restore enum stages.
    fresh = SleepModule({}, data_manager=dm, context=None)
    state = fresh._get_session_state("webchat:lazy")
    assert state["sleep_stage_timeline"][0]["stage"] == SleepStage.REM


@pytest.mark.asyncio
async def test_sqlite_history_does_not_accumulate_l1_over_five_turns(
    monkeypatch, tmp_path
):
    """Blocker 2: real SQLite projection never stores TWS_STATE blocks."""
    db = SQLiteDatabase(str(tmp_path / "conversation.sqlite"))
    await db.initialize()
    conversation = await db.create_conversation("webchat:alice", "webchat")
    manager = ConversationManager(db)
    writer = await manager.create_event_writer(
        conversation.conversation_id, include_history=True
    )
    await writer.start_turn({"umo": "webchat:alice"})

    plugin = make_plugin(monkeypatch)
    configure_fake_modules(plugin)
    event = FakeEvent("webchat:alice", "hello")

    block_re = TimeWeatherSleepPlugin._TWS_STATE_BLOCK_RE
    projected_l1_counts = []
    projected_l1_chars = []
    injected_per_turn = []

    for turn in range(5):
        snapshot = await db.conversation_store.read(
            conversation.conversation_id, include_history=True
        )
        contexts = persistent_messages(snapshot.messages)
        req = ProviderRequest(prompt=f"turn-{turn}", contexts=list(contexts))
        await plugin.on_llm_request(event, req)
        injected = [
            p for p in req.extra_user_content_parts if "<<<TWS_STATE>>>" in p.text
        ]
        assert len(injected) == 1
        assert injected[0]._no_save is True
        injected_per_turn.append(injected[0].text)

        messages = load_messages(contexts) + [
            Message.model_validate(await req.assemble_context())
        ]
        for msg in messages:
            if msg.role == "user":
                part = TextPart(text=f"user-{turn}")
                msg.content = (
                    [part]
                    if isinstance(msg.content, str)
                    else list(msg.content) + [part]
                )
            elif msg.role == "assistant":
                msg.content = TextPart(text=f"assistant-{turn}")
        run_context = types.SimpleNamespace(messages=messages)
        await plugin.on_agent_done(event, run_context, None)
        await writer.save_history(
            dump_messages(messages, include_temporary=True), token_usage=0
        )

        snapshot = await db.conversation_store.read(
            conversation.conversation_id, include_history=True
        )
        projection = persistent_messages(snapshot.messages)
        blocks = []
        for msg in projection:
            content = msg.get("content")
            if isinstance(content, str):
                blocks.extend(block_re.findall(content))
            elif isinstance(content, list):
                for part in content:
                    if isinstance(part, dict) and isinstance(part.get("text"), str):
                        blocks.extend(block_re.findall(part["text"]))
        projected_l1_counts.append(len(blocks))
        projected_l1_chars.append(sum(len(block) for block in blocks))

    assert injected_per_turn == [injected_per_turn[0]] * 5
    assert projected_l1_counts == [0, 0, 0, 0, 0]
    assert projected_l1_chars == [0, 0, 0, 0, 0]


@pytest.mark.asyncio
async def test_on_agent_done_strips_markers_when_part_count_unchanged(monkeypatch):
    """Round-3 regression: cleaning text inside a single part must be written back."""
    plugin = make_plugin(monkeypatch)
    configure_fake_modules(plugin)

    stale_tag = "<<<TWS_TAG>>>\ntired\n<<</TWS_TAG>>>"
    run_context = types.SimpleNamespace(
        messages=[
            types.SimpleNamespace(
                role="user",
                content=[TextPart(text=f"hello {stale_tag} world")],
            )
        ]
    )
    await plugin.on_agent_done(FakeEvent("webchat:alice", "hi"), run_context, None)

    assert len(run_context.messages[0].content) == 1
    assert run_context.messages[0].content[0].text == "hello  world"

    # Same cleanup on dict content parts (as produced by dump_messages), with
    # an L1 block kept in the nearest (last) message and an older one dropped.
    dict_context = types.SimpleNamespace(
        messages=[
            types.SimpleNamespace(
                role="user",
                content=[
                    {"type": "text", "text": "old <<<TWS_STATE>>>\nwinter\n<<</TWS_STATE>>>"}
                ],
            ),
            types.SimpleNamespace(
                role="user",
                content=[
                    {
                        "type": "text",
                        "text": "hi <<<TWS_STATE>>>\nsummer\n<<</TWS_STATE>>> "
                        + stale_tag
                        + " there",
                    }
                ],
            ),
        ]
    )
    await plugin.on_agent_done(
        FakeEvent("webchat:alice", "hi"), dict_context, None
    )
    assert dict_context.messages[0].content[0]["text"] == "old "
    assert dict_context.messages[1].content[0]["text"] == (
        "hi <<<TWS_STATE>>>\nsummer\n<<</TWS_STATE>>>  there"
    )
