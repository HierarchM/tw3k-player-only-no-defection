-- NoDefection_PlayerOnly  (v3)
-- 仅对【玩家派系】武将施加自定义忠诚效果，使其永不叛变；敌方/AI 完全不受影响。
--
-- 为什么有 no_defection_player_only() 这个函数：
--   3K 的官方 mod 加载器 script/_lib/lib_mod_loader.lua 规定，mod 脚本被 load 后
--   只会执行「与文件同名的函数」。文件名 no_defection_player_only.lua
--   对应函数 no_defection_player_only()。没有这个函数，文件虽然被读入但不会执行。
--
-- 忠诚接口：3K 只有 QUERY_CHARACTER.loyalty() 与 MODIFY_CHARACTER.add_loyalty_effect(String)。
--   数值由 DB 决定，所以本 pack 内的 loyalty_factors / loyalty_effects 各增加了一行
--   no_defect_player_lock（max 200，ignore_reset=True，applies_to_ai=False）。

local TAG     = "[NoDefection] "
local LOGFILE = "@NoDefection_log.txt"
local EFFECT  = "no_defect_player_lock"

local function log(m)
    local line = TAG .. tostring(m) .. "\n"
    pcall(function() ModLog(line) end)
    pcall(function()
        local fh = io.open(LOGFILE, "a")
        if fh then fh:write(os.date("%Y-%m-%d %H:%M:%S ") .. line); fh:close() end
    end)
end

local function player_faction()
    local ok, f = pcall(function() return cm:get_local_faction() end)
    if ok and f and not f:is_null_interface() then return f end
    return nil
end

-- 对玩家派系每个武将施加忠诚效果；顺带读出当前忠诚，用于外部验证
local function apply(reason)
    local f = player_faction()
    if not f then
        log("apply(" .. tostring(reason) .. ") skipped: player faction not ready")
        return
    end
    local fk = f:name()
    local applied, failed = 0, 0
    local sample = {}

    pcall(function()
        local chars = cm:model():world():faction_by_key(fk):character_list()
        for i = 0, chars:num_items() - 1 do
            local c = chars:item_at(i)
            if c and not c:is_null_interface() then
                local ok = pcall(function()
                    cm:modify_character(c):add_loyalty_effect(EFFECT)
                end)
                if ok then applied = applied + 1 else failed = failed + 1 end
                if #sample < 6 then
                    local lok, lv = pcall(function() return c:loyalty() end)
                    if lok then sample[#sample + 1] = tostring(lv) end
                end
            end
        end
    end)

    log("apply(" .. tostring(reason) .. ") faction=" .. fk ..
        " applied=" .. applied .. " failed=" .. failed ..
        " loyalty=[" .. table.concat(sample, ",") .. "]")
end

-- 与文件名同名的入口函数，由 core:execute_mods 调用
function no_defection_player_only()
    log("entry function called (v3, effect=" .. EFFECT .. ")")

    apply("mod_init")

    pcall(function()
        core:add_listener("NoDefection_TurnEnd", "FactionTurnEnd",
            function(ctx)
                local f = player_faction()
                return f ~= nil and ctx:faction():name() == f:name()
            end,
            function(ctx) apply("turn_end") end, true)
        log("listener FactionTurnEnd registered")
    end)

    pcall(function()
        core:add_listener("NoDefection_CharCreated", "CharacterCreated",
            function(ctx)
                local f = player_faction()
                if not f then return false end
                local ok, cf = pcall(function() return ctx:character():faction():name() end)
                return ok and cf == f:name()
            end,
            function(ctx) apply("char_created") end, true)
        log("listener CharacterCreated registered")
    end)

    -- 有些情况下 execute_mods 早于 first tick，补一个 first tick 二次保险
    pcall(function()
        cm:add_first_tick_callback(function() apply("first_tick") end)
    end)
end
