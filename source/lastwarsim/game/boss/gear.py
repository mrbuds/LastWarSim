from __future__ import annotations
SLOTS = ('1', '2', '3', '4')
FLAT_ATK, PERCENT_ATK, CRIT = ('50008', '75150', '50011')
BONUS = ('75948', '75949', '75950', '75951', '75952', '75953', '75954', '75955', '75956', '75957', '75958', '75959', '75964', '75973')
COUNTER = '50151'

def stats_of(pieces, uuids):
    total = {}
    for uuid in uuids:
        for key, value in pieces[uuid]['stats'].items():
            total[key] = total.get(key, 0.0) + value
    return total

def apply(stats, hero, pieces, worn, chosen):
    old, new = (stats_of(pieces, worn), stats_of(pieces, chosen))
    delta = lambda key: new.get(key, 0.0) - old.get(key, 0.0)
    change = delta(FLAT_ATK) + hero['base'] * delta(PERCENT_ATK)
    out = dict(stats)
    out['50015'] = stats['50015'] * (hero['attack'] + change) / hero['attack']
    if '50016' in stats:
        out['50008'] = stats.get('50008', 0.0) + delta(FLAT_ATK)
        out['50016'] = stats['50016'] + hero['base'] * delta(PERCENT_ATK)
    out[CRIT] = stats.get(CRIT, 0.0) + delta(CRIT)
    for key in (*BONUS, COUNTER):
        if key in old or key in new:
            out[key] = stats.get(key, 0.0) + delta(key)
    return out

def naked(hero, pieces):
    worn = stats_of(pieces, hero['gear'].values())
    attack = hero['attack'] - worn.get(FLAT_ATK, 0.0) - hero['base'] * worn.get(PERCENT_ATK, 0.0)
    bare = {'bare_percent': hero['parts'].get(PERCENT_ATK, 0.0) - worn.get(PERCENT_ATK, 0.0)} if 'parts' in hero else {}
    return {**hero, **bare, 'attack': attack, 'crit': hero['crit'] - worn.get(CRIT, 0.0), 'gear': {}, 'flat': hero.get('flat', 0.0) - worn.get(FLAT_ATK, 0.0), 'percent': hero.get('percent', 0.0) - worn.get(PERCENT_ATK, 0.0)}