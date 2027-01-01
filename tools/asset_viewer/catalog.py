"""Everything a module can show: items, buildings, props, plants, map icons,
troops and actions, put together from its text files and .brf packages.
"""
from __future__ import annotations

import re
import struct
from collections import Counter, defaultdict
from functools import lru_cache
from pathlib import Path

import numpy as np

import brf

ITEM_TYPES = {1: "horse", 2: "onehand", 3: "twohand", 4: "polearm", 5: "arrows", 6: "bolts", 7: "shield", 8: "bow",
              9: "crossbow", 10: "thrown", 11: "goods", 12: "head", 13: "body", 14: "foot", 15: "hand", 16: "pistol",
              17: "musket", 18: "bullets", 19: "animal", 20: "book"}
WEAPONS = ("onehand", "twohand", "polearm", "bow", "crossbow", "thrown", "pistol", "musket")
ADD_MESH, STRING = ("1964", "3812"), 3        # cur_item_add_mesh (and with_material); the tag of a text
KEEPS_HAIR = 0x01000000                       # on helmets
COVERS_HEAD, COVERS_BEARD = 0x80000000, 0x1000000000
HELD_LEFT = 0x100
HEAD, CALF_L, CALF_R, HAND_L, ITEM_L, HAND_R, ITEM_R = 9, 2, 5, 13, 14, 18, 19
FEMALE_FRAME = 10                             # body armour has its woman's shape in this frame
FIST_FRAME = 10                               # and a hand its closed one
CLOTH = {"texture": "", "flags": 0, "tint": [.62, .13, .11]}
MALE, FEMALE, UNDEAD = 0, 1, 2

BUILDING = re.compile(r"house|castle|town|tower|gate(?!way_sign)|keep|church|mosque|wall|tavern|stable|barn|winery|mill|"
                      r"smithy|hut|village|interior|dungeon|arena|passage|battlement|stair|square|prison|monastery|"
                      r"temple|bridge|roof|building|brewery|weavery|tannery|courtyard|well_|tunnel|fort|palace|harbour")
FURNITURE = re.compile(r"(^|_)(table|chair|bed|sofa|pillow|carpet|bench|stool|cupboard|shelf|shelves|cabinet|lamp|candle|"
                       r"fireplace|throne|bowl|plate|chest|basket|barrel|jug|pot|door|sign|lantern|torch|ladder)(_|$)")
BUILDING_KINDS = (("castle", r"castle|keep|battlement|tower|gate|fort|wall|palace|courtyard"),
                  ("inside", r"interior|dungeon|prison|passage|tavern"),
                  ("village", r"village|farm|hut|barn|mill|stable"), ("town", r"."))
PROP_KINDS = (("banner", r"banner|flag|tableau|heraldic"),
              ("siege", r"siege|belfry|trebuchet|catapult|ladder|mantlet|destroy|ram"),
              ("furniture", FURNITURE.pattern),
              ("nature", r"tree|rock|stone|earth|bush|plant|water|snow|wood_log|valley"), ("other", r"."))


def kind_of(name: str, kinds: tuple) -> str:
    return next(k for k, pattern in kinds if re.search(pattern, name))


def pretty(name: str) -> str:
    return name.replace("_", " ").strip()


def read_words(path: Path) -> list:
    return path.read_text(encoding="utf-8", errors="replace").split()


