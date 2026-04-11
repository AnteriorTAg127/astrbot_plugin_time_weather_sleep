# AstrBot 时间天气睡眠插件

## 简介

 AstrBot 时间天气睡眠插件是一款精心设计的 AstrBot 扩展插件，旨在为机器人赋予更加人性化的时间感知、天气情绪和睡眠规律。通过模拟人类的日常生活节奏和情感变化，让 AstrBot 能够像真实的人一样，对时间、天气和睡眠状态产生自然的反应，从而提供更加真实、生动的对话体验。

 本插件采用了模块化的设计理念，将时间感知、天气系统和睡眠系统三大核心功能进行了完美的融合。每个模块都可以独立启用或禁用，用户可以根据实际需求灵活配置。同时，插件还提供了丰富的配置选项，包括人格过滤、黑白名单、模型选择等功能，满足不同场景下的定制化需求。

## 核心特性

### 1. 模糊时间感知系统

#### 功能描述

 模糊时间感知是本插件的一大创新点。传统的聊天机器人通常能够精确知道当前的具体时间，精确到秒。然而，这种精确的时间感知反而会让对话显得不够自然。人类在日常生活中，通常不会精确记住每一分钟的流逝，而是对时间有一个大致的感知。

 本插件通过模糊时间算法，将精确的时间转换为更加自然的表达方式。例如：

 - "现在是早上8点25分" 会变成 "现在是早上"
 - "现在是下午3点47分" 会变成 "现在是下午"
 - "现在是晚上11点58分" 会变成 "现在是深夜"

 这种模糊处理不仅增加了对话的自然感，还让机器人表现得更像真实的人类。

#### 技术实现

 时间模糊算法会根据配置的时间段划分规则，将24小时划分为多个时段：

 - 凌晨（0:00 - 5:59）
 - 早晨（6:00 - 8:59）
 - 上午（9:00 - 11:59）
 - 中午（12:00 - 13:59）
 - 下午（14:00 - 17:59）
 - 傍晚（18:00 - 19:59）
 - 晚上（20:00 - 22:59）
 - 深夜（23:00 - 23:59）

 用户可以根据实际需求调整每个时段的具体时间范围。

### 2. 虚拟天气系统

#### 功能描述

 虚拟天气系统是本插件的情感调节核心。不同于真实的气象数据，本插件采用预设的虚拟天气模式，通过精心设计的天气-情绪映射机制，让机器人的回复风格随着天气的变化而产生微妙的改变。

 这种设计的好处在于：

 - 不依赖外部API，稳定性高
 - 可以根据对话场景灵活调整天气类型
 - 天气变化可以影响机器人的整体语气和态度
 - 增加了对话的层次感和趣味性

#### 天气类型

 插件支持以下天气类型：

 | 天气类型 | 情绪特征 | 适用场景 |
 |---------|---------|---------|
 | 晴朗 | 积极、开朗、充满活力 | 愉快的对话 |
 | 多云 | 中性、温和、略带思考 | 日常交流 |
 | 阴天 | 沉稳、忧郁、略显消极 | 沉思对话 |
 | 雨天 | 安静、浪漫、情感丰富 | 倾诉场景 |
 | 雪天 | 纯洁、宁静、梦幻 | 特殊对话 |
 | 雾天 | 神秘、迷茫、朦胧 | 悬疑场景 |
 | 雷暴 | 激烈、紧张、戏剧性 | 激烈讨论 |
 | 大风 | 急躁、不稳定、易变 | 特殊场景 |

#### 天气与情绪的关联机制

 每种天气类型都会影响机器人在以下方面的表现：

 - 回复的语气和用词选择
 - 表情符号的使用频率
 - 对话题的态度倾向
 - 回复的长度和详细程度
 - 对某些特定话题的反应

### 3. 睡眠与困倦系统

#### 功能描述

 睡眠系统是本插件最具创新性的功能模块。通过模拟人类的睡眠规律，机器人能够展现出困倦、沉睡和清醒等不同的状态，极大地增强了对话的真实感和趣味性。

