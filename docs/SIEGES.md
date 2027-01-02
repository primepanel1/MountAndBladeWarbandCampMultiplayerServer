# Sieges and the players' land

## A siege, step by step

1. **Begin.** Menu of a castle or town: "Lay siege to it" (`SIEGE start|center`). The server (`siege.py`) checks the army,
   the place and the owner and stores the siege. Everybody gets the list (`SGT`); on the map the place shows
   "(Under Siege)". The kingdom it belongs to becomes hostile to that player.
   A neutral town lets its visitors in, so its menu has no siege: besiege a castle of that kingdom first.
2. **Prepare.** Two game days (`PREPARE_HOURS`), a little more than a minute. Who rides farther away than `CAMP_RANGE` for 20 seconds has left.
   Allies of the first player may join the camp, any other player may go in and defend. The owner is told at once; when he
  rides to his besieged place, its menu asks him whether he goes in and defends it.
3. **The world reacts.** The world host puts the siege into the game's own slots (its own party, slot value 0, stands
   for the players): the kingdom's lords come to help and the food
   runs out. Lords close to the walls fight with the garrison. If they are more than the whole camp, the besiegers have
   36 hours to attack.
4. **Assault.** `PVE 1|C|center`: the world host sends the garrison and the lords in and near the place, the players of
   the camp are asked to join, and the battle server opens the walls of that castle. `PVE 2|C|center`: the soldiers
   go alone and the world host decides. This is refused while a player defends.
   A player who defends stands on the walls with his own soldiers, next to the garrison.
5. **Result.** The world host takes the dead off the garrison (`PVA`). Is nobody left, it gives the place and its
   villages to the faction `fac_rp_lands` and says so (`TOOK`). The server writes down the owner: the player who
   began the siege. A player who defended it is beaten: see "Who is beaten by another player" in the README. After a failed assault new ladders take a day.

## On the battle server

- At most 70 attackers and 50 defenders stand on the field; the others come as those fall.
- Nobody rides: soldiers with horses come on foot.
- Bots climb ladders by themselves. A few places have none (castles 10, 11, 35 and 36 and town 9 in
  `siege.NO_LADDERS`). There the attackers begin inside, as if the gate were broken.
- **Siege tower**: 30 castles and towns have one (`siege.TOWERS`). It begins far from the wall with its bridge up. Six
  soldiers push it, and players who stay close to it help: more men make it faster (ten count at most), and it stops
  when nobody pushes. At the wall the bridge comes down. Places without ladders have no moving tower.

## Land

- Owners are stored in the server's database (world row `sieges`). In the world, all of it belongs to `fac_rp_lands`;
  only in the owner's own game is he its lord, so the game's own taxes and garrison wages work there.
- The kingdom that lost a place is at war with the players' land and may take it back. Then the owner is told and
  loses it.
- **Garrison**: the owner's game reports what he moved (`GARR`). The server checks it against his stored army and the
  world's garrison, and the world host applies it. Companions and prisoners cannot stay in a garrison.
- **Recruiters**: the constable sends somebody out for 5 to 50 men of a kingdom (20 denars each, 10 for the recruiter). They
  join the shared garrison after three game days. Two can be on their way for a castle, four for a town.
- **Training**: the constable makes up to nine soldiers of the garrison better, at most once in 20 hours.
- **Buildings** ("Manage this castle") are ordered and paid through the server. Everybody sees them, and the next owner
  takes them over.
- There are no riots in the players' places.
