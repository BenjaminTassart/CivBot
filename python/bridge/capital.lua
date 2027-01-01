-- Exécuté dans InGame. Toutes les commandes passent par l'interface de Civ VI.
local function explore(player)
    local op = GameInfo.UnitOperations["UNITOPERATION_AUTOMATE_EXPLORE"]
    if not op then return end
    local moved=false
    local ranks={PROMOTION_RANGER=10,PROMOTION_ALPINE=9,PROMOTION_MOBILITY=8,
        PROMOTION_SENTRY=7,PROMOTION_BATTLECRY=6,PROMOTION_VOLLEY=6}
    for _,u in player:GetUnits():Members() do
        local name = GameInfo.Units[u:GetType()].UnitType
        if name=="UNIT_SCOUT" or name=="UNIT_WARRIOR" or name=="UNIT_SLINGER" then
            local cmd=UnitCommandTypes
            local ok,result=UnitManager.CanStartCommand(u,cmd.PROMOTE,false,true)
            local best,score=nil,-1
            for _,index in ipairs(ok and result and result[UnitCommandResults.PROMOTIONS] or {}) do
                local promotion=GameInfo.UnitPromotions[index]
                local value=promotion and (ranks[promotion.UnitPromotionType] or 0)
                if value and value>score then best,score=promotion,value end
            end
            if best then
                UnitManager.RequestCommand(u,cmd.PROMOTE,{[cmd.PARAM_PROMOTION_TYPE]=best.Index})
                event("Promotion demandee "..name.." "..best.UnitPromotionType)
                moved=true
            elseif not u:IsAutomated() and u:GetMovesRemaining()>0 then
                local heal=GameInfo.UnitOperations.UNITOPERATION_HEAL
                if u:GetDamage()>=50 and heal and UnitManager.CanStartOperation(u,heal.Hash,nil,false) then
                    UnitManager.RequestOperation(u,heal.Hash)
                    event("Soins "..name)
                    moved=true
                elseif UnitManager.CanStartOperation(u,op.Hash,nil,false) then
                    UnitManager.RequestOperation(u,op.Hash)
                    event("Exploration "..name.." "..u:GetID())
                    moved=true
                end
            end
        end
    end
    return moved
end