#### 睡眠流程

 完整的睡眠流程包括以下几个阶段：

 1. **清醒状态**：机器人正常工作，对各种话题都能做出积极的回应
 2. **困倦累积**：随着时间的推移，机器人会逐渐表现出困倦的迹象
 3. **入睡准备**：困倦程度达到一定阈值时，机器人开始准备入睡
 4. **深度睡眠**：机器人进入睡眠状态，回复会变得简短、含糊
 5. **梦境生成**：在睡眠过程中，可能会生成随机的梦境描述
 6. **自然醒来**：经过一定的睡眠时长后，机器人会自然醒来

#### 困倦影响

 困倦程度会影响机器人的：

 - 回复速度（困倦时回复会变慢）
 - 回复长度（困倦时回复会变短）
 - 用词准确度（困倦时可能会出现用词不当）
 - 话题关注度（困倦时对复杂话题的回应会减少）
 - 错误率（困倦时出错的可能性增加）

#### 梦境系统

 梦境生成功能会在机器人睡眠时随机触发，生成的梦境内容会：

 - 与最近的对话话题相关
 - 带有睡眠状态的特征（模糊、不连贯）
 - 符合当前的天气和情绪设定
 - 保持机器人的整体人设一致性

## 项目架构

### 目录结构详解

```
astrbot_plugin_time_weather_sleep/
│
├── modules/                          # 核心功能模块目录
│   ├── __init__.py                  # 模块初始化文件
│   ├── time_module.py               # 时间感知核心模块
│   │   ├── FuzzyTimeEngine         # 模糊时间引擎类
│   │   ├── TimePeriodCalculator    # 时段计算器
│   │   └── TimeExpressionGenerator # 时间表达生成器
│   │
│   ├── weather_module.py            # 天气系统核心模块
│   │   ├── WeatherSystem            # 天气系统主类
│   │   ├── WeatherEmotionMapper     # 天气情绪映射器
│   │   ├── WeatherStyleGenerator    # 天气风格生成器
│   │   └── WeatherDataManager       # 天气数据管理器
│   │
│   └── sleep_module.py              # 睡眠系统核心模块
│       ├── SleepEngine              # 睡眠引擎主类
│       ├── SleepStateManager        # 睡眠状态管理器
│       ├── DreamGenerator           # 梦境生成器
│       └── DrowsinessTracker        # 困倦追踪器
│
├── utils/                            # 工具类目录
│   ├── __init__.py                  # 工具模块初始化
│   ├── config_manager.py            # 配置管理器
│   │   ├── ConfigLoader            # 配置文件加载器
│   │   ├── ConfigValidator         # 配置验证器
│   │   └── ConfigSerializer        # 配置序列化器
│   │
│   └── data_manager.py              # 数据管理器
│       ├── DataPersistence          # 数据持久化
│       ├── CacheManager             # 缓存管理
│       └── StateManager             # 状态管理
│
├── data/                             # 持久化数据存储目录
│   ├── time_states.json            # 时间状态数据
│   ├── weather_data.json           # 天气数据缓存
│   ├── sleep_states.json           # 睡眠状态数据
│   └── user_preferences.json       # 用户偏好设置
│
├── main.py                           # 插件主入口文件
│   ├── PluginMeta                  # 插件元信息
│   ├── PluginCore                  # 插件核心类
│   ├── register_commands          # 指令注册
│   └── initialize_modules         # 模块初始化
│
├── _conf_schema.json                # 配置JSON Schema定义
├── requirements.txt                 # Python依赖包列表
├── README.md                        # 项目说明文档
├── LICENSE                          # 许可证文件
└── metadata.yaml                    # 插件元数据配置
```

### 模块依赖关系

