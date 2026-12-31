-- Un tirage local par choix, indépendant du générateur de nombres du jeu.
-- Les préférences sont fournies par le modèle, jamais enregistrées dans la carte.
local strategy
local function choose(group, options)
    if #options<2 then return options[1] end
    local weights=strategy.weights
    local total,peak=0,-math.huge
    for _,o in ipairs(options) do
        o.key=group.."_"..o.label
        o.logit=(weights[o.key] or 0)+(o.prior or 0)
        peak=math.max(peak,o.logit)
    end
    for _,o in ipairs(options) do
        o.mass=math.exp(o.logit-peak)
        total=total+o.mass
    end
    strategy.seed=(strategy.seed*48271)%2147483647
    local threshold=strategy.seed/2147483647*total
    local selected,parts=nil,{}
    for i,o in ipairs(options) do
        threshold=threshold-o.mass
        if not selected and threshold<=0 then selected=i end
        parts[i]=o.label.."="..string.format("%.9f",o.mass/total)
    end
    selected=selected or #options
    print("CIVACT|IA "..group.." "..selected.." "..table.concat(parts,","))
    return options[selected]
end
