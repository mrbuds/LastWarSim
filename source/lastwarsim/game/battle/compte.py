from __future__ import annotations
import collections
import math
import re
from . import journal as ct
from . import cartes
from .moral import PENALTY_CARD
from .pvp import ROLE_RATES
CHIP_EXTRA = 100
LORD, LORD_ID = (13, 1000000)
TYPES = {'1': 'tank', '2': 'missile', '3': 'air'}
LINEUP = {1: 0.0, 2: 0.0, 3: 0.05, 4: 0.15, 5: 0.2}
LINEUP_PAIR = 0.1
LINEUP_STATS = ('75060', '75160', '75260')
DEPLOYED = {'tank': (('75063', '75066'), ('75163', '75166'), ('75263', '75266'), ('75962', '75965')), 'missile': (('75064', '75067'), ('75164', '75167'), ('75264', '75267'), ('75963', '75966')), 'air': (('75065', '75068'), ('75165', '75168'), ('75265', '75268'), ('75964', '75967'))}
HP_RATES = ('75050', '75056', '75070', '75074', '75078')
HP_TYPE = {'tank': ('75053', '75066'), 'missile': ('75054', '75067'), 'air': ('75055', '75068')}
HP_RALLY = '75057'
HP_PLAYERS = ('75050', '75056')
HP_SQUAD = {'tank': '50040', 'missile': '50047', 'air': '50053'}
OWN_TYPE = {'tank': ('75053', '75153', '75253'), 'missile': ('75054', '75154', '75254'), 'air': ('75055', '75155', '75255')}
SOLDIER = (('50066', '50065', 2514.0), ('50068', '50067', 20.0), ('50070', '50069', 4.0))
PROTECTOR, PROTECTOR_WEIGHT = ((('50066', '50065', 2689.67), ('50068', '50067', 21.0), ('50070', '50069', 4.2)), 10)
CHIP_LEVEL = '50231'
SUMMED = ('50153', '50154', '75950')
GEAR_ONLY = ('50005', '50151', '50152', '50154', '76058', '76059')
CHIP_RESIST, INNATE_RESIST = ('76057', 0.1)
NOT_COUNTED = ('75953',)
SLOTS = ('1', '2', '3', '4')
LORD_SHARED = ('50065', '50067', '50069', '50076', '50077', '50078', '50080', '50153', '50154', '50160', '75060', '75160', '75260', '75950', '75953', '75954', '75955', '75956', '76050', '76053', '76056', '76150')
ROLE_SUFFIXES = sorted({s for roles in ROLE_RATES.values() for role in roles for s in role})
KEYS = tuple(sorted({'41001', PENALTY_CARD, CHIP_LEVEL, '71058', '71059', '50005', '50006', '50007', '50009', '50011', '50012', '50013', '50015', '50016', '50017', '50018', '50039', '50040', '50047', '50052', '50053', '50063', '50065', '50067', '50069', '50076', '50077', '50078', '50079', '50080', '50084', '50085', '50151', '50152', '50153', '50154', '50160', '51001', '51003', '51051', '51101', '52004', '52005', '52007', '52011', '52012', '52013', '52014', '52015', '52016', '52024', '52025', '75150', '75153', '75154', '75155', '75156', '75157', '75170', '75174', '75175', '75178', '75250', '75251', '75253', '75254', '75255', '75256', '75257', '75270', '75274', '75278', '75650', '75750', '75948', '75949', '75950', '75951', '75952', '75953', '75954', '75955', '75956', '75957', '75958', '75959', '75973', '75976', '76000', '76001', '76002', '76050', '76051', '76052', '76053', '76056', '76057', '76058', '76059', '76100', '76101', '76102', '76150', '76151', '76152', '76153', '76400', *(family + s for family in ('750', '751', '752') for s in ROLE_SUFFIXES), HP_RALLY, *HP_RATES, *LINEUP_STATS, *(k for keys in HP_TYPE.values() for k in keys), *(k for pairs in DEPLOYED.values() for pair in pairs for k in pair)}, key=int))

