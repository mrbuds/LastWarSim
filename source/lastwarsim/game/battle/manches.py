import copy
from . import noyau as ct
from . import simulate as engine
OURS, THEIRS = ((1, 2, 3, 4, 5, 13), (6, 7, 8, 9, 10, 14))
SOLDIER_STATS = ('50066', '50068', '50070')

def _stats(unit):
    return unit['effect'] if unit.get('effect') else unit['effects']

def source(unit):
    kind = 'effect' if unit.get('effect') else 'effects'
    return unit['source'] if unit.get('source') and unit.get('entamee') is unit.get(kind) else unit

def carried(unit, left):
    if left <= 0:
        return None
    kind = 'effect' if unit.get('effect') else 'effects'
    unit = {**unit, kind: copy.copy(unit.get(kind)), 'source': source(unit)}
    unit['entamee'] = unit[kind]
    origin, before, top = (float(unit.get('black') or unit.get('maxSoldierCount') or 0), float(unit.get('maxSoldierCount') or 0), float(unit['maxHp']))
    if not origin:
        unit['hpBeforeStart'] = unit['initHp'] = left
        return unit
    alive = max(1, min(round(left / top * origin), before))
    stats = ct.effect_of(unit)
    for stat in SOLDIER_STATS:
        if stats.get(stat) and before:
            _set(unit, stat, stats[stat] * alive / before)
    if stats.get('50066') and before:
        top -= stats['50066'] * (1 - alive / before) * (1 + stats.get('50076', 0.0)) * (1 + stats.get('75060', 0.0))
    unit.update(maxHp=top, hpBeforeStart=top * alive / origin, initHp=top * alive / origin, maxSoldierCount=alive, red=alive, black=origin)
    return unit

def _set(unit, stat, value):
    stats = _stats(unit)
    if isinstance(stats, dict):
        stats[stat if stat in stats else int(stat)] = value

def pair(attack, defence):
    units = {**{str(i): u for i, u in attack['units'].items()}, **{str(i): u for i, u in defence['units'].items()}}
    actions = [a for a in attack.get('actions') or () if int(a['casterIndex']) == 11] + [a for a in defence.get('actions') or () if int(a['casterIndex']) == 12]
    return {'units': units, 'actions': sorted(actions, key=lambda a: a['time'])}

def fight(attackers, defenders, data, mode, **options):
    attackers, defenders, a, d, rounds = (list(attackers), list(defenders), 0, 0, [])
    while a < len(attackers) and d < len(defenders):
        engine.simulate({**data, 'replay': [pair(attackers[a], defenders[d])]}, mode=mode, **options)
        combat = engine.simulate.combat
        left = {i: 0.0 if i in combat.dead else combat.hp[i] for i in combat.units}
        stands = [any((left.get(i, 0) > 0 for i in side[:5])) for side in (OURS, THEIRS)]
        winner = 'attaquant' if stands == [True, False] else 'défenseur' if stands == [False, True] else 'temps écoulé' if all(stands) else 'aucun'
        rounds.append({'attaquant': a, 'defenseur': d, 'vainqueur': winner, 'duree': combat.clock, 'restes': left})
        for teams, n, side, stays in ((attackers, a, OURS, winner == 'attaquant'), (defenders, d, THEIRS, stands[1])):
            if stays:
                units = {i: carried(u, left.get(int(i), 0.0)) for i, u in ((int(i), u) for i, u in teams[n]['units'].items()) if i in side}
                teams[n] = {**teams[n], 'units': {i: u for i, u in units.items() if u}}
        a += winner != 'attaquant'
        d += not stands[1]
    return rounds