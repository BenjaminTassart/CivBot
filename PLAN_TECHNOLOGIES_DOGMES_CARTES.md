# CivBot · Technologies, dogmes et cartes économiques

**Protocole approuvé avant implémentation.** Essai limité au simulateur Python. Les deux ajouts ci-dessous font partie du protocole à figer avant le test. Aucune variante ne sera activée à l’issue du test.

## Point de départ

Après le [test du lot 5](resultats/lot5_v1/BILAN.md), les productions hors capitale et les sites de fondation sont passés aux règles manuelles dans Bassin V2. La V1 reste désactivée. Cette décision a été prise après consultation du test. Ses 128 départs sont donc exclus des prochaines comparaisons.

Le [diagnostic précédent](resultats/lot5_diagnostic_resume.csv) mesurait chaque famille isolément face à l’ancien tirage. Les gains étaient de +1,50 point pour les technologies, +1,33 pour les dogmes et +1,19 pour les cartes économiques. Ils doivent être remesurés avec le nouveau comportement de référence. Une technologie peut débloquer une production, un dogme peut débloquer une carte et une carte peut accélérer une production.

## Règles à comparer

Conserver le [PPO V2 du lot 4](resultats/lot4/resume.csv) figé, les deux règles désormais actives et les choix habituels pour les achats, les aménagements et le commerce. Utiliser Bassin V2, profil économique 6, 60 tours, sans entraînement. Le score reste la somme des récompenses `economy_v1`.

| Famille | Quand intervenir | Variante manuelle existante à évaluer |
|---|---|---|
| Technologies · `TECH` | Lorsqu’aucune technologie n’est en cours | Première technologie légale dans l’ordre poterie, exploitation minière, écriture, monnaie, élevage, irrigation, apprentissage. |
| Dogmes · `CIVIC` | Lorsqu’aucun dogme n’est en cours | Suivre les identifiants de [`RESEARCH`](python/training/benchmark.py), du Code des lois à la Philosophie politique. Conserver les choix forcés. |
| Cartes économiques · `SLOT_ECONOMIC_*` | Quand le simulateur ouvre un changement de carte | Privilégier Colonisation pour un colon en chantier, sinon Ilkum pour un bâtisseur. À défaut, privilégier Planification urbaine. |

Prendre la première option légale si aucune priorité ne convient. Ne jamais modifier les prérequis, les coûts ou les accélérations. Conserver un tirage consommé par décision non forcée et journaliser le contexte, les options, la décision et le tour d’achèvement ou de prise d’effet.

### Mesure du recours à la première option

Par phase, variante et famille, compter en dénominateur les décisions effectivement confiées à la règle avec au moins deux options légales. Au numérateur, compter celles où **aucune priorité de la liste n’est disponible** et où la règle choisit donc la première option légale. Une priorité satisfaite en position zéro ne compte pas comme un repli. Planification urbaine est une priorité explicite. Exclure les choix forcés, le tirage et l’argmax. Conserver les deux effectifs, le taux agrégé pondéré par le nombre de choix et le motif de chaque décision. Un dénominateur nul donne un taux non applicable.

## Expérience

| Étape | Départs inclus | Volume et usage |
|---|---|---|
| Diagnostic | `31000000` à `31000127` | 128 cartes pour mesurer les familles seules et leurs interactions. |
| Sélection | `32000000` à `32000127` | 128 autres cartes pour choisir une seule combinaison. |
| Test final | `33000000` à `33000255` | 256 cartes inédites pour la comparaison finale, après gel. |

