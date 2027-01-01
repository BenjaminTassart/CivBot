-- Règles de développement. Les fonctions de planification ne donnent aucun ordre.
local function event(s) print("CIVACT|"..s) end
local function eligible(q,row)
    return row and q:CanProduce(row.Hash,true) and q:CanProduce(row.Hash,false)
end

local function policyPlan(player,id,expanding,apply,plans,cities,units)
    local k=player:GetCulture()
    if not k.GetNumPolicySlots or not Game.IsAllowStrategicCommands(id) then
        if shadow and apply and k.GetNumPolicySlots then shadow("blocked",player,"indisponible") end
        return ""
    end
    local gov=GameInfo.Governments[k:GetCurrentGovernment()]
    local republic=GameInfo.Governments.GOVERNMENT_CLASSICAL_REPUBLIC
    if gov and gov.GovernmentType=="GOVERNMENT_CHIEFDOM" and republic and
        k:IsGovernmentUnlocked(republic.Hash) and k:CivicCompletedThisTurn()
        and k:CanChangeGovernmentAtAll() and not k:GovernmentChangeMade() and apply then
        if k:RequestChangeGovernment(republic.Hash) then
            event("Gouvernement demande : Republique classique")
            if shadow then shadow("blocked",player,"gouvernement_en_transition") end
            return "GOVERNMENT_CLASSICAL_REPUBLIC"
        end
    end
    if k:PolicyChangeMade() then
        if shadow and apply then shadow("blocked",player,"deja_modifie") end
        return ""
    end
    local workers=false
    if plans then
        for _,city in player:GetCities():Members() do
            local plan=plans[city:GetID()]
            local queue=city:GetBuildQueue()
            local h=queue:GetCurrentProductionTypeHash()
            workers=workers or (plan and plan.name=="UNIT_BUILDER") or h==GameInfo.Units.UNIT_BUILDER.Hash
            expanding=expanding or (plan and plan.name=="UNIT_SETTLER") or h==GameInfo.Units.UNIT_SETTLER.Hash
            for i=1,queue:GetSize()-1 do
                local entry=queue:GetAt(i)
                local row=entry and entry.UnitType and GameInfo.Units[entry.UnitType]
                if row then
                    workers=workers or row.UnitType=="UNIT_BUILDER"
                    expanding=expanding or row.UnitType=="UNIT_SETTLER"
                end
            end
        end
    end
    if k:GetNumPolicySlotsOpen()==0 and not k:CivicCompletedThisTurn() and k:GetCostToUnlockPolicies()~=0 then
        if apply and (workers or expanding) then event("Cartes conservees : changement payant") end
        if apply and shadow then shadow("blocked",player,"payant") end
        return ""
    end
    local religion=player.GetReligion and player:GetReligion()
    local faith=gov and gov.GovernmentType=="GOVERNMENT_CHIEFDOM" and religion
        and religion:GetPantheon()<0 and religion:GetFaithYield()<=0 and not religion:CanCreatePantheon()
    local priority={}
    if expanding then table.insert(priority,"POLICY_COLONIZATION") end
    local prepareSettler=cities and cities<7 and player:GetCities():GetCapitalCity():GetPopulation()>=2
    local charges=0
    if cities then
        for _,unit in player:GetUnits():Members() do
            if GameInfo.Units[unit:GetType()].UnitType=="UNIT_BUILDER" then
                charges=charges+unit:GetBuildCharges()
            end
        end
    end
    if workers or (cities and ((units.UNIT_BUILDER or 0)<math.ceil(cities/2) or charges<=cities)) then
        for _,name in ipairs({"POLICY_PUBLIC_WORKS","POLICY_SERFDOM","POLICY_ILKUM"}) do table.insert(priority,name) end
    end
    if prepareSettler and not expanding then table.insert(priority,"POLICY_COLONIZATION") end
    if faith then table.insert(priority,"POLICY_GOD_KING") end
    for _,name in ipairs({"POLICY_URBAN_PLANNING","POLICY_CHARISMATIC_LEADER",
        "POLICY_CARAVANSARIES","POLICY_DISCIPLINE","POLICY_AGOGE","POLICY_CONSCRIPTION",
        "POLICY_COLONIZATION","POLICY_SERFDOM","POLICY_ILKUM",
        "POLICY_DIPLOMATIC_LEAGUE","POLICY_GOD_KING"}) do table.insert(priority,name) end
    for row in GameInfo.Policies() do table.insert(priority,row.PolicyType) end
    local used,add,names,clear={},{},{},{}
    local changed=false
    for slot=0,k:GetNumPolicySlots()-1 do table.insert(clear,slot) end
    for pass=1,2 do
        for slot=0,k:GetNumPolicySlots()-1 do
            local kind=GameInfo.GovernmentSlots[k:GetSlotType(slot)].GovernmentSlotType
            local wild=kind=="SLOT_WILDCARD"
            if wild==(pass==2) then
                local choices,seen={},{}
                for _,name in ipairs(priority) do
                    local row=GameInfo.Policies[name]
                    if row and not seen[name] and not used[name] and (wild or row.GovernmentSlotType==kind)
                       and k:IsPolicyUnlocked(row.Hash) and not k:IsPolicyObsolete(row.Hash)
                       and (not k.IsPolicyBanned or not k:IsPolicyBanned(row.Hash))
                       and (not k.CanPolicyBeSlotted or k:CanPolicyBeSlotted(row.Hash)) then
                        seen[name]=true
                        table.insert(choices,{label=name,prior=#choices==0 and 1.4 or 0})
                        if not strategy or not apply then break end
                    end
                end
                local group=kind..(expanding and "_EXPAND" or workers and "_WORK" or "_BASE")
                local pick=strategy and apply and choose(group,choices) or choices[1]
                if shadow and apply then shadow("slot",slot,choices,pick) end
                if pick then
                    used[pick.label]=true
                    add[slot]=GameInfo.Types[pick.label].Hash
                    table.insert(names,pick.label)
                end
            end
        end
    end
    for _,slot in ipairs(clear) do
        local current=k:GetSlotPolicy(slot)
        if current==-1 or not used[GameInfo.Policies[current].PolicyType] then changed=true end
    end
    if shadow and apply then shadow("cards",player,plans,priority,changed,#names==#clear) end
    if not changed then return "" end
    if apply and #names>0 and #names==#clear then
        local result=k:RequestPolicyChanges(clear,add)
        if shadow then shadow("cardOrders",result) end
        event("Cartes demandees "..table.concat(names,","))
    elseif apply and #clear>0 then
        event("Cartes en attente "..#names.."/"..#clear.." disponibles")
    end
    return table.concat(names,",")
end

local function knownResource(player,p)
    if p:GetResourceType()<0 then return end
    local row=GameInfo.Resources[p:GetResourceType()]
    if row and player:GetResources():IsResourceVisible(row.Hash) then return row end
end

local function tileCost(p)
    return p:GetYield(YieldTypes.FOOD)+1.4*p:GetYield(YieldTypes.PRODUCTION)
        +0.4*p:GetYield(YieldTypes.GOLD)+2*(p:GetYield(YieldTypes.CULTURE)+p:GetYield(YieldTypes.SCIENCE))
end

local function district(city,name,yield,claimed)
    local row=GameInfo.Districts[name]
    if not eligible(city:GetBuildQueue(),row) then return end
    local op=CityOperationTypes
    local result=CityManager.GetOperationTargets(city,op.BUILD,{[op.PARAM_DISTRICT_TYPE]=row.Hash})
    local best,score=nil,-math.huge
    for _,index in ipairs(result and result[CityOperationResults.PLOTS] or {}) do
        local p=Map.GetPlotByIndex(index)
        if not claimed[index] and p:GetOwner()==city:GetOwner() and p:GetImprovementType()<0 and not knownResource(Players[city:GetOwner()],p)
            and p:CanHaveDistrict(row.Index,city:GetOwner(),city:GetID()) then
            local params={[op.PARAM_DISTRICT_TYPE]=row.Hash,[op.PARAM_X]=p:GetX(),
                [op.PARAM_Y]=p:GetY(),[op.PARAM_INSERT_MODE]=op.VALUE_APPEND}
            local bonus=p:GetAdjacencyYield(city:GetOwner(),city:GetID(),row.Index,yield) or 0
            local value=bonus*8-tileCost(p)
            if value>score and CityManager.CanStartOperation(city,op.BUILD,params,true) then
                best={name=name,hash=row.Hash,params=params,bonus=bonus,yield=yield,index=index,value=value,
                    detail=" en "..p:GetX()..","..p:GetY().." bonus "..bonus}
                score=value
            end
        end
    end
    return best
end

local function simple(city,rows,name,key)
    local row=rows[name]
    if eligible(city:GetBuildQueue(),row) then
        return {name=name,hash=row.Hash,params={[key]=row.Hash,
            [CityOperationTypes.PARAM_INSERT_MODE]=CityOperationTypes.VALUE_APPEND}}
    end
end

-- Les deux politiques (capitale et autres villes) utilisent les mêmes contrôles.
local function empirePlans(player,capital,units,cities,items,apply,choice,preview)
    local op=CityOperationTypes
    local plans,claimed,mask,counts={},{},{},{}
    local list={capital}
    local trade=player:GetTrade()
    local limits={UNIT_SETTLER=2,UNIT_TRADER=trade:GetOutgoingRouteCapacity(),
        UNIT_BUILDER=math.max(2,cities),UNIT_SCOUT=1,UNIT_WARRIOR=1,UNIT_SLINGER=1}
    for name in pairs(limits) do counts[name]=units[name] or 0 end
    for _,c in player:GetCities():Members() do
        if c:GetID()~=capital:GetID() then table.insert(list,c) end
        local queue=c:GetBuildQueue()
        local h=queue:GetCurrentProductionTypeHash()
        for name in pairs(limits) do
            local unit=GameInfo.Units[name]
            if unit and h==unit.Hash then counts[name]=counts[name]+1 end
        end
        for i=1,queue:GetSize()-1 do
            local entry=queue:GetAt(i)
            local row=entry and entry.UnitType and GameInfo.Units[entry.UnitType]
            if row and limits[row.UnitType] then counts[row.UnitType]=counts[row.UnitType]+1 end
        end
    end
    local yields={DISTRICT_CAMPUS=YieldTypes.SCIENCE,DISTRICT_COMMERCIAL_HUB=YieldTypes.GOLD,
        DISTRICT_INDUSTRIAL_ZONE=YieldTypes.PRODUCTION,DISTRICT_THEATER=YieldTypes.CULTURE,
        DISTRICT_HARBOR=YieldTypes.GOLD}
    for index,c in ipairs(list) do
        local options,chosen={},nil
        local free=c:GetBuildQueue():GetSize()==0
        for i,name in ipairs(items) do
            local p
            if free and (not limits[name] or counts[name]<limits[name]) then
                if yields[name] then
                    p=district(c,name,yields[name],claimed)
                elseif name:sub(1,5)=="UNIT_" then
                    if name~="UNIT_SETTLER" or c:GetPopulation()>=2 then
                        p=simple(c,GameInfo.Units,name,op.PARAM_UNIT_TYPE)
                    end
                else
                    p=simple(c,GameInfo.Buildings,name,op.PARAM_BUILDING_TYPE)
                end
            end
            if index==1 then mask[i+1]=p and 1 or 0 end
            if p then
                p.city=c
                p.label=name
                p.prior=math.min(1.5,(p.bonus or 0)*.35)
                if name=="UNIT_SETTLER" and cities<5 then p.prior=1.5 end
                if name=="UNIT_BUILDER" and counts[name]==0 then p.prior=1.2 end
                table.insert(options,p)
                if index==1 and i==choice then chosen=p end
            end
        end
        if index==1 then
            mask[1]=#options==0 and 1 or 0
            if not apply then return plans,mask end
            -- L'état peut changer après un achat ou une croissance.
            chosen=chosen or options[1]
        elseif not preview then
            chosen=choose(c:GetPopulation()<3 and "CITY_NEW" or "CITY_GROWN",options)
        end
        if free and not chosen and GameInfo.Projects then
            for _,name in ipairs({"PROJECT_ENHANCE_DISTRICT_CAMPUS","PROJECT_ENHANCE_DISTRICT_COMMERCIAL_HUB",
                "PROJECT_ENHANCE_DISTRICT_INDUSTRIAL_ZONE","PROJECT_ENHANCE_DISTRICT_THEATER"}) do
                chosen=simple(c,GameInfo.Projects,name,op.PARAM_PROJECT_TYPE)
                if chosen then chosen.city=c; break end
            end
        end
        if shadow and index>1 and free then
            shadow("production",c,cities,items,options,chosen,counts,limits,claimed,preview)
        end
        if chosen and (not preview or index==1) then
            plans[c:GetID()]=chosen
            if chosen.index then claimed[chosen.index]=true end
            if limits[chosen.name] then counts[chosen.name]=counts[chosen.name]+1 end
        end
    end
    return plans,mask
end

local function plansFor(player,capital,units,cities,expand,early)
    local plans={}
    if not GameInfo.Districts then return plans end
    local list={capital}
    local builders=units.UNIT_BUILDER or 0
    local traders=units.UNIT_TRADER or 0
    local trader=GameInfo.Units.UNIT_TRADER
    local trade=player.GetTrade and player:GetTrade()
    local capacity=trade and trade:GetOutgoingRouteCapacity() or 0
    local hub=GameInfo.Districts.DISTRICT_COMMERCIAL_HUB
    local currency=GameInfo.Technologies and GameInfo.Technologies.TECH_CURRENCY
    local currencyReady=currency and player:GetTechs():HasTech(currency.Index)
    local builder=GameInfo.Units.UNIT_BUILDER
    for _,c in player:GetCities():Members() do
        if c:GetID()~=capital:GetID() then table.insert(list,c) end
        local queue=c:GetBuildQueue()
        local h=queue:GetCurrentProductionTypeHash()
        if h==builder.Hash then builders=builders+1 end
        if trader and h==trader.Hash then traders=traders+1 end
        for i=1,queue:GetSize()-1 do
            local entry=queue:GetAt(i)
            local row=entry and entry.UnitType and GameInfo.Units[entry.UnitType]
            if row and row.Hash==builder.Hash then builders=builders+1 end
            if row and trader and row.Hash==trader.Hash then traders=traders+1 end
        end
    end
    local capId=capital:GetID()
    local op=CityOperationTypes
    local claimed={}
    for _,c in ipairs(list) do
        local key=c:GetID()
        if c:GetBuildQueue():GetSize()==0 and not (key==capId and expand) then
            local plan
            -- Conserver le départ éclaireur et la priorité du premier colon.
            local opening=key==capId and cities==1 and not units.UNIT_SCOUT and Game.GetCurrentGameTurn()<=3
            local function buildWorker()
                return simple(c,GameInfo.Units,"UNIT_BUILDER",op.PARAM_UNIT_TYPE)
            end
            if builders==0 and not opening then plan=buildWorker() end
            local function buildTrader()
                if trader and cities>1 and traders<capacity then
                    return simple(c,GameInfo.Units,"UNIT_TRADER",op.PARAM_UNIT_TYPE)
                end
            end
            local commercial=hub and c:GetDistricts():HasDistrict(hub.Index,true)
            if not plan and traders==0 and not opening and key~=capId then plan=buildTrader() end
            if commercial and not plan and not opening then
                plan=simple(c,GameInfo.Buildings,"BUILDING_MARKET",op.PARAM_BUILDING_TYPE)
            end
            local best,score=nil,-math.huge
            local function tryDistrict(name,y,priority)
                if plan or opening then return end
                local d=district(c,name,y,claimed)
                if d and d.value+priority>score then best,score=d,d.value+priority end
            end
            if not commercial then tryDistrict("DISTRICT_COMMERCIAL_HUB",YieldTypes.GOLD,10) end
            if not best and currencyReady then
                tryDistrict("DISTRICT_INDUSTRIAL_ZONE",YieldTypes.PRODUCTION,10)
                tryDistrict("DISTRICT_HARBOR",YieldTypes.GOLD,commercial and 3 or 10)
                if commercial then
                    tryDistrict("DISTRICT_CAMPUS",YieldTypes.SCIENCE,5)
                    tryDistrict("DISTRICT_THEATER",YieldTypes.CULTURE,4)
                end
            end
            if best and commercial and best.bonus<2 then plan=buildTrader() end
            if best and not plan then claimed[best.index]=true; plan=best end
            if not plan and not opening then plan=buildTrader() end
            if not plan and not opening and builders<math.ceil(cities/2) then plan=buildWorker() end
            if not plan and key~=capId then
                for _,name in ipairs({"BUILDING_MONUMENT","BUILDING_LIBRARY","BUILDING_MARKET","BUILDING_WORKSHOP",
                    "BUILDING_AMPHITHEATER","BUILDING_LIGHTHOUSE","BUILDING_UNIVERSITY","BUILDING_GRANARY","BUILDING_WATER_MILL"}) do
                    if not early or (name~="BUILDING_GRANARY" and name~="BUILDING_WATER_MILL") then
                        plan=simple(c,GameInfo.Buildings,name,op.PARAM_BUILDING_TYPE)
                        if plan then break end
                    end
                end
            end
            if not plan and not opening and GameInfo.Projects then
                for _,name in ipairs({"PROJECT_ENHANCE_DISTRICT_CAMPUS","PROJECT_ENHANCE_DISTRICT_COMMERCIAL_HUB",
                    "PROJECT_ENHANCE_DISTRICT_INDUSTRIAL_ZONE","PROJECT_ENHANCE_DISTRICT_THEATER"}) do
                    plan=simple(c,GameInfo.Projects,name,op.PARAM_PROJECT_TYPE)
                    if plan then plan.fallback=true; break end
                end
            end
            if early and not plan and key~=capId then
                plan=simple(c,GameInfo.Buildings,"BUILDING_GRANARY",op.PARAM_BUILDING_TYPE)
                    or simple(c,GameInfo.Buildings,"BUILDING_WATER_MILL",op.PARAM_BUILDING_TYPE)
            end
            if plan then
                if plan.hash==builder.Hash then builders=builders+1 end
                if trader and plan.hash==trader.Hash then traders=traders+1 end
                plan.city=c
                plans[key]=plan
            end
        end
    end
    return plans
end

local function describePlan(plan)
    return plan.city:GetName().." demande "..plan.name..(plan.detail or "")
end

local function research(tech)
    local best,score=nil,-math.huge
    local options={}
    local priority={TECH_MINING=110,TECH_POTTERY=103,TECH_WRITING=104,TECH_ANIMAL_HUSBANDRY=80,
        TECH_CURRENCY=140,TECH_THE_WHEEL=65,TECH_BRONZE_WORKING=92,TECH_APPRENTICESHIP=100,
        TECH_IRRIGATION=55,TECH_MASONRY=54,TECH_ENGINEERING=60,TECH_EDUCATION=72,TECH_INDUSTRIALIZATION=110}
    for t in GameInfo.Technologies() do
        if not tech:HasTech(t.Index) and tech:CanResearch(t.Index) then
            local value=(priority[t.TechnologyType] or 0)+(tech:HasBoostBeenTriggered(t.Index) and 25 or 0)
            if strategy then table.insert(options,{label=t.TechnologyType,prior=value/60,row=t}) end
            if value>score then best,score=t,value end
        end
    end
    if strategy and #options>0 then return choose("TECH",options).row,options end
    return best,options
end

local function woodCity(player,p)
    if p:GetOwner()~=player:GetID() or p:GetImprovementType()>=0 or p:GetDistrictType()>=0
        or knownResource(player,p) then return end
    local f=GameInfo.Features[p:GetFeatureType()]
    local name=f and f.FeatureType
    if name~="FEATURE_FOREST" and name~="FEATURE_JUNGLE" then return end
    local prereq=name=="FEATURE_FOREST" and "TECH_MINING" or "TECH_BRONZE_WORKING"
    if not player:GetTechs():HasTech(GameInfo.Technologies[prereq].Index) then return end
    local city=Cities.GetPlotPurchaseCity(p)
    if city and city:GetOwner()==player:GetID() and city:GetBuildQueue():GetSize()>0 then return city,name end
end

local function queueAfterChop(city)
    local q=city:GetBuildQueue()
    if q:GetSize()>1 then return true end
    if q:GetSize()~=1 then return false end
    local op=CityOperationTypes
    local function append(rows,name,key)
        local plan=simple(city,rows,name,key)
        if plan and plan.hash~=q:GetCurrentProductionTypeHash()
            and CityManager.CanStartOperation(city,op.BUILD,plan.params,true) then
            CityManager.RequestOperation(city,op.BUILD,plan.params)
            event("Suite demandee avant coupe "..city:GetName().." "..name)
            return true
        end
    end
    for _,name in ipairs({"BUILDING_MARKET","BUILDING_MONUMENT","BUILDING_WORKSHOP","BUILDING_LIBRARY",
            "BUILDING_LIGHTHOUSE","BUILDING_UNIVERSITY","BUILDING_GRANARY","BUILDING_WATER_MILL"}) do
        if append(GameInfo.Buildings,name,op.PARAM_BUILDING_TYPE) then return true end
    end
    if append(GameInfo.Units,"UNIT_BUILDER",op.PARAM_UNIT_TYPE) then return true end
    return false
end

local function performChop(player,uid)
    for _,u in player:GetUnits():Members() do
        if u:GetID()==uid and GameInfo.Units[u:GetType()].UnitType=="UNIT_BUILDER" and u:GetMovesRemaining()>0 then
            local x,y=u:GetX(),u:GetY()
            local city,feature=woodCity(player,Map.GetPlot(x,y))
            local q=city and city:GetBuildQueue()
            local op=UnitOperationTypes
            local params={[op.PARAM_X]=x,[op.PARAM_Y]=y}
            if q and q:GetSize()>=2 and q:GetAt(1) and UnitManager.CanStartOperation(u,op.REMOVE_FEATURE,nil,params,true) then
                UnitManager.RequestOperation(u,op.REMOVE_FEATURE,params)
                event("Coupe demandee "..feature.." "..x..","..y.." "..city:GetName().." file "..q:GetSize())
                return city:GetID()
            end
        end
    end
    event("Coupe reportee : file ou operation non confirmee")
end

local function builderActions(player,id,track,arrivals,cut)
    if not GameInfo.Boosts then return false end
    local op=UnitOperationTypes
    local tech=player:GetTechs()
    local culture=player:GetCulture()
    local goals={}
    for b in GameInfo.Boosts() do
        if b.BoostClass=="BOOST_TRIGGER_HAVE_X_IMPROVEMENTS" and b.ImprovementType then
            local t=b.TechnologyType and GameInfo.Technologies[b.TechnologyType]
            local c=b.CivicType and GameInfo.Civics[b.CivicType]
            if (t and not tech:HasTech(t.Index) and not tech:HasBoostBeenTriggered(t.Index))
                or (c and not culture:HasCivic(c.Index) and not culture:HasBoostBeenTriggered(c.Index)) then
                table.insert(goals,b)
            end
        end
    end
    local early=not tech:HasTech(GameInfo.Technologies.TECH_APPRENTICESHIP.Index)
    local function weight(name,resource,p)
        local score=0
        if resource then
            score=50+p:GetYield(YieldTypes.PRODUCTION)*9+p:GetYield(YieldTypes.FOOD)*4+
                p:GetYield(YieldTypes.GOLD)*2+(p:GetWorkerCount()>0 and 8 or 0)
            if name=="IMPROVEMENT_PASTURE" or name=="IMPROVEMENT_CAMP" or name=="IMPROVEMENT_QUARRY" then score=score+6 end
        elseif name=="IMPROVEMENT_MINE" and early then score=-12 end
        local target=""
        for _,b in ipairs(goals) do
            if name==b.ImprovementType and (not b.RequiresResource or resource) then
                score=score+10
                target=target.." "..(b.TechnologyType or b.CivicType)
            end
        end
        return score,target
    end
    local moved,claimed=false,{}
    local occupied={}
    for _,unit in player:GetUnits():Members() do
        if GameInfo.Units[unit:GetType()].UnitType=="UNIT_BUILDER" then
            occupied[Map.GetPlot(unit:GetX(),unit:GetY()):GetIndex()]=unit:GetID()
        end
    end
    for _,u in player:GetUnits():Members() do
        if GameInfo.Units[u:GetType()].UnitType=="UNIT_BUILDER" and u:GetMovesRemaining()>0
            and (not arrivals or arrivals[u:GetID()]) then
            local x,y=u:GetX(),u:GetY()
            local here=Map.GetPlot(x,y)
            local best,score=nil,-math.huge
            local function consider(p)
                if p:GetOwner()~=id or p:GetImprovementType()>=0 or p:GetDistrictType()>=0
                   or p:IsImpassable() or claimed[p:GetIndex()] then return end
                local params={[op.PARAM_X]=p:GetX(),[op.PARAM_Y]=p:GetY()}
                if occupied[p:GetIndex()] and occupied[p:GetIndex()]~=u:GetID() then return end
                local resource=knownResource(player,p)
                local dist=Map.GetPlotDistance(x,y,p:GetX(),p:GetY())
                local function offer(name,action)
                    local value,target=weight(name,resource,p)
                    if strategy and strategy.economy and name:sub(1,12)=="IMPROVEMENT_" then
                        value=value+6*(strategy.weights["IMPROVE_"..name:sub(13)] or 0)
                    end
                    if name=="COUPE" then value=43+(p:GetWorkerCount()==0 and 6 or 0) end
                    value=value-dist*6-math.max(0,dist-3)*20+(dist==0 and 25 or 0)
                    if dist>1 then
                        for index,other in pairs(occupied) do
                            if other~=u:GetID() then
                                local start=Map.GetPlotByIndex(index)
                                if Map.GetPlotDistance(start:GetX(),start:GetY(),p:GetX(),p:GetY())<dist then
                                    value=value-32
                                    break
                                end
                            end
                        end
                    end
                    if value>score then
                        score=value
                        best={plot=p,params=params,action=action,name=name,target=target}
                    end
                end
                if not resource and not cut and woodCity(player,p) then
                    if dist==0 and UnitManager.CanStartOperation(u,op.REMOVE_FEATURE,nil,params,true) then
                        offer("COUPE",op.REMOVE_FEATURE)
                    elseif dist>0 and UnitManager.CanStartOperation(u,op.MOVE_TO,nil,params) then
                        offer("COUPE",op.MOVE_TO)
                    end
                    return
                end
                if dist==0 then
                    local ok,r=UnitManager.CanStartOperation(u,op.BUILD_IMPROVEMENT,nil,params,true)
                    for _,hash in ipairs(ok and r and r[UnitOperationResults.IMPROVEMENTS] or {}) do
                        params={[op.PARAM_X]=x,[op.PARAM_Y]=y,[op.PARAM_IMPROVEMENT_TYPE]=hash}
                        if UnitManager.CanStartOperation(u,op.BUILD_IMPROVEMENT,nil,params,true) then
                            offer(GameInfo.Improvements[hash].ImprovementType,op.BUILD_IMPROVEMENT)
                        end
                    end
                elseif not p:IsWater() and UnitManager.CanStartOperation(u,op.MOVE_TO,nil,params) then
                    local name=p:IsHills() and "IMPROVEMENT_MINE" or "IMPROVEMENT_FARM"
                    if resource then
                        local res=resource.ResourceType
                        name=nil
                        for r in GameInfo.Improvement_ValidResources() do
                            if r.ResourceType==res then
                                local imp=GameInfo.Improvements[r.ImprovementType]
                                if imp and not imp.TraitType
                                    and (not imp.PrereqTech or tech:HasTech(GameInfo.Technologies[imp.PrereqTech].Index))
                                    and (not imp.PrereqCivic or culture:HasCivic(GameInfo.Civics[imp.PrereqCivic].Index)) then
                                    name=r.ImprovementType
                                    break
                                end
                            end
                        end
                        if not name then return end
                    elseif p:GetFeatureType()>=0 then return end
                    offer(name,op.MOVE_TO)
                end
            end
            consider(here)
            for _,city in player:GetCities():Members() do
                for _,index in ipairs(Map.GetCityPlots():GetPurchasedPlots(city)) do
                    if not arrivals and index~=here:GetIndex() then consider(Map.GetPlotByIndex(index)) end
                end
            end
            if best and best.action==op.REMOVE_FEATURE then
                local city=woodCity(player,here)
                if city and queueAfterChop(city) then cut=u:GetID() end
            elseif best then
                claimed[best.plot:GetIndex()]=true
                if track and best.action==op.MOVE_TO then track(u,best.params) end
                UnitManager.RequestOperation(u,best.action,best.params)
                event("Batisseur "..u:GetID()..(best.action==op.MOVE_TO and " vers " or " amenagement demande ")..
                    best.plot:GetX()..","..best.plot:GetY().." "..best.name..best.target)
                moved=true
            else event("Batisseur sans cible "..u:GetID()) end
        end
    end
    return moved,cut
end
