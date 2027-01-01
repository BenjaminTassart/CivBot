-- Ce bloc est préfixé uniquement en observation. Entrées locales fournies par Python.
-- Aucun appel de commande, aucune écriture dans les objets du jeu ou de la stratégie.
local shadow
do
    local handlers={}
    local function read(obj,name,...)
        local ok,value=pcall(function(o,n,...) return o[n](o,...) end,obj,name,...)
        if ok then return value end
    end

    -- Uniquement les identifiants ASCII du jeu et des tables construites ici.
    local function encode(x)
        if type(x)=="string" then
            assert(not x:find('[%c"\\]'))
            return '"'..x..'"'
        end
        if type(x)~="table" then return tostring(x) end
        local parts={}
        if #x>0 or next(x)==nil then
            for i,v in ipairs(x) do parts[i]=encode(v) end
            return "["..table.concat(parts,",").."]"
        end
        for k,v in pairs(x) do table.insert(parts,encode(tostring(k))..":"..encode(v)) end
        return "{"..table.concat(parts,",").."}"
    end
    local function send(data)
        data.turn=Game.GetCurrentGameTurn()
        data.player=Game.GetLocalPlayer()
        local s=encode(data)
        for i=1,#s,800 do
            print("CIVOBS|"..i.."|"..#s.."|"..s:sub(i,i+799))
        end
    end

    local function recommend(d,priorities)
        for _,name in ipairs(priorities) do
            for _,label in ipairs(d.options) do
                if label==name then d.lua=name; d.fallback=false; return end
            end
        end
        if #d.options>0 then d.lua=d.options[1]; d.fallback=true end
    end
    local function decision(family,entity,options,bot)
        local d={event="decision",family=family,entity=entity,options={},bot=bot}
        for i,o in ipairs(options) do d.options[i]=o.label end
        return d
    end
    function handlers.order(family,entity,action,target,result,reason)
        send({event="order",family=family,entity=entity,action=action,target=target,
              result=result,reason=reason})
    end
    local function policies(k)
        if not GameInfo or not GameInfo.Policies or not k.IsPolicyUnlocked then return end
        local names={}
        for p in GameInfo.Policies() do
            if k:IsPolicyUnlocked(p.Hash) and not k:IsPolicyObsolete(p.Hash)
                and (not k.IsPolicyBanned or not k:IsPolicyBanned(p.Hash)) then
                table.insert(names,p.PolicyType)
            end
        end
        return names
    end
    function handlers.research(family,options,bot,source)
        local d=decision(family,Game.GetLocalPlayer(),options,bot)
        d.active=-1
        if family=="CIVIC" then
            local ok,names=pcall(policies,source)
            if ok then d.policies=names end
        end
        recommend(d,auditRules[family])
        send(d)
        if not bot then handlers.order(family,d.entity,nil,nil,nil,"aucune_option") end
    end
    function handlers.preview(plan,...)
        plan(...)
    end
    function handlers.production(city,cities,items,options,pick,counts,limits,claimed,preview)
        local d=decision("PRODUCTION",city:GetID(),options,pick and pick.name)
        d.cities=cities
        d.population=city:GetPopulation()
        d.free=true
        d.tiles={}
        d.excluded={}
        d.reserved={}
        for tile in pairs(claimed) do table.insert(d.reserved,tile) end
        local valid={}
        for _,p in ipairs(options) do
            valid[p.name]=true
            if p.index then d.tiles[p.name]=p.index end
        end
        for _,name in ipairs(items) do
            if not valid[name] then
                d.excluded[name]=limits[name] and counts[name]>=limits[name] and "plafond"
                    or name=="UNIT_SETTLER" and d.population<2 and "population"
                    or name:find("^DISTRICT_") and "prerequis_ou_placement" or "indisponible"
            end
        end
        if pick and #options==0 then d.options={pick.name}; d.reason="projet_de_secours" end
        local expand=Game.GetCurrentGameTurn()-auditStart+1<=38 and cities<6
        recommend(d,expand and auditRules.EXPAND or auditRules.PRODUCTION)
        if preview then d.event="preview"; d.bot=nil end
        send(d)
        if not preview and not pick then handlers.order(d.family,d.entity,nil,nil,nil,"aucun_projet") end
    end

    local function government(player)
        local k=player:GetCulture()
        local state={slots={},government=k:GetCurrentGovernment(),
            gold=read(read(player,"GetTreasury"),"GetGoldBalance"),cost=read(k,"GetCostToUnlockPolicies")}
        for i=0,k:GetNumPolicySlots()-1 do
            local index=k:GetSlotPolicy(i)
            local p=index and GameInfo.Policies[index]
            state.slots[i+1]={slot=i,kind=GameInfo.GovernmentSlots[k:GetSlotType(i)].GovernmentSlotType,
                card=index==-1 and "EMPTY" or p and p.PolicyType}
        end
        return state
    end
    function handlers.blocked(player,reason)
        local before=government(player)
        for _,slot in ipairs(before.slots) do
            if slot.kind=="SLOT_ECONOMIC" then
                local d=decision("ECONOMIC",slot.slot,{},slot.card)
                d.before=before
                d.reason=reason
                send(d)
                handlers.order(d.family,d.entity,nil,slot.card,nil,reason)
            end
        end
    end
    local actual,orders={},{}
    function handlers.slot(slot,choices,pick)
        local labels={}
        for i,c in ipairs(choices) do labels[i]=c.label end
        actual[slot+1]={slot=slot,choices=labels,card=pick and pick.label}
    end
    function handlers.cardOrders(result)
        for _,slot in ipairs(orders) do
            handlers.order("ECONOMIC",slot,"POLICY_CHANGES",actual[slot+1].card,result)
        end
    end
    function handlers.cards(player,plans,priority,changed,complete)
        local k=player:GetCulture()
        local before=government(player)
        local used,choices,context={},{},{}
        local settler,builder=false,false
        for _,c in player:GetCities():Members() do
            local q=c:GetBuildQueue()
            local hash=q:GetCurrentProductionTypeHash()
            local plan=plans and plans[c:GetID()]
            local city={id=c:GetID(),current=hash,planned=plan and plan.name,waiting={}}
            settler=settler or hash==GameInfo.Units.UNIT_SETTLER.Hash
            builder=builder or hash==GameInfo.Units.UNIT_BUILDER.Hash
            for j=1,q:GetSize()-1 do
                local entry=q:GetAt(j)
                if entry and entry.UnitType then table.insert(city.waiting,entry.UnitType) end
            end
            table.insert(context,city)
        end
        local group="SLOT_ECONOMIC_"..(settler and "EXPAND" or builder and "WORK" or "BASE")
        local valid=true
        for _,slot in ipairs(before.slots) do
            if slot.kind~="SLOT_ECONOMIC" then
                local p=slot.card and GameInfo.Policies[slot.card]
                if not p or used[slot.card] or not k:IsPolicyUnlocked(p.Hash)
                    or k:IsPolicyObsolete(p.Hash) or (k.IsPolicyBanned and k:IsPolicyBanned(p.Hash)) then
                    valid=false
                else used[slot.card]=true end
            end
        end
        for i,slot in ipairs(before.slots) do
            if slot.kind=="SLOT_ECONOMIC" then
                local d=decision("ECONOMIC",slot.slot,{},changed and actual[i].card or slot.card)
                d.before=before
                d.botPlan=actual
                d.context=context
                d.group=group
                d.excluded={}
                local seen={}
                for _,name in ipairs(priority) do
                    local p=GameInfo.Policies[name]
                    if p and p.GovernmentSlotType==slot.kind and not seen[name] then
                        seen[name]=true
                        if used[name] then d.excluded[name]="reservee"
                        elseif not k:IsPolicyUnlocked(p.Hash) then d.excluded[name]="verrouillee"
                        elseif k:IsPolicyObsolete(p.Hash) then d.excluded[name]="obsolete"
                        elseif k.IsPolicyBanned and k:IsPolicyBanned(p.Hash) then d.excluded[name]="interdite"
                        elseif k.CanPolicyBeSlotted and not k:CanPolicyBeSlotted(p.Hash) then
                            d.excluded[name]="indisponible"
                        else table.insert(d.options,name) end
                    end
                end
                recommend(d,auditRules[group])
                if d.lua then used[d.lua]=true else valid=false end
                table.insert(choices,d)
            end
        end
        for _,d in ipairs(choices) do
            if not valid then d.reason="composition_incomplete"; d.lua=nil; d.fallback=nil end
            send(d)
            if changed and complete then table.insert(orders,d.entity)
            else
                handlers.order(d.family,d.entity,nil,before.slots[d.entity+1].card,nil,
                    changed and "cartes_insuffisantes" or "conservee")
            end
        end
    end
    local function queueState(w,player)
        for _,c in player:GetCities():Members() do
            if c:GetID()==w.entity then
                local q=c:GetBuildQueue()
                local s={hash=q:GetCurrentProductionTypeHash(),size=q:GetSize()}
                local row=GameInfo.Units[w.target] or GameInfo.Buildings[w.target]
                    or GameInfo.Districts[w.target] or (GameInfo.Projects and GameInfo.Projects[w.target])
                if row then s.expected=row.Hash end
                if GameInfo.Buildings[w.target] then
                    s.complete=read(read(c,"GetBuildings"),"HasBuilding",row.Index)
                elseif GameInfo.Districts[w.target] and c.GetDistricts then
                    for _,district in c:GetDistricts():Members() do
                        if district:GetType()==row.Index then
                            s.tile=Map.GetPlot(district:GetX(),district:GetY()):GetIndex()
                            s.complete=district:IsComplete()
                        end
                    end
                end
                return s
            end
        end
    end
    -- Les tours de trajet de Civ VI ne sont pas des points de mouvement de Bassin.
    local function step(tile)
        if not tile or tile:IsWater() or tile:IsImpassable() then return end
        local road=read(tile,"GetRouteType")
        local hills=read(tile,"IsHills")
        local feature=read(tile,"GetFeatureType")
        if road==nil or hills==nil or feature==nil then return end
        local row=feature>=0 and GameInfo.Features[feature]
        if feature>=0 and not row then return end
        local kind=row and row.FeatureType
        local rough=kind=="FEATURE_FOREST" or kind=="FEATURE_JUNGLE" or kind=="FEATURE_MARSH"
        return road>=0 and 1 or 1+(hills and 1 or 0)+(rough and 1 or 0)
    end
    local candidates,excluded,reserved={},{},{}
    function handlers.exclude(p,reason)
        excluded[tostring(p:GetIndex())]=reason
    end
    function handlers.candidate(p,path,here,vis)
        local tile=p:GetIndex()
        if reserved[tile] then handlers.exclude(p,"reservee_observation"); return end
        local item={tile=tile,food=0,production=0,path={},fresh=p:IsFreshWater() and 1 or 0}
        table.insert(candidates,item)
        for dir=0,5 do
            local a=Map.GetAdjacentPlot(p:GetX(),p:GetY(),dir)
            if a and vis:IsRevealed(a:GetIndex()) and not a:IsWater() and not a:IsImpassable() then
                item.food=item.food+a:GetYield(YieldTypes.FOOD)
                item.production=item.production+a:GetYield(YieldTypes.PRODUCTION)
            end
        end
        if not path or path[#path]~=tile then return end
        local cost=0
        for _,index in ipairs(path) do
            if index~=here then
                if not vis:IsRevealed(index) then return end
                local value=step(Map.GetPlotByIndex(index))
                if not value then return end
                table.insert(item.path,{tile=index,cost=value})
                cost=cost+value
            end
        end
        item.cost=cost
        item.score=.14*(item.food+item.production)+item.fresh-.23*cost
    end
    function handlers.site(u,canFound,best,arrived,sites,previous)
        local p=Map.GetPlot(u:GetX(),u:GetY())
        local here=p:GetIndex()
        if canFound then handlers.candidate(p,{here},here,PlayersVisibility[Game.GetLocalPlayer()]) end
        local d=decision("SITE",u:GetID(),{},best and best:GetIndex() or canFound and here or nil)
        d.here=here
        d.previousBot=previous
        d.arrived=arrived
        d.previous=auditDest[tostring(d.entity)]
        d.candidates=candidates
        d.excluded=excluded
        d.botOptions={}
        for i,s in ipairs(sites or {}) do d.botOptions[i]=s.plot:GetIndex() end
        table.sort(candidates,function(a,b) return a.tile<b.tile end)
        local top,unknown,keep=nil,false,false
        for i,c in ipairs(candidates) do
            d.options[i]=c.tile
            if c.tile==d.previous then keep=true end
            if not c.score then unknown=true
            elseif not top or c.score>top.score then top=c end
        end
        if unknown then d.reason="cout_inconnu"
        elseif top then
            d.lua=keep and d.previous or top.tile
            d.reason=keep and "cible_maintenue" or d.previous and "cible_indisponible" or "score"
            reserved[d.lua]=true
        else d.reason="aucun_site" end
        candidates,excluded={},{}
        send(d)
        if not d.bot then handlers.order("SITE",d.entity,nil,nil,nil,"aucun_site") end
    end
    function handlers.trip(u,action,params,result)
        local op=UnitOperationTypes
        local p=params and Map.GetPlot(params[op.PARAM_X],params[op.PARAM_Y]) or Map.GetPlot(u:GetX(),u:GetY())
        handlers.order("SITE",u:GetID(),action,p:GetIndex(),result)
    end
    local function settlement(w,player)
        local s={present=false}
        for _,unit in player:GetUnits():Members() do
            if unit:GetID()==w.entity then
                s.present=true
                s.position=Map.GetPlot(unit:GetX(),unit:GetY()):GetIndex()
            end
        end
        for _,city in player:GetCities():Members() do
            if Map.GetPlot(city:GetX(),city:GetY()):GetIndex()==w.target then s.city=city:GetID() end
        end
        return s
    end
    local function evidence(w,player)
        local f=w.family
        if f=="SITE" then return settlement(w,player) end
        if f=="PRODUCTION" then return queueState(w,player) end
        if f=="ECONOMIC" then return government(player) end
        if f=="TECH" or f=="CIVIC" then
            local tech=f=="TECH"
            local rows=tech and GameInfo.Technologies or GameInfo.Civics
            local source=tech and player:GetTechs() or player:GetCulture()
            local index=read(source,tech and "GetResearchingTech" or "GetProgressingCivic")
            local row=rows[w.target]
            if not row then
                for r in rows() do
                    if (r.TechnologyType or r.CivicType)==w.target then row=r; break end
                end
            end
            local state={index=index}
            if index and index>=0 and rows[index] then
                state.active=rows[index].TechnologyType or rows[index].CivicType
            end
            if row then
                state.complete=read(source,tech and "HasTech" or "HasCivic",row.Index)
                state.progress=read(source,tech and "GetResearchProgress" or "GetCulturalProgress",row.Index)
                state.boost=read(source,"HasBoostBeenTriggered",row.Index)
                if state.complete and not tech then
                    local ok,names=pcall(policies,source)
                    if ok then state.policies=names end
                end
            end
            return state
        end
    end
    function handlers.inspect(player)
        for _,w in ipairs(auditWatch) do
            local ok,state=pcall(evidence,w,player)
            send({event="observation",id=w.id,state=ok and state or {},missing=not ok or not state})
        end
    end
    shadow=function(name,...)
        local ok=pcall(handlers[name],...)
        if not ok then print("CIVOBS|error|"..name) end
    end
end
