# CivBot · Lot 5 — Productions et fondations

**Diagnostic initial sur 128 cartes.** Sur les productions hors capitale et les sites de fondation, choisir systématiquement l’option la mieux notée par le bot actuel rapporte **+1,19 point** sans entraînement. Les règles manuelles gagnent **+1,48 point** face au même tirage de référence. L’écart direct entre règles et argmax reste incertain. La V1 devra donc se mesurer aux deux.

Le diagnostic a précédé l’entraînement et n’a utilisé aucune carte de réglage ou de test final. Le [bilan de la V1](resultats/lot5_v1/BILAN.md) présente séparément les résultats par graine et la décision d’adoption.

**Après le test du lot 5**, la V1 est restée désactivée. Une décision distincte a activé les règles manuelles pour les productions hors capitale et les sites de fondation dans Bassin V2. Dans le protocole historique ci-dessous, « actuel » désigne toujours le tirage initial. Le [plan suivant](PLAN_TECHNOLOGIES_DOGMES_CARTES.md) prend les deux règles actives comme nouvelle référence.

## Que change le passage à l’argmax ?

La [note actuelle](python/env/bassin.py) additionne la priorité donnée par le simulateur et le poids appris pour le couple groupe et libellé. Le bot actuel tire une option selon le softmax de ces notes. **L’argmax** prend la note maximale parmi les options légales, en retenant la première en cas d’égalité. Les poids sont identiques dans les deux cas.

Les écarts ci-dessous sont mesurés face au tirage actuel, dont le score moyen est **36,60**. Seules les familles indiquées changent. La capitale conserve le même PPO échantillonné dans toutes les variantes.

| Périmètre modifié | Méthode | Score moyen | Écart | Intervalle à 95 % de l’écart |
|---|---|---:|---:|---:|
| Productions et sites | Hasard uniforme | 35,89 | −0,70 | −1,31 à −0,11 |
| Productions et sites | Tirage sans poids appris | 36,58 | −0,02 | −0,33 à +0,30 |
| Productions et sites | **Argmax actuel** | **37,78** | **+1,19** | **+0,46 à +1,92** |
| Productions et sites | Règles seules | 38,07 | +1,48 | +0,84 à +2,12 |
| Toutes les secondaires | Hasard uniforme | 33,02 | −3,58 | −4,33 à −2,80 |
| Toutes les secondaires | Tirage sans poids appris | 35,82 | −0,77 | −1,37 à −0,18 |
| Toutes les secondaires | **Argmax actuel** | **38,85** | **+2,25** | **+1,24 à +3,22** |
| Toutes les secondaires | Règles seules | 45,06 | +8,46 | +7,60 à +9,33 |

Le tirage sans poids appris conserve le softmax des seules priorités. Le hasard uniforme donne la même probabilité à chaque option légale.

**Règles moins argmax, carte par carte.** Sur le périmètre V1, l’écart vaut **+0,29 point** (intervalle à 95 % de −0,28 à +0,85). Ces cartes ne permettent donc pas de départager les deux méthodes. Sur les huit familles réunies, les règles gagnent **+6,21 points** (de +5,48 à +6,95).

## Que rapportent les règles famille par famille ?

Pour chaque ligne, une seule famille suit les [règles manuelles du lot 3](python/training/benchmark.py). Les sept autres gardent le tirage actuel. Les nombres de choix sont comptés dans les parties de référence, en excluant les décisions forcées. Les huit familles apparaissent chacune sur les 128 cartes.

| Famille et groupe | Choix | Score moyen | Écart face au tirage actuel | Intervalle à 95 % |
|---|---:|---:|---:|---:|
| Productions hors capitale · `CITY_NEW`, `CITY_GROWN` | 2 346 | 37,39 | +0,80 | +0,27 à +1,33 |
| Sites de fondation · `SITE` | 819 | 37,19 | +0,60 | −0,03 à +1,21 |
| Technologies · `TECH` | 1 717 | 38,10 | +1,50 | +0,70 à +2,31 |
| Dogmes · `CIVIC` | 1 123 | 37,93 | +1,33 | +0,63 à +2,04 |
| Cartes économiques · `SLOT_ECONOMIC_*` | 1 595 | 37,79 | +1,19 | +0,52 à +1,87 |
| Aménagements · `IMPROVE` | 2 021 | 36,99 | +0,39 | +0,005 à +0,795 |
| Achats ou épargne · `INVEST` | 767 | 36,69 | +0,10 | −0,13 à +0,34 |
| Routes commerciales · `TRADE` | 400 | 36,62 | +0,02 | −0,31 à +0,35 |

