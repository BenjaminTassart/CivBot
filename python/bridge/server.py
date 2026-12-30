"""
server.py — Serveur TCP asynchrone (asyncio)

Reçoit l'état du jeu depuis le mod Lua et renvoie les actions de l'agent RL.
Utilise asyncio pour gérer plusieurs connexions sans bloquer.

Architecture :
    Lua (client TCP) → serveur asyncio → GameState → agent RL → action → Lua
"""

import asyncio
import json
import logging
from typing import Optional, Callable, Awaitable

from bridge.protocol import decode_game_state, encode_action, encode_pass, GameState
from training.config import HOST, PORT, BUFFER_SIZE, CONNECTION_TIMEOUT

logger = logging.getLogger("CivBot.Server")


# ============================================================
# Type callbacks
# ============================================================

# Callable qui prend un GameState et retourne (action_type, action_id)
ActionCallback = Callable[[GameState], Awaitable[tuple[str, int]]]


# ============================================================
# Gestionnaire de connexion
# ============================================================

class GameBridgeHandler:
    """
    Gère une connexion persistante avec un client Lua (= une instance de Civ6).
    """

    def __init__(
        self,
        reader: asyncio.StreamReader,
        writer: asyncio.StreamWriter,
        action_callback: ActionCallback,
        instance_id: int = 0,
    ):
        self.reader = reader
        self.writer = writer
        self.action_callback = action_callback
        self.instance_id = instance_id
        self._buffer = b""
        self.turns_processed = 0
        self.last_state: Optional[GameState] = None

        addr = writer.get_extra_info("peername")
        logger.info(f"[Instance {instance_id}] Connexion Lua établie depuis {addr}")

    async def handle(self):
        """Boucle principale : reçoit un état par tour, répond avec une action."""
        try:
            while True:
                # Lire jusqu'au délimiteur \n
                try:
                    raw = await asyncio.wait_for(
                        self.reader.readline(),
                        timeout=CONNECTION_TIMEOUT,
                    )
                except asyncio.TimeoutError:
                    logger.warning(f"[Instance {self.instance_id}] Timeout — connexion Lua perdue ?")
                    break

                if not raw:
                    logger.info(f"[Instance {self.instance_id}] Lua a fermé la connexion")
                    break

                # Décoder l'état
                raw_str = raw.decode("utf-8").strip()
                game_state = decode_game_state(raw_str)

                if game_state is None:
                    logger.error(f"[Instance {self.instance_id}] JSON invalide reçu, PASS forcé")
                    await self._send_pass()
                    continue

                self.turns_processed += 1
                logger.debug(
                    f"[Instance {self.instance_id}] Tour {game_state.turn} | "
                    f"{len(game_state.cities)} cité(s)"
                )

                # Calculer l'action via le callback (agent RL)
                try:
                    action_type, action_id = await self.action_callback(game_state)
                except Exception as e:
                    logger.error(f"[Instance {self.instance_id}] Erreur agent : {e}, PASS forcé")
                    await self._send_pass()
                    continue

                # Envoyer la réponse
                await self._send_action(action_type, action_id)
                self.last_state = game_state

        except ConnectionResetError:
            logger.info(f"[Instance {self.instance_id}] Connexion réinitialisée par Lua")
        finally:
            self.writer.close()
            logger.info(f"[Instance {self.instance_id}] {self.turns_processed} tours traités")

    async def _send_action(self, action_type: str, action_id: int):
        encoded = encode_action(action_type, action_id) + "\n"
        self.writer.write(encoded.encode("utf-8"))
        await self.writer.drain()

    async def _send_pass(self):
        encoded = encode_pass() + "\n"
        self.writer.write(encoded.encode("utf-8"))
        await self.writer.drain()


# ============================================================
# Serveur TCP principal
# ============================================================

class CivBotServer:
    """
    Serveur TCP qui accepte plusieurs instances de Civ6 en parallèle.
    Chaque instance a son propre agent RL ou partage le même modèle.
    """

    def __init__(self, action_callback: ActionCallback, host: str = HOST, port: int = PORT):
        self.action_callback = action_callback
        self.host = host
        self.port = port
        self._server: Optional[asyncio.Server] = None
        self._instance_counter = 0
        self._active_handlers: list[GameBridgeHandler] = []

    async def start(self):
        """Démarre le serveur TCP et accepte les connexions entrant."""
        self._server = await asyncio.start_server(
            self._handle_connection,
            self.host,
            self.port,
        )
        addr = self._server.sockets[0].getsockname()
        logger.info(f"[Server] CivBot serveur démarré sur {addr[0]}:{addr[1]}")
        logger.info(f"[Server] En attente de connexions Lua...")

        async with self._server:
            await self._server.serve_forever()

    async def _handle_connection(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter):
        """Callback appelé pour chaque nouvelle connexion Lua."""
        self._instance_counter += 1
        handler = GameBridgeHandler(
            reader=reader,
            writer=writer,
            action_callback=self.action_callback,
            instance_id=self._instance_counter,
        )
        self._active_handlers.append(handler)
        await handler.handle()
        self._active_handlers.remove(handler)

    def stop(self):
        if self._server:
            self._server.close()
            logger.info("[Server] Serveur arrêté")


# ============================================================
# Callback de test : agent aléatoire
# ============================================================

async def random_action_callback(game_state: GameState) -> tuple[str, int]:
    """Agent aléatoire pour tester le bridge sans vrai modèle RL."""
    import random
    from bridge.protocol import ActionType

    mask = game_state.action_mask
    legal_actions = [i for i, m in enumerate(mask) if m == 1]

    if not legal_actions:
        return ActionType.PASS, 0

    chosen_idx = random.choice(legal_actions)

    if chosen_idx == 0:
        return ActionType.PASS, 0

    # Simplification pour le test : toujours retourner l'index brut
    # En production, utiliser index_to_action() depuis protocol.py
    return ActionType.BUILD_BUILDING, chosen_idx - 1


# ============================================================
# Point d'entrée standalone (test du bridge sans RL)
# ============================================================

if __name__ == "__main__":
    logging.basicConfig(
        level=logging.DEBUG,
        format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
    )
    logger.info("Démarrage du serveur de test (agent aléatoire)...")
    server = CivBotServer(action_callback=random_action_callback)
    try:
        asyncio.run(server.start())
    except KeyboardInterrupt:
        logger.info("Arrêt demandé par l'utilisateur")
