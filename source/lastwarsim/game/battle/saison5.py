from __future__ import annotations
from . import cartes, match
from .journal import packed
from .resistance import RESISTANCE
FORTS = {'fort_tank': 'tank', 'fort_avion': 'avion', 'fort_missile': 'missile'}
KINDS = ('tank', 'avion', 'missile', 'elite', *FORTS)
COFFEES = {'200': {RESISTANCE: 200.0}, '500': {RESISTANCE: 500.0}, '500+': {RESISTANCE: 500.0, '75953': 0.05}}
PROTECTORS = 250
GIANT = 0.25
DRAWS = 8

def monster(kind, level):
    return packed('season5')['monsters'][kind][str(level)]

def levels(kind):
    return [int(n) for n in packed('season5')['monsters'][kind]]

def rally(kind):
    return kind == 'elite' or kind in FORTS

def need(kind, level):
    return int(float(monster(kind, level)['row'].get('monster_resistance') or 0))

def armies(kind, level):
    return monster(kind, level)['row'].get('armies') or 0

def protector_attack(field):
    return GIANT + max(field - 10, 0) / 100

def duel(kind, level, resistance, coffee=None, cards=None, field=None):
    found = monster(kind, level)
    extra = dict(COFFEES.get(coffee) or {})
    for stat, value in cartes.squad_effects(cards).items():
        extra[stat] = extra.get(stat, 0.0) + value
    row, plus = (found['row'], extra.pop(RESISTANCE, 0.0) + (0 if field is None else PROTECTORS))
    foe = {'monsterId': None, 'level': level, 'soldier_factor': row['soldier_factor'], 'meta': {'monster_resistance': row.get('monster_resistance') or 0, 'resistance_type': row.get('resistance_type') or 0, 'uav_skill': found['chips']}}
    return {'kind': 1, 'rally': rally(kind), 'attacking': True, 'units': found['units'], 'team': match.heroes(found['units'], match.THEIRS), 'chips': {}, 'shots': [], 'lord': True, 'monster': 'elite' if rally(kind) else 'danseur', 'armies': armies(kind, level), 'drone': row.get('drone') or None, 'foe': foe, 'resistance': resistance + plus, 'effects': extra, 'cards': dict(cards or {}), 'protectors': None if field is None else protector_attack(field)}

def troops(account, result, number, field=None):
    foe = duel('tank', 1, 0, field=field)
    units, _ = match.lineup(account, foe, result['team'], number, result['chips'], True, result['gear'])
    return sum((float(u.get('maxSoldierCount') or 0) for u in units.values()))