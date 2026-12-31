# Lot 5 · Résultats de la V1

**Décision à la clôture du [test](../../PLAN_LOT_5.md) — conserver le tirage de référence.** Les trois réseaux améliorent le score face au tirage et à l’argmax. Aucun ne dépasse en moyenne les règles manuelles, que le protocole impose aussi de battre. La V1 reste disponible dans le simulateur Python, sans activation par défaut.

**Décision postérieure au test.** Après examen des résultats du commit `ea3f7a4`, les règles manuelles du témoin ont été activées par défaut dans Bassin V2 pour les productions hors capitale et les sites de fondation uniquement. La V1 reste désactivée. Cette décision ne faisait pas partie du critère d’adoption initial. Les résultats ci-dessous restent historiques et le terme « actuel » désigne toujours le tirage de l’époque. La prochaine comparaison devra utiliser de nouvelles cartes.

Le contrôle de l’activation a reproduit exactement les 128 scores de la colonne `cible_regles` des [cartes de diagnostic](../lot5_mesures.csv), soit **38,073** en moyenne, et les 128 scores du témoin historique. Cette vérification de conformité n’a pas réutilisé les cartes du test final.

## Test final par graine

Les scores sont les sommes sur 60 tours des récompenses `economy_v1` dans Bassin V2, profil 6. Les trois témoins obtiennent **37,226** pour le tirage actuel, **39,044** pour son argmax et **39,811** pour les règles manuelles. Seules les productions hors capitale et les fondations varient.

| Graine | Score V1 | Écart au tirage actuel | Écart à l’argmax | Écart aux règles |
|---|---:|---:|---:|---:|
| 731745 | 39,412 | +2,186 | +0,368 | −0,398 |
| 732745 | 39,414 | +2,188 | +0,369 | −0,397 |
| 733745 | 39,559 | +2,333 | +0,515 | −0,251 |
| **Moyenne** | **39,462** | **+2,236** | **+0,417** | **−0,349** |

Chaque variante a joué une fois sur chacun des 128 départs réservés, soit 768 parties. Les écarts sont calculés avant arrondi. Pour chaque carte, le score des trois réseaux est moyenné avant comparaison au témoin. Les intervalles à 95 % utilisent 10 000 rééchantillonnages de cartes entières avec la graine `30000000`. Ils décrivent la variabilité entre cartes pour ces trois réseaux.

| Critère fixé avant l’entraînement | Résultat | Verdict |
|---|---|---|
| Au moins +1 point face au tirage, borne basse positive | +2,236, intervalle de +1,542 à +2,930 | Atteint |
| Borne basse positive face à l’argmax | +0,417, intervalle de +0,183 à +0,670 | Atteint |
| Borne basse positive face aux règles | −0,349, intervalle de −0,834 à +0,145 | Échec |
| Au moins deux graines devant les trois témoins | 0 sur 3 | Échec |
| Baisse du débit limitée à 10 % | 4,68 % | Atteint |
| Légalité et séparation des parties | Aucune action illégale ni aucun mélange détecté | Atteint |

La comparaison aux règles reste incertaine puisque l’intervalle contient zéro. Elle ne démontre donc pas la supériorité exigée pour l’adoption. Aucun nouveau réglage n’a été effectué sur le test.

[Scores par carte](test.csv) · [Intervalles complets par graine et par témoin](test_resume.csv)

## Entraînement et courbes

Les trois réseaux ont chacun reçu 128 mises à jour Adam à partir de 2 048 parties de 60 tours. Les **6 144 parties** représentent 368 640 tours. Chaque lot contient 16 parties avec des historiques indépendants. Les poids du PPO V2 et les préférences apprises du lot 4 sont restés figés.

| Graine | Décisions ciblées | Score moyen d’entraînement | Norme avant la dernière mise à jour | Données |
|---|---:|---:|---:|---|
| 731745 | 52 802 | 36,987 | 0,0240 | [Lots](courbe_731745.csv) · [Parties](parties_731745.csv) |
| 732745 | 52 029 | 36,654 | 0,0267 | [Lots](courbe_732745.csv) · [Parties](parties_732745.csv) |
| 733745 | 52 498 | 36,992 | 0,0207 | [Lots](courbe_733745.csv) · [Parties](parties_733745.csv) |

![Score moyen et norme des corrections au fil des 128 lots, par graine](courbes.png)

Les traits fins donnent les scores bruts par lot et les traits épais leur moyenne mobile sur huit lots. Le second graphique représente la racine de la moyenne des carrés des corrections brutes sur toutes les options légales des décisions ciblées non forcées du lot. Elle part de zéro et augmente pour les trois graines. La progression du score est moins nette. Les lots n’utilisent pas les mêmes cartes et les choix sont échantillonnés pendant l’entraînement.

Les courbes servent uniquement au suivi. Les seuls modèles enregistrés sont les états après la 128ᵉ mise à jour. Aucun point intermédiaire ni aucune graine n’a été sélectionné.

## Réglage avant le test

Les 1 152 parties de [réglage](reglage.csv) couvrent 128 cartes, trois coefficients et trois modèles. La règle de choix porte sur la moyenne des trois graines, sans personnalisation par modèle.

| Graine | λ = 0,5 | λ = 1 | λ = 2 |
|---|---:|---:|---:|
| 731745 | 37,915 | 37,944 | 37,925 |
| 732745 | 37,979 | 37,992 | 38,016 |
| 733745 | 37,956 | 37,973 | 38,215 |
| **Moyenne** | **37,950** | **37,970** | **38,052** |

**λ = 2** a obtenu la meilleure moyenne. Le [fichier de gel](fige.json) a enregistré ce coefficient et les empreintes des trois modèles et des données de réglage avant l’ouverture des cartes de test. L’évaluation utilise l’argmax de la note actuelle augmentée de la correction pondérée. À égalité, la première option légale est retenue. La capitale continue d’échantillonner les actions du PPO V2 et les six autres familles conservent leurs tirages habituels.

## Débit à 16 parties et mémoire

Sur les [trois passages après échauffement](debit.csv), le débit médian passe de **293,21 à 279,49 parties par minute**, soit **−4,68 %**. La baisse reste sous le plafond de 10 %. Les pics de mémoire résidente atteignent 407,38 Mio pour le comportement actuel et 407,46 Mio pour la V1.

Les deux méthodes ont tourné à tour de rôle dans des processus distincts sur les mêmes 128 cartes de réglage, avec 16 environnements par lot. Chaque passage V1 utilise un des trois réseaux. La mémoire inclut le chargement et l’échauffement du processus. Ces mesures concernent l’évaluation sur cette machine.

## Contrôles de l’expérience

- Les 6 528 graines de monde sont distinctes entre les 128 cartes de diagnostic, les 6 144 cartes d’entraînement, les 128 cartes de réglage et les 128 cartes de test. L’identité du monde est vérifiée entre variantes d’un même départ.
- Les moyennes et les nombres de décisions des 384 lots concordent avec les journaux des parties. La référence du gradient exclut la partie en cours et utilise les 15 autres parties au même tour.
- Le gel du réglage précède la création du fichier de test. Le test vérifie les empreintes des modèles et du réglage et refuse de rejouer une évaluation déjà entamée.
- Les 84 tests initiaux et les 93 tests de la suite étendue passent. L’expérience a utilisé le simulateur Python uniquement. Aucun changement dans le jeu, Lua ou FireTuner.
