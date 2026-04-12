# AstrBot 时间天气睡眠感知插件

为 Bot 提供拟人化的时间感知、虚拟天气系统和睡眠困倦机制，让 AI 拥有更自然的行为表现。

## 功能特性

### 1. 时间感知模块
- 模糊时间描述（如"上午"、"傍晚"）
- 时间取整功能（支持自定义粒度）
- 自动注入时间信息到系统提示词
- 可自定义时间段划分和描述模板

### 2. 虚拟天气系统
- 9 种天气类型：晴、多云、阴、小雨、中雨、暴雨、雪、雷阵雨、雾
- 天气动态变化机制（概率触发）
- 天气-情绪映射（活力、温柔度、外向度等）
- 支持 LLM 生成风格指令
- 天气对困倦指数的影响

### 3. 睡眠困倦系统
- 困倦指数管理（0-150）
- 睡眠状态机（清醒、尝试入睡、失眠、睡眠中、午睡中、醒来）
- 睡眠阶段模拟（N1、N2、N3、REM）
- 自然醒/被吵醒机制
- 睡眠期间消息队列
- 梦境系统（REM 阶段）

### 4. 高度可配置
- 独立启用/禁用各模块
- 人格过滤（白名单/黑名单）
- 会话过滤（白名单/黑名单）
- 详细的配置项支持

## 安装方法

### 方式一：插件市场安装（推荐）
1. 打开 AstrBot 管理面板
2. 进入"插件市场"
3. 搜索 `astrbot_plugin_time_weather_sleep`
4. 点击安装并重启 AstrBot

### 方式二：手动安装
```bash
cd /path/to/astrbot/plugins
git clone https://github.com/AnteriorTAg127/astrbot_plugin_time_weather_sleep.git
```

## 管理员命令

| 命令 | 说明 | 示例 |
|------|------|------|
| `/感知状态` | 查看当前会话的感知状态 | `/感知状态` |
| `/感知设置` | 设置感知参数 | `/感知设置 困倦 50` |
| `/感知重置` | 重置当前会话的感知状态 | `/感知重置` |

### /感知设置 参数说明
- `困倦 <0-150>` - 设置困倦指数
- `天气 <天气名>` - 设置天气（晴/多云/阴/小雨/中雨/暴雨/雪/雷阵雨/雾）
- `睡眠 <开/关>` - 强制进入/退出睡眠

## 配置说明

### 基础配置
- `enable_plugin` - 插件总开关
- `debug_mode` - 调试模式（输出详细日志）
- `enable_admin_commands` - 启用管理员命令

### 模块开关
- `enable_time_module` - 启用时间感知模块
- `enable_weather_module` - 启用天气系统模块
- `enable_sleep_module` - 启用睡眠困倦模块

### 过滤配置
- `personality_filter_mode` - 人格过滤模式（disabled/whitelist/blacklist）
- `whitelist_personalities` - 人格白名单
- `blacklist_personalities` - 人格黑名单
- `session_filter_mode` - 会话过滤模式
- `whitelist_sessions` - 会话白名单
- `blacklist_sessions` - 会话黑名单

### 时间模块配置
- `time_rounding_minutes` - 时间取整粒度（分钟，默认 30）
- `time_config` - 时间段划分和模板配置（JSON）
- `enable_date_in_prompt` - 在提示词中包含日期
- `enable_time_in_prompt` - 在提示词中包含时间

### 天气模块配置
- `initial_weather` - 初始天气（默认"晴"）
- `weather_chain_config` - 天气链配置（主链+特殊天气）
- `weather_rules_config` - 天气变化规则
- `emotion_mapping_config` - 天气-情绪映射表
- `weather_coefficients_config` - 天气对困倦的影响系数
- `weather_enable_llm_style` - 启用 LLM 生成风格指令
- `weather_llm_style_cache_ttl` - 风格指令缓存时长（小时）

### 睡眠模块配置
- `initial_tiredness` - 初始困倦指数（默认 20）
- `sleep_threshold` - 入睡阈值（默认 80）

## 工作原理

### 事件监听机制
1. **on_llm_request** - 在 LLM 请求前注入系统提示词（时间、天气、困倦状态）
2. **on_waiting_llm_request** - 等待 LLM 请求时更新天气和困倦状态
3. **on_llm_response** - LLM 响应后更新困倦指数

### 数据持久化
- 会话状态存储在 AstrBot data 目录下
- 支持重启后恢复状态
- 每个会话独立存储

## 项目结构

```
astrbot_plugin_time_weather_sleep/
├── main.py                    # 插件主入口
├── modules/                   # 功能模块
│   ├── time_module.py        # 时间感知模块
│   ├── weather_module.py     # 天气系统模块
│   └── sleep_module.py       # 睡眠困倦模块
├── utils/                     # 工具类
│   ├── config_manager.py     # 配置管理
│   └── data_manager.py       # 数据持久化
├── _conf_schema.json         # 配置 Schema
├── metadata.yaml             # 插件元数据
└── README.md                 # 项目说明
```

## 依赖

- Python 3.8+
- AstrBot v4.23.0+

## 许可证

详见 [LICENSE](LICENSE) 文件

## 作者

AnteriorTAg127

## 仓库

https://github.com/AnteriorTAg127/astrbot_plugin_time_weather_sleep
