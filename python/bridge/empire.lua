-- Modules facultatifs : un ordre indisponible avec un mod ne doit pas bloquer le tour.
local function optional(label,fn,...)
    local ok,result=pcall(fn,...)
    if not ok then
        event("Indisponible "..label.." "..tostring(result):gsub("[\r\n|]"," "):sub(1,180))
        return
    end
    return result
end

local function pantheon(player,id,apply)
    local r=player:GetReligion()
    local current=GameInfo.Beliefs[r:GetPantheon()]
    if current then return current.BeliefType end
    if not r:CanCreatePantheon() then return "en attente" end
    local game=Game.GetReligion()
    local scores={BELIEF_RELIGIOUS_SETTLEMENTS=110,BELIEF_FERTILITY_RITES=85,
        BELIEF_CITY_PATRON_GODDESS=65,BELIEF_DIVINE_SPARK=55,BELIEF_GOD_OF_CRAFTSMEN=45,
        BELIEF_GOD_OF_THE_OPEN_SKY=30,BELIEF_GODDESS_OF_FESTIVALS=30}
    local match={IMPROVEMENT_PASTURE="BELIEF_GOD_OF_THE_OPEN_SKY",
        IMPROVEMENT_PLANTATION="BELIEF_GODDESS_OF_FESTIVALS",IMPROVEMENT_CAMP="BELIEF_GODDESS_OF_THE_HUNT",
        IMPROVEMENT_QUARRY="BELIEF_STONE_CIRCLES",IMPROVEMENT_FISHING_BOATS="BELIEF_GOD_OF_THE_SEA"}
    for _,city in player:GetCities():Members() do
        for _,i in ipairs(Map.GetCityPlots():GetPurchasedPlots(city)) do
            local imp=GameInfo.Improvements[Map.GetPlotByIndex(i):GetImprovementType()]
            local key=imp and match[imp.ImprovementType]
            if key then scores[key]=(scores[key] or 20)+20 end
        end
    end
    local best,value=nil,-1
    for b in GameInfo.Beliefs() do
        local score=scores[b.BeliefType] or 0
        if b.BeliefClassType=="BELIEF_CLASS_PANTHEON" and score>value
            and not game:IsInSomePantheon(b.Index) and not game:IsInSomeReligion(b.Index) then
            best,value=b,score
        end
    end
    if best and apply then
        local op=PlayerOperations
        UI.RequestPlayerOperation(id,op.FOUND_PANTHEON,{[op.PARAM_BELIEF_TYPE]=best.Hash,
            [op.PARAM_INSERT_MODE]=op.VALUE_EXCLUSIVE})
        event("Pantheon demande "..best.BeliefType)
    end
    return best and "disponible "..best.BeliefType or "aucun choix"
end