1. **Contrôler les départs.** Avant chaque phase, contrôler les plages de graines. À l’ouverture de cette phase seulement, vérifier les identifiants des mondes contre les journaux antérieurs, y compris les 6 528 mondes du lot 5. Exiger le même monde et les mêmes graines de tirage initiales entre variantes. En cas de chevauchement, invalider la comparaison avant toute interprétation.
2. **Isoler les effets.** Sur le diagnostic, comparer les huit combinaisons possibles de tirage ou de règles pour les trois familles. Ajouter les sept combinaisons correspondantes avec l’argmax des notes actuelles à la place des règles. Cela donne 15 variantes avec un témoin commun, soit 1 920 parties. Relever le score, les décisions non forcées, les tours de déblocage, les rendements et les changements de carte.
3. **Sélectionner sur des cartes séparées.** Rejouer les 15 variantes sur la sélection. Parmi les sept variantes manuelles, retenir celle qui maximise le plus petit de ses deux gains moyens face à la référence et à l’argmax des mêmes familles. En cas d’égalité, préférer moins de familles modifiées, puis l’ordre technologies, dogmes, cartes. Si aucun candidat ne bat les deux témoins, arrêter sans ouvrir le test.
4. **Figer puis tester une seule fois.** Enregistrer la combinaison, les priorités, le modèle, leurs empreintes et le protocole. Évaluer uniquement la référence, la combinaison choisie et son argmax témoin, soit 768 parties. Calculer les écarts par carte et leurs intervalles à 95 % par bootstrap apparié de 10 000 tirages, graine `33000000`. Aucun changement de règle après ouverture.
5. **Décider sans activer.** Appliquer la grille ci-dessous à la seule combinaison sélectionnée. L’argmax maximise la somme de la priorité du simulateur et du poids appris. En cas d’égalité, retenir le premier maximum légal.

### Décision à figer avant le test

Pour chaque candidat, exiger un gain moyen d’au moins **+1,00 point** face à la référence, une borne basse de l’intervalle apparié à 95 % strictement positive, aucune action illégale, aucune interruption de recherche et une baisse du débit d’au plus 10 %. Mesurer séparément la référence, les règles et l’argmax par lots de 16 sur les cartes de sélection, avec trois passages après échauffement et comparaison des médianes.

1. Proposer les **règles** si elles franchissent ces seuils et si la borne basse à 95 % de « règles moins argmax » est strictement positive.
2. Si cette borne est inférieure ou égale à zéro, les règles n’ont pas démontré leur supériorité. Proposer **l’argmax de la même combinaison** si lui-même franchit tous les seuils face à la référence.
3. Sinon, proposer le maintien de la référence. Dans tous les cas, s’arrêter après le test sans modifier les réglages actifs. La sélection de l’étape 3 reste inchangée.

## Vérifications à faire dans Civ VI avant tout transfert

Le simulateur simplifie les prérequis et représente une seule carte économique. Le jeu gère plusieurs emplacements, des files de production et des changements de gouvernement. Vérifier ces différences dans [capital.lua](python/bridge/capital.lua) et [development.lua](python/bridge/development.lua) puis sur des sauvegardes identiques, en vitesse En ligne. Ces contrôles restent à faire.

- [ ] **État initial.** Consigner le tour, la civilisation, les extensions, la vitesse, le gouvernement, les productions et les recherches en cours. Comparer les journaux à l’interface avant tout ordre.
- [ ] **Productions et sites.** Vérifier les files des villes secondaires, la production de la capitale, les emplacements accessibles et l’arrivée effective des colons. Repérer les écarts avec les règles Python, qui ne sont pas déployées dans le jeu.
- [ ] **Technologies.** Contrôler `CanResearch`, les prérequis, les technologies déjà connues, les Eurêkas et les tours restants. Vérifier qu’une recherche en cours n’est pas écrasée et que le choix demandé est effectivement actif au tour suivant.
- [ ] **Dogmes.** Contrôler `CanProgress`, les inspirations et le passage du Code des lois aux premiers choix libres. Vérifier l’achèvement, les cartes débloquées et l’absence de tour perdu entre deux dogmes.
- [ ] **Cartes économiques.** Tester colon seul, bâtisseur seul, les deux ensemble et aucun des deux, y compris dans les files d’attente. Contrôler les cartes accessibles, obsolètes ou interdites, les emplacements économiques et jokers, l’absence de doublon et le maintien des cartes des autres catégories.
- [ ] **Coûts et gouvernement.** Comparer un changement gratuit après un dogme, un changement payant et une transition de gouvernement. Vérifier l’or avant et après, l’absence de dépense imprévue et la présence de toutes les cartes après validation.
- [ ] **Effets réels et stabilité.** Vérifier les bonus de production et les tours restants, relever les demandes refusées ou répétées et comparer les scores à 60 tours sur plusieurs départs appariés. Ne pas déduire une amélioration dans Civ VI du seul score simulé.
