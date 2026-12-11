-- NoDefection_PlayerOnly
-- 仅对【玩家派系】武将维持高忠诚，使其永不叛变；敌方/AI 完全不受影响。
-- 幂等：每回合施加上限 100，不会溢出，也不会累积异常。

local TAG = "[NoDefection] "
local LOGFILE = "@NoDefection_log.txt"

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

local function each_player_char(fk, fn)
    pcall(function()
        local chars = cm:model():world():faction_by_key(fk):character_list()
        for i = 0, chars:num_items() - 1 do fn(chars:item_at(i)) end
    end)
end

local function apply(reason)
    local f = player_faction()
    if not f then return end
    local fk = f:name()

    pcall(function() cm:faction_apply_character_loyalty_change(fk, "", 100, 100) end)

    each_player_char(fk, function(c)
        pcall(function() cm:apply_character_loyalty_change(c:cqi(), 100, 100) end)
    end)

    each_player_char(fk, function(c)
        local cqi = c:cqi()
        pcall(function() cm:modify_character_personal_loyalty_factor("character_cqi:" .. tostring(cqi), 100) end)
    end)

    log("apply(" .. tostring(reason) .. ") faction=" .. fk)
end

cm:add_first_tick_callback(function()
    log("script loaded")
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
