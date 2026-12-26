from __future__ import annotations
from .resistance import RESISTANCE
HYBRID, COUNTER, ZOMBIES, PURGATOR = ('hybride', 'revers', 'zombies', 'purgeur')
VALUES = {HYBRID: tuple((n / 200 for n in range(2, 12))), COUNTER: tuple((n / 200 for n in range(3, 13))), ZOMBIES: tuple((n * 3 / 200 for n in range(1, 11))), PURGATOR: tuple((n / 50 for n in range(5, 11)))}
PURGATOR_RESISTANCE = 250.0
FULL_LINEUP = 4
RATES = ('75078', '75178', '75278')
COUNTER_RATES = ('50151', '50152')
FROM_MONSTERS = '76053'

def value(cards, card):
    level = (cards or {}).get(card)
    return VALUES[card][level - 1] if level else 0.0

def squad_effects(cards):
    return {RESISTANCE: PURGATOR_RESISTANCE, FROM_MONSTERS: value(cards, PURGATOR)} if value(cards, PURGATOR) else {}

def hero_effects(cards, types):
    rate = value(cards, ZOMBIES) + value(cards, HYBRID) * len(set(types))
    return {k: v for k, v in (*dict.fromkeys(RATES, rate).items(), *dict.fromkeys(COUNTER_RATES, value(cards, COUNTER)).items()) if v}