def _pairs(text, number=float):
    return {k: number(float(v)) for k, v in (x.split(':', 1) for x in text.split(',') if ':' in x)}

def parse(lines):
    heroes, stats, squads, chips, lord, pieces, count, field = ({}, collections.defaultdict(dict), {}, {}, {}, {}, None, 0)
    for line in lines:
        kind, *fields = line.split('|')
        if kind == 'N':
            name = fields[2].strip()
            heroes[str(int(float(fields[0])))] = {'level': int(float(fields[1])), 'name': name.title() if name.isupper() else name, 'skills': _pairs(fields[3], int), 'icon': fields[4].strip(), 'uuid': fields[5].strip() if len(fields) > 5 else ''}
        elif kind in ('H', 'P', 'O', 'F'):
            stats[kind, str(int(float(fields[0])))].update(_pairs(fields[1]))
        elif kind == 'C':
            chips[fields[0]] = [int(float(x)) for x in fields[1].split(',')]
        elif kind == 'L':
            lord = {'rank': int(float(fields[0])), 'skills': _pairs(fields[1], int)}
        elif kind == 'Q':
            squads[fields[0]] = {'team': [int(float(x)) for x in fields[1].split(',')], 'chips': str(int(float(fields[2]))), 'lord': fields[3] == '1'}
        elif kind == 'E':
            uuid, config, slot, only, quality, level, promote, owner = fields[:8]
            pieces[uuid] = {'config': int(float(config)), 'slot': str(int(float(slot))), 'type': int(float(only)), 'quality': int(float(quality)), 'level': int(float(level)), 'promote': int(float(promote)), 'owner': str(int(float(owner))), 'stats': _pairs(fields[8]), 'name': fields[9].strip()}
        elif kind == 'Y':
            field = int(float(fields[0]))
        elif kind == 'END':
            count = [int(x) for x in fields]
    if not heroes or count != [len(heroes), len(pieces)] or (not stats['P', '0']):
        raise ValueError('Lecture incomplète')
    for hero, found in heroes.items():
        found['stats'] = stats['H', hero]
        found['gear'] = {p['slot']: uuid for uuid, p in pieces.items() if p['owner'] == hero}
    for number, squad in squads.items():
        squad['stats'] = stats['F', number]
    if lord:
        lord['stats'] = stats['O', str(LORD)]
    return {'heroes': heroes, 'player': stats['P', '0'], 'lord': lord, 'squads': squads, 'chips': chips, 'pieces': pieces, **({'field': field} if field else {})}

def gear_stats(pieces, uuids):
    total = collections.Counter()
    for uuid in uuids:
        total.update(pieces[uuid]['stats'])
    return total

def dressed(account, hero, chosen=None):
    mine = account['heroes'][str(hero)]
    worn = gear_stats(account['pieces'], mine['gear'].values())
    now = worn if chosen is None else gear_stats(account['pieces'], chosen.values())
    stats = dict(mine['stats'])
    if not worn.get(CHIP_RESIST) and stats.get(CHIP_RESIST, 0.0) >= INNATE_RESIST:
        stats[CHIP_RESIST] = 0.0
    delta = {k: now[k] - worn[k] for k in {*now, *worn}}
    for flat, rate, base, result, total in (('50008', '75150', '50007', '50016', '50015'), ('50010', '75250', '50009', '50018', '50017')):
        scaled = delta.get(rate, 0.0) * stats.get(base, 0.0)
        stats[result] = stats.get(result, 0.0) + scaled
        stats[total] = stats.get(total, 0.0) + scaled + delta.pop(flat, 0.0)
    for key, change in delta.items():
        stats[key] = stats.get(key, 0.0) + change
    for key in (*GEAR_ONLY, *NOT_COUNTED):
        stats[key] = now[key]
    return stats

def hero_type(hero):
    return TYPES.get(str(ct.table('lw_hero')[str(hero)].get('army_type')), 'tank')