```
main.py (主入口)
    │
    ├── config_manager.py (配置管理)
    │       └── data_manager.py (数据管理)
    │
    └── modules/
            │
            ├── time_module.py
            │       └── 依赖: config_manager.py, data_manager.py
            │
            ├── weather_module.py
            │       └── 依赖: config_manager.py, data_manager.py
            │
            └── sleep_module.py
                    └── 依赖: config_manager.py, data_manager.py
```

## 安装指南

### 环境要求

 在开始安装之前，请确保您的系统满足以下要求：

#### 软件要求

 - **Python版本**：Python 3.8 或更高版本
 - **操作系统**：Windows / Linux / macOS
 - **AstrBot版本**：AstrBot 2.0 或更高版本
 - **网络环境**：需要访问 PyPI 下载依赖包

#### 硬件要求

 - **内存**：最低 512MB，建议 2GB 或以上
 - **磁盘空间**：至少 100MB 可用空间
 - **网络**：稳定的互联网连接（用于下载依赖）

### 安装步骤

#### 方法一：AstrBot 插件市场安装（推荐）

 这是最简单的安装方式，适合大多数用户：

 1. 打开 AstrBot 管理后台
 2. 进入"插件管理"页面
 3. 点击"插件市场"或"插件商店"
 4. 在搜索框中输入 `time_weather_sleep` 或 `时间天气睡眠`
 5. 找到插件后，点击"安装"按钮
 6. 等待安装完成后，在插件列表中找到本插件
 7. 点击"启用"按钮启动插件
 8. 根据需要调整配置参数

#### 方法二：Git 手动安装

 适合高级用户或开发者：

 1. 打开终端或命令提示符
 2. 切换到 AstrBot 插件目录：
    ```bash
    cd /path/to/astrbot/plugins
    ```
 3. 使用 Git 克隆仓库：
    ```bash
    git clone https://github.com/yourusername/astrbot_plugin_time_weather_sleep.git
    ```
 4. 进入插件目录：
    ```bash
    cd astrbot_plugin_time_weather_sleep
    ```
 5. 安装依赖包：
    ```bash
    pip install -r requirements.txt
    ```
 6. 重启 AstrBot 服务：
    ```bash
    # 重启命令取决于您的 AstrBot 启动方式
    systemctl restart astrbot
    # 或者
    python -m astrbot
    ```
 7. 在 AstrBot 后台启用插件

#### 方法三：手动下载安装

 如果您无法访问 Git，可以使用此方法：

 1. 在 GitHub 仓库页面点击"Code"按钮
 2. 选择"Download ZIP"下载压缩包
 3. 解压到 AstrBot 的插件目录
 4. 重命名为 `astrbot_plugin_time_weather_sleep`
 5. 打开终端，切换到插件目录
 6. 运行 `pip install -r requirements.txt`
 7. 重启 AstrBot 服务

### 依赖安装验证

 安装完成后，可以通过以下命令验证依赖是否正确安装：

 ```bash
 python -c "import aiohttp; print('aiohttp version:', aiohttp.__version__)"
 ```

 如果输出了版本号，说明依赖安装成功。

## 详细配置说明

### 配置文件位置

 插件的配置文件位于：`/path/to/astrbot/data/plugins/astrbot_plugin_time_weather_sleep/_conf_schema.json`

 同时，运行时数据会保存在 `data/` 目录下。

### 配置参数详解

#### 全局配置

```json
{
  "plugin_name": "时间天气睡眠插件",
  "version": "1.0.0",
  "author": "Plugin Author",
  "description": "为 AstrBot 添加时间感知、天气系统和睡眠功能"
}
```

#### 模块开关配置

```json
{
  "modules": {
    "enable_time": {
      "type": "boolean",
      "default": true,
      "description": "是否启用时间感知功能",
      "options": {
        "true": "启用 - 机器人将具备模糊时间感知能力",
        "false": "禁用 - 机器人不具备时间感知功能"
      }
    },
    "enable_weather": {
      "type": "boolean",
      "default": true,
      "description": "是否启用天气系统",
      "options": {
        "true": "启用 - 天气会影响机器人的情绪和回复风格",
        "false": "禁用 - 天气系统不生效"
      }
    },
    "enable_sleep": {
      "type": "boolean",
      "default": true,
      "description": "是否启用睡眠系统",
      "options": {
        "true": "启用 - 机器人会模拟人类睡眠规律",
        "false": "禁用 - 机器人不会进入睡眠状态"
      }
    }
  }
}
```