Les technologies, les dogmes et les cartes économiques donnent les trois plus grands gains moyens isolés. Ils restent hors V1. La V1 couvre **3 165 des 10 788 choix** (29,3 %, soit 24,7 par partie). Les effets isolés ne s’additionnent pas directement, car chaque choix peut changer les décisions disponibles par la suite.

### Protocole et données

- **128 cartes de diagnostic**, issues du [lot 4](resultats/lot4/cartes.csv). Bassin V2, profil économique 6, 60 tours. Le score est la somme non actualisée des récompenses `economy_v1`. Une valeur plus élevée est meilleure.
- **Même PPO V2 figé** (`ppo_v2.zip`, 24 124 pas). Dans [`episode`](python/training/benchmark.py), la capitale garde `deterministic=False` avec la même graine initiale par carte. Les actions peuvent changer si l’état évolue. Un tirage secondaire est consommé par décision non forcée, même pour les méthodes déterministes.
- **Comparaisons appariées.** Pour chaque carte, soustraire le score du témoin à celui de la variante avant arrondi. Intervalles à 95 % par bootstrap de cartes entières, 10 000 tirages, graine `20261231`, percentiles 2,5 et 97,5. Les intervalles par famille sont exploratoires, sans correction pour comparaisons multiples.
- **Deux séries, zéro mise à jour.** La première a simulé 1 152 parties (9 configurations). La seconde en a simulé 1 408 (11 configurations), dont trois contrôles rejoués. Les scores du tirage actuel, des règles de production seules et des règles de site seules concordent exactement sur les 128 cartes avec la première série. Les deux colonnes de règles combinées viennent de la première série.

| Série | Données par carte | Statistiques |
|---|---|---|
| Première comparaison | [Scores et nombres de choix](resultats/lot5_mesures.csv) | [Moyennes et intervalles](resultats/lot5_resume.csv) |
| Argmax et règles par famille | [Scores et fréquences par famille](resultats/lot5_diagnostic.csv) | [Moyennes et intervalles](resultats/lot5_diagnostic_resume.csv) |

Dans les CSV, `cible` désigne les productions hors capitale et les sites, `tout` les huit familles et `n_…` le nombre de choix non forcés avec le tirage actuel.

## Protocole approuvé pour la V1 · Python uniquement

Dans [Bassin V2](python/env/bassin_v2.py), la [V1](python/training/secondary.py) intervient dans deux familles quand il existe au moins deux options légales.

- **Productions hors capitale** (`CITY_NEW`, `CITY_GROWN`). Utiliser le tour, la population, le type de projet, son coût restant et sa durée estimée.
- **Sites de fondation** (`SITE`). Classer les emplacements déjà proposés à un colon, y compris s’il vient de la capitale. Utiliser le tour, l’eau douce, la nourriture et la production voisines, la distance et le coût du trajet.

Le PPO de la capitale, les autres décisions, le barème et les règles de légalité restent figés. Aucun changement dans Civ VI, Lua ou FireTuner.

### Perte et référence d’apprentissage

Aujourd’hui, [`update_preferences`](python/training/strategy.py) ajuste un poids par groupe et libellé. Les priorités du simulateur tiennent déjà compte du contexte. La V1 ajoute à chaque note actuelle une correction calculée par un réseau partagé de 16 neurones (`tanh`), avec une couche de sortie initialisée à zéro. La probabilité `π` est le softmax de ces notes sur les options légales. Au départ, elle reproduit la distribution actuelle.

Pour une partie `e` au tour `t`, avec la récompense `r` de [`economy_v1`](python/env/economic_score.py) et 16 parties par lot, la mise à jour suit REINFORCE.

1. Calculer le rendement futur `G(e,t) = Σ[k=t…60] 0,97^(k−t) × r(e,k)`.
2. Prendre comme référence `b(e,t)` la moyenne des rendements au même tour des 15 autres parties du lot. Cette référence remplace la moyenne historique par tour pendant cet essai. Elle ne sert jamais à choisir une action.
3. Calculer l’avantage `A(e,t) = tanh((G(e,t) − b(e,t)) / 4)`, traité comme une constante pour le gradient.
4. Minimiser `L = −(1/16) × Σ_e [Σ_d A(e,t_d) × log π(a_d | état_d) / max(1,N_e)]`. La somme intérieure couvre les `N_e` décisions ciblées non forcées de la partie. Une partie sans choix contribue zéro. Chaque partie a le même poids. Aucun bonus d’entropie.

### Cartes et budget prévus

