# CivBot · Porter les cinq règles de Bassin V2 dans Civ VI

**Étapes 1 et 2 approuvées uniquement.** Les cinq règles sont actives dans Bassin V2. Dans Civ VI, le choix **O** les calcule pour comparaison. Le bot actuel conserve toutes les commandes. Les essais contrôlés et la validation indépendante restent en attente d’accord.

## Mode opératoire du diagnostic

1. Arrêter les autres boucles CivBot. Activer FireTuner dans Civ VI, redémarrer le jeu si ce réglage vient de changer et fermer les autres clients FireTuner. Conserver le champion local `python/checkpoints/bassin_v2/champion.zip` pendant les deux passages.
2. Créer une **nouvelle partie solo de diagnostic**, Gathering Storm, Rome avec Trajan, vitesse **En ligne**, sans barbares. Utiliser une carte distincte des futures sauvegardes de validation. Au **tour 1 avant tout ordre**, enregistrer localement sous un nom libre, par exemple `OBS01`, puis charger cette sauvegarde. Attendre la carte jouable. Le nom OBS01 dans le journal est un libellé de diagnostic. Le programme contrôle les graines et le dirigeant à partir du jeu.
3. Ouvrir [Lancer_CivBot.cmd](Lancer_CivBot.cmd), choisir la lettre **O** et appuyer sur **Entrée** à la première invite. Laisser le bot jouer 60 tours sans intervenir. Il peut fonder la capitale et envoyer ses ordres habituels. Le premier passage sert de témoin.
4. À la seconde invite, **garder la console ouverte**. Dans Civ VI, recharger manuellement la même sauvegarde initiale. Vérifier le tour 1, attendre la carte jouable, puis revenir à la console et appuyer sur **Entrée**. Le second passage de 60 tours ajoute le journal des recommandations. Aucune sauvegarde ni aucun rechargement automatique. Les deux passages emploient le même modèle figé, la graine IA 42 et les tirages habituels. Aucun apprentissage.
5. Renvoyer **uniquement le ZIP** indiqué par la console, `python/logs/decisions/OBS01_<date>_<heure>_<microsecondes>.zip`. En cas de blocage, faire **Ctrl+C** une fois, attendre la création de l’archive et joindre le dernier message d’erreur. Si la console est fermée brutalement, compresser le dossier de même nom. Inutile de transmettre modèle ou sauvegarde.

**Durée estimée** de 15 à 25 minutes pour les deux passages, chargements compris, une fois le jeu ouvert. Les huit dernières parties complètes avant ce changement ont duré de 6 min 29 à 7 min 46 par passage, avec une médiane de 6 min 40. Le surcoût de la collecte reste à mesurer en jeu.

### Lecture du ZIP

- `temoin/` et `observation/` contiennent les journaux texte, les rapports de tours JSONL et les traces `actions.json` des messages CIVACT dans l’ordre reçu. Les dossiers de diagnostic sont isolés du calibrage.
- `comparaison.csv` compare l’état des rapports, la capitale, ses ordres et les tirages à chaque tour. `comparaison.txt` compare les traces et indique le premier écart de rapport. Un écart nécessite une inspection, notamment si l’ordre de parcours des villes diffère. Ces traces couvrent les actions journalisées, sans garantir l’identité de toutes les opérations internes du moteur.
- À la racine du ZIP, `partie_*.jsonl` contient les événements bruts. `partie_*.csv` les relie par numéro de décision. `partie_*.familles.csv` donne les effectifs et taux par famille. `lua` et `python` sont les recommandations, `bot` le choix réel, `action` et `target` le dernier ordre déclaré. Les tentatives successives figurent dans le JSONL. Les taux de concordance portent sur les entrées comparables, ceux de repli sur les listes à priorités, ceux de confirmation sur les décisions avec ordre. Les divergences et les cas non résolus sont rapportés à toutes les décisions de la famille. Un taux sans dénominateur reste vide.
- Une prise en compte et un achèvement sont deux preuves différentes. Un chantier d’unité qui disparaît sans preuve de son résultat reste non résolu. Une case de quartier non vérifiable ou un coût de trajet inconnu ne vaut pas confirmation. Le solde d’or peut aussi varier à cause d’autres opérations. Le journal ne permet pas à lui seul d’attribuer la variation aux cartes.

### Convention de comparaison

Le tour relatif 1 démarre à la première lecture stable avec capitale. Pour les sites, la règle utilise les candidats révélés accessibles examinés avant la réduction aux six favoris du bot. Elle conserve une cible encore admissible et réserve les recommandations distinctement des ordres en jeu. Le coût reprend les unités de Bassin pour les cases du trajet révélé, hors départ, avec route, colline et végétation. Une égalité est départagée par indice de case croissant. Pour les cartes, le chantier actif définit la priorité. Les projets prévus et en attente restent séparés dans les événements. Les autres emplacements, y compris les jokers, sont réservés dans la proposition.