def lineup(types, cards=None):
    if not types:
        return 0.0
    counts = sorted(collections.Counter(types).values(), reverse=True)
    if counts[0] >= cartes.FULL_LINEUP and cartes.value(cards, cartes.HYBRID):
        return LINEUP[5]
    return LINEUP_PAIR if counts == [3, 2] else LINEUP[counts[0]]

def shared(squad, player, types, cards=None):
    counted = {out for pairs in DEPLOYED.values() for _, out in pairs} | set(LINEUP_STATS)
    found = {k: v for k, v in squad.items() if k not in counted}
    for kind, number in collections.Counter(types).items():
        for one, out in DEPLOYED[kind]:
            found[out] = number * player.get(one, 0.0)
    found.update(dict.fromkeys(LINEUP_STATS, lineup(types, cards)))
    return found

def _text(skill):
    return re.sub('<[^>]+>', '', str((ct.packed('catalog')['skills'].get(skill) or {}).get('desc_fr') or ''))

def is_magic(unit):
    rows = (ct.table('lw_hero_skill').get(s) or {} for s in unit['skillLevels'])
    return any((str(row.get('is_normal_attack')) == '1' and str(row.get('display_type')) == '2' for row in rows))

def back_line_type(skill):
    found = re.search('des Héros (Tank|Missile|Avion) de dernière ligne contre les monstres', _text(skill))
    return {'Tank': '1', 'Missile': '2', 'Avion': '3'}[found[1]] if found else None

def passive_slots(skill, row, caster, units, kinds):
    if str(row.get('target_type')) in ('1', '3'):
        return (caster,)
    back = back_line_type(skill)
    if back:
        return tuple((i for i in units if i in (3, 4, 5) and kinds.get(i) == back))
    place, troop = (str(row.get('pos_condition') or '0'), str(row.get('troop_condition') or '0'))
    slots = [i for i in units if troop == '0' or kinds.get(i) == troop]
    if place in ('1', '5', '7'):
        return tuple((i for i in slots if i in (1, 2) or (i == LORD and place == '5')))
    return tuple((i for i in slots if place != '6' or i in (3, 4, 5)))

def passives(units, kinds):
    skills, out = (ct.table('lw_hero_skill'), [])
    back = [i for i in units if i in (3, 4, 5)]
    for caster, unit in units.items():
        for skill, level in unit['skillLevels'].items():
            row = skills.get(skill) or {}
            if str(row.get('property') or 'None') == 'None':
                continue
            if caster == LORD:
                stat, base, gain = str(row['property']).split(';')[:3]
                aimed = min(int(str(row['desc_para']).split('|')[3].split(',')[1]), len(back))
                out += [(i, stat, (float(base) + float(gain) * level) * aimed / len(back)) for i in back]
                continue
            aim = passive_slots(skill, row, caster, units, kinds)
            for part in str(row['property']).split('|'):
                stat, base, gain = part.split(';')[:3]
                out += [(i, stat, float(base) + float(gain) * level) for i in aim]
    return out

def max_hp(effect, kind, rally, role=None):
    rates = 1.0 + sum((effect.get(k, 0.0) for k in (*(HP_RATES if role is None else (*HP_PLAYERS, *('750' + s for s in role))), *HP_TYPE[kind], *((HP_RALLY,) if rally and role is None else ()))))
    squad_hp = effect.get(HP_SQUAD[kind], 0.0)
    inner = effect.get('50005', 0.0) + effect.get('50006', 0.0) * rates + effect.get('50084', 0.0) + squad_hp + effect.get('50063', 0.0) + effect.get('51003', 0.0)
    return effect.get('51001', 0.0) + effect.get('52005', 0.0) + (1.0 + effect.get('75060', 0.0)) * (inner + (1.0 + effect.get('50076', 0.0)) * effect['50066'])

def lord_hp(effect):
    return (1.0 + effect.get('75060', 0.0)) * (effect['52004'] + (1.0 + effect.get('50076', 0.0)) * effect['50066'])

