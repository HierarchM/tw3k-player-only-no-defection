-- NoDefection_PlayerOnly  (v2)
-- 仅对【玩家派系】武将施加自定义忠诚效果，使其永不叛变；敌方/AI 完全不受影响。
--
-- v2 相对 v1 的根本修正：
--   v1 使用的 cm:faction_apply_character_loyalty_change / apply_character_loyalty_change /
--   modify_character_personal_loyalty_factor 在 3K 中并不存在（官方 Kailua 定义里只有
--   QUERY_CHARACTER.loyalty() 与 MODIFY_CHARACTER.add_loyalty_effect）。
--   v2 改用官方真实接口 add_loyalty_effect，并配合本 pack 内新增的
--   loyalty factor / loyalty effect "no_defect_player_lock"（+200，不随回合重置，applies_to_ai=false）。

local TAG      = "[NoDefection] "
local LOGFILE  = "@NoDefection_log.txt"
local EFFECT   = "no_defect_player_lock"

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

-- 对玩家派系每个武将施加忠诚效果；顺带读出当前忠诚用于外部验证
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

cm:add_first_tick_callback(function()
    log("script loaded (v2, effect=" .. EFFECT .. ")")
    apply("first_tick")

    pcall(function()
        core:add_listener("NoDefection_TurnEnd", "FactionTurnEnd",
            function(ctx)
                local f = player_faction()
                return f ~= nil and ctx:faction():name() == f:name()
            end,
            function(ctx) apply("turn_end") end, true)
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
    end)
end)
