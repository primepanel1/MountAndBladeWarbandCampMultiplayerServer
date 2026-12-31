"""Phase 7 shared-world protocol (Python 3 runtime). Poll path identical to Phase 5.

NOT Module System source.

Vanilla Warband can only HTTP GET via send_message_to_url. The poll only
tells a player about invites and battles now; where the others are comes over
the link (link_server.py), one line per player.
Each instance reports its local player in the path:

  /warband/poll/{slot}/{x+bias}/{y+bias}/{n}

Response body (pipe-separated integers -> reg0+):

  15|other_x_fixed|other_y_fixed|other_n     apply remote party
  0                                       heartbeat, other not seen yet

CMD_APPLY_REMOTE must match module_constants.py rp_cmd_apply_remote.
"""

HTTP_HOST = "127.0.0.1"
HTTP_PORT = 27100
TCP_HOST = "127.0.0.1"
TCP_PORT = 27000

CMD_NONE = 0
CMD_APPLY_REMOTE = 15
CMD_FIGHT_INVITE = 16
CMD_FIGHT_READY = 17

DUEL_CHALLENGE = 1
DUEL_ACCEPT = 2
DUEL_DECLINE = 3

BATTLE_HOST = "127.0.0.1"
BATTLE_PORT = 7248
STATUS_PENDING = "pending"
STATUS_ACCEPTED = "accepted"
STATUS_DECLINED = "declined"

CMD_NAMES = {
    CMD_NONE: "NONE",
    CMD_APPLY_REMOTE: "APPLY_REMOTE",
    CMD_FIGHT_INVITE: "FIGHT_INVITE",
    CMD_FIGHT_READY: "FIGHT_READY",
}

POSITION_SCALE = 1000
COORD_BIAS = 1000000
POLL_PATH_SUFFIX = "/{reg1}/{reg2}/{reg3}/{reg4}/{reg5}/{reg6}/{reg7}"
# Player numbers. The world host is no player and stays clear of them.
# This is the one place that says how many there are: 64 were tried with the
# server alone, 32 with a real game. Never more than HOST_SLOT.
MAX_PLAYERS = 32
PLAYER_SLOTS = tuple(range(MAX_PLAYERS))
HOST_SLOT = 100
# In one battle. LitdumBattle.txt has more places than that: who lost his
# connection may come back before the old one is gone.
BATTLE_PLAYERS = 16


def letter(slot):
    """a..z, then aa, ab ..., for file and profile names."""
    n = int(slot)
    return (chr(96 + n // 26) if n >= 26 else "") + chr(97 + n % 26)


def slot_name(slot):
    return "player_" + letter(slot)


def encode_warband_body(integers, strings=None):
    parts = [str(int(v)) for v in integers]
    if strings:
        parts.extend(str(s) for s in strings)
    return "|".join(parts)


def map_to_fixed(x, y):
    return int(round(float(x) * POSITION_SCALE)), int(round(float(y) * POSITION_SCALE))


def fixed_to_map(x, y):
    return float(x) / POSITION_SCALE, float(y) / POSITION_SCALE
