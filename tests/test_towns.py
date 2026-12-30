"""Taverns, companions and tournaments shared by all players."""
from conftest import HOST
from fake_player import wait_for

# town, roll, mercenary troop, number, broker, traveller, his faction, bookseller, minstrel, woman, tournament days
TOWN = "22,%d,31,%d,211,0,0,0,233,0,%d"


def table(host, roll=100, number=6, days=0, more=""):
    host.table("NT", host.epoch, TOWN % (roll, number, days) + ";23,%d,32,4,0,0,0,0,0,0,0;k240,22" % roll + more)


def start(server, *slots):
    host = server.join(HOST)
    host.epoch = host.wait_owner(HOST)
    players = [server.join(s) for s in slots]
    wait_for(lambda: all(server.hub.link_up(s) for s in slots), what="the players")
    for p in players:
        p.event("HELLO", "lua")
    return host, players


def known(server, roll):
    wait_for(lambda: server.hub.npc_tables["NT"]["table"].startswith("22,%d," % roll), what="the table")


def news(p):
    """The newest TAV: [taken, companions, played]"""
    got = [e[2] for e in list(p.events) if e[1] == "TAV"]
    return got[-1].split("|")[1:] if got else None


def hired(p):
    return [e[2] for e in list(p.events) if e[1] == "HIRED"]


def test_everybody_gets_the_same_town_table(server):
    host, (a, b) = start(server, 0, 1)
    table(host, days=9)
    for p in (a, b):
        assert p.wait_line("NT").split("|", 3)[3].startswith(TOWN % (100, 6, 9))


def test_mercenaries_can_only_be_hired_once(server):
    host, (a, b) = start(server, 0, 1)
    table(host)
    known(server, 100)
    a.event("HIRE", "22,100,6")
    b.event("HIRE", "22,100,6")
    wait_for(lambda: hired(a) and hired(b), what="both answers")
    assert sorted((hired(a)[0], hired(b)[0])) == ["22,31,0", "22,31,6"]
    wait_for(lambda: news(a) == news(b) == ["22:100:6", "", ""], what="the news")


def test_what_one_leaves_the_other_can_hire(server):
    host, (a, b) = start(server, 0, 1)
    table(host)
    known(server, 100)
    a.event("HIRE", "22,100,4")
    assert a.wait_event("HIRED") == "22,31,4"
    b.event("HIRE", "22,100,3")
    b.event("HIRE", "22,100,2")
    wait_for(lambda: hired(b) == ["22,31,0", "22,31,2"], what="the answers")


def test_new_mercenaries_after_a_new_roll(server):
    host, (a,) = start(server, 0)
    table(host)
    known(server, 100)
    a.event("HIRE", "22,100,6")
    a.wait_event("HIRED")
    table(host, roll=172, number=3)
    known(server, 172)
    wait_for(lambda: news(a) and news(a)[0] == "", what="the new roll")
    a.event("HIRE", "22,100,1")         # what his game still showed
    a.event("HIRE", "22,172,3")
    wait_for(lambda: hired(a)[1:] == ["22,31,0", "22,31,3"], what="the answers")


def test_nonsense_is_ignored(server):
    host, (a,) = start(server, 0)
    table(host)
    known(server, 100)
    for bad in ("", "22,100", "22,100,-3", "22,100,0", "99,100,1", "22,100,1;22", "x,1,1"):
        a.event("HIRE", bad)
    for bad in ("x", "240/", "240//241", "-1"):
        a.event("COMP", bad)
    a.event("TOUR", "99")
    a.event("TOUR", "22")               # there is no tournament
    a.event("HIRE", "22,100,1")
    wait_for(lambda: "22,31,1" in hired(a), what="the good one")
    assert [h for h in hired(a) if not h.endswith(",0")] == ["22,31,1"]
    assert server.hub.towns.companions == {} and server.hub.towns.played == {}


def state(*heroes, gold=100):
    return "1|2|%d|31:5|-|%s|-" % (gold, "/".join(map(str, heroes)) or "-")


def test_a_companion_follows_one_player(server):
    host, (a, b) = start(server, 0, 1)
    a.event("COMP", "240/241")
    wait_for(lambda: news(b) and news(b)[1] == "240:0/241:0", what="the first claim")
    before = len([e for e in b.events if e[1] == "TAV"])
    b.event("COMP", "241/242")
    wait_for(lambda: news(a) and news(a)[1] == news(b)[1] == "240:0/241:0/242:1", what="only the free one")
    assert len([e for e in b.events if e[1] == "TAV"]) > before
    # as long as his game has not let go of the other's companion, nothing is saved
    b.event("PSAVE", state(241, 242))
    b.event("PSAVE", state(242, gold=70))
    wait_for(lambda: server.hub.player_state.get(1) == state(242, gold=70), what="the good state")
    a.event("COMP", "240")
    wait_for(lambda: news(b)[1] == "240:0/242:1", what="241 is free")
    b.event("COMP", "241/242")
    wait_for(lambda: news(a) and news(a)[1] == "240:0/241:1/242:1", what="241 has a new master")