### Proposition pour l’étape 4

Réserver **32 nouvelles sauvegardes** indépendantes au tour 1, sans réutiliser OBS01, les cartes de réglage ou les essais par famille. Une paire par départ, avec le même modèle et la même graine IA, donnerait **64 passages de 60 tours**, soit 3 840 tours et environ 7 h 07 de jeu à la médiane observée, hors chargements. Alterner l’ordre des deux stratégies sur 16 paires chacune. Ce budget permet d’examiner la dispersion des 32 écarts appariés. Sa précision dépendra de la variance mesurée sur les diagnostics. Fixer les seuils et le protocole avant ouverture. Aucune sauvegarde de validation n’est créée ou utilisée à ce stade.

## Plan de référence

L’objectif est de répondre, pour chaque décision, à trois questions. Que recommandait la règle avec les informations disponibles à cet instant ? Quel ordre le bot a-t-il réellement envoyé ? Quel résultat a ensuite été observé dans le jeu ?

## 1. Comparer les règles sur un même état de jeu

Le simulateur et Civ VI n’ont pas les mêmes cartes, trajets ni options disponibles. Pour contrôler le portage, rejouer en Python la décision Lua sur **la liste ordonnée des choix réellement disponibles dans Civ VI**, enregistrée avant l’ordre. Une comparaison par numéro de tour entre deux mondes différents ne suffirait pas.

Utiliser [les priorités Python](python/env/manual.py) comme référence versionnée. Transmettre à Lua les mêmes listes d’identifiants et tester les deux implémentations sur des cas communs. Conserver le PPO de la capitale, la fondation initiale de celle-ci, les achats, les aménagements et les routes commerciales. La V1 et l’argmax expérimental restent désactivés.

| Famille | Règle à porter et contrainte à vérifier | Preuve recherchée dans Civ VI |
|---|---|---|
| Production hors capitale | Pour une file libre, préférer un colon légal jusqu’au tour 38 inclus avec moins de six villes, puis suivre la liste Python. Conserver les limites d’unités, les prérequis, les réservations de cases et les files déjà engagées. | Identifiant de ville, projet et case de quartier dans la file après l’ordre. Suivre ensuite l’achèvement, le remplacement ou l’interruption. |
| Fondation | Classer les sites accessibles et révélés pour chaque colon, y compris ceux produits dans la capitale. Réserver la cible pour éviter un doublon. Conserver une destination valide entre les tours et justifier chaque changement. | Relier le colon, sa cible et ses positions successives. Confirmer une ville du joueur sur la case visée. La disparition du colon seule ne suffit pas. |
| Technologie | Quand aucune recherche n’est en cours, appliquer la liste `TECH` aux technologies autorisées. Conserver l’ordre légal pour le repli. | Comparer l’identifiant demandé avec la recherche active puis le déblocage. Consigner Eurêka, progression et tour d’achèvement. |
| Dogme | Même principe avec `CIVIC`, sans interrompre un dogme en cours. Distinguer le choix forcé du premier choix libre. | Vérifier le dogme actif, l’inspiration, l’achèvement et les cartes nouvellement disponibles. |
| Carte économique | Si un colon est en chantier, privilégier Colonisation. Sinon, si un bâtisseur est en chantier, privilégier Ilkum. Planification urbaine vient ensuite. Ne pas payer de changement ni modifier les autres catégories pour satisfaire la règle. | Comparer le gouvernement, chaque paire emplacement–carte et le solde d’or avant et après. Valider aussi les cartes conservées et les éventuels refus. |

### Écarts à traiter explicitement

- **Tour et légalité.** Conserver le tour du jeu et le tour relatif de la simulation, qui commence à 1. Une capitale fondée au tour 2 décale ces repères. Revérifier les choix juste avant l’ordre, notamment après un achat. Si la liste change, conserver les deux états et la raison du nouveau choix.
- **Sites.** [Bassin V2](python/env/bassin_v2.py) note les voisins et le trajet avec `0,14 × (nourriture + production) + eau douce − 0,23 × coût du trajet`. [Le Lua actuel](python/bridge/capital.lua) emploie d’autres pondérations et traite aussi la case occupée. Proposer le calcul de Bassin sur les données révélées, avec les mêmes unités et un départage déterministe. Consigner les composantes, la case actuelle et les chemins exclus. Si le coût est inconnu, signaler une comparaison impossible et garder la logique existante pour ce cas.
- **Cartes multiples.** Bassin simule un emplacement. Dans le jeu, traiter les emplacements économiques par ordre d’indice, retirer les cartes déjà utilisées et préserver les autres emplacements, y compris les jokers. Vérifier les cartes obsolètes, interdites ou indisponibles. Si la composition complète n’est pas légale ou gratuite, ne rien envoyer et journaliser le blocage. Distinguer les productions en cours, planifiées et en attente dans les files.
- **Replis.** Sur le [test historique](resultats/institutions/BILAN.md), 42,21 % des choix technologiques et 49,90 % des dogmes ont utilisé la première option faute de priorité disponible. Conserver l’ordre exact des options et la priorité trouvée. Une priorité satisfaite en position zéro ne constitue pas un repli. Distinguer aussi les choix forcés et les listes vides.