#### 时间感知配置

```json
{
  "time_config": {
    "fuzzy_mode": {
      "type": "boolean",
      "default": true,
      "description": "是否启用模糊时间模式",
      "note": "模糊模式下，机器人不会知道具体分钟数"
    },
    "periods": {
      "type": "object",
      "default": {
        "dawn": {"start": "05:00", "end": "06:59"},
        "morning": {"start": "07:00", "end": "09:59"},
        "forenoon": {"start": "10:00", "end": "11:59"},
        "noon": {"start": "12:00", "end": "13:59"},
        "afternoon": {"start": "14:00", "end": "17:59"},
        "evening": {"start": "18:00", "end": "19:59"},
        "night": {"start": "20:00", "end": "22:59"},
        "midnight": {"start": "23:00", "end": "04:59"}
      },
      "description": "时间段定义，可根据需要调整",
      "customizable": true
    },
    "time_expressions": {
      "type": "object",
      "description": "不同时间段的时间表达方式",
      "examples": {
        "dawn": ["天快亮了", "清晨时分", "黎明前"],
        "morning": ["早上好", "新的一天开始了", "早晨"],
        "afternoon": ["下午时分", "午后的阳光", "下午"],
        "evening": ["傍晚时分", "夕阳西下", "黄昏"],
        "night": ["夜深了", "夜晚", "夜色"]
      }
    }
  }
}
```

#### 天气系统配置

```json
{
  "weather_config": {
    "current_weather": {
      "type": "string",
      "default": "sunny",
      "description": "当前天气类型",
      "options": [
        "sunny",      // 晴朗
        "cloudy",     // 多云
        "overcast",   // 阴天
        "rainy",      // 雨天
        "snowy",      // 雪天
        "foggy",      // 雾天
        "stormy",     // 雷暴
        "windy"       // 大风
      ]
    },
    "weather_change_interval": {
      "type": "integer",
      "default": 3600,
      "description": "天气自动变化间隔（秒）",
      "note": "设置为0则禁用自动变化"
    },
    "emotion_mapping": {
      "type": "object",
      "description": "天气类型到情绪的映射关系",
      "default": {
        "sunny": {
          "mood": "positive",
          "energy": 0.9,
          "expressiveness": 0.8
        },
        "cloudy": {
          "mood": "neutral",
          "energy": 0.6,
          "expressiveness": 0.5
        },
        "overcast": {
          "mood": "melancholic",
          "energy": 0.4,
          "expressiveness": 0.3
        },
        "rainy": {
          "mood": "romantic",
          "energy": 0.5,
          "expressiveness": 0.6
        },
        "snowy": {
          "mood": "peaceful",
          "energy": 0.4,
          "expressiveness": 0.5
        },
        "foggy": {
          "mood": "mysterious",
          "energy": 0.3,
          "expressiveness": 0.7
        },
        "stormy": {
          "mood": "intense",
          "energy": 1.0,
          "expressiveness": 1.0
        },
        "windy": {
          "mood": "unstable",
          "energy": 0.8,
          "expressiveness": 0.9
        }
      }
    }
  }
}
```

#### 睡眠系统配置