def soldiers(effect, protectors=False):
    if protectors:
        effect['50079'] = float(math.ceil(effect.get('50079', 0.0) / PROTECTOR_WEIGHT))
    for out, research, base in PROTECTOR if protectors else SOLDIER:
        effect[out] = effect.get('50079', 0.0) * (base + effect.get(research, 0.0)) * (PROTECTOR_WEIGHT if protectors else 1)

def has_lord(account):
    return bool((account.get('lord') or {}).get('stats', {}).get('50079'))

def team_units(account, team, number, rally=True, lord=True, gear=None, role=None, cards=None, protectors=None):
    player, squad = (account['player'], account['squads'].get(str(number), {}).get('stats', {}))
    units = {}
    for slot, hero in enumerate(team, start=1):
        if hero:
            mine = account['heroes'][str(hero)]
            units[slot] = {'heroId': int(hero), 'heroLevel': mine['level'], 'skillLevels': dict(mine['skills']), 'effect': dressed(account, hero, (gear or {}).get(int(hero)))}
    types = {i: hero_type(u['heroId']) for i, u in units.items()}
    if lord and has_lord(account):
        lord = account['lord']
        units[LORD] = {'heroId': LORD_ID, 'skillLevels': dict(lord['skills']), 'effect': lord['stats']}
    common = shared(squad, player, types.values(), cards)
    for slot, unit in units.items():
        own, theirs, team_part = (dict(unit['effect']), player, common)
        if slot == LORD:
            theirs, team_part = ({k: v for k, v in part.items() if k in LORD_SHARED} for part in (player, common))
        else:
            others = {k for kind, pairs in OWN_TYPE.items() if kind != types[slot] for k in pairs}
            theirs = {k: v for k, v in player.items() if k not in others}
        mix = lambda k, a, b: a + b if k in SUMMED else max(a, b)
        unit['effect'] = {k: mix(k, own.get(k, 0.0), theirs.get(k, 0.0)) + team_part.get(k, 0.0) for k in {*own, *theirs, *team_part}}
    kinds = {i: str(ct.table('lw_hero').get(str(u['heroId']), {}).get('army_type')) for i, u in units.items()}
    for slot, stat, value in passives(units, kinds):
        units[slot]['effect'][stat] = units[slot]['effect'].get(stat, 0.0) + value
    for slot, unit in units.items():
        if slot != LORD:
            for stat, value in cartes.hero_effects(cards, types.values()).items():
                unit['effect'][stat] = unit['effect'].get(stat, 0.0) + value
        soldiers(unit['effect'], protectors is not None)
        if protectors is not None and slot != LORD:
            unit['effect']['94074'] = protectors
        unit['maxSoldierCount'] = int(unit['effect'].get('50079', 0))
        unit['maxHp'] = lord_hp(unit['effect']) if slot == LORD else max_hp(unit['effect'], types[slot], rally, role)
    return units

def chip_levels(account, number):
    level, table = (int(account['player'].get(CHIP_LEVEL, 0)), ct.table('lw_hero_skill'))
    own = account['chips'].get(str(number), [])
    return {skill: level for skill in (*own, *(s + CHIP_EXTRA for s in own)) if str(skill) in table}

def fight(account, team, number, chips=None, rally=True, lord=True, gear=None, role=None, cards=None, protectors=None):
    units = team_units(account, team, number, rally, lord, gear, role, cards, protectors)
    for unit in units.values():
        magic = is_magic(unit)
        unit['stat'] = {'magicDamage': float(magic), 'physicalDamage': float(not magic)}
        unit['hpBeforeStart'] = unit['initHp'] = unit['maxHp']
    chips = account['squads'].get(str(number), {}).get('chips', '0') if chips is None else chips
    return {'replay': [{'units': {str(i): u for i, u in units.items()}, 'actions': []}], 'summary': {'ext': {}}, 'content': {'ext.isMuster': rally}, 'drone': {'chips': chip_levels(account, chips), 'attack': account['player'].get('50085', 0.0) or max((u['effect'].get('50085', 0.0) for u in units.values()), default=0.0)}}