| Usage | Graines de départ incluses | Parties par modèle | Statut |
|---|---|---:|---|
| Diagnostic | `20261231` à `20261358` | 128 par variante | Mesuré sur les cartes du lot 4 |
| Entraînement | Trois plages détaillées ci-dessous | 2 048 | Apprentissage de la correction |
| Réglage | `29000000` à `29000127` | 128 par réglage | Réservé au choix du réglage |
| Test final | `30000000` à `30000127` | 128 | Réservé à la décision d’adoption |

Les trois graines d’apprentissage `731745`, `732745` et `733745` pilotent l’initialisation et les tirages des modèles. Pour les cartes d’entraînement, utiliser respectivement 2 048 graines consécutives à partir de `21000000`, `22000000` et `23000000`. Journaliser la graine de départ et la graine du monde. Vérifier l’absence de recoupement entre ensembles et l’identité des mondes entre variantes sur une même carte.

**Par graine**, 2 048 parties de 60 tours représentent 122 880 tours et 128 lots de 16. Effectuer une mise à jour Adam à la fin de chaque lot, au taux de 0,001, avec norme du gradient plafonnée à 1. Un seul passage sur chaque lot. **Au total, 6 144 parties d’entraînement et 384 mises à jour**, soit 128 par modèle. Le PPO et les poids existants restent figés.

Conserver [les 16 environnements de `DummyVecEnv`](python/training/train_secondary.py), chacun avec son historique. Les 16 parties utilisent les mêmes poids jusqu’à la fin du lot.

### Courbe d’apprentissage par lot

Pour chaque graine, relever avant la mise à jour le score moyen des 16 parties et la norme quadratique moyenne `√(Σᵢ δᵢ² / M)`. Les `δᵢ` sont les corrections brutes du réseau sur les `M` options légales des décisions ciblées non forcées du lot. La normalisation permet de comparer des lots de tailles différentes en nombre d’options.

La [courbe](resultats/lot5_v1/courbes.png) affiche aussi la moyenne mobile du score sur huit lots. Elle ne sert ni à interrompre l’apprentissage ni à choisir un modèle ou un réglage. Seuls les trois états après la 128ᵉ mise à jour sont enregistrés.

### Mode de choix et réglage

Pendant l’entraînement, tirer chaque action ciblée selon `π`. Pour le réglage et le test, utiliser le dernier état de chaque modèle après 128 mises à jour, sans apprentissage supplémentaire. Sur les productions et les sites, comparer quatre méthodes.

| Méthode | Choix en évaluation |
|---|---|
| Préférences actuelles | Tirage selon le softmax de la note actuelle |
| Argmax actuel | Maximum de la note actuelle |
| Règles seules | Choix direct de `manual_choice` |
| V1 | Maximum de `note actuelle + λ × correction du réseau` |

En cas d’égalité, retenir la première option légale dans l’ordre du simulateur. Dans les quatre méthodes, le PPO de la capitale reste en mode échantillonné et les six autres familles gardent le tirage actuel. Comparer les scores avec le même protocole par carte que le diagnostic. Les variantes modifiant **toutes** les décisions secondaires ne servent qu’au diagnostic.

**Réglage proposé.** Comparer uniquement `λ = 0,5`, `1` et `2` sur les 128 cartes de réglage, soit 1 152 parties pour trois modèles et trois valeurs. Retenir une valeur commune maximisant la moyenne des scores sur les cartes et les trois graines. En cas d’égalité, préférer 1, puis 0,5, puis 2. Figer cette valeur et les trois modèles avant d’ouvrir le test final. Ne sélectionner aucune graine sur ses résultats de test.

### Critère d’adoption fixé avant entraînement

Sur les 128 cartes de test, évaluer une fois les trois modèles et les trois témoins, soit 768 parties de 60 tours au profil 6. Pour chaque témoin et chaque carte, moyenner les trois écarts V1 moins témoin. Calculer l’intervalle à 95 % par bootstrap de ces 128 moyennes appariées (10 000 tirages, graine `30000000`). Publier aussi les écarts par graine.

Adopter la V1 seulement si **toutes** les conditions suivantes sont remplies.

- Gain moyen d’au moins **+1,00 point** face aux préférences actuelles échantillonnées, avec une borne basse à 95 % strictement positive.
- Borne basse à 95 % strictement positive face à chacun des deux témoins déterministes du périmètre V1, l’argmax actuel et les règles seules.
- Au moins deux des trois graines battent chacune les trois témoins en moyenne. Aucune action illégale et aucun mélange des historiques.
- Baisse du débit d’au plus **10 %** face à la version actuelle en évaluation sur la même machine, à 16 parties par lot. Mesurer sur les cartes de réglage, comparer les médianes de trois passages après échauffement et relever le pic de mémoire.

Si une condition échoue, conserver le comportement actuel. Aucun réglage supplémentaire sur les cartes du test final.
