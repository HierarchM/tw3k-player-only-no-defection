# TW3K — 玩家派系武将永不叛变（Player-Only No Defection）

Total War: THREE KINGDOMS 的 MOD：**只对玩家派系的武将维持高忠诚，使其永不叛变；敌方/AI 派系完全不受影响，仍可叛变、仍可被招揽。**

## 实现方式：脚本 + 一张自定义数据行

这个 MOD 不是纯脚本，也不是纯改表，而是两者的组合。原因如下。

### 3K 的脚本接口没有「设置忠诚」

从游戏官方 Kailua 定义（`tw-modding/modder_resources` 的 3K `scripting_docs`）实测，与忠诚相关的接口只有两个：

```lua
--# assume QUERY_CHARACTER_SCRIPT_INTERFACE.loyalty: method() --> number
--# assume MODIFY_CHARACTER_SCRIPT_INTERFACE.add_loyalty_effect: method(String loyalty_effect)
```

- 能**读**忠诚数值
- 能**施加一个具名的忠诚效果**，但数值由数据表决定，脚本改不了

不存在 `set_loyalty` 之类的直接写入接口。

### 所以强度必须写在数据表里

`loyalty_effects` 表定义「效果名 → 对哪个 factor 加多少、持续多久、是否对 AI 生效」，
`loyalty_factors` 表定义「每个 factor 的上限、下限、是否随回合重置」。

MOD 在这两张表各追加一行：

| 表 | 追加行 |
|---|---|
| `loyalty_factors` | `key=no_defect_player_lock`, `maximum_value=200`, `minimum_value=0`, **`ignore_reset=True`** |
| `loyalty_effects` | `key=no_defect_player_lock`, `factor=no_defect_player_lock`, `value=200`, `duration=-1`, **`applies_to_ai=False`** |

`ignore_reset=True` 是关键：游戏内绝大多数 factor 每回合会清零，必须先有这一位，
效果才可能长期驻留而不需要靠反复叠加硬撑。

### 脚本只负责「限定给谁」

```lua
local chars = cm:model():world():faction_by_key(player_faction_key):character_list()
for i = 0, chars:num_items() - 1 do
    cm:modify_character(chars:item_at(i)):add_loyalty_effect("no_defect_player_lock")
end
```

派系 key 取自 `cm:get_local_faction()`，即当前玩家。**对 AI 派系零写入。**

三重触发：进入战役（`add_first_tick_callback`）、每回合（`FactionTurnEnd`）、新武将加入（`CharacterCreated`）。
重复施加是幂等的——效果不叠加，只是持续维持在 200（受 factor 上限约束）。

### 脚本必须有一个与文件同名的函数

3K 的 mod 加载器（`script/_lib/lib_mod_loader.lua`）只在「文件里存在与文件同名的函数」时才执行该 mod：

```lua
core:load_mods("/script/_lib/mod/", "/script/campaign/mod/", "/script/campaign/" .. CampaignName .. "/mod/");
```

因此 `no_defection_player_only.lua` 必须定义 `function no_defection_player_only()`，
入口逻辑写在这个函数里。**没有这个函数，文件会被读入但从不执行**，且不会产生任何报错。


## 构建

仓库只托管源码与工具，不托管二进制 pack。先本地构建：

```bash
pip install websockets
python tools/build_pack_rpfm.py \
    --rpfm-dir "<RPFM 解压目录>" \
    --game-data "<游戏根目录>/data" \
    --lua src/no_defection.lua \
    --out dist/@NoDefection_PlayerOnly.pack
```

脚本会自动从官方 `database.pack` 提取两张表的原始副本、追加自定义行、放入 Lua 脚本并保存为 Mod 类型 pack。

## 安装

```
<游戏根目录>\data\@NoDefection_PlayerOnly.pack
```

pack 内含 4 个文件：

```
db\loyalty_factors_tables\data__          # 官方表 + 1 行自定义
db\loyalty_effects_tables\data__          # 官方表 + 1 行自定义
script\_lib\mod\no_defection_player_only.lua
script\campaign\mod\no_defection_player_only.lua
```

两份脚本路径是为兼容不同的加载约定，内容完全相同。

## 验证方法

进入游戏、读过一回合后，检查**游戏根目录**是否生成 `@NoDefection_log.txt`：

- `script loaded (v2, effect=no_defect_player_lock)` → 脚本已被加载
- `apply(turn_end) faction=<你的派系 key> applied=<n> failed=<m> loyalty=[...]` → 已生效，且会打印实际忠诚读数
- **文件不出现** → 脚本未被加载，需调整加载路径

日志里的 `loyalty=[...]` 是 `QUERY_CHARACTER.loyalty()` 的真实读数，可以直接看到数值是否被抬高。

## 已知限制

1. 覆盖了 `loyalty_factors` / `loyalty_effects` **整张表**（内容与官方一致，仅多 1 行）。若有其他 MOD 也改这两张表，会按加载顺序互相覆盖。
2. 忠诚存在引擎侧上限，实际显示可能封顶在常数（如 100）；效果本身给 200 是为了在最坏情况下也有富余。
3. 本方案作用于「忠诚度过低导致的叛变 / 内战叛变」。外交界面的**招揽（bribe）**是独立路径，不在覆盖范围内。
4. 仅玩家派系生效，因此你仍可正常招揽敌方派系中不满的武将。

## 回滚

删除 `data\@NoDefection_PlayerOnly.pack` 即可完全恢复原状。本 MOD 不修改任何官方文件。

## 目录

```
src/no_defection.lua          # 脚本源（与 pack 内一致）
tools/build_pack_rpfm.py      # 从官方表 + 脚本构建完整 pack
tools/verify_pack_rpfm.py     # 用 RPFM 校验结构与内容完整性
docs/DESIGN.md                # 技术设计与取舍（含 v1 失败复盘）
docs/VERIFICATION.md          # 验证记录与证据
```
