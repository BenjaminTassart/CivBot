# CivBot – session de 60 tours

## Lancement automatique

Activer FireTuner dans Civ VI puis redémarrer le jeu si nécessaire. Avec Steam connecté et Civ VI fermé ou au menu principal, ouvrir **Lancer_CivBot.cmd** et choisir **6**. Le programme ouvre le jeu via Steam si FireTuner est inaccessible, puis demande une nouvelle carte solo avec Trajan (Rome), à la vitesse En ligne. Les autres paramètres sont ceux par défaut du jeu. Il refuse de prendre la main sur une partie déjà ouverte.

Le lancement attend jusqu'à environ six minutes. Valider si nécessaire les fenêtres de Steam ou du jeu. Si FireTuner ne donne pas accès au menu, créer la partie manuellement et utiliser le choix 4. Le lancement depuis le menu reste à confirmer en conditions réelles.

Le choix 6 joue **60 tours** et laisse la carte ouverte au début du tour 61. Il ne poursuit pas jusqu'à une victoire. Pour une autre durée, depuis le dossier python, utiliser par exemple `python -m training.train --live --auto --steps 100` (minimum 2).

Dans **python/logs/parties**, deux fichiers portent le même nom daté. Le **.txt** donne les observations, les ordres et le bilan. Le **.jsonl** contient une ligne initiale puis une ligne par transition confirmée. Par exemple, la ligne du tour 11 indique le choix du modèle au tour 10, l'ordre retenu après application des règles, la récompense brute et l'état observé au tour 11. Elle comprend les rendements, l'or par tour, les villes, la population de la capitale, les déblocages et les détails transmis par le jeu.

À la fin, le programme relit le rapport local et vérifie la continuité des tours. Il ajoute à chaque récompense 0,05 fois la variation de la somme production + science + culture de l'empire, avec une correction limitée à ±0,5 par tour. PPO utilise ces scores avec les observations et actions gardées en mémoire. Le programme effectue une mise à jour sur la session entière et enregistre une nouvelle archive dans **python/checkpoints/live**. La session suivante reprend la dernière archive. Aucun envoi externe. En cas d'interruption avant la fin, les rapports partiels restent disponibles mais ne suffisent pas à reprendre l'apprentissage. Seule la production de la capitale est apprise.

## Lancement manuel

Choisir **Solo**, Rome et la vitesse **En ligne**. La vitesse est indépendante du mode multijoueur. Une fois la carte chargée, ouvrir **Lancer_CivBot.cmd** puis choisir **4**. Le programme contrôle la connexion, le mode et la vitesse avant de charger le modèle. Activer FireTuner dans Civ VI puis redémarrer le jeu si ce réglage vient de changer.

Le choix 2 teste la connexion sans jouer, même sans capitale. Le choix 3 reste expérimental. Lors du test LAN du 20 décembre, le port local 4318 était indisponible malgré FireTuner activé. Si la connexion est refusée, passer par le solo. Le choix 1 reste une simulation simplifiée.

Le bot joue 60 transitions, donc du début du tour 1 au début du tour 61 pour une nouvelle partie. Il ne crée pas le salon et ne relance pas le jeu. Il utilise les commandes du jeu sans prendre la souris. Il refuse les offres commerciales entrantes des IA quand le bouton « Refuser un accord » est disponible et que la session est identifiée sans ambiguïté. Certains dialogues peuvent encore demander une intervention. Ctrl+C interrompt la session.

## Journal et bilan

Chaque session crée un fichier daté dans **python/logs/parties**. Les lignes sont écrites au fil de la partie. Le bilan en fin de fichier compte les transitions confirmées et les ordres. Un ordre peut échouer dans le jeu. Vérifier les variations observées, les déblocages et les chantiers. Une interruption conserve le journal déjà écrit. Les objectifs utilisent le numéro du tour dans le jeu.

Le fichier **bilan_initial_T60.txt** reconstitue la partie précédente. Les chiffres de cette partie portent seulement sur la capitale. Les nouveaux journaux donnent la production cumulée des villes et la science et la culture du joueur.

## Décisions

Les colons en expansion demandent au moteur de Civ VI un trajet vers le site choisi. Ils évitent les destinations déjà demandées par les bâtisseurs et les personnages illustres du tour. Une destination qui bloque un colon est écartée pendant trois tours. Le bot vérifie la position et les points de mouvement (PM) après les ordres. Si une unité a avancé et dépensé des PM, il peut poursuivre son trajet. À destination, il tente la fondation, l'aménagement ou l'activation si le jeu l'autorise. Les lignes « PM » du journal indiquent le solde avant et après le déplacement. Une unité peut garder des PM si la prochaine case coûte trop cher. Les unités militaires en exploration restent pilotées par Civ VI.

