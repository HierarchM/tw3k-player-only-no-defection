# 设计说明

## 需求

> 我方派系内的武将永不叛变；**仅我方**，敌方不受影响。

「仅我方」是硬约束，它决定了实现层级。

## 一、被排除的路径：直接改叛变阈值表

从 `database.pack` 解出两张叛变阈值表（字段经 RPFM schema 确认）：

| 表 | 字段 |
|---|---|
| `campaign_group_character_defection_loyalty_thresholds` | `campaign_group`, `spouse_loyalty_threshold_value`, `main_loyalty_threshold_value`, `child_loyalty_threshold_value`, `main_loyalty_low_warning_threshold`, `governor_retire_loyalty_threshold` |
| `campaign_group_civil_war_defection_loyalty_thresholds` | `campaign_group`, `loyalty_threshold_value`, `spy_loyalty_threshold_value`, `spy_public_order_threshold_value`, `public_order_threshold_value` |

主键是 `campaign_group`（如 `3k_main_campaign_group`），**没有任何 player / AI / faction 限定字段**。
改表等于改全局：敌方也永不叛变，玩家再也挖不到人。与需求冲突，排除。

## 二、失败的尝试：凭其他作品的 API 名推测

第一版（v1）假设 3K 存在与 Troy / Warhammer 同族的接口：

```lua
cm:faction_apply_character_loyalty_change(faction_key, "", 100, 100)
cm:apply_character_loyalty_change(cqi, 100, 100)
cm:modify_character_personal_loyalty_factor("character_cqi:" .. cqi, 100)
```

三层 `pcall` 看起来「稳健」，实际是把不确定性藏了起来：`pcall` 只能捕获调用抛错，
捕获不到「函数根本不存在」之外的语义问题，而这三者在 3K 里连符号都没有。
最终表现为**脚本正常运行、MOD 完全无效**。

判定依据（两条独立证据，见 `VERIFICATION.md`）：

1. 在 6.15 GB 的 `data.pack`（游戏全部脚本明文存放）中搜索，三个名字 **0 命中**；
   同法搜 `add_loyalty_effect` 得 **6 命中**，证明搜索方法本身有效。
2. 3K 官方 Kailua 定义中 `MODIFY_CHARACTER_SCRIPT_INTERFACE` 的完整方法列表里没有这三者。

**教训：跨作品推断 API 名是高危操作；`pcall` 掩盖失败比报错更危险。**

## 三、真实约束

3K 与忠诚相关的脚本接口只有两个：

```lua
--# assume QUERY_CHARACTER_SCRIPT_INTERFACE.loyalty: method() --> number
--# assume MODIFY_CHARACTER_SCRIPT_INTERFACE.add_loyalty_effect: method(String loyalty_effect)
```

能读、能「施加一个具名效果」，**不能直接写数值**。所以强度必须落在数据表里。

## 四、v2 设计

### 双表各加一行

| 表 | 追加行 | 作用 |
|---|---|---|
| `loyalty_factors` | `key=no_defect_player_lock`, `maximum_value=200`, `minimum_value=0`, `ignore_reset=True` | 定义这个忠诚因素的存在与上限 |
| `loyalty_effects` | `key=no_defect_player_lock`, `factor=no_defect_player_lock`, `value=200`, `duration=-1`, `applies_to_ai=False` | 定义「施加该效果时，对上述 factor 加 200，永不失效，且对 AI 无效」 |

### 为什么必须新增，而不是复用现成效果

现成的高正值效果看似够用，例如 `presented_gift`（+40）或 `past_experience_fondness`（+15，duration 近永久）。
但它们对应的 factor 都是 `ignore_reset=False`，即**每回合清零**。这意味着：

- 依赖它们需要每回合重新施加，且实际数值只在「施加 → 回合结算」窗口内有效；
- 一旦某回合施加时机晚于叛变判定，就会失效；
- 靠反复调用多个效果硬堆，会在武将面板留下一串「最近获赠礼物」「最近被提拔」之类的假记录。

`ignore_reset=True` 让效果一次施加后长期驻留，这是「永不叛变」成立的结构性前提，不是调参问题。

### 为什么 `applies_to_ai=False`

