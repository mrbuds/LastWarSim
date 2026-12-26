from __future__ import annotations
SLOTS = ('1', '2', '3', '4')
FLAT_ATK, PERCENT_ATK, CRIT = ('50008', '75150', '50011')
COUNTER = '50151'

def stats_of(pieces, uuids):
    total = {}
    for uuid in uuids:
        for key, value in pieces[uuid]['stats'].items():
            total[key] = total.get(key, 0.0) + value
    return total

def naked(hero, pieces):
    worn = stats_of(pieces, hero['gear'].values())
    attack = hero['attack'] - worn.get(FLAT_ATK, 0.0) - hero['base'] * worn.get(PERCENT_ATK, 0.0)
    bare = {'bare_percent': hero['parts'].get(PERCENT_ATK, 0.0) - worn.get(PERCENT_ATK, 0.0)} if 'parts' in hero else {}
    return {**hero, **bare, 'attack': attack, 'crit': hero['crit'] - worn.get(CRIT, 0.0), 'gear': {}, 'flat': hero.get('flat', 0.0) - worn.get(FLAT_ATK, 0.0), 'percent': hero.get('percent', 0.0) - worn.get(PERCENT_ATK, 0.0)}