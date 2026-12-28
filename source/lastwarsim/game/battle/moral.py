import functools
import itertools
from .journal import enemy_slot, stat_of
LF_OURS = 600.0
MORALE_CAP = 2.0
_TIERS = {}
_PROTECTORS = {}
PROTECTOR_LIMIT, PROTECTOR_MULTIPLIER = (100, 10.0)

def soldier_factor(unit, default=LF_OURS, team=()):
    attack, capacity = (stat_of(unit, '50068'), stat_of(unit, '50079'))
    if not attack or not capacity:
        return default
    count = float(unit.get('maxSoldierCount') or 0)
    if count >= 2:
        mixed = _mixed(int(count), *(stat_of(unit, total) - count * stat_of(unit, each, 0) for total, each in (('50066', '50065'), ('50068', '50067'), ('50070', '50069'))))
        if mixed:
            return mixed
    return _tier(attack, capacity, stat_of(unit, '50067'), float(unit.get('black') or capacity), float(unit.get('maxSoldierCount') or 0), default, frozenset(team))

@functools.lru_cache(maxsize=4096)
def _mixed(count, health, attack, defence):
    levels = _soldiers()
    if min((abs(count * a - attack) for _, a, _, _ in levels)) < 0.05:
        return None
    found = set()
    for size in (2, 3):
        for kinds in itertools.combinations(levels, size):
            (h1, a1, *_), (h3, a3, *_) = (kinds[0], kinds[-1])
            if size == 2:
                numbers = (round((attack - count * a3) / (a1 - a3)),)
            else:
                h2, a2 = kinds[1][:2]
                whole, p, q = ((h1 - h3) * (a2 - a3) - (h2 - h3) * (a1 - a3), health - count * h3, attack - count * a3)
                if abs(whole) < 1e-09:
                    continue
                numbers = (round((p * (a2 - a3) - q * (h2 - h3)) / whole), round(((h1 - h3) * q - (a1 - a3) * p) / whole))
            numbers += (count - sum(numbers),)
            if min(numbers) < 1:
                continue
            sums = [sum((n * kind[k] for n, kind in zip(numbers, kinds))) for k in range(4)]
            if abs(sums[0] - health) < 0.4 and abs(sums[1] - attack) < 0.02 and (abs(sums[2] - defence) < 0.02):
                found.add(sums[3] / count)
        if found:
            break
    return found.pop() if len(found) == 1 else None

@functools.lru_cache(maxsize=1)
def _soldiers():
    from .journal import table
    out = []
    for row in table('lw_soldier').values():
        values = dict((part.split(';') for part in str(row['soldier_effect_number']).split('|'))) if str(row.get('type')) == '1' else {}
        if '50067' in values:
            out.append((float(values['50065']), float(values['50067']), float(values['50069']), float(row['level_factor'])))
    return sorted(out, key=lambda kind: kind[1])

@functools.lru_cache(maxsize=4096)
def _tier(attack, capacity, bonus, origin, now, default, team):
    if not _TIERS:
        from .journal import table
        for row in table('lw_soldier').values():
            if str(row.get('type')) in ('1', '4'):
                values = dict((part.split(';') for part in str(row['soldier_effect_number']).split('|')))
                if '50067' in values:
                    (_TIERS if str(row['type']) == '1' else _PROTECTORS)[float(values['50067'])] = float(row['level_factor'])
    left = now / origin if 0 < now < origin else 1.0
    base = attack / capacity / left - bonus
    protectors = capacity < PROTECTOR_LIMIT and base > max(_TIERS) + 0.3
    known_tiers = _PROTECTORS if protectors else _TIERS
    if protectors:
        base = attack / capacity / left / PROTECTOR_MULTIPLIER - bonus
    if not min(known_tiers) - 0.3 < base < max(known_tiers) + 0.3:
        return default
    below, above = (max((t for t in known_tiers if t <= base), default=min(known_tiers)), min((t for t in known_tiers if t >= base), default=max(known_tiers)))
    nearest = known_tiers[min(known_tiers, key=lambda known: abs(known - base))]
    if min(base - below, above - base) < 0.02 or below >= above:
        return nearest
    held = [t for t, factor in known_tiers.items() if factor in team]
    below, above = (max((t for t in held if t < base), default=below), min((t for t in held if t > base), default=above))
    return known_tiers[below] + (known_tiers[above] - known_tiers[below]) * (base - below) / (above - below)

def enemy_factor(side, default=245.0):
    from .journal import table
    if side.get('soldier_factor'):
        return float(side['soldier_factor'])
    count, power = (float(side.get('soldierCountBeforeStart') or 0), float(side.get('soldierPowerBeforeStart') or 0))
    if not count or not power:
        return default
    row = min((r for r in table('lw_soldier').values() if str(r.get('type')) == '2'), key=lambda r: abs(float(r['power']) - power / count))
    return float(row['level_factor'])

def morale(count, level_factor, t11=0.0, bonus=0.0, card=0.0):
    return (level_factor + t11) * count * (1 + bonus + card)

def morale_factor(ratio, cap=MORALE_CAP):
    return min(max(ratio, 1.0), cap)

def _has(unit, stat):
    effect = unit.get('effect') or {}
    return stat in effect or int(stat) in effect

def sides(units, lf_ours, lf_enemy, cards=True):
    player = any((_has(u, '50015') for i, u in units.items() if enemy_slot(i)))
    out = {False: [0, 0.0, 0.0], True: [0, 0.0, 0.0]}
    held = {camp: {soldier_factor(u, lf_ours) for i, u in units.items() if enemy_slot(i) == camp and int(i) <= 10} for camp in out}
    for index, unit in units.items():
        enemy = enemy_slot(index)
        count, wild = (unit.get('maxSoldierCount') or 0, enemy and (not player))
        total = out[enemy]
        total[0] += count
        total[1] += stat_of(unit, '50079', 0) if int(index) <= 10 else count
        lf = (lf_enemy if wild else soldier_factor(unit, lf_ours, held[enemy])) + stat_of(unit, '50160', 0)
        total[2] += morale(count, lf, 0, 0 if wild else stat_of(unit, '50080', 0), stat_of(unit, '76400', 0) if cards else 0.0)
    return out

def card_share(unit):
    bonus = 1.0 + stat_of(unit, '50080')
    return (bonus + stat_of(unit, '76400')) / bonus
ARENA = 11

def boss_morale(units, enemy_level):
    units = {i: u for i, u in units.items() if int(i) != 13}
    return morale_factor(morale_ratio(units, enemy_level))

def morale_ratio(units, enemy_level=245.0, cards=True):
    side = sides(units, LF_OURS, enemy_level, cards)
    return side[False][2] / max(side[True][2], 1.0)
PENALTY_CARD = '42002'

def start_share(units):
    out = {}
    for index, unit in units.items():
        capacity, count = (stat_of(unit, '50079'), float(unit.get('maxSoldierCount') or 0))
        if (int(index) <= 5 or (6 <= int(index) <= 10 and _has(unit, '50015'))) and capacity and count:
            out[int(index)] = 1.0 - max(1.0 - count / capacity, 0.0) * (1.0 - stat_of(unit, PENALTY_CARD, 0))
    return out