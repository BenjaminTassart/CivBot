# Technologies, dogmes et cartes économiques · Bilan du test

**Décision postérieure au test — activer les trois règles manuelles dans Bassin V2.** Après examen des résultats publiés dans le commit `9ddd861`, les technologies, les dogmes et les cartes économiques passent aux règles TDC. Cette décision **déroge au plafond de 10 % de baisse du débit**. Le débit médian mesuré sur la sélection est passé de 227,91 à 186,87 parties par minute, soit **−18,01 %**. Le gain moyen sur le test était de **+5,610 points**. Cette dérogation concerne ce choix dans le simulateur uniquement. La V1 et l’argmax restent désactivés.

**Conclusion d’origine du protocole figé — conserver la référence.** Les deux variantes dépassaient la limite de débit. Aucune n’a été activée à la clôture du test. La [décision enregistrée](test/decision.json), le [protocole figé](fige.json) et les mesures restent inchangés. Dans les tableaux, « référence » désigne toujours le comportement antérieur à l’activation. Les 256 cartes ont déjà servi à la décision et ne constituent plus un test indépendant. Le [portage vers Civ VI](../../PLAN_PORTAGE_CIV_VI.md) reste soumis à accord.

**Contrôle après activation.** Sur les [128 cartes de diagnostic](diagnostic/scores.csv), le réglage par défaut a reproduit chaque score de `regles_TDC` (45,399 en moyenne). Le mode historique a reproduit chaque score de `reference` (39,870). Seuls les achats, les aménagements et le commerce ont alimenté l’historique des préférences apprises dans le mode courant. Les cartes du test final n’ont pas été rejouées.

## Résultats sur les 256 cartes réservées

| Variante | Score moyen | Écart face à la référence | Intervalle à 95 % de l’écart |
|---|---:|---:|---:|
| Référence | 39,668 | — | — |
| Règles TDC | 45,278 | +5,610 | +5,022 à +6,204 |
| Argmax TDC | 41,066 | +1,398 | +0,805 à +1,991 |

Les deux variantes franchissent le seuil de score de +1,00 point avec une borne basse positive. L’écart « règles moins argmax » est de **+4,212** points, avec un intervalle à 95 % de **+3,800 à +4,640**. La condition pour proposer l’argmax en l’absence de supériorité des règles n’est donc pas remplie. Le critère de débit suffit à écarter les deux variantes.

[Statistiques du test](test/resume.csv) · [Décision enregistrée](test/decision.json)

## Recours à la première option légale

| Famille | Replis | Choix manuels non forcés | Taux |
|---|---:|---:|---:|
| Technologies | 1 309 | 3 101 | 42,21 % |
| Dogmes | 1 275 | 2 555 | 49,90 % |
| Cartes économiques | 0 | 3 246 | 0,00 % |
| **Ensemble** | **2 584** | **8 902** | **29,03 %** |

Un repli signifie qu’aucune priorité explicite ne figurait dans les options légales. Une priorité satisfaite en première position ne compte pas comme un repli. Planification urbaine fait partie des priorités explicites et figure dans les options économiques du simulateur. Le taux nul de cette famille est propre à ces règles et à ce simulateur.

Pour les dogmes, près d’un choix sur deux dépend de l’ordre des options légales. Le score mesure donc l’effet combiné de la liste de priorités et de cet ordre. Il ne permet pas d’attribuer le gain à la seule liste.

## Intégrité du test

Le protocole a été figé le 31 décembre 2026 à 23 h 40 min 58 s UTC. Le fichier des scores du test a été créé à 23 h 41 min 18 s UTC, après vérification des empreintes. Les 256 mondes du test sont distincts des 8 384 mondes déjà consignés. Chaque variante a joué une fois sur chacun de ces départs. Les intervalles proviennent de 10 000 tirages de cartes appariées, graine `33000000`.

Aucune action illégale ni interruption de recherche n’a été détectée. La relecture des 4 608 parties des trois phases confirme les effectifs et les taux de repli. Les 104 tests automatisés passent. Aucun essai dans Civ VI n’a été réalisé.

## Débit sur la sélection

Après échauffement, trois passages par méthode sur les 128 cartes de sélection, par lots de 16. L’ordre de passage a été alterné. Ces mesures concernent le temps de simulation complet sur cette machine, y compris les conséquences des choix sur la suite de chaque partie.

| Méthode | Débit médian en parties/min | Variation | Limite de 10 % |
|---|---:|---:|---|
| Référence | 227,91 | — | — |
| Règles TDC | 186,87 | −18,01 % | Dépassée |
| Argmax TDC | 200,86 | −11,87 % | Dépassée |

[Neuf chronométrages](debit.csv) · [Protocole figé et empreintes](fige.json) · [Plan approuvé](../../PLAN_TECHNOLOGIES_DOGMES_CARTES.md)

## Comment la combinaison a été retenue

Chaque série utilise Bassin V2, profil économique 6, 60 tours, sans entraînement. Le PPO V2 de la capitale est figé et continue de tirer ses actions. La référence conserve les règles de production hors capitale et de fondation adoptées après le lot 5. Les autres choix gardent leur fonctionnement habituel. T désigne les technologies, D les dogmes et C les cartes économiques.

| Familles modifiées | Score des règles sur le diagnostic | Gain des règles sur la sélection face à la référence | Gain face à l’argmax sur la sélection | Plus petit des deux gains |
|---|---:|---:|---:|---:|
| T | 42,343 | +2,986 | +3,131 | +2,986 |
| D | 41,185 | +0,987 | +0,408 | +0,408 |
| C | 41,731 | +1,742 | +0,183 | +0,183 |
| TD | 43,239 | +3,657 | +3,178 | +3,178 |
| TC | 44,329 | +5,122 | +3,508 | +3,508 |
| DC | 42,637 | +2,618 | +0,812 | +0,812 |
| **TDC** | **45,399** | **+6,014** | **+4,134** | **+4,134** |

Le [diagnostic](diagnostic/resume.csv) et la [sélection](selection/resume.csv) ont chacun comparé 15 variantes sur leurs propres 128 cartes. Seule la [dernière colonne de la sélection](selection/classement.csv) décide de la combinaison. Les règles TDC ont obtenu 45,425 contre 39,411 pour la référence et 41,291 pour l’argmax sur la sélection. Ces scores ne sont pas ceux du test.

## Données de contrôle

Chaque dossier contient les scores par carte, les rendements de fin de partie, les nombres de choix et les changements de carte économique. Dans les journaux compressés, chaque ligne JSON décrit une partie avec ses options légales, le contexte, le choix, son motif et son tour d’effet. Une recherche toujours en cours au tour 60 a un tour d’effet `null`.

| Phase | Scores | Parties | Replis | Journal |
|---|---|---|---|---|
| Diagnostic | [128 cartes](diagnostic/scores.csv) | [1 920 parties](diagnostic/parties.csv) | [Taux](diagnostic/replis.csv) | [JSONL compressé](diagnostic/decisions.jsonl.gz) |
| Sélection | [128 cartes](selection/scores.csv) | [1 920 parties](selection/parties.csv) | [Taux](selection/replis.csv) | [JSONL compressé](selection/decisions.jsonl.gz) |
| Test final | [256 cartes](test/scores.csv) | [768 parties](test/parties.csv) | [Taux](test/replis.csv) | [JSONL compressé](test/decisions.jsonl.gz) |
