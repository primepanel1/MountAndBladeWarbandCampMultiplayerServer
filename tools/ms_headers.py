"""Fetch the public Module System headers and compiler this project builds with.

They belong to others, so they are not in this repo: they come from one fixed
commit of a public repository, and every file must have the checksum below.
"""
from __future__ import annotations

import concurrent.futures
import hashlib
import time
import urllib.parse
import urllib.request
from pathlib import Path

COMMIT = "8b7118a10444f11a8808b77f3ddf5097fd1fa656"
URL = ("https://raw.githubusercontent.com/diegoami/diplomacy-plus-for-warband/" + COMMIT
       + "/" + urllib.parse.quote("Module_system 1.165") + "/")
SHA256 = {
    "header_animations.py": "631761f29cae6e6c6b48d670983e9788c5d95cadb680a2e114b3091b98b3416e",
    "header_common.py": "98577fe644ea4789e603fb16d87862892f75adf1d43cea899941c095b81fc3ca",
    "header_dialogs.py": "9c5aef0e3e50f5d9c8c0367f73789cda563541d3386a6acc59d017df7ec00c83",
    "header_factions.py": "6ae6f6d19ea426cd99b68262726ddf8fdf46ad3aacac5aa460733460e2279038",
    "header_game_menus.py": "6cb7f81dff9b8c3ac41f03f32a1be1d419201903dba0c4367b5b488d1f6e35d7",
    "header_ground_types.py": "ea9f1470fcec230fb209ec0cfdb7ce7829aeaadf5fbfefec876ce367294b8320",
    "header_item_modifiers.py": "c4e13c763179e20db18b3b4b25031cb5020f009b4a6f62379921b112a88b0c77",
    "header_items.py": "4b349eb8cf807db172525aae2e15d12135968b8b34332f3137c1d540f1fea9a4",
    "header_map_icons.py": "b305804a87dcd980086cf7a65bc8aeefca8e9e360443194666e9dbcf105eb35f",
    "header_meshes.py": "38d4dbe4e45b647e2a67eec686fc512bbff5ac17102975382ecc5620c6a26dc4",
    "header_mission_templates.py": "645ce876a8292738acc89e4075a5a9a9af66943c0ccbe78715a5417b50e4f0f8",
    "header_mission_types.py": "c1d785a4e41d093fdc5068a4f6be021aa77acead918c160e3295f1f2f271ab47",
    "header_music.py": "4ebd98e8d8d021fa68eead3b79d159197e421a884b25f1545417572da9783f27",
    "header_operations.py": "a2cf562ca451194a7cb70b7bea7c4c4573557e96d51b4488147bf35159182c43",
    "header_particle_systems.py": "74f91a9894253b8fc8cdfccf2018bc8b207edf59b0db61521124d7c92a2a422f",
    "header_parties.py": "63059956439c682839f0a5b2e7d623c7da532f22b46782f9adfb71304f1e8a40",
    "header_postfx.py": "89ed146bacaefe947ef3e67be918e74ce225cca54633c9e271da04886d35dd2c",
    "header_presentations.py": "5ef8006f16d838a195597fca7906b9c8f561823e0ea832b3236580c07066a4f8",
    "header_quests.py": "021b71c0c18d3cfb5b06ca55ae6e8690364b04cd6169e61d5ab29a784abe384a",
    "header_scene_props.py": "b2c714e2d4c5f9d63a07b3285bc9594a1a61cb11ee01ab04eb3bee9231ea6c47",
    "header_scenes.py": "d477b15a28e580ba439e8359697697c635abc6183e1cbde4ad5c32e89d5539bd",
    "header_skills.py": "317cacc522eeb0ef7845d2f4fda8248c3b0a5a23060a1eb222fe1ea3aaa159b6",
    "header_skins.py": "e93ed65706740aaeb8834c09603751ae266e8d3ef594a29f5b55e77a121501c0",
    "header_sounds.py": "133350a734d4f32f5b1527df738122a9892bcc9b55afad8f1214a38270aa0545",
    "header_strings.py": "44058bc967689fcabf92d98991731122e102ea58beec29e2b1648a9fff038afe",
    "header_tableau_materials.py": "80cbba4820844e0d1a663baaac827278158d32b6cda525fb54f3d3d98c043eec",
    "header_terrain_types.py": "0cfde277785790ac51bbd44b5386ae38cd71723e9a48625b5687fa300f2d0969",
    "header_triggers.py": "2e14cfb89be641eb06335152098dc701b9cc3196d710fbc0a83fd4233c3a0342",
    "header_troops.py": "15858b351665c45b3eb80eb583fc6766771b8f27eaaa9278fb37bb7bf81075c0",
    "process_animations.py": "e309deeeb7287a38ad0fd99a64679f2c33402d9df0ed4f4fef53b42a3c900862",
    "process_common.py": "4ac2ff9783580106ac2c28c8d7a4942600ed7f369d990fba1c49440da7ee0875",
    "process_dialogs.py": "e902df351c6bf70635a211352c377ad573b5e27a525aaacb6d7c9edcdaf919d2",
    "process_factions.py": "ebba989bc8c05dcb5e96b4a136ebba15c3b74380da37445ff29000eee7c64c51",
    "process_game_menus.py": "d00746e38d21ae1a8b7c764a1c437b5437a280d2a7fb3169e7d43ef4573dbe80",
    "process_global_variables.py": "3f568d3f13d0a331556a5fb3a772b817900443e4a6cd5600c73035a2816f5c35",
    "process_global_variables_unused.py": "2e764358c7348862d106b3253c97bf2288a23a2bdb142e26afa267050eb3d602",
    "process_info_pages.py": "4bcf9d4cbaed049d0380519c9d78c2b134e9c8e892d90ef29ff08cd9fee78069",
    "process_init.py": "58742ebf39e269825a749d8a33145484722e43e3488ee1146dc489ee2e70b192",
    "process_items.py": "e69d4851af85a7ffb3ca0eb01f5073ab0c528f26911624e2b29e3dded1e8efb7",
    "process_line_correction.py": "e0bb0938065fee5c0223703188e214804be10cef7bdb06e6dc4f5aa826183c9a",
    "process_map_icons.py": "7f2ded2247428aa92a6408dea890be07c68f0e2b29363d4849664f3352000034",
    "process_meshes.py": "bf9e8ab369dd295208a6d15b71151ce612bc15134e4abe1519f131666d1c34af",
    "process_mission_tmps.py": "312e5c28d3883c150414d19c294c19ea2f6cfe8fad5bcab824162991deabb32d",
    "process_music.py": "5ac46561bb2e8901046c0968b4c9611138889379892ebd706f31aeb4cb752bfb",
    "process_operations.py": "7481650c3f8244b2e1c1d86e221784553dd0ba2378fbed6b2a33792355a2ad7e",
    "process_particle_sys.py": "7313b508d54dc4b19db8583cc8ba1a174451b8540a37ff56d525340c619d6a8d",
    "process_parties.py": "fbf3ee26cf734d252dc375ba7bd952b56dd5f88f47825b0d2eaa9bbe60539cd6",
    "process_party_tmps.py": "378ba232f7dc2d0c9905a7ef13769ca4fd04350e89db6be364e43d826c591c68",
    "process_postfx.py": "25c151c7cc22971814e319bf7a3c8d679e528e8858b56ea287e4b1d0e4837ceb",
    "process_presentations.py": "4d62abc09febb3f5baa615e2b29750ce69001e712d660c9afabaf4ecf7a24f16",
    "process_quests.py": "c80dd44b14fe73d51720f9370697d9495f709fd8ad23e60d1bf16e8d101c823c",
    "process_scene_props.py": "5e057ea5bfae5a59f9c06759b0cd758b91991019a07a8b4ccd6bf93e3320bb3d",
    "process_scenes.py": "fa58a5fe57fcd242c73407aa61bf91340cacffdc00b4b0a2c76b549580443a6a",
    "process_scripts.py": "36f422851673e74d6879678a5e4b4133c193e6a1b266128667b5e0650232fd1b",
    "process_simple_triggers.py": "5f0b3a5ba6cc7b13cf4a55a0bc62dc9d8d4f79a3ecbb38760b5ee6afe02f548e",
    "process_skills.py": "8dc7136a7a08f85ed59af99e9af6a8623bc16be9d9b28d9cc1e0fdff2fc233e5",
    "process_skins.py": "26f0b42b64a3a21d73280162ee274144393749221ef2b4833857a8b36b2922c7",
    "process_sounds.py": "fb9c53bfdeca140821c064434974786c56ff4d476669a1789ddd942e66be6bfe",
    "process_strings.py": "75367a95ddc920d727efabef72b65365a52b5f7ffccb18b16dad8d26d231daa5",
    "process_tableau_materials.py": "864dd95267216508f8970c33dfadbf251563e1224465998e45f97549f0eb2cfe",
    "process_tags_unused.py": "722bfebefbb462f300eb7b171c720e738e827ed683534c4140533592e8d7fc75",
    "process_troops.py": "390984c0cd937c3402ceebb2f029594603610021f1fa9aa546141c9dc6378dd4",
}


def _get(name: str) -> bytes:
    for attempt in range(4):
        try:
            with urllib.request.urlopen(URL + name, timeout=30) as r:
                data = r.read()
            break
        except OSError:
            if attempt == 3:
                raise
            time.sleep(2 + 3 * attempt)
    if hashlib.sha256(data).hexdigest() != SHA256[name]:
        raise ValueError("%s is not the file this project was made with" % name)
    return data


def fetch(folder: Path) -> None:
    with concurrent.futures.ThreadPoolExecutor(8) as pool:
        for name, data in zip(SHA256, pool.map(_get, SHA256)):
            (folder / name).write_bytes(data)