## 2. Relier une recommandation à son effet

Aujourd’hui, [strategy.lua](python/bridge/strategy.lua) émet les tirages `CIVACT|IA`, [live.py](python/bridge/live.py) les collecte et [journal.py](python/bridge/journal.py) compare notamment les cartes demandées aux cartes actives. Cette comparaison par ensemble ne suffit pas pour identifier un emplacement précis. [report.py](python/training/report.py) utilise aussi les décisions pour l’apprentissage.

Ajouter après accord un fichier séparé `python/logs/decisions/<partie>.jsonl`, écrit au fil de l’eau. Garder les rapports de tours existants lisibles et les décisions manuelles hors du calcul des gradients. Les événements de comparaison auraient un canal distinct des tirages `CIVACT|IA`.

| Événement lié au même identifiant | Données à enregistrer |
|---|---|
| Décision | Partie, sauvegarde, tentative, tour réel et relatif, joueur, famille, identifiant stable de ville, unité ou emplacement, numéro de décision, version des règles. État avant choix, options légales ordonnées, exclusions motivées, priorités ou scores, recommandation Python rejouée, recommandation Lua et choix du bot actuel. |
| Ordre | Identifiant de décision, tentative, action exacte, cible, heure, résultat immédiat si disponible. Si aucun ordre ne part, motif explicite. Après une rencontre, une reprise ou un délai dépassé, vérifier l’état avant tout nouvel envoi. |
| Observation | Même identifiant, tour, état relu dans Civ VI, preuve attendue et preuve constatée. Distinguer ordre demandé, prise en compte, achèvement, divergence, refus, interruption et résultat encore inconnu. |

Relire l’état après traitement de l’ordre puis aux tours suivants jusqu’à résolution. Une production ou recherche déjà achevée avant la première relecture peut être confirmée par sa preuve d’achèvement. À la fin des 60 tours, conserver les actions encore en cours comme telles. Une information absente ne vaut ni succès ni échec. Conserver les tentatives liées sans compter deux fois une même décision.

**Exemple fictif.** Au tour 18, la ville 7 recommande un colon. Après un achat, le colon disparaît des options légales. Le bot envoie un ordre de grenier. Au tour 19, la file contient bien le grenier. Le bilan signale une recommandation révisée et un ordre confirmé. Il ne crédite aucune production de colon.

## 3. Déroulement proposé après accord

1. **Tests hors jeu.** Rejouer les listes enregistrées et des cas limites Python/Lua. Couvrir les tours 38 et 39, cinq et six villes, les égalités, les listes vides, les colonies concurrentes, les recherches en cours, les changements payants et les reprises. Vérifier qu’aucun ordre n’est émis par le calcul d’une recommandation.
2. **Observation seule.** Calculer les cinq recommandations en parallèle de la stratégie actuelle, sans ordre supplémentaire, sans consommation de son générateur aléatoire et sans apprentissage. Vérifier sur des sauvegardes identiques que la journalisation ne change pas les actions. Une recommandation non envoyée n’a pas d’effet mesurable.
3. **Essais contrôlés.** Après validation des journaux, activer une famille à la fois sur des copies de sauvegardes solo, puis les cinq ensemble. Commencer par les recherches et les dogmes, puis les productions, les cartes et les fondations. Utiliser un réglage réversible par famille. Conserver les mêmes modèles figés et départs pour la stratégie actuelle et le portage.
4. **Validation indépendante.** Réserver de nouvelles sauvegardes avant les essais comparatifs. Fixer la version des règles, les seuils de réussite et le budget de temps avant de les ouvrir. Comparer sur 60 tours les scores appariés, les tours de déblocage, les rendements et les temps de traitement. La dérogation au débit de Bassin ne s’applique pas au jeu.

## 4. Livrables et contrôles avant activation générale

- Un CSV par décision reliant recommandation, ordre, observation, délai et motif d’écart, avec un lien vers les événements sources. Un résumé par famille donnera les effectifs et taux de concordance Python–Lua, de replis, d’ordres confirmés, de divergences et de cas non résolus.
- Exiger une concordance complète entre Python et Lua sur les mêmes entrées comparables. Lister séparément les entrées manquantes ou non comparables. Contrôler chaque ordre sans preuve et chaque décision sans ordre.
- Vérifier l’absence d’ordre illégal ou doublé, de dépense imprévue, de recherche écrasée et de modification involontaire de la capitale. Tester la désactivation de chaque famille et la reprise après interruption.
- Présenter les résultats et les cas litigieux avant toute activation générale. **Aucune étape côté Civ VI ne commence sans accord.**