-- Utiliser les mêmes libellés localisés que les boutons CHOICE_EXIT du jeu.
local function closeGreeting(id)
    if not ContextPtr then return false end
    local path = "/InGame/DiplomacyActionView"
    local view = ContextPtr:LookUpControl(path)
    if not view or view:IsHidden() then return false end
    local deal=ContextPtr:LookUpControl("/InGame/DiplomacyDealView")
    if deal and not deal:IsHidden() then
        local refuse=ContextPtr:LookUpControl("/InGame/DiplomacyDealView/RefuseDeal")
        if not refuse or refuse:IsHidden() or refuse:GetText()~=Locale.Lookup("LOC_DIPLOMACY_DEAL_REFUSE_DEAL") then
            return false
        end
        local target
        for _,other in ipairs(PlayerManager.GetAliveMajors()) do
            local i=other:GetID()
            local session=i~=id and DiplomacyManager.FindOpenSessionID(id,i)
            if session then
                local info=DiplomacyManager.GetSessionInfo(session)
                if target or other:IsHuman() or not info or info.ToPlayer~=id or info.FromPlayer~=i
                    or DealManager.HasPendingDeal(id,i) then return false end
                target=session
            end
        end
        if not target then return false end
        DiplomacyManager.AddResponse(target,id,"NEGATIVE")
        event("Refus offre commerciale IA")
        return true
    end
    local panel = ContextPtr:LookUpControl(path.."/ConversationContainer")
    local stack = ContextPtr:LookUpControl(path.."/ConversationSelectionStack")
    if not panel or panel:IsHidden() or not stack then return false end
    local exits = {}
    for _,suffix in ipairs({"FIRST_MEET_NEAR_RECIPIENT_BUSY","FIRST_MEET_NEAR_INITIATOR_NO_HOSPITALITY",
                            "NO_MANS_NO_EXCHANGE","FIRST_MEET_DECLINE_INFO","FIRST_MEET_DECLINE_VISIT"}) do
        exits[Locale.Lookup("LOC_DIPLO_CHOICE_"..suffix)] = true
    end
    local matched, goodbye, delegation, visible = false, false, false, 0
    local passage, war = false, false
    local apology, defiance = false, false
    for _,button in ipairs(stack:GetChildren()) do
        if not button:IsHidden() then
            visible = visible + 1
            for _,label in ipairs(button:GetChildren()) do
                if label.GetText then
                    local text = label:GetText()
                    if text == Locale.Lookup("LOC_DIPLO_WARNING_TOO_MANY_TROOPS_NEAR_ME_CHOICE_POSITIVE") then passage=true end
                    if text == Locale.Lookup("LOC_DIPLO_WARNING_TOO_MANY_TROOPS_NEAR_ME_CHOICE_NEGATIVE") then war=true end
                    if text == Locale.Lookup("LOC_DIPLO_WARNING_DONT_SETTLE_NEAR_ME_CHOICE_POSITIVE") then apology=true end
                    if text == Locale.Lookup("LOC_DIPLO_WARNING_DONT_SETTLE_NEAR_ME_CHOICE_NEGATIVE") then defiance=true end
                    if exits[text] then matched = true end
                    if text == Locale.Lookup("LOC_DIPLO_CHOICE_EXIT") then goodbye = true end
                    if text == Locale.Lookup("LOC_DIPLO_DELEGATION_CHOICE_NEGATIVE") then delegation = true end
                end
            end
        end
    end
    local border = ((passage and war) or (apology and defiance))
        and visible == 2 and not GameConfiguration.IsAnyMultiplayer()
    if not border and not matched and not (goodbye and (delegation or visible == 1)) then return false end
    local sessions = {}
    for i=0,63 do
        if i ~= id and Players[i] then
            local session = DiplomacyManager.FindOpenSessionID(id,i)
            if session then
                local info = DiplomacyManager.GetSessionInfo(session)
                if not info or info.ToPlayer ~= id or info.FromPlayer ~= i then return false end
                sessions[#sessions+1] = {player=i, session=session}
            end
        end
    end
    local target
    if #sessions==1 then
        if border and Players[sessions[1].player]:IsHuman() then return false end
        target=sessions[1].session
    elseif #sessions>1 and not GameConfiguration.IsAnyMultiplayer() then
        -- Plusieurs rencontres peuvent être en attente. Seul le dirigeant
        -- actuellement affiché peut recevoir la réponse visible.
        local label=ContextPtr:LookUpControl(path.."/LeaderResponseName")
        if not label or not label:GetText() then return false end
        for _,entry in ipairs(sessions) do
            local leader=PlayerConfigurations[entry.player]:GetLeaderName()
            local title=Locale.ToUpper(Locale.Lookup("LOC_DIPLOMACY_DEAL_OTHER_PLAYER_SAYS",leader))
            if label:GetText()==title then
                if target or Players[entry.player]:IsHuman() then return false end
                target=entry.session
            end
        end
    end
    if not target then return false end
    if border then
        DiplomacyManager.AddResponse(target,id,"POSITIVE")
        event(apology and "Frontiere IA : promesse de fonder plus loin" or "Frontiere IA : troupes de passage")
    else
        DiplomacyManager.CloseSession(target)
    end
    return true
end

local function checkSession(id, lan, soloOnline)
    if GameConfiguration.IsHotseat() then error("Hotseat incompatible") end
    if GameConfiguration.IsAnyMultiplayer() then
        if soloOnline then error("Option 4 : charger une partie solo a la vitesse En ligne") end
        if not GameConfiguration.IsLANMultiplayer() or GameConfiguration.IsInternetMultiplayer() then
            error("Utiliser une partie locale LAN avec des IA")
        end
        for _,other in ipairs(PlayerManager.GetAliveMajors()) do
            if other:GetID() ~= id and other:IsHuman() then error("Autre joueur humain present") end
        end
    elseif lan then error("Ce profil attend une partie LAN avec IA") end
    if (lan or soloOnline) and GameInfo.GameSpeeds[GameConfiguration.GetGameSpeedType()].GameSpeedType ~= "GAMESPEED_ONLINE" then
        error("Choisir la vitesse En ligne")
    end
end

local function settle(player,id,track,claimed)
    local moved=false
    claimed=claimed or {}
    for _,u in player:GetUnits():Members() do
        if GameInfo.Units[u:GetType()].UnitType == "UNIT_SETTLER" and u:GetMovesRemaining()>0 then
            local history=strategy and CivBotSettlerHistory and CivBotSettlerHistory[id.."/"..u:GetID()]
            local arrived=history and history.target and history.turn==Game.GetCurrentGameTurn()-1
                and history.target==Map.GetPlot(u:GetX(),u:GetY()):GetIndex()
            local canFound=UnitManager.CanStartOperation(u,UnitOperationTypes.FOUND_CITY,nil,false)
            if canFound and (not strategy or arrived) then
                if shadow then shadow("site",u,true,nil,true) end
                local result=UnitManager.RequestOperation(u,UnitOperationTypes.FOUND_CITY)
                if shadow then shadow("trip",u,"FOUND_CITY",nil,result) end
                print("CIVACT|Fondation demandee en "..u:GetX()..","..u:GetY())
                moved=true
            else
                -- Laisser le moteur calculer le trajet complet, y compris les détours.
                local x,y = u:GetX(),u:GetY()
                local vis = PlayersVisibility[id]
                -- L'état du contexte InGame persiste entre deux appels FireTuner.
                CivBotSettlerHistory=CivBotSettlerHistory or {}
                local unitKey=id.."/"..u:GetID()
                local recent=CivBotSettlerHistory[unitKey] or {}
                local turn=Game.GetCurrentGameTurn()
                if recent.turn and recent.turn>=turn then recent={} end
                local here=Map.GetPlot(x,y):GetIndex()
                recent.blocked=recent.blocked or {}
                if recent.turn==turn-1 and recent[#recent]==here and recent.target then
                    recent.blocked[recent.target]=turn+2
                end
                local occupied={}
                for _,other in player:GetUnits():Members() do
                    local kind=GameInfo.Units[other:GetType()].UnitType
                    if other:GetID()~=u:GetID() and (kind=="UNIT_BUILDER" or kind=="UNIT_SETTLER") then
                        occupied[Map.GetPlot(other:GetX(),other:GetY()):GetIndex()]=true
                    end
                end
                recent.turn=turn
                local previous=recent.target
                recent.target=nil
                table.insert(recent,here)
                if #recent>4 then table.remove(recent,1) end
                CivBotSettlerHistory[unitKey]=recent
                local function penalty(p)
                    local cost=(recent.blocked[p:GetIndex()] or -1)>=turn and math.huge or 0
                    for _,index in ipairs(recent) do
                        if index==p:GetIndex() then cost=cost+6 end
                    end
                    return cost
                end
                local known={}
                for _,other in ipairs(PlayerManager.GetAlive()) do
                    for _,c in other:GetCities():Members() do
                        if vis:IsRevealed(Map.GetPlot(c:GetX(),c:GetY()):GetIndex()) then
                            table.insert(known,c)
                        end
                    end
                end
                local best,score = nil,-math.huge
                local sites,continuation={},nil
                local function land(p)
                    return p and vis:IsRevealed(p:GetIndex()) and not p:IsWater()
                        and not p:IsImpassable() and (p:GetOwner()==-1 or p:GetOwner()==id)
                end
                for dx=-6,6 do for dy=-6,6 do
                    local p = Map.GetPlot(x+dx,y+dy)
                    if land(p) and p:GetOwner()==-1 then
                        local feature=p.GetFeatureType and GameInfo.Features[p:GetFeatureType()]
                        local safe = (dx~=0 or dy~=0) and not (feature and feature.NaturalWonder)
                            and not occupied[p:GetIndex()] and not claimed[p:GetIndex()]
                        for _,c in ipairs(known) do
                            if Map.GetPlotDistance(c:GetX(),c:GetY(),p:GetX(),p:GetY())<4 then safe=false end
                        end
                        local value = (p.IsFreshWater and p:IsFreshWater() and 4 or 0) - Map.GetPlotDistance(x,y,p:GetX(),p:GetY()) - penalty(p)
                        if safe and value>-math.huge and (strategy or value>score) then
                            local op=UnitOperationTypes
                            local params={[op.PARAM_X]=p:GetX(),[op.PARAM_Y]=p:GetY()}
                            local route
                            if UnitManager.CanStartOperation(u,op.MOVE_TO,nil,params) then
                                if UnitManager.GetMoveToPathEx then
                                    local path=UnitManager.GetMoveToPathEx(u,p:GetIndex())
                                    local plots=path and path.plots
                                    route=plots
                                    if not plots or plots[#plots]~=p:GetIndex() then
                                        if shadow then shadow("exclude",p,"trajet_incomplet") end
                                        value=-math.huge
                                    else
                                        local turns=path.turns or {}
                                        value=value-2*math.max(0,(turns[#plots] or 1)-1)
                                    end
                                end
                                if strategy and value>-math.huge then
                                    local food,prod=0,0
                                    for direction=0,5 do
                                        local adj=Map.GetAdjacentPlot(p:GetX(),p:GetY(),direction)
                                        if adj and vis:IsRevealed(adj:GetIndex()) then
                                            food=food+adj:GetYield(YieldTypes.FOOD)
                                            prod=prod+adj:GetYield(YieldTypes.PRODUCTION)
                                        end
                                    end
                                    local label=(p:IsFreshWater() and "FRESH" or "DRY")..
                                        (Map.GetPlotDistance(x,y,p:GetX(),p:GetY())<=3 and "_NEAR" or "_FAR")..
                                        (prod>=6 and "_PROD" or "_LOW")..(food>=9 and "_FOOD" or "_LEAN")
                                    table.insert(sites,{plot=p,label=label,prior=value*.55+(food+prod)*.12})
                                    if shadow then shadow("candidate",p,route,here,vis) end
                                    if previous==p:GetIndex() then continuation=p end
                                end
                                if value>score then best,score=p,value end
                            elseif shadow then shadow("exclude",p,"deplacement_interdit")
                            end
                        elseif shadow and p:GetIndex()~=here then
                            shadow("exclude",p,claimed[p:GetIndex()] and "reservee" or occupied[p:GetIndex()]
                                and "occupee" or not safe and "distance_ou_merveille" or "bloquee")
                        end
                    end
                end end
                if strategy and #sites>0 then
                    table.sort(sites,function(a,b) return a.prior>b.prior end)
                    while #sites>6 do table.remove(sites) end
                    if canFound then table.insert(sites,{plot=Map.GetPlot(x,y),label="HERE",prior=3}) end
                    best=continuation or choose("SITE",sites).plot
                end
                if shadow then shadow("site",u,canFound,best,false,sites,previous) end
                if canFound and (not best or best:GetIndex()==here) then
                    local result=UnitManager.RequestOperation(u,UnitOperationTypes.FOUND_CITY)
                    if shadow then shadow("trip",u,"FOUND_CITY",nil,result) end
                    event("Fondation demandee en "..x..","..y)
                    moved=true
                elseif best then
                    local op=UnitOperationTypes
                    local params={[op.PARAM_X]=best:GetX(),[op.PARAM_Y]=best:GetY()}
                    recent.target=best:GetIndex()
                    claimed[recent.target]=true
                    if track then track(u,params) end
                    local result=UnitManager.RequestOperation(u,op.MOVE_TO,params)
                    if shadow then shadow("trip",u,"MOVE_TO",params,result) end
                    print("CIVACT|Colon vers "..best:GetX()..","..best:GetY().." depuis "..x..","..y)
                    moved=true
                else
                    print("CIVACT|Colon sans route connue")
                end
            end
        end
    end
    return moved
end

local function trackMove(u,params)
    CivBotTrips[u:GetID()]={x=u:GetX(),y=u:GetY(),pm=u:GetMovesRemaining(),params=params}
end

local function travel(player,id,pendingCut)
    local op=UnitOperationTypes
    local trips=CivBotTrips or {}
    CivBotTrips={}
    local arrivals,acted={},false
    local cut=pendingCut and pendingCut>=0 and pendingCut or nil
    for _,u in player:GetUnits():Members() do
        local t=trips[u:GetID()]
        if t then
            local x,y,pm=u:GetX(),u:GetY(),u:GetMovesRemaining()
            local kind=GameInfo.Units[u:GetType()].UnitType
            event(kind.." "..u:GetID().." en "..x..","..y.." PM "..t.pm.." -> "..pm)
            if pm>0 and (x~=t.x or y~=t.y) then
                if x==t.params[op.PARAM_X] and y==t.params[op.PARAM_Y] then
                    if kind=="UNIT_SETTLER" and UnitManager.CanStartOperation(u,op.FOUND_CITY,nil,false) then
                        local result=UnitManager.RequestOperation(u,op.FOUND_CITY)
                        if shadow then shadow("trip",u,"FOUND_CITY",nil,result) end
                        event("Fondation demandee en "..x..","..y)
                        acted=true
                    elseif kind=="UNIT_BUILDER" then
                        arrivals[u:GetID()]=true
                    elseif kind:find("^UNIT_GREAT_") then
                        local cmd=GameInfo.UnitCommands.UNITCOMMAND_ACTIVATE_GREAT_PERSON.Hash
                        if UnitManager.CanStartCommand(u,cmd,false) then
                            UnitManager.RequestCommand(u,cmd)
                            acted=true
                        end
                    end
                elseif pm<t.pm and UnitManager.CanStartOperation(u,op.MOVE_TO,nil,t.params) then
                    trackMove(u,t.params)
                    local result=UnitManager.RequestOperation(u,op.MOVE_TO,t.params)
                    if shadow and kind=="UNIT_SETTLER" then shadow("trip",u,"MOVE_TO",t.params,result) end
                end
            end
        end
    end
    if next(arrivals) then
        local built,newCut=builderActions(player,id,nil,arrivals,cut)
        acted=acted or built
        cut=newCut or cut
    end
    if next(CivBotTrips) or cut and cut~=pendingCut then return "TRAVEL|"..(cut or -1) end
    return acted and "MOVING" or "READY"
end

-- Une merveille naturelle peut accueillir le colon initial sans autoriser la fondation.
local function capitalSite(unit,id)
    local best,score=nil,-math.huge
    local op=UnitOperationTypes
    local vis=PlayersVisibility[id]
    for d=0,5 do
        local p=Map.GetAdjacentPlot(unit:GetX(),unit:GetY(),d)
        if p and vis:IsRevealed(p:GetIndex()) and not p:IsWater() and not p:IsImpassable()
            and p:GetOwner()==-1 and p:GetDistrictType()<0 then
            local f=GameInfo.Features[p:GetFeatureType()]
            local x,y=p:GetX(),p:GetY()
            local params={[op.PARAM_X]=x,[op.PARAM_Y]=y}
            if not (f and f.NaturalWonder) and UnitManager.CanStartOperation(unit,op.MOVE_TO,nil,params) then
                local value=(p:IsFreshWater() and 30 or 0)+(not f and not p:IsHills() and 14 or 0)
                    +math.max(2,p:GetYield(YieldTypes.FOOD))*3+p:GetYield(YieldTypes.GOLD)
                local yields={}
                for j=0,5 do
                    local t=Map.GetAdjacentPlot(x,y,j)
                    if t and vis:IsRevealed(t:GetIndex()) then
                        table.insert(yields,t:GetYield(YieldTypes.FOOD)+1.6*t:GetYield(YieldTypes.PRODUCTION))
                    end
                end
                table.sort(yields,function(a,b) return a>b end)
                value=value+(yields[1] or 0)+(yields[2] or 0)
                if value>score then best,score={tile=p,params=params},value end
            end
        end
    end
    return best
end

local function main(mode, expected, choice, items, lan, soloOnline, pendingCut, preset)
    local id = Game.GetLocalPlayer()
    if preset and GameConfiguration.IsAnyMultiplayer() then error("BOT exige le mode solo") end
    checkSession(id,lan,soloOnline and not preset)
    if mode == "check" then return "OK" end
    if ContextPtr and (mode=="finish" or mode=="verify" or mode=="retry" or mode=="postcut" or mode=="travel") then
        local view=ContextPtr:LookUpControl("/InGame/NaturalWonderPopup")
        if view and not view:IsHidden() then return "WONDER" end
    end
    local player = Players[id]
    if player and mode ~= "read" and mode ~= "preview" and closeGreeting(id) then return "MEETING" end
    if not player or not player:IsTurnActive() or UI.IsProcessingMessages() then return "WAIT" end
    if player.IsTurnActiveComplete and not player:IsTurnActiveComplete() then return "WAIT" end
    local turn = Game.GetCurrentGameTurn()
    if mode=="found" and turn==expected-1 then return "WAIT" end
    if mode == "retry" and turn ~= expected then return "ADVANCED" end
    if expected >= 0 and expected ~= turn then error("Tour modifie") end
    local city = player:GetCities():GetCapitalCity()
    if not city then
        if mode~="start" and mode~="arrive" and mode~="found" then return "NO_CITY" end
        for _,unit in player:GetUnits():Members() do
            if GameInfo.Units[unit:GetType()].UnitType=="UNIT_SETTLER" then
                local x,y=unit:GetX(),unit:GetY()
                if mode~="start" and Map.GetPlot(x,y):GetIndex()~=choice then return "WAIT" end
                if UnitManager.CanStartOperation(unit,UnitOperationTypes.FOUND_CITY,nil,false) then
                    UnitManager.RequestOperation(unit,UnitOperationTypes.FOUND_CITY)
                    event("Fondation capitale demandee en "..x..","..y)
                    return "FOUNDING"
                end
                if mode=="arrive" and unit:GetMovesRemaining()==0 then
                    UI.RequestAction(ActionTypes.ACTION_ENDTURN,{REASON="UserForced"})
                    return "REST"
                end
                if mode=="start" and unit:GetMovesRemaining()>0 then
                    local site=capitalSite(unit,id)
                    if site then
                        UnitManager.RequestOperation(unit,UnitOperationTypes.MOVE_TO,site.params)
                        event("Depart non constructible "..x..","..y.." colon vers "..site.tile:GetX()..","..site.tile:GetY())
                        return "RELOCATE|"..turn.."|"..site.tile:GetIndex()
                    end
                end
                error("Fondation impossible en "..x..","..y.." : verifier le colon et les cases voisines")
            end
        end
        error("Aucun colon disponible pour fonder la capitale")
    end
    local q = city:GetBuildQueue()
    if mode == "travel" then return travel(player,id,pendingCut) end
    if mode == "explore" then
        if shadow then shadow("inspect",player) end
        CivBotTrips={}
        local special=specialists(player,id,trackMove)
        local worker,cut=builderActions(player,id,trackMove)
        local scouts=optional("exploration",explore,player)
        local reserved={}
        for _,trip in pairs(CivBotTrips) do
            local params=trip.params
            local target=Map.GetPlot(params[UnitOperationTypes.PARAM_X],params[UnitOperationTypes.PARAM_Y])
            if target then reserved[target:GetIndex()]=true end
        end
        local founding=settle(player,id,trackMove,reserved)
        if next(CivBotTrips) then return "TRAVEL|"..(cut or -1) end
        if cut then return "CHOP|"..cut end
        return (founding or scouts or worker or special) and "MOVING" or "READY"
    end
    if mode == "finish" or mode == "verify" or mode == "retry" or mode=="postcut" then
        if ContextPtr then
            local view = ContextPtr:LookUpControl("/InGame/DiplomacyActionView")
            if view and not view:IsHidden() then return "WAIT" end
        end
        if mode=="postcut" then
            local target=CityManager.GetCity(id,choice)
            if not target or target:GetBuildQueue():GetSize()<1 then return "WAIT" end
            event("Apres coupe "..target:GetName().." file "..target:GetBuildQueue():GetSize())
        elseif mode=="verify" then
            if q:GetCurrentProductionTypeHash()~=choice then return "WAIT" end
        elseif choice > 0 then
            local name = choice == #items+1 and "UNIT_SETTLER" or items[choice]
            local row = GameInfo.Units[name] or GameInfo.Buildings[name]
            if q:GetCurrentProductionTypeHash() ~= row.Hash then return "WAIT" end
        end
        if pendingCut and pendingCut>=0 and (mode=="verify" or mode=="finish") then
            local target=performChop(player,pendingCut)
            if target then return "CUT|"..target end
        end
        UI.RequestAction(ActionTypes.ACTION_ENDTURN, {REASON="UserForced"})
        return "END"
    end
    local tech = player:GetTechs()
    local culture = player:GetCulture()
    local mask = {}
    local rows = {}
    local free = q:GetSize() == 0
    local units, cities, prod = {},0,0
    for _,u in player:GetUnits():Members() do
        local name = GameInfo.Units[u:GetType()].UnitType
        units[name] = (units[name] or 0)+1
    end
    for _,c in player:GetCities():Members() do
        cities = cities+1
        prod = prod+c:GetYield(YieldTypes.PRODUCTION)
    end
    local early = not culture:HasCivic(GameInfo.Civics.CIVIC_FEUDALISM.Index)
    local settler = GameInfo.Units.UNIT_SETTLER
    local expand = free and cities<7 and not units.UNIT_SETTLER and settler
        and city:GetPopulation()>=2 and q:CanProduce(settler.Hash,true) and q:CanProduce(settler.Hash,false)
    local plans
    if strategy and mode~="invest" and mode~="preview" then
        expand=false
        plans,mask=empirePlans(player,city,units,cities,items,mode=="act",choice)
    else
        plans=plansFor(player,city,units,cities,expand,early)
    end
    local plan=city.GetID and plans[city:GetID()]
    if mode=="invest" then
        if not Game.IsAllowStrategicCommands(id) then return "NONE" end
        if strategy and strategy.economy and items[choice] then
            plans[city:GetID()]={name=items[choice]}
        end
        if shadow and strategy then shadow("preview",empirePlans,player,city,units,cities,items,true,choice,true) end
        return optional("achat",investment,player,units,plans,true) and "PURCHASE" or "NONE"
    end
    if mode=="preview" then
        local a={policyPlan(player,id,expand,false,plans,cities,units)}
        table.insert(a,optional("achat",investment,player,units,plans,false) or "aucun achat")
        for _,p in pairs(plans) do table.insert(a,describePlan(p)) end
        return table.concat(a,";")
    end
    local available=false
    if not strategy then
        local limits = {UNIT_WARRIOR=1,UNIT_SCOUT=1,UNIT_SLINGER=1}
        local avoid = {BUILDING_GRANARY=true,BUILDING_WATER_MILL=true,BUILDING_ANCIENT_WALLS=true}
        for i,name in ipairs(items) do
            local unit = name:sub(1,5) == "UNIT_"
            local row
            if unit then row = GameInfo.Units[name] else row = GameInfo.Buildings[name] end
            -- Civ VI teste séparément les prérequis et les restrictions de production.
            local ok = free and not expand and (not plan or plan.fallback) and row and not (early and avoid[name])
                       and (not limits[name] or (units[name] or 0)<limits[name])
                       and q:CanProduce(row.Hash, true)
                       and q:CanProduce(row.Hash, false)
            rows[i] = row
            mask[i+1] = ok and 1 or 0
            if ok then available = true end
        end
        -- Avant la Monnaie, ne pas laisser la capitale inactive faute de quartier.
        if early and free and not expand and not available and not plan then
            for i,name in ipairs(items) do
                if (name=="BUILDING_GRANARY" or name=="BUILDING_WATER_MILL") and eligible(q,rows[i]) then
                    mask[i+1]=1
                    available=true
                end
            end
        end
        mask[1] = available and 0 or 1
        if available then plan=nil end
    end
    if mode == "act" then
        -- La croissance ou un chantier peuvent se terminer entre la lecture et l'ordre.
        -- Réévaluer avant tout envoi, puis vérifier le véritable chantier par son hash.
        local original=choice
        if strategy then
            if not plan then choice=0 end
        elseif expand then
            choice=#items+1
            items[choice]="UNIT_SETTLER"
            rows[choice]=settler
        elseif mask[choice+1] ~= 1 then
            choice=0
            if available then
                for i=1,#items do
                    if mask[i+1]==1 then choice=i; break end
                end
            end
        end
        if original~=choice then
            event("Etat actualise T"..turn.." population "..city:GetPopulation().." ordre "..(items[choice] or (plan and plan.name) or "attente"))
        end
        policyPlan(player,id,expand,true,plans,cities,units)
        manageEmpire(player,id,true)
        for key,p in pairs(plans) do
            if key~=city:GetID() then
                local result=CityManager.RequestOperation(p.city,CityOperationTypes.BUILD,p.params)
                if shadow then shadow("order","PRODUCTION",key,"BUILD",p.name,result) end
                event(describePlan(p))
            end
        end
        local op = PlayerOperations
        if tech:GetResearchingTech() < 0 then
            local t,options=research(tech)
            if shadow then shadow("research","TECH",options,t and t.TechnologyType,tech) end
            if t then
                local result=UI.RequestPlayerOperation(id,op.RESEARCH,{
                    [op.PARAM_TECH_TYPE]=t.Hash,[op.PARAM_INSERT_MODE]=op.VALUE_EXCLUSIVE})
                if shadow then shadow("order","TECH",id,"RESEARCH",t.TechnologyType,result) end
                event("Recherche demandee "..t.TechnologyType)
            end
        end
        if culture:GetProgressingCivic() < 0 then
            local priorities = {"CIVIC_CODE_OF_LAWS","CIVIC_FOREIGN_TRADE","CIVIC_EARLY_EMPIRE",
                "CIVIC_CRAFTSMANSHIP","CIVIC_STATE_WORKFORCE","CIVIC_POLITICAL_PHILOSOPHY",
                "CIVIC_GAMES_RECREATION","CIVIC_DEFENSIVE_TACTICS","CIVIC_FEUDALISM"}
            for c in GameInfo.Civics() do table.insert(priorities,c.CivicType) end
            local options,seen={},{}
            for i,key in ipairs(priorities) do
                local c=GameInfo.Civics[key]
                if c and not seen[key] and not culture:HasCivic(c.Index) and culture:CanProgress(c.Index) then
                    seen[key]=true
                    table.insert(options,{label=key,row=c,prior=i<=9 and 1 or 0})
                end
            end
            local pick=strategy and choose("CIVIC",options) or options[1]
            if shadow then shadow("research","CIVIC",options,pick and pick.label,culture) end
            if pick then
                local result=UI.RequestPlayerOperation(id,op.PROGRESS_CIVIC,{
                    [op.PARAM_CIVIC_TYPE]=pick.row.Hash,[op.PARAM_INSERT_MODE]=op.VALUE_EXCLUSIVE})
                if shadow then shadow("order","CIVIC",id,"PROGRESS_CIVIC",pick.label,result) end
                event("Dogme demande "..pick.label)
            end
        end
        if plan then
            CityManager.RequestOperation(city,CityOperationTypes.BUILD,plan.params)
            event(describePlan(plan))
            return "PLAN|"..plan.name.."|"..plan.hash
        end
        if choice == 0 then
            if original~=0 then return free and "IDLE" or "BUSY" end
            return "PASS"
        end
        local build = CityOperationTypes
        local key = items[choice]:sub(1,5) == "UNIT_" and build.PARAM_UNIT_TYPE or build.PARAM_BUILDING_TYPE
        CityManager.RequestOperation(city,build.BUILD,{
            [key]=rows[choice].Hash,[build.PARAM_INSERT_MODE]=build.VALUE_APPEND})
        if original~=choice then return "PLAN|"..items[choice].."|"..rows[choice].Hash end
        return "BUILD"
    end
    local growth = city:GetGrowth()
    local tr = player:GetTreasury()
    local function unlocked(name)
        local civic = GameInfo.Civics[name]
        return civic and culture:HasCivic(civic.Index) and 1 or 0
    end
    local values = {turn,city:GetPopulation(),growth:GetFoodSurplus(),
        tr:GetGoldYield()-tr:GetTotalMaintenance(),unlocked("CIVIC_FEUDALISM"),
        unlocked("CIVIC_GUILDS")}
    for _,k in ipairs({"FOOD","PRODUCTION","CULTURE","SCIENCE","GOLD"}) do
        table.insert(values,city:GetYield(YieldTypes[k]))
    end
    local completed = {}
    for t in GameInfo.Technologies() do if tech:HasTech(t.Index) then table.insert(completed,t.TechnologyType) end end
    for c in GameInfo.Civics() do if culture:HasCivic(c.Index) then table.insert(completed,c.CivicType) end end
    local empire = {cities,prod,tech:GetScienceYield(),culture:GetCultureYield(),
        units.UNIT_WARRIOR or 0,units.UNIT_SETTLER or 0,expand and 1 or 0,q:GetCurrentProductionTypeHash() or 0}
    local details={}
    if culture.GetNumPolicySlots then
        for slot=0,culture:GetNumPolicySlots()-1 do
            local index=culture:GetSlotPolicy(slot)
            table.insert(details,"Carte "..slot.." "..(index==-1 and "vide" or GameInfo.Policies[index].PolicyType))
        end
        table.insert(details,"Batisseurs "..(units.UNIT_BUILDER or 0))
        table.insert(details,"Commercants "..(units.UNIT_TRADER or 0))
        manageEmpire(player,id,false,details)
        for _,u in player:GetUnits():Members() do
            local name=GameInfo.Units[u:GetType()].UnitType
            if name=="UNIT_SCOUT" or name=="UNIT_WARRIOR" or name=="UNIT_SLINGER" then
                table.insert(details,name.." "..u:GetX()..","..u:GetY().." niveau "..u:GetExperience():GetLevel()..
                    (u:IsAutomated() and " exploration auto" or " manuel"))
            end
        end
        local government=GameInfo.Governments[culture:GetCurrentGovernment()]
        if government then table.insert(details,government.GovernmentType) end
        for _,c in player:GetCities():Members() do
            local hash=c:GetBuildQueue():GetCurrentProductionTypeHash()
            local row=hash and hash~=0 and (GameInfo.Units[hash] or GameInfo.Buildings[hash] or GameInfo.Districts[hash] or GameInfo.Projects[hash])
            local name=row and (row.UnitType or row.BuildingType or row.DistrictType or row.ProjectType)
            table.insert(details,c:GetName().." "..(name or (hash==0 and "libre" or tostring(hash))))
            for _,d in c:GetDistricts():Members() do
                local kind=GameInfo.Districts[d:GetType()].DistrictType
                if kind~="DISTRICT_CITY_CENTER" and d:IsComplete() then
                    table.insert(details,c:GetName().." termine "..kind)
                end
            end
            for _,index in ipairs(Map.GetCityPlots():GetPurchasedPlots(c)) do
                local tile=Map.GetPlotByIndex(index)
                local resource=knownResource(player,tile)
                if resource and tile:GetWorkerCount()>0 then
                    table.insert(details,"Ressource travaillee "..resource.ResourceType.." "..tile:GetX()..","..tile:GetY())
                end
                local imp=tile:GetImprovementType()
                if imp>=0 then
                    table.insert(details,GameInfo.Improvements[imp].ImprovementType.." "..tile:GetX()..","..tile:GetY())
                end
            end
        end
        for t in GameInfo.Technologies() do
            if tech:HasBoostBeenTriggered(t.Index) then table.insert(completed,"EUREKA_"..t.TechnologyType) end
        end
    end
    local built = {}
    if city.GetBuildings then
        local buildings = city:GetBuildings()
        for _, name in ipairs(items) do
            local row = GameInfo.Buildings[name]
            if row and buildings:HasBuilding(row.Index) then table.insert(built, name) end
        end
    end
    -- Première couronne uniquement. Même ordre que dans BasinV2.snapshot.
    local ring = {0, 0, 0, 0}
    if shadow then shadow("inspect",player) end
    if Map and Map.GetAdjacentPlot and city.GetX and city.GetY then
        for direction=0,5 do
            local plot = Map.GetAdjacentPlot(city:GetX(), city:GetY(), direction)
            if plot then
                ring[1] = ring[1]+1
                ring[2] = ring[2]+plot:GetYield(YieldTypes.FOOD)
                ring[3] = ring[3]+plot:GetYield(YieldTypes.PRODUCTION)
                ring[4] = ring[4]+plot:GetYield(YieldTypes.GOLD)
            end
        end
    end
    return table.concat(values,",").."|"..table.concat(mask,",").."|"..table.concat(empire,",").."|"..table.concat(completed,",").."|"..(plan and plan.name or "").."|"..table.concat(details,";")
        .."|"..table.concat(built,",").."|"..table.concat(ring,",")
end




