"""Adaptateur FireTuner local pour une partie solo déjà chargée."""
import re
import random
import socket
import struct
import time
from pathlib import Path


class LiveGame:
    def __init__(self, items):
        self.items = items
        self.script = "\n".join(Path(__file__).with_name(name).read_text(encoding="utf-8-sig")
                                for name in ("strategy.lua","development.lua","empire.lua","capital.lua"))
        self.strategy = None
        self.decisions = []
        self.sock = None
        self.lan = False
        self.solo_online = False
        self.preset = False
        self.journal = None
        self.observer = None
        self.require_turn_one = False
        self.trace = None
        self.expand = False
        self.busy = False
        self.plan = ""
        self.disaster_context = None
        self.wonder_context = None
        self.can_invest = False
        self.economy = False
        self.pending_cut = -1

    def note(self, message):
        if self.journal:
            self.journal.write("  " + message)

    def configure_strategy(self, weights, seed):
        self.rng = random.Random(seed)
        if any(not re.fullmatch(r"[a-zA-Z0-9_]+", k) or not -4 <= v <= 4 for k,v in weights.items()):
            raise ValueError("Préférences de stratégie invalides")
        self.strategy = ",".join(f'["{k}"]={float(v)}' for k,v in weights.items())

    def decision(self, message):
        _, group, index, details = message.split()
        names, probs = [], []
        for pair in details.split(","):
            label, probability = pair.split("=")
            names.append(label)
            probs.append(float(probability))
        selected = int(index)-1
        if not 0 <= selected < len(names) or abs(sum(probs)-1) > .001:
            raise ValueError("Choix de stratégie invalide")
        self.decisions.append(dict(group=group, choices=names, probabilities=probs, selected=selected))
        self.note(f"IA {group} → {names[selected]} ({len(names)} options)")

    def close(self):
        if self.sock:
            self.sock.close()
            self.sock = None

    def _send(self, tag, msg):
        body = msg.encode() + b"\x00"
        self.sock.sendall(struct.pack("<II", len(body), tag) + body)

    def _receive(self):
        def exact(n):
            buf = bytearray()
            while len(buf) < n:
                part = self.sock.recv(n - len(buf))
                if not part:
                    raise ConnectionError("FireTuner déconnecté")
                buf.extend(part)
            return buf
        size, tag = struct.unpack("<II", exact(8))
        if size > 4_194_304:
            raise ConnectionError("Trame FireTuner invalide")
        return exact(size).rstrip(b"\x00").decode(errors="replace")

    def contexts(self):
        try:
            self.sock = socket.create_connection(("127.0.0.1", 4318), timeout=5)
        except OSError as exc:
            advice = ("Le LAN peut rendre FireTuner indisponible. "
                      "Pour jouer, charger une partie solo à la vitesse En ligne puis choisir 4."
                      if self.lan else
                      "Vérifier que la carte solo est chargée, que FireTuner est activé "
                      "et qu'aucun autre client ne l'utilise.")
            raise ConnectionError(f"FireTuner inaccessible sur 127.0.0.1:4318 ({exc}). {advice}") from exc
        self._send(4, "APP:")
        self._receive()
        self._send(4, "LSQ:")
        return self._receive()

    @staticmethod
    def find_context(contexts, name):
        match = re.search(r"(?:^|[:\0\s])(\d+)[\0\s:]+" + re.escape(name) + r"(?=[\0\s:]|$)", contexts)
        return int(match[1]) if match else None

    def _connect(self):
        contexts = self.contexts()
        self.context = self.find_context(contexts, "InGame")
        if self.context is None:
            raise ConnectionError(f"Contexte InGame introuvable dans {contexts[:300]!r}")
        self.disaster_context = self.find_context(contexts, "NaturalDisasterPopup")
        self.wonder_context = self.find_context(contexts, "NaturalWonderPopup")

    def command(self, mode, turn=-1, action=0):
        if self.sock is None:
            self._connect()
        catalog = "{" + ",".join(f'"{item}"' for item in self.items[1:]) + "}"
        # Les arguments viennent du catalogue local et du numéro de tour validé.
        call = (f'pcall(main,"{mode}",{int(turn)},{int(action)},{catalog},'
                f'{str(self.lan).lower()},{str(self.solo_online).lower()},{int(self.pending_cut)},'
                f'{str(self.preset).lower()})')
        config = ""
        if self.strategy is not None:
            draw = mode in ("act","explore") or (self.economy and mode=="invest")
            seed = self.rng.randrange(1,2147483647) if draw else 1
            config = f'\nstrategy={{seed={seed},economy={str(self.economy).lower()},weights={{{self.strategy}}}}}'
        code = self.script + config + f'\nlocal ok,r={call}\nprint("CIVRL|"..tostring(ok).."|"..tostring(r))'
        if self.observer:
            code = self.observer.prefix(mode) + code
        else:
            code = "local shadow\n" + code
        context = self.context
        if mode in ("disaster", "wonder"):
            context = self.wonder_context if mode == "wonder" else self.disaster_context
            if context is None:
                return "WAIT"
            code = """
            local function dismiss()
                if ContextPtr:IsHidden() or not Controls.Close or Controls.Close:IsHidden()
                    or not OnClose then return "WAIT" end
                OnClose()
                return "DISMISSED"
            end
            local ok,r=pcall(dismiss)
            print("CIVRL|"..tostring(ok).."|"..tostring(r))
            """
        result = self.execute(context, code, mode)
        if result == "WONDER":
            if self.wonder_context is None:
                self.close()
                self._connect()
            if self.command("wonder") != "DISMISSED":
                raise RuntimeError("Merveille naturelle bloquée. Vérifier la fenêtre NaturalWonderPopup.")
            self.note("Fenêtre de merveille naturelle fermée")
            return "WAIT"
        if result == "WAIT" and self.wonder_context is not None and mode not in ("wonder", "disaster"):
            if self.command("wonder") == "DISMISSED":
                self.note("Fenêtre de merveille naturelle fermée")
        return result

    def execute(self, context, code, mode):
        self._send(3, f"CMD:{context}:{code}")
        # Le jeu peut suspendre FireTuner pendant une transition diplomatique.
        # Attendre la réponse originale, sans renvoyer une commande incertaine.
        deadline = time.monotonic() + (10 if mode in ("read", "menu") else 120)
        while time.monotonic() < deadline:
            self.sock.settimeout(max(.1, deadline-time.monotonic()))
            msg = self._receive()
            if self.observer and msg.startswith("O") and "CIVOBS|" in msg:
                self.observer.receive(msg.split("CIVOBS|", 1)[1].strip())
                continue
            if msg.startswith("O") and "CIVACT|" in msg:
                message = msg.split("CIVACT|",1)[1].strip()
                if self.trace is not None:
                    self.trace.append([mode, message])
                if message.startswith("IA ") and self.strategy is not None:
                    self.decision(message)
                else:
                    self.note(message)
            if msg.startswith("O") and "CIVRL|" in msg:
                status, result = msg.split("CIVRL|", 1)[1].strip().split("|", 1)
                if status != "true":
                    raise RuntimeError(f"Erreur Lua dans {mode} : {result}")
                if result in ("MEETING","FOUNDING","END","ADVANCED"):
                    self.note(f"{mode} → {result}")
                return result
        raise TimeoutError(f"FireTuner sans réponse pour {mode}")

    def read(self, after=None, founding=False):
        waiting_city = False
        deadline = time.monotonic() + 120
        repeat_at = time.monotonic() + 6
        popup_at = time.monotonic() + 4
        retries = 0
        candidate = None
        relocation = None
        while time.monotonic() < deadline:
            mode = "start" if founding else ("poll" if after is not None or waiting_city else "read")
            if self.require_turn_one and mode == "start" and not relocation:
                reply = self.command(mode, 1)
            else:
                reply = self.command(*relocation) if relocation else self.command(mode)
            if reply.startswith("RELOCATE|") and founding and not relocation:
                _, turn, tile = reply.split("|")
                relocation = ("arrive", int(turn), int(tile))
                time.sleep(.8)
                continue
            if reply == "REST" and relocation and relocation[0] == "arrive":
                self.note("Déplacement du colon terminé, fondation au prochain tour")
                relocation = ("found", relocation[1] + 1, relocation[2])
                time.sleep(.5)
                continue
            if reply == "MEETING":
                print("Rencontre ou délégation terminée sans engagement.", flush=True)
                time.sleep(1.5)
                continue
            if reply == 'FOUNDING':
                relocation = None
                founding = False
                waiting_city = True
            if reply == "NO_CITY" and after is not None:
                raise RuntimeError("Capitale perdue. Partie arrêtée.")
            if reply in ("WAIT", "NO_CITY", "FOUNDING"):
                if reply == "WAIT" and after is not None and self.disaster_context is not None and time.monotonic() >= popup_at:
                    if self.command("disaster") == "DISMISSED":
                        self.note("Fenêtre de catastrophe naturelle fermée")
                    popup_at = time.monotonic() + 5
                if reply == "NO_CITY" and not waiting_city:
                    raise RuntimeError("Pas de capitale. Le mode --live peut la fonder sur place.")
                time.sleep(.5)
                continue
            values, mask, *extra = reply.split("|")
            turn, pop, surplus, gpt, feudal, guilds, food, prod, cult, sci, gold = map(float, values.split(","))
            if after is not None and turn == after:
                # Une notification peut annuler la demande de fin du tour.
                # Le contrôle Lua vérifie encore le tour et l'activité du joueur.
                if time.monotonic() >= repeat_at and retries < 2:
                    retries += 1
                    repeat_at = time.monotonic() + 10
                    print(f"Tour {after} toujours actif, nouvelle demande de fin ({retries}/2).")
                    self.command("retry", after)
                time.sleep(.5)
                continue
            # Au changement de tour, Civ VI peut publier le nouveau numéro
            # avant la croissance, les unités et les choix de production.
            if extra and (after is not None or waiting_city or founding):
                snapshot = (turn, pop, mask, extra[0], tuple(extra[2:3]), tuple(extra[4:6]))
                if candidate != snapshot:
                    candidate = snapshot
                    time.sleep(.35)
                    continue
            data = dict(turn=int(turn), gold_per_turn=gpt, action_mask=list(map(int, mask.split(","))),
                        n_actions=len(self.items), civics_unlocked={
                            "CIVIC_FEUDALISM": bool(feudal), "CIVIC_GUILDS": bool(guilds)},
                        cities=[dict(population=int(pop), food_surplus=surplus,
                                     yields=dict(food=food, production=prod, culture=cult,
                                                 science=sci, gold=gold))])
            if extra:
                cities, production, science, culture, warriors, settlers, expand, current = map(float, extra[0].split(","))
                self.expand, self.busy = bool(expand), bool(current)
                data["empire"] = dict(villes=int(cities), production=production, science=science,
                                      culture=culture, guerriers=int(warriors), colons=int(settlers),
                                      chantier=int(current))
                data["unlocks"] = list(filter(None,extra[1].split(",")))
                self.plan = extra[2] if len(extra)>2 else ""
                if len(extra)>3:
                    data["details"] = extra[3].split(";")
                    data["empire"]["batisseurs"] = next((int(s.split()[1]) for s in data["details"]
                                                          if s.startswith("Batisseurs ")), 0)
                    self.can_invest = any(s.startswith("Or ") for s in data["details"])
                if len(extra) >= 6:
                    count, food, production, gold = map(float, extra[5].split(","))
                    data["cities"][0].update(buildings=list(filter(None, extra[4].split(","))),
                                             neighbors=[count, food, production, gold])
                if self.journal:
                    self.journal.observe(data)
            if self.observer:
                self.observer.stable(data["turn"])
            return data
        raise TimeoutError("Tour bloqué. Vérifier les fenêtres et décisions en attente dans Civ VI.")

    def start(self, rng):
        return self.read(founding=True)

    def advance(self, turn, action):
        self.decisions = []
        name = self.items[action]
        if self.expand:
            if action != 0:
                raise ValueError("Un colon est déjà planifié")
            name, action = "UNIT_SETTLER", len(self.items)
        elif action == 0:
            name = self.plan or ("Chantier en cours" if self.busy else "Aucun choix admissible")
        print(f"Tour {turn}  {name}", flush=True)
        self.last_order = name
        self.note(f"Décision T{turn} — {name}")
        if self.can_invest and self.command("invest", turn, action if self.economy else 0) == "PURCHASE":
            # La production est recalculée par act après le traitement de l'achat.
            time.sleep(.65)
        result = self.command("act", turn, action)
        if result == "MEETING":
            time.sleep(1.5)
            result = self.command("act", turn, action)
        scripted = result.startswith("PLAN|")
        if scripted:
            _, order, expected_hash = result.split("|")
            self.note("Ordre capitale " + order)
            self.last_order = name = order
            action = int(expected_hash)
        elif result in ("IDLE", "BUSY"):
            self.last_order = name = "Chantier en cours" if result == "BUSY" else "Aucun choix admissible"
            self.note("Décision actualisée — " + name)
            action = 0
        elif result != ("BUILD" if action else "PASS"):
            raise RuntimeError("Action non confirmée, arrêt avant la fin du tour")
        # Laisser le jeu traiter les rencontres déclenchées par le mouvement
        # avant de demander la fin du tour. Ne jamais rejouer la production.
        phase = "explore"
        self.pending_cut = -1
        # Une scène diplomatique peut retarder la confirmation de la file.
        deadline = time.monotonic() + 90
        while time.monotonic() < deadline:
            time.sleep(.2)
            result = self.command(phase, turn, action)
            if phase in ("explore", "travel") and result.startswith("TRAVEL|"):
                phase = "travel"
                self.pending_cut = int(result.split("|")[1])
                time.sleep(.8)
                continue
            if phase == "explore" and result.startswith("CHOP|"):
                self.pending_cut = int(result.split("|")[1])
                result = "MOVING"
            if phase in ("verify", "finish") and result.startswith("CUT|"):
                self.pending_cut = -1
                phase, action = "postcut", int(result.split("|")[1])
                time.sleep(.8)
                continue
            if phase in ("explore", "travel") and result in ("READY", "MOVING"):
                phase = "verify" if scripted else "finish"
                if result == "MOVING":
                    time.sleep(1.5)
                continue
            if result == "END":
                if self.journal:
                    self.journal.orders[name] += 1
                data = self.read(after=turn)
                if self.journal and data["turn"] == turn + 1:
                    self.journal.turns += 1
                return data
            if result == "MEETING":
                time.sleep(1.5)
                continue
            if result != "WAIT":
                break
        raise RuntimeError(f"Production ou fin de tour non confirmée (T{turn}, {phase}, {result})")
