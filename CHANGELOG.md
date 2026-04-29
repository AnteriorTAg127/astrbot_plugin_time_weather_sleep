# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [v1.1.0] - 2026-04-29

### Added
- 时间查询检测功能：当用户输入包含"现在几点了"等询问时间的关键词时，自动在用户消息前注入精确的当前时间
- `get_current_time` LLM 工具，模型可在对话中主动获取精确时间
- 醒来困倦恢复量配置项 `wake_tiredness_reduction` 和 `wake_tiredness_reduction_interrupted`
- 睡眠期间连续消息跟踪机制，同一发送者在 30 秒内的连续消息仅触发一次唤醒检查
- 天气模块计划变化时间过期的自动重置与清理逻辑
- 数据管理器异步任务处理的可靠性优化

### Changed
- `time_module.py`：新增 `contains_time_query()` 和 `get_time_injection_text()` 方法
- `sleep_module.py`：唤醒逻辑增加连续消息判断参数 `is_consecutive`
- `data_manager.py`：优化异步任务队列处理，增强异常保护
- `metadata.yaml`：版本更新至 v1.1.0

### Fixed
- 天气模块中计划变化时间过期后未正确重置的问题
- 数据管理器在并发场景下的异步任务处理竞态条件

## [v1.0.1] - 2026-04-16

### Added
- LLM 调用限流机制（`utils/rate_limiter.py`），基于令牌桶算法，默认每分钟 5 次，防止并发过载
- 数据存储节流机制（`Debouncer`），默认延迟 5 秒保存，合并短时间内的多次数据变更减少 IO 操作
- 睡眠回复锁机制（`asyncio.Lock` + 2 秒延迟），避免睡眠期间多条消息刷屏
- 睡眠回复多样化：7 种随机回复（Zzz...、呼...、嗯...、别吵...、嘘...、（翻身）、（咂嘴））
- 困倦等级阈值配置项 `tiredness_thresholds_config`，支持自定义 mild/significant/extreme 三级阈值
- 详细改进记录文档 `IMPROVEMENTS.md`

### Changed
- **天气系统重构**：天气变化机制从概率触发改为基于随机时长的变化模式，增加主天气链双向变化逻辑
- **季节系统引入**：新增 `season_config` 配置，支持北/南半球，季节相关的特殊天气限制（如雪只在冬季出现）
- **天气模块配置重构**：支持从外部 JSON 文件加载配置，新增 LLM 风格指令生成（`weather_enable_llm_style`）和缓存机制（`weather_llm_style_cache_ttl`）
- **睡眠系统重构**：
  - 困倦提示词从单一模式改为分级模式（mild/significant/extreme）
  - 新增起床气效果（`grumpy_config`）：醒来后若干轮对话内活力降低、攻击倾向增加
  - 新增梦境生成系统（`dream_config`）：基于入睡前对话历史，支持噩梦概率计算
  - 新增失眠判断逻辑（`insomnia_check_prompt_template`）：调用 LLM 判断角色是否失眠
  - 新增睡眠期间消息总结功能（`wake_summary_prompt_template`）
  - 睡眠状态机扩展（尝试入睡、失眠、N1/N2/N3/REM 睡眠阶段）
- **数据管理重构**：`DataManager` 重构为基于插件数据目录的结构，引入会话状态概念，支持 JSON 持久化
- **时间模块调整**：移除对 LLM 的依赖，使用固定模板生成时间描述
- **配置管理增强**：`ConfigManager` 重构，支持从 `_conf_schema.json` 默认值和外部配置文件加载
- **异常处理细化**：将宽泛的 `Exception` 捕获拆分为 `ValueError`、`KeyError`、`TypeError`、`OSError`、`RuntimeError`、`ConnectionError`、`TimeoutError` 等具体类型

### Fixed
- 梦境生成逻辑：只使用入睡前的对话历史生成梦境，避免睡眠期间的消息导致时间错乱
- `_enter_sleep` 方法中新增 `pre_sleep_messages` 字段保存入睡前的消息记录

### Performance
- 高频日志从 `info` 降级为 `debug`，减少生产环境日志噪音

## [v1.0.0] - 2026-04-12

### Added
- 🎉 初始版本发布

**时间感知模块：**
- 模糊时间描述（上午、傍晚等），支持自定义时间段划分和描述模板
- 时间取整功能（可配置粒度，默认 30 分钟）
- 自动注入时间信息到系统提示词

**虚拟天气系统：**
- 9 种天气类型：晴、多云、阴、小雨、中雨、暴雨、雪、雷阵雨、雾
- 天气动态变化机制（基于概率触发）
- 天气-情绪映射（活力、温柔度、外向度、内省度等参数）
- 天气对困倦指数的影响系数

**睡眠困倦系统：**
- 困倦指数管理（0-150），基于时间段、对话轮次动态变化
- 睡眠状态机：清醒、尝试入睡、睡眠中、醒来
- 睡眠窗口机制（夜间睡眠窗口 22:00-06:00，午睡窗口 13:00-15:00）
- 自然醒/被吵醒/噩梦惊醒机制
- 睡眠期间消息队列（防刷屏保护）

**基础架构：**
- 插件主入口和事件监听机制（`on_llm_request` / `on_waiting_llm_request` / `on_llm_response`）
- 数据管理器（`DataManager`）支持会话状态存储
- 配置管理器（`ConfigManager`）支持从 `_conf_schema.json` 读取配置
- 管理员命令：`/感知状态`、`/感知设置`、`/感知重置`
- 人格过滤和会话过滤（白名单/黑名单模式）
- 模块独立开关配置
- 完整项目文档和配置说明

[v1.1.0]: https://github.com/AnteriorTAg127/astrbot_plugin_time_weather_sleep/compare/v1.0.1...v1.1.0
[v1.0.1]: https://github.com/AnteriorTAg127/astrbot_plugin_time_weather_sleep/compare/v1.0.0...v1.0.1
[v1.0.0]: https://github.com/AnteriorTAg127/astrbot_plugin_time_weather_sleep/releases/tag/v1.0.0
