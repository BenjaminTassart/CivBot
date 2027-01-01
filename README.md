# CivBot – session de 60 tours

## Comparer les recommandations dans Civ VI

Le choix **O** de **Lancer_CivBot.cmd** fait jouer le bot actuel deux fois 60 tours sur une même sauvegarde solo de diagnostic. Les recommandations ne pilotent aucun ordre. Le modèle reste figé. Prévoir **15 à 25 minutes** et un rechargement manuel entre les passages. Voir le [mode opératoire et les fichiers à renvoyer](PLAN_PORTAGE_CIV_VI.md#mode-opératoire-du-diagnostic).

## Bassin V2 et campagne hybride

### Comparer trois stratégies hors jeu

Depuis `python`, lancer la comparaison avec une archive PPO de l’empire. La commande lit le modèle sur CPU, sans entraînement ni connexion au jeu.

    python -m training.benchmark --model checkpoints/bassin_v2/champion.zip --seed 20261231 --games 128 --turns 60 --csv comparaison.csv

Chaque graine à partir de `--seed` produit un départ de Bassin V2 sur Continents, profil économique 6 sans calibrage local. Chaque stratégie repart de la même graine dans un environnement neuf. Le programme vérifie la graine du monde et additionne les récompenses `economy_v1` sur toute la partie.

- **Hasard légal** tire uniformément parmi les actions autorisées et parmi les options proposées hors capitale.
- **Règles** privilégie les colons jusqu’au tour 38 tant que l’empire a moins de six villes, puis le commerce, la croissance et la science. La stratégie suit des priorités de recherche et de politique. Pour les sites, routes, achats et aménagements, elle choisit l’option la mieux notée par le simulateur.
- **PPO** tire les productions selon la politique masquée du modèle figé et utilise ses préférences apprises pour les décisions secondaires. Les tirages sont initialisés par la graine de partie.

Le fichier `comparaison.csv` donne les deux graines, les trois scores et leurs écarts par carte. Importer `graine_monde` comme texte dans un tableur pour préserver ses chiffres. Le fichier `comparaison_resume.csv` donne les moyennes, les intervalles à 95 % et l’empreinte SHA-256 du modèle. Chaque intervalle utilise les percentiles 2,5 et 97,5 de 10 000 rééchantillonnages avec remise de cartes entières. Les écarts sont calculés avant le rééchantillonnage. Pour relancer, conserver le modèle et les paramètres et choisir un nouveau nom de CSV.

Sur les [128 cartes mesurées](resultats/lot3_bassin_v2.csv), les règles obtiennent **47,198** points en moyenne, PPO **36,086** et le hasard **31,554**. PPO dépasse le hasard sur 104 cartes. Les règles dépassent PPO sur les 128. Ces résultats portent sur les stratégies complètes dans ce simulateur. Le [résumé des mesures](resultats/lot3_bassin_v2_resume.csv) identifie le champion local testé. Si le champion a changé, sa copie de référence pour cette mesure est `checkpoints/bassin_v2/continents/suivi_20261231_170923/champion.zip` sur la machine de test. Les modèles de l’empire ne sont pas inclus dans le dépôt.

### Observations de la capitale et comparaison à budget égal

Le format `v2` passe de 39 à 54 valeurs pour l’empire et de 21 à 36 pour la capitale seule. Les actions gardent leurs indices. Le temps écoulé et le temps restant sont des fractions de la durée demandée, à partir de la première décision, même si la fondation a lieu au tour 2. Dix indicateurs signalent les bâtiments du catalogue déjà construits. Les quatre dernières données ajoutées décrivent les cases adjacentes, avec leur nombre et les totaux de nourriture, de production et d’or. Bassin V2 et FireTuner passent par le [même encodeur](python/env/observations.py). Les deux simulateurs abstraits sans grille indiquent zéro case.

Les échelles proviennent de 1 920 décisions du champion sur 32 parties de 60 tours, graines 5000 à 5031, hors des cartes de test. L’ancien plafond était atteint ou dépassé 530 fois pour la nourriture, 385 pour la production et 283 pour le surplus. Les 95ᵉ percentiles correspondants étaient 21, 19 et 7. La transformation `x / hypot(échelle, x)` maintient le signe et distingue les fortes valeurs sans les ramener toutes au même plafond.

Les archives portent le champ `observation_version`. Les évaluations figées conservent le format d’origine. Une archive sans version est reconnue en `v1` uniquement si son catalogue et ses dimensions correspondent. Les formats inconnus ou incohérents sont refusés. En entraînement, la reprise d’une archive `v1` transfère les poids vers un nouveau réseau `v2`, décale les colonnes du masque et de l’empire, initialise les 15 nouvelles entrées à poids nul et réinitialise l’optimiseur. Le changement de normalisation peut modifier les décisions dès la reprise.

Pour reproduire l’expérience depuis `python`, utiliser le champion du lot 3 et un dossier de sortie neuf.

    python -m training.compare_observations --model checkpoints/bassin_v2/continents/suivi_20261231_170923/champion.zip --output checkpoints/lot4_repetition --games 256 --test-games 128

Chaque modèle repart des mêmes poids et préférences, avec un optimiseur neuf. Il reçoit 16 lots de 16 parties sur les mêmes cartes de 60 tours, soit 15 360 pas supplémentaires par modèle, graine d’entraînement 731745. Les deux réseaux finaux sont évalués sans sélection intermédiaire sur les 128 cartes du lot 3. Les témoins hasard et règles sont communs aux deux versions. Les fichiers `ppo_v1.zip` et `ppo_v2.zip` restent dans le dossier d’expérience, à l’écart des champions.

À budget égal, PPO passe de **35,706** en `v1` à **36,596** en `v2`. Le gain apparié atteint **+0,890** point, avec un intervalle à 95 % de +0,106 à +1,661. La version enrichie gagne sur 75 cartes, perd sur 52 et fait jeu égal sur une. Les règles restent devant avec 47,198 points. Le score de 36,086 du lot 3 est celui du champion avant les deux entraînements supplémentaires. L’intervalle décrit la variabilité sur les cartes pour cette paire de modèles. Une seule graine d’entraînement a été utilisée.

Consulter le [résumé statistique](resultats/lot4/resume.csv), les [scores par carte](resultats/lot4/cartes.csv) et les parties d’entraînement [v1](resultats/lot4/entrainement_v1.csv) et [v2](resultats/lot4/entrainement_v2.csv). En jeu, contrôler dans le JSONL du mode 6 que `remaining_turns` descend de 60 à 0, que `cities[0].buildings` reflète les constructions et que `cities[0].neighbors` correspond à la première couronne.

### Lot 5 · Productions et fondations dans le simulateur Python

**Décision prise après le test du lot 5.** Dans les simulations courantes de Bassin V2, y compris les lots de 16 parties, les [règles manuelles](python/env/manual.py) choisissent désormais les productions hors capitale et les sites de fondation. La [V1](PLAN_LOT_5.md) reste désactivée par défaut. Ce changement est distinct de la décision d’adoption du réseau. Les cartes du test ont déjà servi à examiner les résultats et ne constituent plus une validation indépendante de ce choix.

- Les villes secondaires privilégient un colon légal jusqu’au tour 38 inclus si l’empire compte moins de six villes. Elles suivent ensuite la liste de priorités du témoin du lot 5, en commençant par le négociant, le grenier et le bâtisseur.
- Chaque colon, même produit dans la capitale, vise le site légal le mieux noté par le simulateur. En cas d’égalité, le premier site proposé est retenu.
- Les choix imposés par ces règles ne servent pas à mettre à jour les préférences apprises. La production de la capitale reste pilotée par le PPO. Le simulateur abstrait du mode 8 et les commandes envoyées à Civ VI restent inchangés.

Les comparaisons historiques des lots 3 à 5 conservent leurs témoins d’origine. Dans ces résultats, `actuel` désigne le tirage antérieur au changement.

Depuis `python`, avec le PPO local `checkpoints/lot4_observations/ppo_v2.zip` du lot 4, les commandes suivantes exécutent l’expérience dans un dossier neuf à côté de `resultats/lot5_diagnostic.csv`.

    python -m training.train_secondary ../resultats/lot5_repetition
    python -m training.plot_secondary ../resultats/lot5_repetition
    python -m training.evaluate_secondary reglage ../resultats/lot5_repetition
    python -m training.speed_secondary ../resultats/lot5_repetition
    python -m training.evaluate_secondary test ../resultats/lot5_repetition

Chaque graine produit un seul état final après 128 lots de 16 parties. La courbe sert au suivi. Le réglage fixe un coefficient commun aux trois réseaux. Le fichier `fige.json` conserve ce coefficient et les empreintes des modèles et du CSV de réglage. Le test vérifie ces empreintes avant la première partie et refuse d’écraser un test déjà entamé. Pour consulter les résultats existants, lire [le bilan du lot 5](resultats/lot5_v1/BILAN.md).

### Comparaison hors jeu des technologies, dogmes et cartes économiques

**Réglage actuel de Bassin V2.** Les simulations courantes, y compris les lots de 16 parties, utilisent aussi les [priorités manuelles](python/env/manual.py) pour les technologies, les dogmes et les cartes économiques. Ce choix, pris après le test, accepte une baisse de débit mesurée de **18,01 %** pour un plafond initial de **10 %**. Les achats, les aménagements et les routes commerciales conservent leurs tirages. La V1 et l’argmax restent désactivés.

Les recherches en cours se poursuivent. La prochaine technologie ou le prochain dogme suit la première priorité légale. Pour une carte économique, un colon en chantier donne la priorité à Colonisation, sinon un bâtisseur donne la priorité à Ilkum. Planification urbaine vient ensuite. Si aucune priorité ne convient, le premier choix légal est retenu. Ces décisions n’alimentent pas le gradient des préférences.

Le [protocole approuvé](PLAN_TECHNOLOGIES_DOGMES_CARTES.md) et ses témoins restent historiques. Le commit `9ddd861` contient le code correspondant aux empreintes du test. Le [plan de portage vers Civ VI](PLAN_PORTAGE_CIV_VI.md) couvre les cinq familles et les journaux de comparaison. Aucune modification du jeu n’est incluse.

Le programme `training.institution_measurements` sépare le diagnostic, la sélection, le gel après chronométrage et le test unique. Le [protocole figé](resultats/institutions/fige.json) identifie les données et le code vérifiés avant le test. Consulter le [bilan](resultats/institutions/BILAN.md) pour les résultats, sans relancer les simulations.

Dans les fichiers, `T` désigne les technologies, `D` les dogmes et `C` les cartes économiques. Chaque dossier contient les scores appariés, les rendements finaux, les statistiques et les taux de repli. Dans `decisions.jsonl.gz`, chaque ligne décrit une partie. Le motif `repli` indique l’absence de priorité disponible. Un tour d’effet nul au sens JSON (`null`) signale une recherche encore en cours à la fin de la partie.

### Continents · mode M

Le mode **M** de `Lancer_CivBot.cmd` lance 256 simulations de 60 tours sans démarrer le jeu. Pour reproduire le premier lot avec les mêmes rapports et le même modèle, utiliser depuis `python` la commande suivante.

    python -m training.continents --seed 731745 --games 256 --batch 16

Chaque lancement de M reprend le dernier `continents/candidat.zip` validé en simulation. En son absence, il utilise le modèle de départ du mode hybride. Si un nouveau modèle progresse sur les cartes de sélection et obtient un gain positif mais incertain sur les cartes de test, `progression.json` permet de poursuivre cette piste au lot suivant. La référence à battre reste le dernier modèle validé. Un gain supérieur à la marge à 95 % est nécessaire pour le remplacer. Une piste qui régresse est abandonnée. Ces décisions interviennent en fin de lot.

Pour suivre les progrès, lire `delta` et `margin95` dans `bilan.json`. Les cartes changent entre les lots, donc les scores bruts de deux lots ne sont pas directement comparables. `reference.zip` conserve le modèle à battre et `initial.zip` le point de départ si celui-ci est différent. Les compteurs `tours_depart` et `tours_selection` incluent les tours hérités du modèle précédent. Seuls les tours jusqu’à la meilleure étape sélectionnée sont repris.

Le [générateur](python/env/continents.py) crée des mondes cylindriques de 84 × 54 hexagones. Des champs interpolés à plusieurs échelles dessinent les terres, les chaînes de montagnes et le climat. La latitude, l’humidité et la température modulent les biomes. Le drainage suit des chemins vers les étendues d’eau. Les ressources respectent les associations terrain ou végétation du cache local. Le générateur choisit huit départs majeurs et douze cités-États en tenant compte des rendements et de l’espacement.

Les autres civilisations occupent leurs sites et limitent l’expansion sans jouer de tours. Les rivières sont représentées par des cases, les unités se déplacent par voie terrestre et le simulateur ne lit pas les cartes du jeu. Les graines sont propres à Bassin. Les paramètres `sea`, `temperature`, `rainfall` et `age` se règlent avec `BasinV2Env(profile={"economy":5,"climate":{"sea":0.62,"rainfall":0.4}})`.

Les résultats sont dans `python/checkpoints/bassin_v2/continents`. Chaque lot contient une carte interactive `atlas.html` issue du premier essai de test, les graines de monde et les types de départ dans `parties.csv`, les 128 comparaisons dans `comparaison.csv` et le bilan de contrôle dans `controle.json`. Pour retrouver un monde d’entraînement, utiliser `Continents(int(graine_monde), fertile=depart=="fertile")`. Les 64 cartes de sélection sont distinctes des 128 cartes de test.

M entraîne sur la nouvelle géographie même si le contrôle la refuse. Dans ce cas les paramètres expérimentaux restent isolés. V et H évaluent la version 6 et conservent le profil précédent en cas de régression. Le champion réel reste soumis à la comparaison dans Civ VI.

### Économie de l’empire

Le profil 6 de M suit le trésor, les achats, les routes et les activités de chaque ville. Le bot peut épargner, acheter un bâtiment, un bâtisseur ou un négociant. Il conserve 100 pièces d’or après un achat. Le coût simulé en or est une estimation à partir du coût de production. Dans Civ VI, le mode H interroge le jeu pour connaître le prix et la disponibilité. Il peut aussi acheter des cases.

Les routes terrestres intérieures utilisent les quartiers de la destination. Les cités-États simulées ont seulement un centre-ville pour le calcul des rendements étrangers. Les négociants sont réaffectés à l’expiration de leur route. La durée reste simplifiée. Les bâtisseurs tiennent compte des technologies, des rendements, du logement et des ressources de luxe. Chaque type de luxe exploité est réparti en priorité entre les villes en déficit. Un doublon n’ajoute pas de bonus.

Tous les modes d’apprentissage utilisent le [barème `economy_v1`](python/env/economic_score.py). Son indice additionne la production et la science de l’empire, 0,8 fois la culture, 0,45 fois le revenu net, 1,5 fois la population de la capitale et 0,35 fois son surplus de nourriture plafonné à 6. La petite simulation utilise les rendements de sa seule ville. Chaque tour rapporte 12 % de la variation de l’indice et 0,6 % de son niveau final. Chaque unité de déficit coûte 0,04 point pour l’or et 0,12 point pour la nourriture.

Les nouvelles archives de modèle et les rapports JSONL indiquent le barème dans `objective`. Les CSV de scores et `bilan.json` utilisent `objectif`. Les anciens modèles restent chargeables. Si le barème est absent ou différent, les préférences sont conservées et les références de rendement par tour sont réinitialisées. Pour reprendre une comparaison hybride interrompue, le bot peut recalculer les scores des essais antérieurs à partir de leurs rapports JSONL complets.

Dans le dossier daté du mode M, ouvrir `atlas.html` et déplacer le curseur pour suivre l’économie au fil des tours. Le fichier `economie.csv` compare le modèle initial et le modèle sélectionné sur les mêmes cartes de test. Les colonnes cumulées additionnent les rendements observés sur 60 tours. Le fichier `bilan.json` contient les moyennes et la marge de validation.

### Règles du préréglage BOT

Le profil économique 3 cible *Gathering Storm* en vitesse **En ligne**. Depuis le dossier `python`, la commande `python -m training.check_rules` compare les paramètres de référence au fichier local `DebugGameplay.sqlite`. Le cache reflète le dernier jeu chargé. Pour vérifier une autre configuration, charger d’abord la partie correspondante. La commande accepte aussi `--db chemin` et lit la base en mémoire sans modifier le jeu.

Les paramètres numériques de [online_rules.py](python/env/online_rules.py) proviennent des tables `GameSpeeds`, `GlobalParameters`, `Units`, `Buildings`, `Technologies`, `Civics` et `ModifierArguments`. Le facteur de vitesse vaut 50 %. Bassin arrondit les coûts à l’entier inférieur. Les colons et bâtisseurs utilisent un compteur de productions terminées dans tout l’empire. Les coefficients appris ne changent plus les prix connus.

La [Civilopedia sur la croissance](https://civilopedia.app/civilization/6/gathering-storm/en-US/concepts/cities-12/) décrit les pénalités de logement. Le [calcul du seuil alimentaire](https://forums.civfanatics.com/threads/population-growth-formula.694910/) reprend les trois constantes de la base locale. La [capacité en quartiers](https://civilopedia.app/civilization/6/gathering-storm/en-US/concepts/cities-10/) augmente aux populations 1, 4, 7 et suivantes. [Ilkum](https://civilopedia.app/civilization/6/gathering-storm/en-US/governments/policy-ilkum/) accélère les bâtisseurs. Servage ajoute deux charges.

### Terrain, quartiers et bâtiments

Le profil économique 4 utilise [les paramètres extraits](python/env/map_data.json) du cache Gameplay de Gathering Storm. Depuis `python`, lancer `python -m training.map_data` pour comparer les données installées au fichier du projet. Pour examiner un autre cache, utiliser `python -m training.map_data --db chemin --export comparaison.json`. Le jeu reste fermé. Un changement du cache ne remplace jamais automatiquement les paramètres du simulateur.

Le calcul additionne les rendements du terrain, de la végétation, de la ressource et de l’aménagement, puis applique les interactions des bâtiments de la ville qui travaille la case. Les citoyens ne peuvent pas se partager une case. Le modèle suppose des villes antiques de Trajan à pleine loyauté, avec un monument à la fondation. Il tient compte des prérequis, de l’entretien, du bonus du moulin pour le blé, le riz et le maïs et de la capacité commerciale commune du marché et du phare.

Les cinq quartiers simulés ont un coût initial de 54 en vitesse standard et une remise possible de 40 % dans le cache. Le calcul du prix à la pose utilise la [formule de progression mesurée par la communauté](https://sullla.com/Civ6/rbmod.html) et une [approximation de la remise par type de quartier](https://note.com/nasu_g/n/nad803ed82b75?hl=en). Le nombre de technologies et de dogmes vient de la base locale. L’arbre simplifié, les arrondis et la date de réévaluation de la remise peuvent produire des écarts. Les quartiers présents et les constructions en cours entrent dans le calcul. Un prix déjà fixé reste stable.

La géographie et les ressources sont générées et ne reproduisent pas la carte réelle. Le modèle utilise les lacs pour représenter l’eau navigable. La diplomatie, les achats, les interactions de spécialistes et les déclencheurs des recherches restent incomplets. Les coefficients appris ajustent les rendements agrégés de chaque ville. Les versions précédentes restent rejouables. Les modes V et H évaluent la version 6 sur 108 graines appariées par type de départ et conservent le profil précédent si l’erreur augmente sur les cartes de contrôle ou d’ajustement. Le nombre de sauvegardes réelles de contrôle figure dans `control_maps`, la proposition écartée dans `rejected_profile`.

### Lancement et validation

Dans **Lancer_CivBot.cmd**, **V** lance le recalibrage et 256 parties hors jeu par lots de 16. **H** répète des cycles hybrides jusqu’à Ctrl+C. Pour H, utiliser Steam connecté, FireTuner activé, la configuration solo BOT sans barbares, et partir du jeu fermé ou du menu principal. Arrêter toute autre boucle CivBot auparavant. Le programme sauvegarde le départ du tour 1 une fois et le recharge entre les essais. L’arrêt peut laisser la partie en cours à l’écran. Revenir au menu avant une nouvelle campagne.

Chaque cycle hybride comprend les étapes suivantes.

1. Lire jusqu’à 60 rapports BOT complets et regrouper les essais par sauvegarde du tour 1. Dès deux départs distincts, le programme réserve pour le contrôle le quart des départs les plus anciens, avec un minimum de un. Chaque carte pèse autant, quel que soit le nombre de répétitions. Sur trois périodes de 20 tours, il compare le nombre de villes, la production, la science, la culture et le revenu par ville, ainsi que le surplus alimentaire positif et la population de la capitale.
2. Ajuster les rendements et les coûts par type de départ. Le profil fertile correspond à un surplus initial de nourriture d’au moins 3. Si les deux profils existent, les simulations tirent chacun avec une probabilité de 50 %. Le contrôle utilise le profil correspondant au premier tour réel. Les rendements évoluent progressivement et les premières villes ont un seuil de croissance réduit avec la version 2 de l’économie. Les coûts restent des estimations sensibles aux achats, aux coupes et aux bonus. Le réglage précédent est conservé si l’erreur moyenne augmente sur les cartes de contrôle ou sur les cartes d’ajustement avec une nouvelle série de graines. L’entraînement utilise ensuite 64 cartes de sélection et 128 cartes de test distinctes.
3. Jouer une partie réelle d’apprentissage de 60 tours. La première campagne peut partir du candidat déjà validé par V. Aux cycles suivants, la simulation repart du champion hybride. Si le nouveau modèle ne franchit pas le seuil du test simulé, l’apprentissage réel reprend la version antérieure.
4. Comparer les modèles figés en trois paires de parties réelles, avec la même carte et la même graine IA au sein de chaque paire. L’ordre de passage alterne. Le candidat doit gagner au moins deux paires et obtenir une meilleure moyenne. Ce filtre reste indicatif sur une seule carte.
5. Archiver le gagnant, recalibrer avec les nouveaux rapports et recommencer. Une interruption avant la décision conserve le champion précédent. Les choix 6 et 7 gardent leurs propres archives.

Un cycle par défaut représente **sept parties réelles**, soit environ une heure si une partie prend huit minutes. Pour limiter le nombre de cycles, exécuter depuis le dossier python

    python -m training.hybrid --cycles 1 --games 256 --batch 16 --pairs 3
    python -m training.hybrid --offline --games 256 --batch 16 --seed 384

Les résultats sont dans **python/checkpoints/bassin_v2**. Le fichier **calibrage.json** décrit les mesures, les échantillons et les écarts. **candidat.zip** est la version validée en simulation et **champion.zip** la référence retenue après comparaison dans le jeu. Les sous-dossiers datés contiennent le bilan, les CSV, une trace de carte et, en mode hybride, les fichiers **apprentissage.json**, **essais.json**, **decision.json** et **calibrage_apres.json**. Les observations réelles détaillées restent dans **python/logs/parties**.

### Ce que représente la V2

La carte procédurale comporte 469 hexagones. Le terrain modifie le coût des trajets et les routes accélèrent les déplacements. Chaque citoyen travaille au plus une case. Les logements freinent la croissance, les activités influencent les rendements et les quartiers bénéficient de leur voisinage. Les équipes d’aménagement ont des charges et les liaisons commerciales expirent. Les 15 recherches et 12 dogmes forment deux arbres avec des réductions de coût liées aux actions réalisées. Trois rôles de gouverneurs, trois panthéons et trois cités partenaires produisent des bonus économiques.

La V2 garde des règles simplifiées. L’IA apprend les choix compatibles avec CivBot. Les affectations des citoyens, les emplacements des quartiers, les gouverneurs, les panthéons et les émissaires suivent des règles locales. Les trajets et les coûts ne reproduisent pas exactement ceux de Civ VI. Il n’y a ni combat, ni diplomatie complète, ni rendu graphique. Les scores des modes 8 et V proviennent de simulateurs différents et ne sont pas directement comparables.

## Bassin, entraînement économique hors jeu

Le **choix 8** de **Lancer_CivBot.cmd** entraîne le modèle sur 1 024 parties de 60 tours, par lots de 16 sur le processeur. Il fonctionne sans Steam, Civ VI ni FireTuner. Il reprend le candidat de Bassin s'il existe, sinon le dernier modèle de l'empire, puis à défaut le modèle classique ou celui de simulation. Une nouvelle graine est choisie à chaque lancement.

Bassin est un simulateur abstrait de bourgs qui partagent une caisse d'investissement. Les crues, les terrains, la croissance, les équipes de travaux et les délais de transport modifient les rendements. Le bot décide de l'expansion, des investissements locaux, de la recherche et des priorités collectives. Les identifiants de CivBot assurent la compatibilité des observations, des actions et des préférences. Les coûts, effets et conditions de déblocage sont propres à cette simulation. Les combats, l'exploration, la diplomatie, les déplacements case par case et l'affichage sont exclus.

Chaque exécution crée un dossier daté dans **python/checkpoints/eco**. Le fichier **parties.csv** contient les scores et rendements de chaque entraînement, **exemple.jsonl** détaille les 60 tours d'un test et **comparaison.csv** compare les résultats du modèle de départ et du modèle sélectionné. Les lots partagent une politique PPO et les mises à jour des autres décisions sont moyennées entre les cartes.

La sélection périodique utilise 64 cartes fixes. Le test final utilise 128 autres cartes avec les mêmes tirages initiaux pour les deux versions. Le candidat remplace uniquement **checkpoints/eco/candidat.zip** si son gain moyen dépasse 1,96 fois l'erreur standard des écarts appariés. Ce seuil est indicatif. Le résultat concerne uniquement Bassin. Les archives de jeu restent séparées.

Le **choix 9** teste ce candidat dans une vraie partie solo BOT de 60 tours, sans mise à jour ni écrasement du modèle en jeu. Comme pour le choix 6, partir du menu principal ou du jeu fermé. Le rapport est dans **python/logs/parties**. Les choix 6 et 7 gardent leur sélection habituelle de modèles.

Exemple depuis le dossier python pour imposer la source, la durée et les tirages

    python -m training.eco --games 1024 --batch 16 --turns 60 --seed 73 --resume checkpoints/simulation/capital_v1.zip

Le nombre de parties doit être un multiple de la taille du lot. Pour poursuivre ensuite l'apprentissage en jeu à partir du candidat, utiliser explicitement la commande suivante. Les nouveaux modèles de cette commande rejoignent les archives de l'empire.

    python -m training.train --live --auto --steps 60 --attempts 0 --resume checkpoints/eco/candidat.zip

## Rejouer la même carte

Avec FireTuner activé, partir du menu principal ou du jeu fermé. Dans **Lancer_CivBot.cmd**, le **choix 7** charge la configuration solo **BOT** puis sauvegarde le tour 1 avant le premier ordre. Chaque série possède sa propre sauvegarde locale **CivBot_T1_….Civ6Save**, dans les sauvegardes solo de Civ VI. Le programme vérifie la présence du fichier et la stabilité de sa taille et de sa date de modification.

Après 60 transitions, le bot traite le rapport puis recharge le départ si un nouvel essai est prévu. La progression de la carte est remplacée à chaque reprise. Le modèle appris est conservé. Le programme vérifie le tour, le dirigeant et les graines de la carte et du jeu. Le score peut baisser sur un essai.

**Ctrl+C** interrompt la boucle. Un nouveau lancement du choix 7 crée une nouvelle série sur une nouvelle carte. Pour limiter la série à six essais et garder le dernier à l'écran, lancer depuis le dossier python

    python -m training.train --live --auto --steps 60 --attempts 6

Le CSV de la série dans **python/logs/parties** compare les scores, le nombre de villes et les rendements finaux avec le nom de chaque rapport et du modèle produit. Les journaux et modèles s'accumulent à chaque essai. Le choix 6 conserve le mode à essai unique.

## Entraînement et comparaison des modèles

Les modes 6 et 7 utilisent un catalogue étendu. Au premier lancement, le bot reprend les poids du dernier modèle classique disponible, réduit l’influence de ses anciennes préférences et initialise les nouvelles entrées et sorties. Il garde les anciens fichiers intacts. Le modèle de la capitale tient compte des rendements de l’empire, du nombre de villes, de colons et de bâtisseurs et de la découverte de la Monnaie.

- La capitale choisit avec PPO parmi les productions disponibles, y compris les colons, bâtisseurs, commerçants, bâtiments et cinq types de quartiers. Un campus peut précéder la plateforme commerciale.
- Les autres villes choisissent parmi les mêmes productions selon leur population et les possibilités locales. Les emplacements des quartiers sont calculés par les règles de voisinage. Les ordres concurrents réservent les cases et les unités déjà en file comptent pour les plafonds.
- Pour chaque colon après le départ, le bot compare jusqu’à six sites accessibles connus, plus la case actuelle si la fondation y est autorisée. Il apprend des préférences selon l'eau douce, la distance et les rendements alentour.
- La recherche, les dogmes et les cartes politiques sont choisis parmi les options disponibles. Les changements payants restent exclus. Les cartes tiennent compte des chantiers de colons et de bâtisseurs.
- Ces décisions hors capitale utilisent des probabilités ajustées selon les récompenses futures, avec une référence par tour apprise au fil des parties. Ces préférences sont enregistrées dans la même archive que PPO. La production, les objectifs du bot et les choix de l’IA restent soumis aux contraintes du jeu.

Le fichier JSONL indique les options de la capitale dans `options` et les autres choix dans `decisions`, avec leurs probabilités et un indice `selected` qui commence à zéro. Le CSV distingue le nombre de tours où la capitale avait plusieurs possibilités et le nombre de décisions supplémentaires. Plusieurs décisions peuvent avoir lieu au même tour.

Le mode 7 alterne trois parties d’apprentissage et trois parties de validation sans mise à jour. Pour une série limitée, les essais restants sont consacrés à l’apprentissage si le groupe de validation ne peut pas être terminé. Les validations utilisent les mêmes trois graines IA à chaque comparaison. Le moteur du jeu peut encore produire des différences. Seuls les groupes complets sont classés. Une moyenne strictement supérieure remplace le champion. En cas d’égalité ou de recul, le prochain groupe d’apprentissage repart du champion conservé.

Les modes **6 et 7** donnent la priorité à `--resume`. Par défaut, ils cherchent dans **python/checkpoints/live/empire/best** le champion validé sur le même départ. Chaque fichier JSON associe la moyenne exacte à l’empreinte de l’archive ZIP, aux graines de carte et de partie, au dirigeant, au barème, au nombre de tours et à la graine IA. Une nouvelle sauvegarde du même départ retrouve donc son record si ces paramètres concordent.

Sur un départ inédit, le bot reprend le dernier champion validé du même barème, sans importer sa moyenne. Une ancienne archive de série sans JSON peut aussi servir de point de départ si son journal confirme les trois validations. À défaut, le bot reprend le dernier `civbot_*.zip` terminé. Le journal de partie indique le modèle choisi. Le mode 6 entraîne sur une seule partie et laisse la validation au mode 7.

Pour repartir explicitement du meilleur modèle d’une série, lancer depuis le dossier python en remplaçant le nom du fichier par celui enregistré

    python -m training.train --live --auto --steps 60 --attempts 0 --resume checkpoints/live/empire/best/CivBot_T1_IDENTIFIANT.zip

## Lancement automatique

Les modes 6 et 7 activent le démarrage automatique intégré à Civ VI avant la création et chaque rechargement. Le jeu valide ainsi « Commencer » ou « Continuer » sans souris. Le bot vérifie que le jeu ne demande plus cette validation au tour 1, puis rétablit le réglage précédent.

Activer FireTuner dans Civ VI puis redémarrer le jeu si nécessaire. Avec Steam connecté et Civ VI fermé ou au menu principal, ouvrir **Lancer_CivBot.cmd** et choisir **6**. Le programme ouvre le jeu via Steam si FireTuner est inaccessible. Il refuse de prendre la main sur une partie déjà ouverte.

Les choix **6 et 7** exigent une configuration solo enregistrée sous **BOT** dans Civ VI, avec les barbares désactivés. Le programme recherche `BOT.Civ6Cfg` dans le dossier des sauvegardes solo et demande à Civ VI de charger cette configuration. Il vérifie l'absence de barbares avant la création et au tour 1. En cas d'échec, la session s'arrête. La vitesse et le dirigeant sélectionnés sont conservés. Si le dirigeant est vide ou aléatoire standard, le programme choisit Trajan. Les graines sont renouvelées au début de chaque série. Les essais suivants du choix 7 utilisent directement la sauvegarde du tour 1.

Le lancement attend jusqu'à environ six minutes. Valider si nécessaire les fenêtres de Steam ou du jeu. Si FireTuner ne donne pas accès au menu, créer la partie manuellement et utiliser le choix 4.

Le choix 6 joue **60 tours** et laisse la carte ouverte au début du tour 61. Il ne poursuit pas jusqu'à une victoire. Pour une autre durée, depuis le dossier python, utiliser par exemple `python -m training.train --live --auto --steps 100` (minimum 2).

Dans **python/logs/parties**, deux fichiers portent le même nom daté. Le **.txt** donne les observations, les ordres et le bilan. Le **.jsonl** contient une ligne initiale puis une ligne par transition confirmée. Par exemple, la ligne du tour 11 indique le choix du modèle au tour 10, l'ordre retenu après application des règles, la récompense du tour et l'état observé au tour 11. Elle comprend les rendements, l'or par tour, les villes, la population de la capitale, les déblocages et les détails transmis par le jeu.

À la fin, le programme vérifie la continuité des tours et additionne les récompenses enregistrées. PPO et les décisions hors capitale utilisent les mêmes récompenses. La relecture des anciens rapports sans barème ou marqués `legacy` conserve leur correction historique. Leurs scores ne sont pas directement comparables à ceux de `economy_v1`.

Chaque partie d’entraînement complète produit une archive dans **python/checkpoints/live/empire**. Aucun envoi externe. En cas d'interruption avant la fin, les rapports partiels restent disponibles mais ne suffisent pas à reprendre l'apprentissage.

## Lancement manuel

Choisir **Solo**, Rome et la vitesse **En ligne**. La vitesse est indépendante du mode multijoueur. Une fois la carte chargée, ouvrir **Lancer_CivBot.cmd** puis choisir **4**. Le programme contrôle la connexion, le mode et la vitesse avant de charger le modèle. Activer FireTuner dans Civ VI puis redémarrer le jeu si ce réglage vient de changer.

Le choix 2 teste la connexion sans jouer, même sans capitale. Le choix 3 reste expérimental. Lors du test LAN du 20 décembre, le port local 4318 était indisponible malgré FireTuner activé. Si la connexion est refusée, passer par le solo. Le choix 1 reste une simulation simplifiée.

Le bot joue 60 transitions, donc du début du tour 1 au début du tour 61 pour une nouvelle partie. Il ne crée pas le salon et ne relance pas le jeu. Il utilise les commandes du jeu sans prendre la souris. Il refuse les offres commerciales entrantes des IA quand le bouton « Refuser un accord » est disponible et que la session est identifiée sans ambiguïté. Certains dialogues peuvent encore demander une intervention. Ctrl+C interrompt la session.

## Journal et bilan

Chaque session crée un fichier daté dans **python/logs/parties**. Les lignes sont écrites au fil de la partie. Le bilan en fin de fichier compte les transitions confirmées et les ordres. Un ordre peut échouer dans le jeu. Vérifier les variations observées, les déblocages et les chantiers. Une interruption conserve le journal déjà écrit. Les objectifs utilisent le numéro du tour dans le jeu.

Le fichier **bilan_initial_T60.txt** reconstitue la partie précédente. Les chiffres de cette partie portent seulement sur la capitale. Les nouveaux journaux donnent la production cumulée des villes et la science et la culture du joueur.

## Déplacements et règles du mode manuel

Les colons en expansion demandent au moteur de Civ VI un trajet vers le site choisi. Ils évitent les destinations déjà demandées par les bâtisseurs et les personnages illustres du tour. Une destination qui bloque un colon est écartée pendant trois tours. Le bot vérifie la position et les points de mouvement (PM) après les ordres. Si une unité a avancé et dépensé des PM, il peut poursuivre son trajet. À destination, il tente la fondation, l'aménagement ou l'activation si le jeu l'autorise. Les lignes « PM » du journal indiquent le solde avant et après le déplacement. Une unité peut garder des PM si la prochaine case coûte trop cher. Les unités militaires en exploration restent pilotées par Civ VI.

Le bot utilise la commande de fermeture du jeu lorsqu'une découverte de merveille naturelle bloque les déplacements ou la fin du tour. Chaque fermeture est consignée dans le journal.

Les priorités de production et de recherche décrites ci-dessous concernent les modes manuels. Les modes automatiques conservent les règles de déplacement, de commerce et d’aménagement.

Le guerrier de départ compte dans le plafond de un guerrier vivant. Un remplacement est possible après perte. Un seul éclaireur et un seul frondeur peuvent être entretenus par ces choix de production. Les unités déjà présentes restent en place. Le bot privilégie un colon dès que la capitale peut le produire, tant que l’empire possède moins de sept villes et aucun colon libre. Les colons cherchent un site connu et tentent de fonder sur une case autorisée. Leur déplacement est rudimentaire, sans escorte ni planification des dangers. Une ville peut rester sans production faute de choix admissible.

L’éclaireur, le guerrier et le frondeur reçoivent des promotions disponibles et reprennent l’exploration automatique quand ils peuvent se déplacer. Le journal indique leur position et leur niveau. Ces unités ne restent donc plus en garnison permanente.

Le modèle choisit la production de la capitale parmi les options restantes. Les règles gèrent les colons, les bâtisseurs, les quartiers et les autres villes. Le bot recherche la Monnaie en priorité, vise une plateforme commerciale puis un marché et ne propose un campus que dans une ville possédant déjà une plateforme commerciale. Il privilégie les routes vers la capitale. Si possible, il transfère un commerçant libre de la capitale dans une ville pouvant la desservir. Les routes existantes arrivent à échéance normalement.

Les bâtisseurs en file comptent dans la cible d’un pour deux villes, arrondie au supérieur. Le bot privilégie les ressources visibles selon leurs rendements, leur exploitation et la distance. Les mines sans ressource ont une priorité réduite avant l’Apprentissage. Les bois et forêts tropicales sans ressource visible ni aménagement peuvent être coupés, au maximum une fois par tour pour l’empire. Le bot vérifie que la ville propriétaire a un chantier actif et un suivant en file avant la coupe, puis contrôle de nouveau la file.

Le bot vise les Eurêkas et inspirations liés aux aménagements. Lors des changements gratuits, il réévalue même les emplacements occupés en fonction des chantiers en cours, en file et prévus. Il cherche Colonisation pour les colons et Ilkum, Servage ou Travaux publics selon les cartes disponibles pour les bâtisseurs. Il ne paie pas pour changer de cartes. En Chefferie, Dieu-Roi aide à obtenir le panthéon si la foi stagne. Le journal vérifie les cartes au tour suivant.

Le bot choisit un panthéon selon les croyances disponibles et les aménagements. Il privilégie Magnus dans la capitale puis sa promotion Surplus logistique dès qu’un titre le permet. Il peut déplacer le gouverneur déjà présent, puis le réaffecter au tour suivant. Les émissaires rejoignent les cités-États rencontrées selon leur spécialité et les seuils de bonus. Les personnages illustres visent les cases d’activation signalées par le jeu. Les prophètes restent disponibles pour un choix manuel de religion.

Le bot peut acheter son premier commerçant ou une case, avec une limite d’un achat par tour et une réserve de 100 pièces. Il compare le gain de voisinage au prix et aux rendements perdus pour le quartier prévu. Il peut aussi acheter des ressources terrestres visibles à fort rendement. Le jeu affecte les citoyens et le journal signale les ressources travaillées. Le bot produit des commerçants selon la capacité disponible et choisit les routes selon leurs rendements. Le combat et la négociation des accords restent à développer.

Le journal distingue les ordres envoyés des observations du tour suivant. Une ville « libre » à la lecture peut recevoir une production dans le même tour. Pour contrôler le résultat, consulter sa ligne au tour suivant. Les quartiers terminés et les aménagements sont répétés à chaque observation. Les fondations de villes et les déblocages influencent le score par leurs effets sur l’économie.

En mode manuel, le programme reprend le dernier modèle de python/checkpoints/live et enregistre deux mises à jour de 30 tours pour une session de 60. Un bloc incomplet est perdu en cas d’arrêt. Les anciennes archives sont conservées. Les modules historiques du mod Lua et du CNN ne sont pas requis.

## Commandes depuis python

    python -m training.train --live --lan --steps 60
    python -m training.train --live --solo-online --steps 60
    python -m training.train --probe
    python -m unittest discover -v

Le test Lua utilise lupa si installé. Le test de session simule les réponses du jeu et entraîne le vrai modèle dans un répertoire temporaire.