local function governors(player,id,apply)
    if not player.GetGovernors then return end
    local g=player:GetGovernors()
    if not g then return end
    local op=PlayerOperations
    local names={"RESOURCE_MANAGER","EDUCATOR","BUILDER","MERCHANT","DEFENDER","CARDINAL","AMBASSADOR"}
    local info={tostring(g:GetGovernorPoints()-g:GetGovernorPointsSpent()).." titres libres"}
    local candidate,unassigned
    for _,suffix in ipairs(names) do
        local row=GameInfo.Governors["GOVERNOR_THE_"..suffix]
        if row and g:HasGovernor(row.Hash) then
            local gov=g:GetGovernor(row.Hash)
            local city=gov:GetAssignedCity()
            table.insert(info,suffix.." "..(city and city:GetName() or "non affecte"))
            if not city and not unassigned then unassigned=row end
        elseif row and not candidate and g:CanAppoint() and g:CanEverAppointGovernor(row.Hash) then
            candidate=row
        end
    end
    local capital=player:GetCities():GetCapitalCity()
    local magnus=GameInfo.Governors.GOVERNOR_THE_RESOURCE_MANAGER
    local surplus=GameInfo.GovernorPromotions.GOVERNOR_PROMOTION_RESOURCE_MANAGER_SURPLUS_LOGISTICS
    local manager=magnus and g:HasGovernor(magnus.Hash) and g:GetGovernor(magnus.Hash)
    if manager and surplus and manager:HasPromotion(surplus.Hash) then table.insert(info,"Surplus logistiques") end
    if apply then
        local assigned=manager and manager:GetAssignedCity()
        if manager and (not assigned or assigned:GetID()~=capital:GetID()) and g:CanAssignGovernor(magnus.Hash,capital,true) then
            UI.RequestPlayerOperation(id,op.ASSIGN_GOVERNOR,{[op.PARAM_GOVERNOR_TYPE]=magnus.Index,
                [op.PARAM_PLAYER_ONE]=id,[op.PARAM_CITY_DEST]=capital:GetID()})
            event("Affectation demandee Magnus "..capital:GetName())
            return
        end
        if manager and surplus and not manager:HasPromotion(surplus.Hash)
            and g:CanPromote() and g:CanPromoteGovernor(magnus.Hash) then
            UI.RequestPlayerOperation(id,op.PROMOTE_GOVERNOR,{[op.PARAM_GOVERNOR_TYPE]=magnus.Index,
                [op.PARAM_GOVERNOR_PROMOTION_TYPE]=surplus.Index})
            event("Promotion demandee Magnus Surplus logistiques")
            return
        end
        local best,value=nil,-1
        for _,city in player:GetCities():Members() do
            if not city:GetAssignedGovernor() and (not unassigned or g:CanAssignGovernor(unassigned.Hash,city,true)) then
                local score=city:GetPopulation()*3+city:GetYield(YieldTypes.PRODUCTION)
                if city:GetID()==player:GetCities():GetCapitalCity():GetID() then score=score+20 end
                if score>value then best,value=city,score end
            end
        end
        if best and unassigned then
            UI.RequestPlayerOperation(id,op.ASSIGN_GOVERNOR,{[op.PARAM_GOVERNOR_TYPE]=unassigned.Index,
                [op.PARAM_PLAYER_ONE]=id,[op.PARAM_CITY_DEST]=best:GetID()})
            event("Affectation demandee "..unassigned.GovernorType.." "..best:GetName())
        elseif best and candidate then
            UI.RequestPlayerOperation(id,op.APPOINT_GOVERNOR,{[op.PARAM_GOVERNOR_TYPE]=candidate.Index})
            event("Nomination demandee "..candidate.GovernorType)
        end
    end
    return table.concat(info,", ")
end

local function envoys(player,id,apply)
    local inf=player:GetInfluence()
    local n=inf:GetTokensToGive()
    local info={n.." libres"}
    local priorities={SCIENTIFIC=14,CULTURAL=13,INDUSTRIAL=12,TRADE=8,RELIGIOUS=3,MILITARISTIC=2}
    local list={}
    for _,minor in ipairs(PlayerManager.GetAliveMinors()) do
        local i=minor:GetID()
        if player:GetDiplomacy():HasMet(i) and minor:GetInfluence():CanReceiveInfluence() then
            local name=PlayerConfigurations[i]:GetLeaderTypeName()
            local count=minor:GetInfluence():GetTokensReceived(id)
            table.insert(info,name.." "..count)
            if inf:CanGiveTokensToPlayer(i) then
                local kind=GameInfo.Leaders[name].InheritFrom or ""
                table.insert(list,{id=i,name=name,count=count,weight=priorities[kind:match("([^_]+)$")] or 1})
            end
        end
    end
    if apply and inf:CanGiveInfluence() then
        for j=1,n do
            local best,value=nil,-1
            for _,m in ipairs(list) do
                local score=m.weight+(m.count==0 and 12 or m.count==2 and 8 or m.count==5 and 5 or 0)
                if m.count<6 and score>value then best,value=m,score end
            end
            if not best then break end
            UI.RequestPlayerOperation(id,PlayerOperations.GIVE_INFLUENCE_TOKEN,{[PlayerOperations.PARAM_PLAYER_ONE]=best.id})
            best.count=best.count+1
            event("Emissaire demande "..best.name)
        end
    end
    return table.concat(info,", ")
end

