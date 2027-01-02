# Kingdoms of the players

Players who own a castle or a town can found a kingdom together. Open the camp menu and choose "Your kingdom".
There is room for four. The rules are in `kingdom.py`; the map side is `game/map/kingdoms.lua`.

## Members

- **Founding** needs a castle or town of one's own, a colour and a name of 3 to 24 letters. The founder is king.
- The king invites players, sends them away and names an heir. Who joins or leaves is his own decision.
- Members are allies: they share battles and sieges and cannot attack each other. After somebody leaves, neither side can
  attack for one game day.
- When the king leaves, his heir is king, or else the member who has been there longest. When the last one leaves, the
  kingdom ends. It also ends after 60 game days without a castle.
- Somebody who serves one of the game's kingdoms must leave that service first.

## Land

- A place belongs to the member who began the siege, and shows the kingdom's name and colour on the map.
- The king can give his own places to members, with their villages and garrison. What he gave returns to him when that
  member leaves. What a member took himself stays his.
- Players can only besiege a place while somebody of its kingdom is in the game. The game's own lords do not wait.

## War and peace

- Taking a place from a kingdom means war with it, for all members. A new member brings his own enemies along.
- Otherwise the king declares war. Members cannot besiege a kingdom they are at peace with.
- The game's kingdoms talk about peace 20 game days after the war began. They want 1000 denars from the treasury, and 2000
  more for each castle or town they lost. After 60 days they may offer peace for nothing.
- Peace holds for 40 days, and they no longer claim what they lost.
- **Two kingdoms of players**: war begins for both as soon as one king declares it, and ends every alliance between their
  members. For peace, one king offers it and the other has 10 days to accept. Then nobody of them can attack the other
  side for 40 days.
- They can also declare war on a kingdom of players: one chance in 60 each day, and only while a member is in the game and
  it has fewer than two wars.

## Banner

- The king chooses it in the kingdom's menu, in the game's own window. It flies over every place of the kingdom, in
  everybody's game. A player without a kingdom can choose one for his own land in the same menu.

## Money

- Any member can pay into the treasury; only the king takes out. The server changes the purse and the treasury in one step.
- **Tax:** members owe a part (0 to 50 %) of their land's weekly income, counted as 1000 for a town, 300 for a castle and 200
  for a village. It is taken from their purse while they play. Unpaid tax grows to three weeks at most.

## Lords of the game

- The king can ask a lord close by to serve him ("Lords." in the menu). Kings, pretenders and prisoners cannot be asked.
- A lord wants 2000 denars from the treasury when he joins and 300 every week. When the treasury cannot pay, he goes back.
- His answer is a matter of chance: 10 %, and 10 % more for each castle or town of the kingdom (40 % at most), and 30 %
  more when he has no land himself. Who said no can be asked again after 15 days.
- A kingdom can have two lords for each of its castles and towns.
- He brings his own men and acts as a lord of that faction in the world of the world host. The castles and villages he
  had stay with his old kingdom, and he owns none in the new one.
- The king can send him away. Lords also go back when the kingdom ends.

## Limits

- Whoever is neither an ally nor protected by a peace can be attacked, also without a war.
- Relations with the six kingdoms, whom a player serves and until when are saved on the server. Land that a king of the game
  gives to a player is not: the world's table decides who owns a place.