Le bot utilise la commande de fermeture du jeu lorsqu'une découverte de merveille naturelle bloque les déplacements ou la fin du tour. Chaque fermeture est consignée dans le journal.

Le guerrier de départ compte dans le plafond de un guerrier vivant. Un remplacement est possible après perte. Un seul éclaireur et un seul frondeur peuvent être entretenus par ces choix de production. Les unités déjà présentes restent en place. Le bot privilégie un colon dès que la capitale peut le produire, tant que l’empire possède moins de sept villes et aucun colon libre. Les colons cherchent un site connu et tentent de fonder sur une case autorisée. Leur déplacement est rudimentaire, sans escorte ni planification des dangers. Une ville peut rester sans production faute de choix admissible.

L’éclaireur, le guerrier et le frondeur reçoivent des promotions disponibles et reprennent l’exploration automatique quand ils peuvent se déplacer. Le journal indique leur position et leur niveau. Ces unités ne restent donc plus en garnison permanente.

Le modèle choisit la production de la capitale parmi les options restantes. Les règles gèrent les colons, les bâtisseurs, les quartiers et les autres villes. Le bot recherche la Monnaie en priorité, vise une plateforme commerciale puis un marché et ne propose un campus que dans une ville possédant déjà une plateforme commerciale. Il privilégie les routes vers la capitale. Si possible, il transfère un commerçant libre de la capitale dans une ville pouvant la desservir. Les routes existantes arrivent à échéance normalement.

Les bâtisseurs en file comptent dans la cible d’un pour deux villes, arrondie au supérieur. Le bot privilégie les ressources visibles selon leurs rendements, leur exploitation et la distance. Les mines sans ressource ont une priorité réduite avant l’Apprentissage. Les bois et forêts tropicales sans ressource visible ni aménagement peuvent être coupés, au maximum une fois par tour pour l’empire. Le bot vérifie que la ville propriétaire a un chantier actif et un suivant en file avant la coupe, puis contrôle de nouveau la file.

Le bot vise les Eurêkas et inspirations liés aux aménagements. Lors des changements gratuits, il réévalue même les emplacements occupés en fonction des chantiers en cours, en file et prévus. Il cherche Colonisation pour les colons et Ilkum, Servage ou Travaux publics selon les cartes disponibles pour les bâtisseurs. Il ne paie pas pour changer de cartes. En Chefferie, Dieu-Roi aide à obtenir le panthéon si la foi stagne. Le journal vérifie les cartes au tour suivant.

Le bot choisit un panthéon selon les croyances disponibles et les aménagements. Il privilégie Magnus dans la capitale puis sa promotion Surplus logistique dès qu’un titre le permet. Il peut déplacer le gouverneur déjà présent, puis le réaffecter au tour suivant. Les émissaires rejoignent les cités-États rencontrées selon leur spécialité et les seuils de bonus. Les personnages illustres visent les cases d’activation signalées par le jeu. Les prophètes restent disponibles pour un choix manuel de religion.

Le bot peut acheter son premier commerçant ou une case, avec une limite d’un achat par tour et une réserve de 100 pièces. Il compare le gain de voisinage au prix et aux rendements perdus pour le quartier prévu. Il peut aussi acheter des ressources terrestres visibles à fort rendement. Le jeu affecte les citoyens et le journal signale les ressources travaillées. Le bot produit des commerçants selon la capacité disponible et choisit les routes selon leurs rendements. Le combat et la négociation des accords restent à développer.

Le journal distingue les ordres envoyés des observations du tour suivant. Une ville « libre » à la lecture peut recevoir une production dans le même tour. Pour contrôler le résultat, consulter sa ligne au tour suivant. Les quartiers terminés et les aménagements sont répétés à chaque observation. Le score tient compte de la croissance, des rendements, des variations du nombre de villes et de certains déblocages. Les objectifs du document reward_function_civ6_v2.md sont partiellement intégrés.

En mode manuel, le programme reprend le dernier modèle de python/checkpoints/live et enregistre deux mises à jour de 30 tours pour une session de 60. Un bloc incomplet est perdu en cas d’arrêt. Les anciennes archives sont conservées. Les modules historiques du mod Lua et du CNN ne sont pas requis.

## Commandes depuis python

    python -m training.train --live --lan --steps 60
    python -m training.train --live --solo-online --steps 60
    python -m training.train --probe
    python -m unittest discover -v

Le test Lua utilise lupa si installé. Le test de session simule les réponses du jeu et entraîne le vrai modèle dans un répertoire temporaire.