local function greatAction(u,id,claimed,apply,track)
    local gp=u:GetGreatPerson()
    local row=GameInfo.GreatPersonIndividuals[gp:GetIndividual()]
    local name=row.GreatPersonIndividualType
    local x,y=u:GetX(),u:GetY()
    local label=name.." "..x..","..y.." charges "..gp:GetActionCharges()
    if not apply or u:GetMovesRemaining()<=0 or gp:GetActionCharges()<1 then return label end
    local cmd=GameInfo.UnitCommands.UNITCOMMAND_ACTIVATE_GREAT_PERSON.Hash
    if UnitManager.CanStartCommand(u,cmd,false) then
        UnitManager.RequestCommand(u,cmd)
        event("Activation demandee "..label)
        return true
    end
    local op=UnitOperationTypes
    local best,score=nil,-math.huge
    for _,i in ipairs(gp:GetActivationHighlightPlots() or {}) do
        local p=Map.GetPlotByIndex(i)
        local d=Map.GetPlotDistance(x,y,p:GetX(),p:GetY())
        if d>0 and not claimed[i] and PlayersVisibility[id]:IsRevealed(i) then
            local params={[op.PARAM_X]=p:GetX(),[op.PARAM_Y]=p:GetY()}
            local value=(p:GetOwner()==id and 10 or 0)+(knownResource(Players[id],p) and 5 or 0)-d
            if value>score and UnitManager.CanStartOperation(u,op.MOVE_TO,nil,params) then
                best,score={params=params,i=i},value
            end
        end
    end
    if best then
        claimed[best.i]=true
        if track then track(u,best.params) end
        UnitManager.RequestOperation(u,op.MOVE_TO,best.params)
        event(name.." vers "..best.params[op.PARAM_X]..","..best.params[op.PARAM_Y])
        return true
    end
    event("Pas de cible disponible "..label)
end

local function route(player,id,u)
    for _,city in player:GetCities():Members() do
        for _,active in ipairs(city:GetTrade():GetOutgoingRoutes()) do
            if active.TraderUnitID==u:GetID() then return end
        end
    end
    local origin=CityManager.GetCityAt(u:GetX(),u:GetY())
    if not origin or origin:GetOwner()~=id or u:GetMovesRemaining()<=0 then return end
    local op=UnitOperationTypes
    local m=Game.GetTradeManager()
    local capital=player:GetCities():GetCapitalCity()
    local transfer=GameInfo.UnitOperations.UNITOPERATION_TELEPORT_TO_CITY
    if origin:GetID()==capital:GetID() and transfer then
        local destination,rank=nil,-math.huge
        for _,city in player:GetCities():Members() do
            local params={[op.PARAM_X]=city:GetX(),[op.PARAM_Y]=city:GetY()}
            if city:GetID()~=capital:GetID() and m:CanStartRoute(id,city:GetID(),id,capital:GetID())
                and UnitManager.CanStartOperation(u,transfer.Hash,nil,params) then
                local score=-city:GetPopulation()-#city:GetTrade():GetOutgoingRoutes()*10
                if score>rank then destination,rank={params=params,name=city:GetName()},score end
            end
        end
        if destination then
            UnitManager.RequestOperation(u,transfer.Hash,destination.params)
            event("Transfert commercant vers "..destination.name.." pour desservir la capitale")
            return true
        end
    end
    local best,score=nil,-math.huge
    local classes={}
    local learn=strategy and strategy.economy
    for _,other in ipairs(PlayerManager.GetAlive()) do
        local owner=other:GetID()
        if owner==id or player:GetDiplomacy():HasMet(owner) then
            for _,city in other:GetCities():Members() do
                local a,b=origin:GetID(),city:GetID()
                local p={[op.PARAM_X0]=city:GetX(),[op.PARAM_Y0]=city:GetY(),
                    [op.PARAM_X1]=u:GetX(),[op.PARAM_Y1]=u:GetY()}
                if PlayersVisibility[id]:IsRevealed(Map.GetPlot(city:GetX(),city:GetY()):GetIndex())
                    and m:CanStartRoute(id,a,owner,b) and UnitManager.CanStartOperation(u,op.MAKE_TRADE_ROUTE,nil,p) then
                    if not learn and owner==id and b==capital:GetID() then
                        UnitManager.RequestOperation(u,op.MAKE_TRADE_ROUTE,p)
                        event("Route demandee "..origin:GetName().." vers "..capital:GetName())
                        return true
                    end
                    local value=0
                    for y,w in pairs({[YieldTypes.PRODUCTION]=3,[YieldTypes.FOOD]=2,[YieldTypes.GOLD]=1,
                        [YieldTypes.CULTURE]=3,[YieldTypes.SCIENCE]=3}) do
                        value=value+w*(m:CalculateOriginYieldFromPotentialRoute(id,a,owner,b,y)
                            +m:CalculateOriginYieldFromPath(id,a,owner,b,y))
                    end
                    if learn then
                        local key=owner~=id and "FOREIGN" or (b==capital:GetID() and "CAPITAL" or "DOMESTIC")
                        if not classes[key] or value>classes[key].value then
                            classes[key]={label=key,params=p,name=city:GetName(),value=value,prior=value*.2}
                        end
                    elseif value>score then best,score={params=p,name=city:GetName()},value end
                end
            end
        end
    end
    if learn then
        local choices={}
        for _,k in ipairs({"CAPITAL","DOMESTIC","FOREIGN"}) do
            if classes[k] then table.insert(choices,classes[k]) end
        end
        if #choices>0 then best=choose("TRADE",choices) end
    end
    if best then
        UnitManager.RequestOperation(u,op.MAKE_TRADE_ROUTE,best.params)
        event("Route demandee "..origin:GetName().." vers "..best.name)
        return true
    end
