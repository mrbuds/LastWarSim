from __future__ import annotations
from . import match
from .journal import packed
DRAWS = 8

def monster(level):
    return packed('invasion')[str(level)]

def levels():
    return [int(n) for n in packed('invasion')]

def duel(level):
    found = monster(level)
    row = found['row']
    chips = {int(k): v for k, v in found['chips'].items() if not k.startswith('7001')}
    return {'kind': 1, 'rally': True, 'attacking': True, 'units': found['units'], 'team': match.heroes(found['units'], match.THEIRS), 'chips': {12: chips} if chips else {}, 'shots': [], 'lord': True, 'monster': 'zombie', 'drone': row.get('drone') or None, 'foe': {'monsterId': None, 'level': level, 'soldier_factor': row['soldier_factor'], 'meta': {}}}