# CivBot · Lot 5 — Productions et fondations

**Mesures terminées. V1 en attente d’accord.** Sur les 128 cartes du lot 4, les règles manuelles appliquées aux seules productions hors capitale et aux sites de fondation gagnent **1,48 point** face aux préférences actuelles. La future V1 devra donc aussi battre ces règles. Aucun modèle n’a été entraîné ni remplacé.

## Quel poids ont les décisions secondaires ?

Sur les 10 788 décisions secondaires où le bot actuel avait réellement le choix, **3 165 concernent la V1** (29,3 %, soit 24,7 par partie). On compte 2 346 productions et 819 choix de site. Chaque famille apparaît sur les 128 cartes. Cette proportion mesure la fréquence des choix, pas leur part du score.

Le score est la somme sur 60 tours des récompenses `economy_v1`. Plus il est élevé, mieux c’est. Les écarts sont calculés carte par carte en soustrayant le score actuel à celui de la variante, avant arrondi.

| Décisions modifiées | Méthode | Score moyen | Écart | Intervalle à 95 % de l’écart |
|---|---|---:|---:|---:|
| Aucune | Préférences actuelles | 36,60 | 0,00 | Référence |
| Toutes les secondaires | Hasard uniforme | 33,02 | −3,58 | −4,33 à −2,80 |
| Toutes les secondaires | Règles seules | 45,06 | +8,46 | +7,60 à +9,33 |
| Toutes les secondaires | Priorités sans poids appris | 35,82 | −0,77 | −1,37 à −0,18 |
| Productions et sites | Hasard uniforme | 35,89 | −0,70 | −1,31 à −0,11 |
| **Productions et sites** | **Règles seules** | **38,07** | **+1,48** | **+0,84 à +2,12** |
| Productions et sites | Priorités sans poids appris | 36,58 | −0,02 | −0,33 à +0,30 |
| Productions seules | Règles seules | 37,39 | +0,80 | +0,27 à +1,33 |
| Sites seuls | Règles seules | 37,19 | +0,60 | −0,03 à +1,21 |

**Interprétation.** Sur le périmètre de la V1, retirer les poids appris tout en gardant les priorités et le tirage change peu la moyenne. L’intervalle inclut zéro. Le gain des règles est plus net pour les productions que pour les sites pris isolément. Les deux effets ne s’additionnent pas directement, car chaque choix peut modifier la suite de la partie. Le gain de 8,46 points concerne un périmètre plus large, hors V1.

### Comment les mesures ont été obtenues

- **1 152 parties, zéro mise à jour.** Neuf configurations sur les [128 départs du lot 4](resultats/lot4/cartes.csv), graines `20261231` à `20261358`, Bassin V2, profil économique 6. Même PPO V2 de capitale figé (`ppo_v2.zip`, 24 124 pas), mêmes graines de tirage initiales. Les actions de la capitale peuvent évoluer si l’état change. Les 128 scores actuels reproduisent exactement ceux du lot 4.
- **Méthodes.** Le [choix actuel](python/env/bassin.py) tire au sort selon le softmax des priorités du simulateur et des poids appris. Le témoin sans poids conserve uniquement le softmax des priorités. Le hasard donne la même probabilité à chaque option légale. Les [règles manuelles du lot 3](python/training/benchmark.py) choisissent directement selon une liste de production ou le meilleur indice de site.
- **Comparaison.** Seuls les choix indiqués dans chaque ligne ont été remplacés en mémoire. Un tirage est consommé par décision non forcée, même pour les règles. Les intervalles sont calculés par bootstrap apparié sur les cartes entières, 10 000 tirages, graine `20261231`, percentiles 2,5 et 97,5. Ils décrivent la variabilité entre cartes pour ce modèle figé.
- [Scores et nombres de décisions par carte](resultats/lot5_mesures.csv) · [Moyennes et intervalles complets](resultats/lot5_resume.csv). Dans les CSV, `cible` désigne les productions hors capitale et les sites de fondation.

## V1 proposée après accord · Python uniquement

Dans [Bassin V2](python/env/bassin_v2.py), deux décisions seraient concernées quand il existe au moins deux options légales.