end

local function specialists(player,id,track)
    local claimed,moved={},false
    for _,u in player:GetUnits():Members() do
        local name=GameInfo.Units[u:GetType()].UnitType
        if name=="UNIT_TRADER" then
            moved=optional("route",route,player,id,u) or moved
        elseif name:find("^UNIT_GREAT_") and name~="UNIT_GREAT_PROPHET" then
            moved=optional(name,greatAction,u,id,claimed,true,track) or moved
        end
    end
    return moved
end

local function investment(player,units,plans,apply)
    local budget=math.floor(player:GetTreasury():GetGoldBalance())-100
    if budget<=0 then return end
    local cmd=CityCommandTypes
    local trader=GameInfo.Units.UNIT_TRADER
    local trade=player:GetTrade()
    local need=trader and not units.UNIT_TRADER and trade:GetOutgoingRouteCapacity()>0
    local count=0
    for _,city in player:GetCities():Members() do
        count=count+1
        if need and city:GetBuildQueue():GetCurrentProductionTypeHash()==trader.Hash then need=false end
    end
    for _,plan in pairs(plans) do if plan.name=="UNIT_TRADER" then need=false end end
    local best,value=nil,0
    local learn=apply and strategy and strategy.economy
    local offers={}
    local function consider(city,params,cost,score,reason)
        if cost and cost>0 and cost<=budget and (learn or score>value)
            and CityManager.CanStartCommand(city,cmd.PURCHASE,false,params,true) then
            local label=reason:sub(1,5)=="case " and "PLOT" or reason
            local item={city=city,params=params,reason=reason.." cout "..cost.." "..city:GetName(),
                        label=label,prior=score/60-cost*.002}
            if learn and (not offers[label] or item.prior>offers[label].prior) then offers[label]=item end
            if score>value then best,value=item,score end
        end
    end
    for _,city in player:GetCities():Members() do
        local gold=city:GetGold()
        if need and count>1 then
            local formation=MilitaryFormationTypes.STANDARD_MILITARY_FORMATION
            local cost=gold:GetPurchaseCost(YieldTypes.GOLD,trader.Hash,formation)
            consider(city,{[cmd.PARAM_UNIT_TYPE]=trader.Hash,[cmd.PARAM_YIELD_TYPE]=YieldTypes.GOLD,
                [cmd.PARAM_MILITARY_FORMATION_TYPE]=formation},cost,90,"UNIT_TRADER")
        end
        local d=plans[city:GetID()]
        if learn then
            local queue=city:GetBuildQueue():GetCurrentProductionTypeHash()
            local formation=MilitaryFormationTypes.STANDARD_MILITARY_FORMATION
            for _,key in ipairs({"BUILDING_GRANARY","BUILDING_WATER_MILL","BUILDING_LIBRARY",
                    "BUILDING_MARKET","BUILDING_WORKSHOP","BUILDING_AMPHITHEATER","BUILDING_UNIVERSITY","UNIT_BUILDER"}) do
                local unit=key=="UNIT_BUILDER"
                local row=unit and GameInfo.Units[key] or GameInfo.Buildings[key]
                if row and row.Hash~=queue and (not d or d.name~=key)
                    and (not unit or (units.UNIT_BUILDER or 0)<count) then
                    local params={[cmd.PARAM_YIELD_TYPE]=YieldTypes.GOLD}
                    local cost
                    if unit then
                        params[cmd.PARAM_UNIT_TYPE]=row.Hash
                        params[cmd.PARAM_MILITARY_FORMATION_TYPE]=formation
                        cost=gold:GetPurchaseCost(YieldTypes.GOLD,row.Hash,formation)
                    else
                        params[cmd.PARAM_BUILDING_TYPE]=row.Hash
                        cost=gold:GetPurchaseCost(YieldTypes.GOLD,row.Hash)
                    end
                    consider(city,params,cost,45+city:GetPopulation()*3,key)
                end
            end
        end
        local targets=CityManager.GetCommandTargets(city,cmd.PURCHASE,{[cmd.PARAM_PLOT_PURCHASE]=true})
        for _,i in pairs(targets and targets[CityCommandResults.PLOTS] or {}) do
            local p=Map.GetPlotByIndex(i)
            local cost=gold:GetPlotPurchaseCost(i)
            if p:GetOwner()==-1 and cost and cost>0 and cost<=budget and not p:IsImpassable() then
                local x,y=p:GetX(),p:GetY()
                local params={[cmd.PARAM_PLOT_PURCHASE]=true,[cmd.PARAM_X]=x,[cmd.PARAM_Y]=y}
                local reason="case "..x..","..y.." "
                local resource=knownResource(player,p)
                if d and d.index and not resource and p:GetImprovementType()<0 then
                    local row=GameInfo.Districts[d.name]
                    if p:CanHaveDistrict(row.Index,city:GetOwner(),city:GetID()) then
                        local bonus=p:GetAdjacencyYield(city:GetOwner(),city:GetID(),row.Index,d.yield) or 0
                        local delta=bonus*8-tileCost(p)-d.value
                        if bonus>=2 and bonus>d.bonus and delta>=7 and cost<=delta*12 then
                            consider(city,params,cost,45+delta-cost/15,reason..d.name.." bonus "..d.bonus.." vers "..bonus)
                        end
                    end
                end
                if resource and not p:IsWater() and (units.UNIT_BUILDER or 0)>0 then
                    local quality=tileCost(p)
                    if resource.ResourceClassType=="RESOURCECLASS_LUXURY" or resource.ResourceClassType=="RESOURCECLASS_STRATEGIC" then
                        quality=quality+2
                    end
                    if quality>=5 and cost<=quality*15 then
                        consider(city,params,cost,quality*4-cost/10,reason..resource.ResourceType)
                    end
                end
            end
        end
    end
    if learn and best then
        local choices={{label="SAVE",prior=.7}}
        local keys={}
        for key in pairs(offers) do table.insert(keys,key) end
        table.sort(keys)
        for _,key in ipairs(keys) do table.insert(choices,offers[key]) end
        best=choose("INVEST",choices)
        if best.label=="SAVE" then return end
    end
    if best and apply then
        CityManager.RequestCommand(best.city,cmd.PURCHASE,best.params)
        event("Achat demande "..best.reason)
    end
    return best and best.reason