这是双保险。脚本本身已把作用对象限定为 `cm:get_local_faction()`，AI 派系根本不会被调用到。
再加这一位，意味着即使将来有别的机制把该效果施加到 AI 武将身上，引擎也会忽略它。

### 脚本侧

```lua
local chars = cm:model():world():faction_by_key(player_faction_key):character_list()
for i = 0, chars:num_items() - 1 do
    cm:modify_character(chars:item_at(i)):add_loyalty_effect("no_defect_player_lock")
end
```

- `chars:item_at(i)` 返回的对象正是 `cm:modify_character()` 接受的入参，与官方脚本 `trigger_civil_war_in_faction` 的写法一致
- 三重触发覆盖「开局 / 每回合 / 新武将加入」
- 幂等：效果不叠加，重复施加只是维持

### 观测设计

脚本用 `QUERY_CHARACTER.loyalty()` 读出每个武将的真实忠诚，写进日志：

```
apply(turn_end) faction=3k_main_faction_liu_bei applied=9 failed=0 loyalty=[100,100,87,...]
```

这条日志的价值：既证明脚本在跑，又能直接看到数值是否被抬高。**这是区分「代码写完」与「功能生效」的唯一可靠手段。**

## 五、加载机制（v3 修正）

### 实测：v2 装进游戏后毫无反应

v2 部署后实际进游戏打了一局（有存档记录），游戏根目录**没有**生成任何日志文件。
说明脚本连第一行都没执行 —— 不是 API 出错，而是**根本没被调用**。

### 根因：加载器只执行「与文件同名的函数」

游戏自带 `script/_lib/lib_mod_loader.lua` 里的原文：

```lua
core:load_mods(
    "/script/_lib/mod/",            -- general script library mods
    "/script/campaign/mod/",        -- root campaign folder
    "/script/campaign/" .. CampaignName .. "/mod/"   -- campaign-specific
);
```

注释写得很明确：

> The following scripting loads all scripts within a "mod" folder of each campaign and then executes
> **a function of the same name as the file** (if one such function is declared)
> Example: `cool_mod.lua` would be loaded and then any function by the name of `cool_mod` will be run

也就是说：

- 路径对了（`script/_lib/mod/` 与 `script/campaign/mod/` 都在加载列表里）
- 但**只写顶层代码不够**，必须在文件里定义一个与文件名同名的函数
- 缺少该函数时，文件被读入却从不执行，**且不产生任何错误或警告**

v2 的脚本只有顶层 `cm:add_first_tick_callback(...)`，没有 `no_defection_player_only()` 函数 → 静默不执行。

v3 的修正：把入口逻辑包进 `function no_defection_player_only()`。

### 加载时序

| 时机 | 动作 |
|---|---|
| `NewSession` | `core:load_mods(...)` 编译所有 mod 脚本 |
| `FirstTickAfterWorldCreated` | `core:execute_mods(context)` 调用同名函数 |

所以在入口函数里执行首次施加 + 注册监听器即可；额外补一个 `add_first_tick_callback` 作为二次保险。

## 六、pack 构建

用 RPFM v5.3.4 server 生成（非手工拼二进制）：

1. 从官方 `database.pack` 提取两张表原始副本（保证 96 / 68 行的其余内容与官方逐字节一致）
2. 新建 `pack_type=Mod`（枚举 3；误用 4 会被按 Movie 解析而报尺寸不符）
3. 加入表副本与两份脚本
4. `table.edit` 各 insert 一行
5. `pack.save`

RPFM 保存时会附加 3 个 `.rpfm_reserved` 元数据文件（notes / dependencies / file_notes），游戏忽略。

## 七、风险与边界

1. **整表覆盖**：MOD 携带两张表的完整副本。若其他 MOD 也改这两张表，按加载顺序互相覆盖（已确认现存 `@大圣江南` 不涉及）。
2. **显示上限**：效果给 200，引擎可能把显示值封顶在常数。不影响判定，但无法从 UI 区分「刚好满」与「远超上限」。
3. **覆盖范围**：作用于忠诚过低导致的叛变与内战叛变；外交招揽（bribe）是独立路径。