```json
{
  "sleep_config": {
    "enable_sleep_cycle": {
      "type": "boolean",
      "default": true,
      "description": "是否启用完整的睡眠周期"
    },
    "sleep_hours": {
      "type": "object",
      "description": "睡眠时间设置",
      "default": {
        "wake_time": "07:00",
        "sleep_time": "23:00",
        "nap_enabled": true,
        "nap_duration": 30
      }
    },
    "drowsiness_rate": {
      "type": "float",
      "default": 0.1,
      "min": 0.01,
      "max": 1.0,
      "description": "困倦累积速率（每小时增加的比例）",
      "note": "值越大，机器人越快进入困倦状态"
    },
    "dreams": {
      "type": "object",
      "default": {
        "enabled": true,
        "frequency": 0.3,
        "max_length": 100,
        "topics": ["日常", "自然", "奇幻", "回忆"]
      }
    },
    "sleep_behaviors": {
      "type": "object",
      "description": "不同睡眠状态下的行为配置",
      "default": {
        "drowsy": {
          "response_delay": 2.0,
          "response_length": "short",
          "error_rate": 0.1
        },
        "sleeping": {
          "response_delay": 5.0,
          "response_length": "minimal",
          "error_rate": 0.3
        },
        "waking": {
          "response_delay": 1.0,
          "response_length": "medium",
          "error_rate": 0.05
        }
      }
    }
  }
}
```

#### 人格过滤配置

```json
{
  "model_config": {
    "primary_model": {
      "type": "string",
      "default": "default",
      "description": "主模型名称"
    },
    "personality_filter": {
      "type": "object",
      "description": "人格过滤器配置",
      "default": {
        "enabled": true,
        "strictness": 0.7,
        "preserved_traits": ["humor", "empathy", "curiosity"]
      }
    },
    "blacklist": {
      "type": "array",
      "description": "禁用的话题关键词列表",
      "default": []
    },
    "whitelist": {
      "type": "array",
      "description": "优先响应的话题关键词列表",
      "default": []
    }
  }
}
```

## 使用指南

### 基础使用

#### 启用插件

 1. 登录 AstrBot 管理后台
 2. 进入"插件管理"页面
 3. 找到"时间天气睡眠插件"
 4. 点击开关按钮启用插件
 5. 点击"配置"按钮进入配置页面
 6. 根据需要调整各项参数
 7. 点击"保存"按钮应用配置

#### 验证插件状态

 插件启用后，可以通过以下方式验证：

 - 向机器人发送测试消息，观察是否有时间/天气/睡眠相关的自然反应
 - 查看日志文件，确认没有错误信息
 - 在配置页面查看插件状态显示

### 高级使用

#### 自定义时间段

 如果您想调整机器人的时间感知，可以修改 `time_config.periods` 配置：

 1. 打开配置文件
 2. 找到 `periods` 部分
 3. 修改各个时间段的具体时间
 4. 保存并重启插件

 示例：调整早晨时段

 ```json
 "periods": {
   "morning": {
     "start": "06:00",
     "end": "10:00"
   }
 }
 ```

#### 调整天气影响

 如果您想让天气对机器人产生更大的影响，可以：

 1. 提高 `weather_config.emotion_mapping` 中各项的 `expressiveness` 值
 2. 降低 `weather_config.weather_change_interval` 以增加天气变化频率
 3. 调整不同天气的 `energy` 值

#### 配置睡眠模式

 根据实际需求调整睡眠系统：

 - 如果希望机器人更容易困倦：提高 `sleep_config.drowsiness_rate`
 - 如果希望梦境更频繁：提高 `sleep_config.dreams.frequency`
 - 如果希望机器人睡得更久：调整 `sleep_config.sleep_hours`

### 使用场景示例

#### 场景一：日常对话

 在晴朗天气的早晨，机器人会以积极的态度回应您的问候：

 ```
 用户：早上好！
 机器人：早安！阳光明媚的一天开始了，感觉精神特别好呢～有什么我可以帮你的吗？
 ```

#### 场景二：深夜对话

 在深夜时分，机器人会表现出困倦：

 ```
 用户：你在干什么？
 机器人：（揉眼睛）嗯...有点困了...我刚好像在做梦...你有什么事吗...
 ```