def test_a_refused_claim_is_answered_even_if_nothing_changed(server):
    host, (a, b) = start(server, 0, 1)
    a.event("COMP", "240")
    wait_for(lambda: news(b) and news(b)[1] == "240:0", what="the claim")
    before = len([e for e in b.events if e[1] == "TAV"])
    b.event("COMP", "240")
    wait_for(lambda: len([e for e in b.events if e[1] == "TAV"]) > before, what="an answer")


def test_a_tournament_once_for_each_player(server):
    host, (a, b) = start(server, 0, 1)
    table(host, days=9)
    known(server, 100)
    a.event("TOUR", "22")
    wait_for(lambda: news(a) and news(a)[2] == "22" and news(b), what="A has played")
    assert news(b)[2] == ""
    table(host, days=8)
    wait_for(lambda: server.hub.npc_tables["NT"]["table"].startswith(TOWN % (100, 6, 8)), what="a day later")
    b.event("TOUR", "22")
    wait_for(lambda: news(b)[2] == "22", what="B has played")
    assert news(a)[2] == "22"
    table(host, days=0)
    wait_for(lambda: news(a) and news(a)[2] == news(b)[2] == "", what="it is over")
    table(host, days=13)
    wait_for(lambda: server.hub.npc_tables["NT"]["table"].startswith(TOWN % (100, 6, 13)), what="the next one")
    a.event("TOUR", "22")
    wait_for(lambda: news(a) and news(a)[2] == "22", what="A plays again")


def test_it_is_all_there_after_a_restart(server, tmp_path):
    import link_server
    import towns
    host, (a,) = start(server, 0)
    table(host, days=5)
    known(server, 100)
    a.event("HIRE", "22,100,2")
    a.event("COMP", "240")
    a.event("TOUR", "22")
    wait_for(lambda: news(a) == ["22:100:2", "240:0", "22"], what="everything")
    a.event("PSAVE", state(240))
    wait_for(lambda: server.hub.player_state.get(0), what="the state")
    server.hub.save_state(force=True)
    again = towns.Towns(link_server.LinkHub(server.world, print, print, server.db))
    again.tick()
    assert again.news(0).split("|")[1:] == ["22:100:2", "240:0", "22"]
    assert again.news(1).split("|")[1:] == ["22:100:2", "240:0", ""]


def test_a_new_player_does_not_inherit(server):
    host, (a,) = start(server, 0)
    a.event("COMP", "240")
    wait_for(lambda: news(a) and news(a)[1] == "240:0", what="the claim")
    a.event("HELLO", "lua")             # nothing was ever saved for him
    wait_for(lambda: news(a) and news(a)[1] == "", what="a clean start")


QUEST = "q34,1,300,Looters near %5Bx%5D,1=22;gdebt_to_merchants_guild,40;p1,10,-100,200,5:12:0,3,-1,30,looters"


def test_quests_come_back_with_the_character(server):
    host, (a,) = start(server, 0)
    assert a.wait_event("QRESTORE") == "-"
    a.event("QST", QUEST)
    a.event("QST", "not | kept")
    a.event("PSAVE", state())
    wait_for(lambda: server.hub.player_state.get(0) and server.db.load_quests(0), what="both are stored")
    a.event("HELLO", "lua")
    wait_for(lambda: [e[2] for e in a.events if e[1] == "QRESTORE"] == ["-", QUEST], what="the quests")


def test_quests_without_a_character_are_not_given(server):
    server.db.save_quests(0, QUEST)
    host, (a,) = start(server, 0)
    assert a.wait_event("QRESTORE") == "-"


def test_a_freed_lord_is_only_passed_on_if_he_is_there(server):
    host, (a,) = start(server, 0)
    host.table("NL", host.epoch, "300,15,24;301,15,-1")
    wait_for(lambda: server.hub.npc_tables["NL"]["table"], what="the lords")
    for wish in ("301,24", "300,25", "999,24", "300;24", "300,24"):
        a.event("FREE", wish)
    assert host.wait_event("FREE") == "300,24"
    assert len([e for e in host.events if e[1] == "FREE"]) == 1
