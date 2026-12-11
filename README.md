# TW3K — 玩家派系武将永不叛变（Player-Only No Defection）

Total War: THREE KINGDOMS 的 Lua 脚本 MOD：**只对玩家派系的武将维持高忠诚，使其永不叛变；敌方/AI 派系完全不受影响，仍可叛变、仍可被招揽。**

## 为什么是 Lua，而不是改数据表

三国忠诚度/叛变的核心阈值表（`campaign_group_character_defection_loyalty_thresholds` 与 `campaign_group_civil_war_defection_loyalty_thresholds`）按 **campaign_group** 组织，**没有 player/AI 区分字段**。改表只能做到"全局永不叛变"，会连带让 AI 也不叛变，玩家无法再挖人。

要区分"我方 / 敌方"，只能落到**脚本层**：脚本能拿到 `cm:get_local_faction()`，即当前玩家派系。

## 实现要点

每回合（以及首次进入战役、武将加入时）对**玩家派系**的所有武将施加忠诚提升，且封顶 100：

```lua
-- 1) 派系批量（优先）
cm:faction_apply_character_loyalty_change(faction_key, "", 100, 100)

-- 2) 单角色兜底
cm:apply_character_loyalty_change(cqi, 100, 100)

-- 3) 个人忠诚因子兜底
cm:modify_character_personal_loyalty_factor("character_cqi:" .. cqi, 100)
```

三种 API 依次尝试、全部 `pcall` 保护：任一不存在或参数不兼容，不会报错中断，也不会崩游戏。

**限定逻辑**：监听器先判定 `ctx:faction():name() == cm:get_local_faction():name()`，不通过直接返回 —— 因此对 AI 派系零写入。

## 构建

仓库只托管源码与工具，不托管二进制 pack。先本地构建：

```bash
pip install websockets
python tools/build_pack_rpfm.py \
    --rpfm-dir "<RPFM 解压目录>" \
    --lua src/no_defection.lua \
    --out dist/@NoDefection_PlayerOnly.pack
```

## 安装

把生成的 `dist/@NoDefection_PlayerOnly.pack` 复制到游戏 data 目录：

```
<游戏根目录>\data\@NoDefection_PlayerOnly.pack
```

pack 由 RPFM 生成，`pack_type = Mod`，含两份相同脚本（兼容两种加载路径约定）：

```
script\_lib\mod\no_defection_player_only.lua
script\campaign\mod\no_defection_player_only.lua
```

## 验证方法

进入游戏、读过一回合后，检查**游戏根目录**是否生成 `@NoDefection_log.txt`：

- 出现 `script loaded` → 脚本已被加载
- 出现 `apply(turn_end) faction=<你的派系 key>` → 每回合已在生效
- **文件不出现** → 脚本未被加载，需调整加载路径

## 已知限制

1. **`cm:faction_apply_character_loyalty_change` 在 3K 本体是否完整存在，未经游戏内实测。** 该 API 名出自 Troy / Warhammer 官方脚本文档，3K 社区 MOD 使用了同族接口。脚本做了三层兜底，但若全部不命中，会静默无效（不崩游戏）。
2. 本方案覆盖"忠诚度过低导致叛变 / 内战叛变"。外交界面的**招揽（bribe）**是否完全独立于忠诚阈值未证实；若仍能挖走武将，需另做处理。
3. 仅玩家派系生效：敌方武将的忠诚机制完全不受影响，因此你仍可正常招揽敌方派系中不满的武将。

## 回滚

删除 `data\@NoDefection_PlayerOnly.pack` 即可完全恢复原状。本 MOD 不修改任何官方文件。

## 目录

```
src/no_defection.lua          # 脚本源（与 pack 内一致）
tools/build_pack_rpfm.py      # 用 RPFM 从源脚本重建 pack
tools/verify_pack_rpfm.py     # 用 RPFM 校验 pack 结构与内容完整性
docs/DESIGN.md                # 技术设计与取舍
docs/VERIFICATION.md          # 验证记录与证据
```
