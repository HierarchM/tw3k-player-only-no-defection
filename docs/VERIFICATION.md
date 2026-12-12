# 验证记录

环境：Windows / Python 3.13 / RPFM v5.3.4（`rpfm_server`）/ luaparser
工具资料来源：`tw-modding/modder_resources`（3K 官方 Kailua 脚本定义）

## 1. v1 被推翻的证据（关键）

v1 的脚本调用了三个 API：

```lua
cm:faction_apply_character_loyalty_change(...)
cm:apply_character_loyalty_change(...)
cm:modify_character_personal_loyalty_factor(...)
```

用两条独立证据判定它们**在 3K 中不存在**：

| 检查 | 方法 | 结果 |
|---|---|---|
| 官方脚本是否调用过 | 在 `data.pack`（6.15 GB，游戏全部脚本明文存放）全文搜索 | 三个名字 **0 命中** |
| 官方 API 定义是否存在 | 3K `scripting_docs/kailua/ca_types.lua` 中 `MODIFY_CHARACTER_SCRIPT_INTERFACE` 的全部 `assume` 声明 | 只有 `add_loyalty_effect`，无上述三者 |
| 对照项是否可被搜到 | 同样在 `data.pack` 搜 `add_loyalty_effect` | **6 命中**（证明该搜索方法有效，0 命中不是方法失效） |

结论：v1 的三层 `pcall` 兜底全部落空且不报错，**MOD 静默无效**。这是 v1 交付时未闭环的风险，现已确认并修正。

## 2. 找出真实 API 与数值

| 项 | 结果 |
|---|---|
| 真实接口 | `cm:modify_character(char):add_loyalty_effect("key")` |
| 参数语义 | 传的是 `loyalty_effects` 表的 **`key` 列**（官方脚本传 `civil_war_event` / `recently_promoted` / `presented_gift`，均能在 key 列找到） |
| 数值来源 | 官方 `loyalty_effects` 表共 68 行，列 `applies_to_ai / factor / key / value / duration` |
| 例 | `civil_war_event` = -250 / 2 回合；`presented_gift` = +40 / 10；`past_experience_fondness` = +15 / 近永久 |
| 上限规则 | `loyalty_factors` 表 96 行，列 `key / maximum_value / minimum_value / ignore_reset`；绝大多数为 `ignore_reset=False`（每回合清零） |

读取方式为 RPFM 的 `table.rows`（`source: {pack: database.pack}`），非手工解析二进制。

## 3. v2 构建后的验证（RPFM 实测）

| 检查项 | 结果 |
|---|---|
| pack 打开 | 成功，`pack_type=Mod`，`file_count=4` |
| 文件清单 | 两张 DB 表 + 两份脚本，类型分别 `DB` / `Text` |
| 因素表读回 | `['no_defect_player_lock', 200, 0, True, '']` —— 上限 200、不重置 ✓ |
| 效果表读回 | `[False, 'no_defect_player_lock', 'no_defect_player_lock', 200, -1]` —— `applies_to_ai=False`、value 200、duration -1 ✓ |
| 行数变化 | factors 96 → 97，effects 68 → 69（各仅 +1 行，其余与官方一致） |
| Lua 语法 | `luaparser` 解析通过；RPFM 语法级检查无相关报告 |
| 内容完整性 | pack 内脚本 `files.extract` 后与源文件 **MD5 一致** |
| 自动诊断 | `total=1`，唯一一条 `DependenciesCacheNotGenerated`（环境类，与 MOD 无关） |
| 冲突检查 | 现存第三方 MOD `@大圣江南_修复v35.pack` 的 856 个文件中，**0 个**涉及 `loyalty` / `defection` 表 → 不会覆盖 |

## 4. 历史缺陷与修复（保留记录）

手工构建 pack 时曾用 `pack_type=4`，RPFM 报：

```
This file's reported size is '4877' bytes, but we expected it to be '2502' bytes.
```

根因：枚举为 `Boot=0 / Release=1 / Patch=2 / Mod=3 / Movie=4`，写 4 会被按 **Movie** 解析，索引假设不同。
修复：改用 RPFM 直接生成（`pack_type=Mod`）。**此类缺陷无法靠自定义解析器自检发现，只能由真实工具暴露。**

## 5. 首次游戏内实测：脚本未执行（v2 → v3 的根因）

v2 部署后，实际进游戏打了一局（游戏 `mp_log.txt` 有战役存档写入记录，时间覆盖整段游玩）。

| 检查项 | 结果 |
|---|---|
| 游戏是否真的运行了战役 | `mp_log.txt` 中有 auto-save 写入记录 |
| 游戏根目录 `@NoDefection_log.txt` | **不存在** |
| 游戏日志中的 lua / script 记录 | 无（TW 日志不记录 lua 加载情况，无法从这里排查） |
| 结论 | 脚本连第一行都没跑，不是 API 报错 |

### 根因

游戏自带 `script/_lib/lib_mod_loader.lua`（经 RPFM 从 `data.pack` 提取，4622 字节）明确规则：

```lua
core:load_mods("/script/_lib/mod/", "/script/campaign/mod/", "/script/campaign/" .. CampaignName .. "/mod/");
```

> "loads all scripts within a mod folder ... and then executes **a function of the same name as the file**"

- 路径本身正确（两个目录都在加载列表内）
- 但脚本必须在文件里定义**与文件名同名的函数**，否则文件被读入却不执行
- 缺少该函数时**不报错、不警告**，是纯静默失败

v2 的脚本只有顶层 `cm:add_first_tick_callback(...)`，没有 `no_defection_player_only()` → 因此完全没执行。

### 修正（v3）

入口逻辑包进 `function no_defection_player_only()`，并在函数内：
1. 立即施加一次效果
2. 注册 `FactionTurnEnd` / `CharacterCreated` 监听
3. 追加 `cm:add_first_tick_callback` 二次保险

v3 构建与静态验证结果：

| 检查项 | 结果 |
|---|---|
| `luaparser` 语法 | 通过（3823 字节） |
| pack 打开 | `pack_type=Mod`，`file_count=4` |
| 因素表读回 | `['no_defect_player_lock', 200, 0, True, '']` ✓ |
| 效果表读回 | `[False, 'no_defect_player_lock', ..., 200, -1]` ✓ |
| 诊断 | `total=1`，仅环境提示 |
| 脚本内容 | MD5 一致 |
| 构建脚本 | 直接用交付的 `tools/build_pack_rpfm.py` 跑通（16158 字节） |
| 部署 | 构建产物与游戏目录文件字节一致，MD5 `cc9e3c031cccff18` |

## 6. 未完成 / 待确认

1. **游戏内运行验证（v3）**：需再进游戏读档过一回合，检查 `@NoDefection_log.txt`。
   日志中 `loyalty=[...]` 为真实读数，可直接判断效果是否生效。
2. **忠诚显示上限**：效果给 200，但引擎可能把显示值封顶在常数（如 100）。这不影响「不叛变」的判定，
   但意味着无法从 UI 数值区分「刚好满」与「远超上限」。
3. **招揽路径**：外交界面 bribe 是否独立于忠诚，未验证。

