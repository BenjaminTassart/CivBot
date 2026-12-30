import socket
import logging

logger = logging.getLogger("CivBot.TunerClient")

class TunerClient:
    """
    Client TCP pour communiquer avec le port FireTuner (4318) de Civilization VI.
    Permet d'injecter du code Lua en temps réel dans le jeu.
    """
    def __init__(self, host: str = "127.0.0.1", port: int = 4318):
        self.host = host
        self.port = port

    def send_action(self, action_type: str, action_id: int) -> bool:
        """Envoie l'action choisie au jeu sous forme d'événement LuaEvents."""
        cmd = f'LuaEvents.CivBot_ExecuteAction("{action_type}", {action_id})'
        return self.send_command(cmd)

    def send_command(self, command_string: str) -> bool:
        """Envoie une commande Lua brute au port FireTuner."""
        try:
            b_command = command_string.encode("utf-8")
            command_prefix = b"CMD:0:"
            delimiter = b"\x00"
            message = command_prefix + b_command + delimiter
            
            # Header du protocole FireTuner (longueur sur 1 octet + octets fixes)
            message_length = len(message).to_bytes(1, byteorder="little")
            message_header = message_length + b"\x00\x00\x00\x03\x00\x00\x00"
            data = message_header + message

            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            sock.settimeout(2.0)
            sock.connect((self.host, self.port))
            sock.sendall(data)
            sock.close()
            logger.info(f"Commande Tuner envoyee : {command_string}")
            return True
        except ConnectionRefusedError:
            logger.error("Connexion refusee sur le port 4318. Verifiez que l'option Tuner est activee dans Civ6.")
            return False
        except Exception as e:
            logger.error(f"Erreur de communication Tuner : {e}")
            return False