end

local function manageEmpire(player,id,apply,details)
    local function run(label,fn)
        local result=optional(label,fn,player,id,apply)
        if details and result then table.insert(details,label.." "..result) end
    end
    if player.GetReligion then run("Pantheon",pantheon) end
    run("Gouverneurs",governors)
    if player.GetInfluence then run("Emissaires",envoys) end
    if details and player.GetTrade then
        local t=player:GetTrade()
        table.insert(details,"Routes "..t:GetNumOutgoingRoutes().."/"..t:GetOutgoingRouteCapacity())
        local capital=player:GetCities():GetCapitalCity()
        for _,city in player:GetCities():Members() do
            for _,r in ipairs(city:GetTrade():GetOutgoingRoutes()) do
                if r.DestinationCityPlayer==id and r.DestinationCityID==capital:GetID() then
                    table.insert(details,"Route capitale "..city:GetName().." vers "..capital:GetName())
                end
            end
        end
        table.insert(details,"Or "..math.floor(player:GetTreasury():GetGoldBalance()))
        for _,u in player:GetUnits():Members() do
            if GameInfo.Units[u:GetType()].UnitType:find("^UNIT_GREAT_") then
                local s=optional("illustre",greatAction,u,id,{},false)
                if s then table.insert(details,s) end
            end
        end
    end
end
