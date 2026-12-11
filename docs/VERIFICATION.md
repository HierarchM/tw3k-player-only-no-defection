# 验证记录

环境：Windows / Python 3.13 / RPFM v5.3.4 (`rpfm_server`) / luaparser

## 1. Lua 语法

| 工具 | 结果 |
|---|---|
| luaparser（`ast.parse`） | `LUA SYNTAX OK` |
| RPFM diagnostics（语法级） | 无 Lua 相关报告 |

## 2. pack 结构与内容（RPFM 实测，非自检）

| 检查项 | 方法 | 结果 |
|---|---|---|
| 能否打开 | `pack.open` | 成功 |
| pack 类型 | `pack.open` 返回 `pack_type` | `Mod` |
| 文件数 | `pack.open` 返回 `file_count` | `2` |
| 3K schema | `session.set_game {game:"three_kingdoms"}` | `schema_loaded: true` |
| 自动诊断 | `diagnostics.run` + `diagnostics.list` | `total=1`，唯一一条为 `DependenciesCacheNotGenerated`（未加载原版依赖缓存，环境类，与 MOD 无关） |
| 文件清单 | `files.list` | 两份 lua 均列出，`file_type = Text` |
| 内容完整性 | `files.extract` 后与源文件比对 | **MD5 完全一致**（2370 字节，`299fa2dcc30f7ba3...`） |

## 3. 修复过的真实缺陷

手工构建的 pack 曾使用 `pack_type = 4`，RPFM 打开时报：

```
This file's reported size is '4877' bytes, but we expected it to be '2502' bytes.
```

根因：RPFM 的 pack_type 枚举为 `Boot=0 / Release=1 / Patch=2 / Mod=3 / Movie=4`。写 4 会被按 **Movie** 解析，索引结构假设不同 → 尺寸校验失败。

修复：改用 RPFM 直接生成（`pack_type=Mod`，枚举值 3）。**这类缺陷无法靠自定义解析器自检发现，只能由真实工具暴露。**

## 4. 未完成 / 待确认

1. **游戏内运行验证**：需进游戏读档过一回合，检查游戏根目录 `@NoDefection_log.txt` 是否生成。
2. **API 存在性**：`cm:faction_apply_character_loyalty_change` 在 3K 本体是否完整支持，未经实测（脚本有三层兜底）。
3. **招揽路径**：外交界面的 bribe 是否独立于忠诚阈值，未验证。
