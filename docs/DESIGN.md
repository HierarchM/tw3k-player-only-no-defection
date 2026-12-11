# 设计说明

## 需求

> 我方派系内的武将永不叛变；**仅我方**，敌方不受影响。

"仅我方"是硬约束。它决定了实现层级。

## 为什么数据表方案不可行

### 证据：表结构

从 `database.pack` 解出的两张叛变阈值表（经 RPFM schema 确认字段）：

| 表 | 字段 |
|---|---|
| `campaign_group_character_defection_loyalty_thresholds` | `campaign_group`, `spouse_loyalty_threshold_value`, `main_loyalty_threshold_value`, `child_loyalty_threshold_value`, `main_loyalty_low_warning_threshold`, `governor_retire_loyalty_threshold` |
| `campaign_group_civil_war_defection_loyalty_thresholds` | `campaign_group`, `loyalty_threshold_value`, `spy_loyalty_threshold_value`, `spy_public_order_threshold_value`, `public_order_threshold_value` |

主键是 `campaign_group`（如 `3k_main_campaign_group`），**没有任何 player/AI 或 faction 限定字段**。因此改表 = 改全局。

### 另一个被排除的路径

`character_loyalty_difficulty_factor_modifiers` 看似是"玩家难度专属"通道，但实测其 `value` 是 **F32 乘数 1.0**（并非 I32 阈值），与 RPFM schema version 5 的描述不一致，语义不可靠，放弃。

## 选定方案：Lua 脚本 + 玩家派系限定

### 为什么可行

脚本层能拿到 `cm:get_local_faction()`，这是唯一能在运行时区分"玩家 / AI"的入口。

### 三层 API 兜底

不同 Total War 作品（Troy / WH2 / 3K）的忠诚度脚本接口命名不完全一致，因此依次尝试三种写法，全部 `pcall` 包裹：

| 优先级 | API | 来源 |
|---|---|---|
| 1 | `cm:faction_apply_character_loyalty_change(faction_key, trait_key, change, threshold)` | Troy 官方脚本文档；`trait_key=""` 表示该派系全体 |
| 2 | `cm:apply_character_loyalty_change(cqi, change, threshold)` | Troy 官方脚本文档 |
| 3 | `cm:modify_character_personal_loyalty_factor("character_cqi:<cqi>", change)` | WH2 风格接口；3K 社区 MOD 使用 `cm:modify_character(cqi):add_loyalty_effect(key)` 同族 |

**设计取舍**：三层是串行尝试而非"命中即返回"——因为 `pcall` 返回 true 只代表调用没抛错，不代表游戏真的生效（例如参数签名兼容但内部被忽略）。全部执行的成本极低且幂等，收益是命中率最大化。

### 幂等性

每次 `+100` 且 `threshold=100` 封顶。重复施加不会累积异常，忠诚始终停在 100，不会出现溢出或 UI 异常。

### 触发时机

- `cm:add_first_tick_callback` —— 进入战役立即执行一次（此时玩家派系已就绪）
- `FactionTurnEnd` 监听 —— 每回合维持
- `CharacterCreated` 监听 —— 新武将加入时立即补上

三个时机覆盖"开局 / 持续 / 新加入"，避免武将因某一回合漏施加而掉到阈值下。

### 限定逻辑

所有监听器的判定函数都先比较派系名：

```lua
local f = cm:get_local_faction()
return f ~= nil and ctx:faction():name() == f:name()
```

不匹配直接返回 false，监听器不触发 —— 对 AI 派系零写入。

## pack 构建

用 **RPFM v5.3.4 server** 生成（而非手工拼二进制），关键点：

- `pack_type` 必须是 **`Mod`（枚举值 3）**。手工误用 4（= `Movie`）会导致 RPFM 按 Movie 格式解析索引并报 `reported size ≠ expected` —— 这类错误自检发现不了。
- RPFM 保存时会自动附加 3 个 `.rpfm_reserved` 元数据文件（notes / dependencies / file_notes），属正常，游戏忽略。
- 脚本同时放两份路径，兼容不同加载约定：
  - `script\_lib\mod\` —— 游戏自带示例脚本 `test_script_here.lua` 所在目录（官方证据）
  - `script\campaign\mod\` —— 社区文档约定

## 可观测性设计

脚本会向游戏根目录写 `@NoDefection_log.txt`（`ModLog` + `io.open` 双通道）。目的是让"脚本是否真的在跑"可被外部判定，而不是靠猜。这是区分「代码写完」与「功能生效」的唯一可靠手段。
