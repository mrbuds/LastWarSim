from .journal import Kept
from .regles import LAYER_MAX
LORDS = (13, 14)

class Camp:

    def __init__(self, ours, units, types, plays):
        self.ours, self.plays = (ours, plays)
        self.heroes = tuple(range(1, 6)) if ours else tuple(range(6, 11))
        self.lord = 13 if ours else 14
        self.slots = (*self.heroes, self.lord)
        self.present = tuple((i for i in self.slots if i in units))
        self.types = types
        self.layer_cap = min(LAYER_MAX, max(types['1'], 1))
        self.follow = None
        self.counter_windows, self.counter_casts, self.counter_ratio, self.counter_gap = ([], [], 1.0, 1000.0)
        self.counters = 0
        self.dom = {}
        self.pool, self.last, self.need, self.rest, self.burst, self.hunted = (0.0, -1000000000.0, 15.0, 1500.0, 0.0, None)
        self.lord_crits = 0.0

def camp_slots(caster):
    return (*range(1, 6), 13) if caster <= 5 or caster in (11, 13) else (*range(6, 11), 14)

def foe_slots(caster):
    return (*range(6, 11), 14) if caster <= 5 or caster in (11, 13) else (*range(1, 6), 13)

def in_front(slot):
    return slot in (1, 2, 6, 7, 13, 14)

def turns(effect):
    place = effect.get('pvp_pos_condition')
    return any((str(p) in ('7', '8', '9', '10') for p in (place if isinstance(place, list) else str(place).split('|'))))
_PLACES = Kept()

def _place(effect, rank):
    known = _PLACES.get((id(effect), rank))
    if known and known[0] is effect:
        return known[1]

    def part(key, default):
        value = effect.get(key)
        value = value if isinstance(value, list) else str(default if value in (None, '') else value).split('|')
        return str(value[min(rank, len(value) - 1)]) if value else default
    found = (part('target_type', '4'), part('pvp_pos_condition', '0'), part('pvp_other_condition', '0'), part('pvp_troop_condition', '0'), int(part('pvp_pos_num', '1')))
    _PLACES.keep((id(effect), rank), (effect, found))
    return found

def buff_slots(effect, rank, caster, units, types, attacks, turn=0):
    side, place, other, troop, wide = _place(effect, rank)
    if side == '3' or place == '1':
        return (caster,)
    slots = [i for i in (foe_slots(caster) if side == '0' else camp_slots(caster)) if i in units]
    if place == '13':
        first = 0 if caster <= 5 else 5
        behind = first + {1: 4, 2: 5, 3: 4, 4: 3, 5: 4}.get(caster - first, 0)
        return (behind,) if behind in units else ()
    if troop != '0':
        slots = [i for i in slots if types.get(i) == troop]
    if other == '6':
        heroes = [i for i in slots if i not in LORDS] or slots
        return (max(heroes, key=lambda i: attacks.get(i, 0.0)),) if heroes else ()
    if place in ('7', '8') and side == '0':
        row = [i for i in slots if in_front(i) == (place == '7')]
        return tuple((row[turn % len(row):] + row[:turn % len(row)])[:wide]) if row else ()
    if place in ('5', '6', '7'):
        return tuple((i for i in slots if in_front(i) == (place != '6')))
    if place in ('9', '10'):
        first, rest = ([i for i in slots if in_front(i) == (place == '9')], [i for i in slots if in_front(i) != (place == '9')])
        spin = lambda row: row[turn % len(row):] + row[:turn % len(row)] if row else []
        return tuple((spin(first) + spin(rest))[:wide])
    return tuple(slots)