- **Productions hors capitale** (`CITY_NEW`, `CITY_GROWN`). Utiliser le tour, la population, le type de projet, son coût restant et sa durée estimée.
- **Sites de fondation** (`SITE`). Classer les emplacements déjà proposés à un colon, y compris s’il vient de la capitale. Utiliser le tour, l’eau douce, la nourriture et la production voisines, la distance et le coût du trajet.

Le PPO de la capitale, les autres décisions, le barème et les règles de légalité resteraient figés. Aucun changement dans Civ VI, Lua ou FireTuner.

### Perte et référence d’apprentissage

Aujourd’hui, [`update_preferences`](python/training/strategy.py) ajuste un poids par groupe et libellé. Les priorités du simulateur tiennent déjà compte du contexte. La V1 ajouterait à chaque note actuelle une correction calculée par un réseau partagé de 16 neurones (`tanh`), avec une couche de sortie initialisée à zéro. La probabilité `π` serait le softmax de ces notes sur les options légales. Au départ, elle reproduirait la distribution actuelle.

Pour une partie `e` au tour `t`, avec la récompense `r` de [`economy_v1`](python/env/economic_score.py) et 16 parties par lot, la mise à jour suivrait REINFORCE.

1. Calculer le rendement futur `G(e,t) = Σ[k=t…60] 0,97^(k−t) × r(e,k)`.
2. Prendre comme référence `b(e,t)` la moyenne des rendements au même tour des 15 autres parties du lot. Cette référence remplace la moyenne historique par tour pendant cet essai. Elle ne sert jamais à choisir une action.
3. Calculer l’avantage `A(e,t) = tanh((G(e,t) − b(e,t)) / 4)`, traité comme une constante pour le gradient.
4. Minimiser `L = −(1/16) × Σ_e [Σ_d A(e,t_d) × log π(a_d | état_d) / max(1,N_e)]`. La somme intérieure couvre les `N_e` décisions ciblées non forcées de la partie. Une partie sans choix contribue zéro. Chaque partie a le même poids. Aucun bonus d’entropie.

### Budget et simulateur à 16 parties

Conserver [`DummyVecEnv` et les lots de 16](python/training/eco.py). Chaque partie garde son propre historique. Les 16 parties utilisent les mêmes poids jusqu’à la fin du lot. Le calcul des notes et la conservation des caractéristiques peuvent augmenter le temps et la mémoire. Les mesures ci-dessus ne permettent pas de chiffrer ce surcoût.

- Trois entraînements indépendants, de graines `731745`, `732745` et `733745`. Par graine, 256 parties de 60 tours, soit 15 360 tours et 16 lots de 16 parties.
- **Une mise à jour Adam par lot**, au taux de 0,001, avec norme du gradient plafonnée à 1. Un seul passage, sans réutilisation des parties. Chaque modèle reçoit **16 mises à jour**, soit **48 au total** pour les trois modèles. Aucun ajustement du PPO ni des poids existants. Évaluer le dernier état de chaque modèle, sans sélection intermédiaire.

### Critère d’adoption fixé avant entraînement

Réserver 128 nouveaux départs de `30000000` à `30000127`, distincts de l’entraînement et du diagnostic. Évaluer les trois modèles et les témoins sur les mêmes départs, à 60 tours, profil 6, sans mise à jour. Pour chaque carte, moyenner les trois écarts de score avant de rééchantillonner les cartes par paires (10 000 tirages, graine `30000000`). Vérifier aussi les résultats de chaque graine séparément.

Adopter la V1 seulement si **toutes** les conditions suivantes sont remplies.

- Gain moyen d’au moins **+1,00 point** face aux préférences actuelles et borne basse de l’intervalle à 95 % strictement positive.
- Borne basse à 95 % strictement positive face aux règles manuelles appliquées aux seules productions et fondations. Les autres choix restent identiques dans leur fonctionnement.
- Gain moyen positif face aux deux témoins pour au moins deux des trois graines, aucune action illégale et aucun mélange des historiques.
- Baisse du débit d’au plus **10 %** face à la version actuelle en évaluation sur la même machine, à 16 parties par lot. Comparer les médianes de trois passages après échauffement et relever le pic de mémoire.

Si une condition échoue, conserver le comportement actuel. Aucune variante ne sera activée sur la seule base du diagnostic.