class Catalog:
    def __init__(self, module: Path, game: Path):
        self.module, self.game = Path(module), Path(game)
        self.meshes: dict = {}
        self.materials: dict = {}
        self.skeletons: dict = {}
        self.animations: dict = {}
        self.package: dict = {}               # mesh -> its .brf
        self.broken: list = []                # packages that could not be read
        self._packages()
        self.groups = defaultdict(list)       # "house" -> house, house.1, house.2 (no far-away versions)
        for name in self.meshes:
            if ".lod" not in name.lower():
                self.groups[re.sub(r"\.\d*$", "", name)].append(name)
        self.textures = self._textures()
        self.names = self._names()
        self.items = self._items()
        self.item_ids = list(self.items)
        self.factions = self._factions()
        self.skins = self._skins()
        self.troops = self._troops()
        self.used_by = defaultdict(list)
        for key, troop in self.troops.items():
            for item in dict.fromkeys(troop["items"]):
                self.used_by[item].append(key)
        self.props, self.plants, self.icons = self._props(), self._plants(), self._icons()
        self.actions = self._actions()

    # ---- files
    def _packages(self) -> None:
        for line in (self.module / "module.ini").read_text(encoding="utf-8", errors="replace").splitlines():
            m = re.match(r"\s*load_(mod_|module_)?resource\s*=\s*(\S+)", line, re.I)
            if not m:
                continue
            path = (self.module / "Resource" if m[1] else self.game / "CommonRes") / (m[2] + ".brf")
            try:
                got = brf.read(path)
            except (OSError, ValueError, struct.error) as exc:
                self.broken.append("%s: %s" % (path.name, exc))
                continue
            # The mod loads its own packages before the game's: the first of a name counts.
            for name, mesh in got.meshes.items():
                if name not in self.meshes:
                    self.meshes[name], self.package[name] = mesh, path.name
            for mine, new in ((self.materials, got.materials), (self.skeletons, got.skeletons),
                              (self.animations, got.animations)):
                for name, thing in new.items():
                    mine.setdefault(name, thing)

    def _textures(self) -> dict:
        found: dict = {}
        for folder in (self.game / "Textures", self.module / "Textures"):       # the module's own ones win
            if folder.is_dir():
                found.update({p.stem.lower(): p for p in folder.rglob("*") if p.suffix.lower() == ".dds"})
        return found

    def _names(self) -> dict:
        """Turkish names, where the module has them."""
        names: dict = {}
        for file in ("item_kinds", "troops", "factions"):
            path = self.module / "languages" / "tr" / (file + ".csv")
            if path.is_file():
                for line in path.read_text(encoding="utf-8-sig", errors="replace").splitlines():
                    key, _, text = line.partition("|")
                    if text and not key.endswith("_pl"):
                        names.setdefault(key, text.strip())
        return names

    # ---- lists
    def _items(self) -> dict:
        items: dict = {}
        strings = [text.split(" ", 1)[1] for text in
                   (self.module / "strings.txt").read_text(encoding="utf-8", errors="replace").splitlines()[2:] if " " in text]
        item: dict = {}
        for line in (self.module / "item_kinds1.txt").read_text(encoding="utf-8", errors="replace").splitlines():
            if not line.startswith(" itm_"):
                self._added(item, line.split(), strings)
                continue
            t = line.split()
            n = int(t[3])
            meshes = [(t[4 + 2 * i], int(t[5 + 2 * i])) for i in range(n)]
            rest = t[4 + 2 * n:]
            flags = int(rest[0])
            keys = ("price", "modifiers", "weight", "abundance", "head", "body", "leg", "difficulty", "hp", "speed",
                    "missile_speed", "reach", "ammo", "thrust", "swing")
            stats = {k: float(v) for k, v in zip(keys, rest[2:])}
            stats.pop("modifiers")
            stats["price"] = int(stats["price"])
            items[t[0]] = {"id": t[0], "name": pretty(t[1]), "type": ITEM_TYPES.get(flags & 255, "other"), "flags": flags,
                           # the top bits say when a mesh is used: 0 in the hand, 1 inventory, 2 flying, 3 carried
                           "mesh": next((m for m, bits in meshes if not bits >> 60), meshes[0][0] if meshes else ""),
                           "meshes": list(dict.fromkeys(m for m, _ in meshes)), "added": [], "stats": stats}
            item = items[t[0]]
        return items

    def _added(self, item: dict, words: list, strings: list) -> None:
        """Pieces an item's script puts on when it is made, such as the pole under a flag."""
        for i, word in enumerate(words[:-2]):
            if word in ADD_MESH and words[i + 2].isdigit() and int(words[i + 2]) >> 56 == STRING:
                number = int(words[i + 2]) & 0xFFFFFFFF
                mesh = strings[number].replace("{!}", "").strip() if number < len(strings) else ""
                if mesh in self.groups and mesh not in item["added"]:
                    item["added"].append(mesh)

    def item_parts(self, thing: dict, **more) -> list:
        return [p for m in [thing["mesh"], *thing["added"]] for p in self.whole(m, **more)]

    def _factions(self) -> list:
        text = (self.module / "factions.txt").read_text(encoding="utf-8", errors="replace")
        return [(m[1], pretty(m[2])) for m in re.finditer(r"(fac_\S+) (\S+) ", text)]

    def _troops(self) -> dict:
        lines = (self.module / "troops.txt").read_text(encoding="utf-8", errors="replace").splitlines()
        troops: dict = {}
        for i, line in enumerate(lines):
            if not line.startswith("trp_"):
                continue
            t = line.split()
            flags, faction = int(t[4]), int(t[7])
            worn = [int(v) for v in lines[i + 1].split()[::2]]
            face = [int(v) for v in lines[i + 5].split()[:4]]
            sex = flags & 15
            troops[t[0]] = {"id": t[0], "name": pretty(t[1]), "flags": flags, "skin": sex if sex < len(self.skins) else 0,
                            "faction": faction, "level": int(lines[i + 2].split()[-1]),
                            "items": [self.item_ids[v] for v in worn if 0 <= v < len(self.item_ids)], "face": face,
                            "type": "hero" if flags & 16 else "woman" if sex else "soldier"}
        return troops

    def _props(self) -> dict:
        props: dict = {}
        for line in (self.module / "scene_props.txt").read_text(encoding="utf-8", errors="replace").splitlines():
            t = line.split()
            if len(t) >= 5 and t[0].startswith("spr_") and t[3] in self.groups:
                name = t[0][4:]
                house = bool(BUILDING.search(name)) and not FURNITURE.search(name) and not re.search(PROP_KINDS[0][1] + "|barrier|belfry", name)
                props[t[0]] = {"id": t[0], "name": pretty(name), "mesh": t[3], "building": house,
                               "type": kind_of(name, BUILDING_KINDS if house else PROP_KINDS)}
        return props

    def _plants(self) -> dict:
        path = self.module / "Data" / "flora_kinds.txt"
        path = path if path.is_file() else self.game / "Data" / "flora_kinds.txt"
        plants, kind = {}, ""
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines()[1:]:
            t = line.split()
            if not t:
                continue
            if not line[0].isspace():
                kind = t[0]
            elif t[0] in self.groups:
                plants.setdefault(t[0], {"id": t[0], "name": pretty(t[0]), "mesh": t[0],
                                         "type": kind_of(kind + " " + t[0], (("grass", "grass|flower|fern|weed|wheat"), ("bush", "bush|thorn|shrub|plant|cactus|grape"),
                                                                ("rock", "rock|stone"), ("tree", ".")))})
        return plants

    def _icons(self) -> dict:
        icons: dict = {}
        for line in (self.module / "map_icons.txt").read_text(encoding="utf-8", errors="replace").splitlines():
            t = line.split()
            if len(t) >= 8 and t[2] in self.groups:
                icons[t[0]] = {"id": t[0], "name": pretty(t[0]), "mesh": t[2],
                               "type": kind_of(t[0], (("place", "town|castle|village|camp|bridge|ruin"), ("banner", "banner|flag"),
                                                      ("figure", ".")))}
        return icons

    def _actions(self) -> dict:
        lines = (self.module / "actions.txt").read_text(encoding="utf-8", errors="replace").splitlines()[1:]
        actions: dict = {}
        now = None
        for line in lines:
            t = line.split()
            if len(t) == 4:
                now = actions.setdefault(t[0], {"id": t[0], "name": pretty(t[0]), "parts": []})
            elif len(t) > 4 and now and t[1] in self.animations:
                if int(t[3]) > int(t[2]):
                    now["parts"].append([t[1], int(t[2]), int(t[3]), max(.05, float(t[0]))])
        kinds = (("death", "fall|death|strike_fall"), ("ride", r"ride|rider|horse|mount"), ("defend", "defend|parr|block|shield"),
                 ("attack", "ready|release|strike|kick|lancer|spearwall|reload|cancel"),
                 ("walk", "walk|run|turn|jump|crouch|swim"), ("life", "."))
        out = {}
        for key, action in actions.items():
            if action["parts"]:
                bones = len(self.animations[action["parts"][0][0]].turns)
                action["skeleton"] = self.skeleton_of(bones)
                action["type"] = "horse" if action["skeleton"] == "skel_horse" else kind_of(key, kinds)
                out[key] = action
        return out

    def skeleton_of(self, bones: int) -> str:
        return next((s.name for s in self.skeletons.values() if len(s.bones) == bones), "skel_human")

    def _skins(self) -> list:
        words = iter(read_words(self.module / "skins.txt")[3:])

        def take(n):
            return [next(words) for _ in range(n)]

        def count():
            return int(next(words))
        skins = []
        for _ in range(count()):
            name, _flags, body, calf, hand, head = take(6)
            keys = [(int(k[1]), float(k[3]), float(k[4])) for k in (take(6) for _ in range(count()))]
            hairs, beards, _, _ = (take(count()) for _ in range(4))
            faces = []
            for _ in range(count()):
                face, colour, n_hair, n_colours = take(4)
                take(int(n_hair))
                faces.append((face, int(colour), [int(c) for c in take(int(n_colours))]))
            take(2 * count())
            skeleton, scale = take(2)
            take(2)
            for _ in range(count()):
                take(2)
                take(2 * count())
            skins.append({"name": name, "body": body, "calf": calf, "hand": hand, "head": head, "keys": keys, "hairs": hairs,
                          "beards": beards, "faces": faces, "skeleton": skeleton, "scale": float(scale)})
        return skins

    # ---- what the page asks for
    def overview(self) -> dict:
        def row(key, thing, kind):
            return [key, thing["name"], self.names.get(key, ""), thing["type"], kind]
        buildings = [p for p in self.props.values() if p["building"]]
        props = [p for p in self.props.values() if not p["building"]]
        troops = []
        for key, troop in self.troops.items():
            name = self.factions[troop["faction"]] if troop["faction"] < len(self.factions) else ("", "")
            troops.append(row(key, troop, [name[1], self.names.get(name[0]) or name[1]]))
        return {"module": self.module.name, "broken": self.broken,
                "actions": {k: v["parts"] for k, v in self.actions.items()}, "lists": {
            "items": [row(k, v, "") for k, v in self.items.items() if v["mesh"] in self.groups and k != "itm_no_item"],
            "troops": troops,
            "buildings": [row(p["id"], p, "") for p in buildings], "props": [row(p["id"], p, "") for p in props],
            "plants": [row(k, v, "") for k, v in self.plants.items()], "icons": [row(k, v, "") for k, v in self.icons.items()],
            "actions": [row(k, v, "") for k, v in self.actions.items()],
            "meshes": [[k, k, "", "mod" if self.package[v[0]] in self.own_packages() else "game", self.package[v[0]]]
                       for k, v in sorted(self.groups.items()) if k]}}

    @lru_cache(maxsize=1)
    def own_packages(self) -> set:
        folder = self.module / "Resource"
        return {p.name for p in folder.iterdir()} if folder.is_dir() else set()

    def part(self, mesh: str, **more) -> dict:
        m = self.meshes[mesh]
        mat = self.materials.get(more.pop("material", None) or m.material)
        part = {"mesh": mesh, "rigged": bool(m.rig), "points": len(m.points), "faces": len(m.faces),
                "package": self.package[mesh], "material": mat.name if mat else m.material, **more}
        if mat:
            part.update(flags=mat.flags & 0xFFFFFFFF, shader=mat.shader, texture=self.texture(mat.diffuse),
                        bump=self.texture(mat.bump), shine=round(float(mat.specular[0]), 2), gloss=[round(float(c), 3) for c in mat.specular[1:]])
            if part["texture"] and self.clear(part["texture"]):
                part.update(CLOTH)              # the game paints the owner's banner on this one
        return part

    def texture(self, name: str) -> str:
        stem = Path(name).stem.lower()
        return stem if stem in self.textures else ""

    @lru_cache(maxsize=None)
    def clear(self, texture: str) -> bool:
        """A picture with nothing on it."""
        data = self.textures[texture].read_bytes()
        if data[84:88] != b"DXT5":
            return False
        height, width = struct.unpack_from("<II", data, 12)
        alpha = np.frombuffer(data[128:128 + (width + 3) // 4 * ((height + 3) // 4) * 16], "u1").reshape(-1, 16)[:, :2]
        return not alpha.any()

    def whole(self, name: str, **more) -> list:
        """A thing with all its pieces."""
        return [self.part(m, **more) for m in self.groups.get(name, [])]

    def model(self, kind: str, key: str, worn: bool = False, skin: int = MALE, dice: int = 0) -> dict:
        if kind == "items":
            return self._item_model(key, worn, skin)
        if kind == "troops":
            return self._troop_model(key, dice)
        if kind == "actions":
            action = self.actions[key]
            if action["skeleton"] == "skel_horse":
                horse = next(i for i in self.items.values() if i["type"] == "horse")
                out = self._item_model(horse["id"], False, MALE)
            else:
                out = {"parts": self.body(skin, [], None), "skeleton": "skel_human"}
            return {**out, "action": key, "info": {"parts": action["parts"]}}
        if kind == "meshes":
            parts = self.whole(key)
            return {"parts": parts, "skeleton": self._rig_of(parts), "info": {}}
        thing = {"buildings": self.props, "props": self.props, "plants": self.plants, "icons": self.icons}[kind][key]
        return {"parts": self.whole(thing["mesh"]), "skeleton": None, "info": {"mesh": thing["mesh"]}}

    def _rig_of(self, parts: list):
        if not any(p["rigged"] for p in parts):
            return None
        bones = [b for p in parts for b, _ in self.meshes[p["mesh"]].rig]
        horse = self.skeletons.get("skel_horse")
        return "skel_horse" if horse and max(bones) >= len(self.skeletons["skel_human"].bones) else "skel_human"

    def _item_model(self, key: str, worn: bool, skin: int) -> dict:
        item = self.items[key]
        info = {"stats": item["stats"], "mesh": item["mesh"], "meshes": item["meshes"], "used_by": self.used_by.get(key, []),
                "wearable": item["type"] in WEAPONS + ("head", "body", "foot", "hand", "shield")}
        if worn and info["wearable"]:
            return {"parts": self.body(skin, [key], None), "skeleton": "skel_human", "action": "stand_man", "info": info}
        parts = self.item_parts(item)
        if item["type"] == "hand":
            parts += self.whole(self.other_side(item["mesh"]), beside=.16)
        if item["type"] == "horse":
            return {"parts": parts, "skeleton": "skel_horse", "action": "horse_stand", "info": info}
        if item["type"] == "head":              # made for the head's bone: put it there, the right way up
            return {"parts": [{**p, "bone": HEAD} if not p["rigged"] else p for p in parts], "skeleton": "skel_human", "info": info}
        return {"parts": parts, "skeleton": None, "info": info, "up": item["type"] in WEAPONS + ("shield", "hand", "arrows", "bolts")}

    def other_side(self, mesh: str) -> str:
        return re.sub(r"L$", "R", re.sub(r"_l$", "_r", mesh))

    def outfit(self, troop: dict, dice: int = 0) -> list:
        """One thing for each place on the body; another throw of the dice gives another one."""
        by = defaultdict(list)
        for key in dict.fromkeys(troop["items"]):
            kind = self.items[key]["type"]
            by["weapon" if kind in WEAPONS else kind].append(key)
        picked = [by[k][dice % len(by[k])] for k in ("head", "body", "foot", "hand", "weapon") if by[k]]
        held = next((self.items[k] for k in picked if self.items[k]["type"] in WEAPONS), None)
        if by["shield"] and (held is None or held["type"] in ("onehand", "polearm", "thrown")):
            picked.append(by["shield"][dice % len(by["shield"])])
        return picked

    def _troop_model(self, key: str, dice: int) -> dict:
        troop = self.troops[key]
        faction = self.factions[troop["faction"]] if troop["faction"] < len(self.factions) else ("", "")
        picked = self.outfit(troop, dice)
        return {"parts": self.body(troop["skin"], picked, troop["face"]), "skeleton": "skel_human", "action": "stand_man",
                "scale": self.skins[troop["skin"]]["scale"],
                "info": {"items": list(dict.fromkeys(troop["items"])), "picked": picked, "level": troop["level"],
                         "faction": [faction[1], self.names.get(faction[0], "")]}}

    def body(self, skin: int, items: list, face: list | None) -> list:
        s = self.skins[skin if skin < len(self.skins) else 0]
        woman = skin != MALE
        code = face[0] if face else 1
        face_no = min(code >> 12 & 63, len(s["faces"]) - 1)
        material, colour, hair_colours = s["faces"][face_no]
        on = {"head": None, "body": None, "foot": None, "hand": None}
        held = []
        for key in items:
            item = self.items[key]
            if item["type"] in on:
                on[item["type"]] = item
            else:
                held.append(item)
        parts: list = []
        armour, helmet, flesh = on["body"], on["head"], rgb(colour)
        if armour:
            parts += self.item_parts(armour, item=armour["id"], **({} if self.meshes_rigged(armour["mesh"]) else {"bone": 8}),
                                **({"frame": FEMALE_FRAME} if woman else {}))
        else:
            parts += self.whole(s["body"], tint=flesh)
        if on["foot"]:
            foot = on["foot"]["mesh"]
            if self.meshes_rigged(foot):
                parts += self.whole(foot, item=on["foot"]["id"])
            else:
                parts += self.whole(foot, item=on["foot"]["id"], bone=CALF_L) + \
                    self.whole(self.other_side(foot), item=on["foot"]["id"], bone=CALF_R)
        else:
            parts += self.whole(s["calf"], bone=CALF_L, tint=flesh) + \
                self.whole(self.other_side(s["calf"]), bone=CALF_R, tint=flesh)
        hand = on["hand"]["mesh"] if on["hand"] else s["hand"]
        more = {"item": on["hand"]["id"]} if on["hand"] else {"tint": flesh}
        for name, bone, side in ((hand, HAND_L, True), (self.other_side(hand), HAND_R, False)):
            closed = {"frame": FIST_FRAME} if any(self.in_left(i) == side for i in held) else {}
            parts += self.whole(name, bone=bone, **more, **closed)
        if not (helmet and helmet["flags"] & COVERS_HEAD):
            words = ",".join(str(w) for w in face[:3]) if face else ""
            parts += self.whole(s["head"], bone=HEAD, material=material, face="%d:%s" % (self.skins.index(s), words))
            hair, beard = code & 63, code >> 6 & 63
            share = (code >> 24 & 63) / 63 * max(0, len(hair_colours) - 1)
            tint = rgb(hair_colours[round(share)]) if hair_colours else [1, 1, 1]
            if 0 < hair <= len(s["hairs"]) and not (helmet and not helmet["flags"] & KEEPS_HAIR):
                parts += self.whole(s["hairs"][hair - 1], bone=HEAD, tint=tint)
            if 0 < beard <= len(s["beards"]) and not (helmet and helmet["flags"] & COVERS_BEARD):
                parts += self.whole(s["beards"][beard - 1], bone=HEAD, tint=tint)
        if helmet:
            rigged = self.meshes_rigged(helmet["mesh"])
            parts += self.item_parts(helmet, item=helmet["id"], **({} if rigged else {"bone": HEAD}))
        for item in held:
            parts += self.item_parts(item, item=item["id"], held=True, bone=ITEM_L if self.in_left(item) else ITEM_R)
        return parts

    @staticmethod
    def in_left(item: dict) -> bool:
        return item["type"] == "shield" or item["flags"] & 0xF00 == HELD_LEFT

    def meshes_rigged(self, name: str) -> bool:
        return any(self.meshes[m].rig for m in self.groups.get(name, []))

    # ---- what the graphics card wants
    def geometry(self, name: str, frame: int = -1, face: str = "") -> bytes:
        """Counts and box, then points (44 bytes each) and triangles."""
        m = self.meshes[name]
        points, normals = m.points, m.vertex["normal"]
        if frame >= 0:
            points, normals = next(((p, n) for t, p, n in m.frames if t == frame), (points, normals))
        if face:
            points = self._face(m, face)
        v = m.vertex
        out = np.zeros(len(v), [("p", "<f4", 3), ("n", "<f4", 3), ("uv", "<f4", 2), ("c", "u1", 4), ("b", "u1", 4), ("w", "u1", 4)])
        if len(v):
            out["p"] = points[v["point"]]
            out["n"] = normals if len(normals) == len(v) else v["normal"]
            out["uv"][:, 0], out["uv"][:, 1] = v["uv"][:, 0], 1 - v["uv"][:, 1]       # the file counts from the bottom
            out["c"] = np.ascontiguousarray(v["colour"]).view("u1").reshape(-1, 4)[:, [2, 1, 0, 3]]
        if m.rig and len(v):
            weights = np.zeros((len(points), 64), np.float32)
            for bone, pairs in m.rig:
                weights[pairs["point"], bone] = pairs["weight"]
            best = np.argsort(-weights, axis=1)[:, :4]
            share = np.take_along_axis(weights, best, 1)
            share /= np.maximum(share.sum(1, keepdims=True), 1e-6)
            out["b"], out["w"] = best[v["point"]], np.round(share * 255)[v["point"]]
        faces = m.faces
        if self.half(m):
            other = out.copy()
            other["p"][:, 0] *= -1
            other["n"][:, 0] *= -1
            if "head" in name:                  # the picture has the whole face, the model its right half
                other["uv"][:, 0] = 1 - other["uv"][:, 0]
            faces = np.concatenate([faces, faces[:, ::-1] + len(out)])
            out = np.concatenate([out, other])
        used = out["p"] if len(out) else np.zeros((1, 3), np.float32)
        return struct.pack("<II6f", len(out), faces.size, *used.min(0), *used.max(0)) + out.tobytes() + faces.astype("<u4").tobytes()

    @staticmethod
    def half(m: brf.Mesh) -> bool:
        """Heads and beards are kept as one half; the game mirrors them."""
        return bool(re.search("head|beard", m.name)) and len(m.points) > 0 and not m.rig \
            and m.points[:, 0].min() > -.003 and m.points[:, 0].max() > .02

    def _face(self, head: brf.Mesh, face: str) -> np.ndarray:
        skin, _, words = face.partition(":")
        keys = self.skins[int(skin)]["keys"]
        points = head.points.copy()
        shapes = {t: p for t, p, _ in head.frames}
        word = [int(w) for w in words.split(",")] if words else []
        for i, (time, low, high) in enumerate(keys):
            if time in shapes and word and i < 42:
                value = word[1 + i // 21] >> 3 * (i % 21) & 7
                points += (shapes[time] - head.points) * (low + (high - low) * value / 7)
        return points

    def skeleton(self, name: str) -> dict:
        bones = self.skeletons[name].bones
        rest = self.pose(bones, [b.matrix for b in bones])
        return {"names": [b.name for b in bones], "parents": [b.parent for b in bones],
                "rest": [m.T.ravel().round(5).tolist() for m in rest],
                "back": [np.linalg.inv(m).T.ravel().round(5).tolist() for m in rest]}

    @staticmethod
    def pose(bones: list, local: list) -> list:
        world: list = []
        for bone, m in zip(bones, local):
            world.append(m if bone.parent < 0 else world[bone.parent] @ m)
        return world

    def motion(self, name: str, first: int, last: int) -> bytes:
        """Where every bone is in every frame: frames, bones, then matrices."""
        a = self.animations[name]
        bones = self.skeletons[self.skeleton_of(len(a.turns))].bones
        frames = np.arange(first, min(last, first + 900) + 1, dtype=np.float32)
        world = np.zeros((len(bones), len(frames), 4, 4), np.float32)
        for i, (bone, turn) in enumerate(zip(bones, a.turns)):
            local = np.tile(bone.matrix, (len(frames), 1, 1))
            local[:, :3, :3] = matrices(between(turn["frame"], turn["q"], frames, True))
            if i == 0 and len(a.moves):
                local[:, :3, 3] += between(a.moves["frame"], a.moves["p"], frames, False)
            world[i] = local if bone.parent < 0 else world[bone.parent] @ local
        flat = world.transpose(1, 0, 3, 2).astype("<f4")
        return struct.pack("<II", len(frames), len(bones)) + flat.tobytes()


def rgb(colour: int) -> list:
    return [round((colour >> s & 255) / 255, 3) for s in (16, 8, 0)]


def between(times, values, at, turning: bool) -> np.ndarray:
    """Values for the frames between the written ones."""
    if not len(times):
        return np.tile(np.array([0, 0, 0, 1] if turning else [0, 0, 0], np.float32), (len(at), 1))
    after = np.clip(np.searchsorted(times, at), 0, len(times) - 1)
    before = np.clip(np.where(times[after] <= at, after, after - 1), 0, len(times) - 1)
    span = np.maximum(times[after] - times[before], 1)
    share = np.clip((at - times[before]) / span, 0, 1)[:, None]
    a, b = values[before], values[after]
    if turning:
        b = np.where((a * b).sum(1, keepdims=True) < 0, -b, b)
    return a + (b - a) * share


def matrices(q: np.ndarray) -> np.ndarray:
    x, y, z, w = (q / np.maximum(np.linalg.norm(q, axis=1, keepdims=True), 1e-9)).T
    return np.stack([np.stack(r, 1) for r in (
        (1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)),
        (2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)),
        (2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)))], 1)


def counts(catalog: Catalog) -> dict:
    return {k: dict(Counter(row[3] for row in v)) for k, v in catalog.overview()["lists"].items()}