#### 场景三：雨天倾诉

 在雨天，机器人会更加感性：

 ```
 用户：我今天心情不好
 机器人：（望着窗外的雨）这样的天气确实容易让人感到惆怅呢。雨声好像在倾听你的心事，愿意说说发生了什么吗？
 ```

#### 场景四：睡眠状态

 当机器人进入睡眠状态时：

 ```
 用户：你在吗？
 机器人：（沉睡中，发出轻微的呼吸声）zzZ...
 ```

#### 场景五：梦境描述

 在睡眠中触发梦境：

 ```
 用户：你梦到什么了？
 机器人：（半梦半醒）嗯...梦见...在下雪...很安静...有人在远处唱歌...
 ```

## 数据管理

### 数据存储位置

 所有持久化数据都存储在插件的 `data/` 目录下，这样即使插件更新或重装，数据也不会丢失。

#### 数据文件说明

 - **`time_states.json`**：存储机器人的时间感知状态、最后更新时间等
 - **`weather_data.json`**：存储天气数据缓存、天气历史记录等
 - **`sleep_states.json`**：存储睡眠状态、困倦程度、入睡时间等
 - **`user_preferences.json`**：存储用户个性化设置

### 数据备份

 建议定期备份 `data/` 目录，防止重要数据丢失：

 ```bash
 # 备份命令示例
 cp -r data/ data_backup_$(date +%Y%m%d)/
 ```

### 数据重置

 如需重置所有数据，可以：

 1. 停止 AstrBot 服务
 2. 删除 `data/` 目录下的所有文件
 3. 重启 AstrBot 服务

 注意：重置数据会导致所有状态回到初始值，请谨慎操作。

## 常见问题

### Q1：插件安装后没有反应怎么办？

 **可能原因及解决方案：**

 1. 检查 Python 版本是否满足要求（需要 3.8+）
    ```bash
    python --version
    ```

 2. 检查依赖是否安装成功
    ```bash
    pip list | grep aiohttp
    ```

 3. 查看 AstrBot 日志文件，检查是否有错误信息
    ```bash
    tail -f /path/to/astrbot/logs/astrbot.log
    ```

 4. 重启 AstrBot 服务
    ```bash
    systemctl restart astrbot
    ```

### Q2：时间感知不准确怎么办？

 **排查步骤：**

 1. 确认系统时间是否正确
 2. 检查 `time_config.periods` 配置是否正确
 3. 确认 `enable_time` 设置为 `true`
 4. 检查插件日志中的时间计算是否有异常

### Q3：天气系统如何生效？

 **配置步骤：**

 1. 确保 `enable_weather` 设置为 `true`
 2. 设置 `current_weather` 为期望的天气类型
 3. 调整 `emotion_mapping` 中的情绪映射
 4. 在对话中适当提及天气相关话题，观察机器人反应

### Q4：睡眠系统不工作怎么办？

 **检查清单：**

 1. 确认 `enable_sleep` 设置为 `true`
 2. 检查 `sleep_hours` 的时间配置是否合理
 3. 确认 `drowsiness_rate` 值不为0
 4. 检查系统时间是否准确
 5. 等待一段时间，观察困倦累积是否正常

### Q5：如何禁用某个功能模块？

 **操作步骤：**

 1. 打开插件配置页面
 2. 找到对应的开关设置
 3. 将其设置为 `false`（禁用）
 4. 保存配置
 5. 无需重启，配置会立即生效

### Q6：插件占用内存太多怎么办？

 **优化建议：**

 1. 将不需要的模块设置为禁用状态
 2. 增加 `weather_config.weather_change_interval` 减少天气计算频率
 3. 降低 `sleep_config.drowsiness_rate` 减少状态更新频率
 4. 定期清理 `data/` 目录下的缓存文件

### Q7：如何完全卸载插件？

 **卸载步骤：**

 1. 在 AstrBot 后台禁用并卸载插件
 2. 删除插件目录
    ```bash
    rm -rf /path/to/astrbot/plugins/astrbot_plugin_time_weather_sleep
    ```
 3. （可选）删除数据目录
    ```bash
    rm -rf /path/to/astrbot/data/plugins/astrbot_plugin_time_weather_sleep/data
    ```
 4. 重启 AstrBot 服务

