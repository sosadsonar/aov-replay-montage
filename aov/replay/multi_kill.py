"""When the game calls kills of one hero a double, triple, quadra or penta kill.

From LAchievementRecorder.OnActorDeathd and LObjWrapper.IsInMultiKill (Arena of Valor 1.64): a kill goes on counting when
less than 10 s have passed since the hero's last kill, less than 20 s once four are counted. A death in between changes nothing.
The game's Vietnamese text calls them Double Kill, Triple Kill, Quad kill, Mega kill; the English one says Penta Kill for five.
"""
SECONDS, SECONDS_FROM_FOUR = 10.0, 20.0


def goes_on(count, gap):
    """Does a kill `gap` seconds after the last one continue a run of `count` kills?"""
    return count > 0 and gap < (SECONDS_FROM_FOUR if count >= 4 else SECONDS)