## API 接口说明

### 内部 API

 插件内部提供以下 API 接口供其他模块调用：

#### 时间模块 API

 ```python
 # 获取当前模糊时间
 from modules.time_module import FuzzyTimeEngine
 time_engine = FuzzyTimeEngine()
 current_period = time_engine.get_current_period()
 # 返回: "morning", "afternoon" 等

 # 获取时间表达
 time_expression = time_engine.get_time_expression()
 # 返回: "早上好", "下午时分" 等
 ```

#### 天气模块 API

 ```python
 # 获取当前天气
 from modules.weather_module import WeatherSystem
 weather = WeatherSystem()
 current_weather = weather.get_current_weather()
 # 返回: "sunny", "rainy" 等

 # 获取情绪配置
 emotion_config = weather.get_emotion_config()
 # 返回: {"mood": "positive", "energy": 0.9, ...}
 ```

#### 睡眠模块 API

 ```python
 # 获取当前睡眠状态
 from modules.sleep_module import SleepEngine
 sleep_engine = SleepEngine()
 state = sleep_engine.get_sleep_state()
 # 返回: "awake", "drowsy", "sleeping" 等

 # 获取困倦程度
 drowsiness = sleep_engine.get_drowsiness_level()
 # 返回: 0.0 到 1.0 之间的浮点数
 ```

### 插件钩子

 插件提供以下钩子函数，可在其他插件中调用：

 ```python
 # 在其他插件中导入钩子
 from astrbot_plugin_time_weather_sleep.hooks import (
     on_time_changed,
     on_weather_changed,
     on_sleep_state_changed
 )

 # 使用钩子
 @on_time_changed
 def handle_time_change(new_period):
     print(f"时间变化了：{new_period}")

 @on_weather_changed
 def handle_weather_change(new_weather):
     print(f"天气变化了：{new_weather}")
 ```

## 注意事项

### 重要提醒

 1. **数据备份**：在进行插件更新之前，请务必备份 `data/` 目录
 2. **配置检查**：更新插件后，建议检查并更新配置文件，确保兼容性
 3. **版本兼容性**：请确保您的 AstrBot 版本支持本插件
 4. **资源占用**：插件会占用一定的内存和 CPU 资源，请根据服务器配置合理使用

### 安全建议

 1. **配置权限**：确保配置文件权限设置正确，防止未授权访问
 2. **数据安全**：不要将 `data/` 目录中的敏感信息分享给他人
 3. **网络访问**：插件不需要访问外部网络，可以放心在离线环境中使用
 4. **日志审查**：定期查看日志文件，及时发现和处理异常情况

### 性能优化建议

 1. **定期清理**：定期清理 `data/` 目录中的旧数据，减少存储占用
 2. **合理配置**：根据实际需求调整配置，避免不必要的资源消耗
 3. **状态管理**：避免频繁的状态切换，减少计算开销
 4. **缓存利用**：插件内部有缓存机制，请合理利用

## 故障排除

### 常见错误及解决方案

#### 错误1：ImportError: No module named 'aiohttp'

 **原因**：未安装依赖包
 **解决方案**：
 ```bash
 pip install aiohttp
 ```

#### 错误2：Config validation failed

 **原因**：配置文件格式错误或缺少必填项
 **解决方案**：
 1. 检查 JSON 格式是否正确
 2. 参照 `_conf_schema.json` 补全必填项
 3. 使用 JSON 验证工具检查语法

#### 错误3：Plugin initialization failed

 **原因**：插件初始化失败，可能是配置或代码问题
 **解决方案**：
 1. 查看 AstrBot 日志获取详细错误信息
 2. 检查配置文件是否正确
 3. 尝试重置配置文件为默认值
 4. 查看是否与其他插件冲突

#### 错误4：Time period not found

 **原因**：时间段配置错误
 **解决方案**：
 1. 检查 `time_config.periods` 配置
 2. 确保所有时间段都正确覆盖24小时
 3. 避免时间段重叠

#### 错误5：Weather type invalid

 **原因**：使用了不支持的天气类型
 **解决方案**：
 1. 检查 `weather_config.current_weather` 的值
 2. 确保使用支持的天气类型：`sunny`, `cloudy`, `overcast`, `rainy`, `snowy`, `foggy`, `stormy`, `windy`

### 日志分析

#### 查看插件日志

 ```bash
 # 查看 AstrBot 主日志
 tail -f /path/to/astrbot/logs/astrbot.log | grep time_weather_sleep

 # 查看错误日志
 grep -i error /path/to/astrbot/logs/astrbot.log
 ```

#### 启用调试模式

 在配置文件中添加：

 ```json
 {
   "debug_mode": true
 }
 ```

 然后重启插件，查看更详细的日志输出。

## 更新日志

### v1.0.0 (2026-04-12)

 **新增功能：**

 - 模糊时间感知系统
 - 虚拟天气系统
 - 睡眠与困倦系统
 - 完整的配置管理系统
 - 数据持久化功能
 - 人格过滤系统
 - 黑白名单配置

 **初始版本发布**

## 贡献指南

### 如何贡献

 我们欢迎社区成员贡献代码、文档和问题反馈！

#### 报告问题

 如果您发现任何问题，请在 GitHub Issues 中提交，包括：

 - 详细的错误描述
 - 复现步骤
 - 环境信息（Python版本、操作系统、AstrBot版本等）
 - 相关日志截图

#### 提交代码

 1. Fork 本仓库
 2. 创建您的功能分支 (`git checkout -b feature/AmazingFeature`)
 3. 提交您的更改 (`git commit -m 'Add some AmazingFeature'`)
 4. 推送到分支 (`git push origin feature/AmazingFeature`)
 5. 创建 Pull Request

#### 代码规范

 - 使用 Python 3.8+ 语法
 - 遵循 PEP 8 代码规范
 - 添加必要的注释和文档字符串
 - 确保代码通过现有的单元测试
 - 使用 ruff 工具格式化代码

### 开发环境设置

 ```bash
 # 克隆仓库
 git clone https://github.com/yourusername/astrbot_plugin_time_weather_sleep.git
 cd astrbot_plugin_time_weather_sleep

 # 创建虚拟环境
 python -m venv venv
 source venv/bin/activate  # Linux/Mac
 # 或
 venv\Scripts\activate  # Windows

 # 安装依赖
 pip install -r requirements.txt

 # 安装开发依赖
 pip install pytest ruff black

 # 运行测试
 pytest

 # 格式化代码
 ruff check .
 ```

## 技术支持

### 获取帮助

 - **文档**：查看本 README 文件和代码注释
 - **Issues**：在 GitHub Issues 中提问
 - **讨论**：参与 GitHub Discussions

### 联系方式

 - **GitHub Issues**：用于提交问题和建议
 - **邮箱**：support@example.com（示例）

## 许可证

 本插件采用 [LICENSE](LICENSE) 文件中指定的许可证。

 详细许可证信息请查看 [LICENSE](LICENSE) 文件。

## 鸣谢

 感谢以下人员和项目的贡献：

 - AstrBot 官方团队提供的插件开发框架
 - 所有提交问题和代码的社区成员
 - 依赖库开发者

## 总结

 AstrBot 时间天气睡眠插件致力于为 AstrBot 用户提供更加智能化、人性化的对话体验。通过模拟人类的日常生活节奏和情感变化，让机器人不再是冰冷的程序，而是一个有血有肉、有情感有节奏的数字伙伴。

 我们期待您的使用和反馈，共同打造更加优秀的插件！

 ---

 **版本信息**：v1.0.0
 **最后更新**：2026-04-12
 **维护者**：Plugin Author
