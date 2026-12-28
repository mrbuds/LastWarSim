from __future__ import annotations
import copy
import random
import statistics
from . import compte, manches, pvp
from . import simulate as engine
from .resistance import RESISTANCE
EVEN = 1000.0
OURS, THEIRS = ((1, 2, 3, 4, 5, 13), (6, 7, 8, 9, 10, 14))
PAIRED = (714, 744)
FLAWLESS = 5000.0
SPEED = 0.4
DRILL = {'ver': (1020100, 10, range(10, 131, 10)), 'maraudeur': (1030100, 10, range(10, 121, 10)), 'garde': (1020000, 1, range(1, 13)), 'mutant': (1021000, 1, range(1, 25))}
MONSTERS = {'s5_monster_dancer_name': 'danseur', '300602': 'elite', 'season_s4_monster_lang_name': 'elite', 'activity_Sara_008': 'oninjas', 'monster_boss_name_001': 'marcheur', '300550': 'zombie'}

def heroes(units, side):
    return [int(units[str(i)]['heroId']) if str(i) in units else 0 for i in side[:5]]

def is_players(replay):
    units = replay.get('units') or {}
    found = [units[str(i)] for i in range(1, 11) if str(i) in units]
    sides = [any((str(i) in units for i in side[:5])) for side in (OURS, THEIRS)]
    return 'actions' in replay and all(sides) and all(('50068' in engine.ct.effect_of(u) and '50015' in engine.ct.effect_of(u) for u in found))

def against(data):
    foe = ((data.get('content') or {}).get('ext.player') or {}).get('2') or {}
    return foe if foe.get('meta') else {}

def hunt(data, replay):
    content, foe = (data['content'], {**against(data), 'monsterId': None})
    units = {str(i): _light(replay['units'][str(i)]) for i in THEIRS if str(i) in replay['units']}
    chips = {} if foe['meta'].get('uav_skill') else engine.chip_levels({**data, 'replay': [replay]}, engine.ct.table('lw_hero_skill'), 12)
    return {'kind': content.get('ext.battleType'), 'rally': bool(content.get('ext.isMuster')), 'attacking': True, 'units': units, 'team': heroes(replay['units'], THEIRS), 'chips': {12: chips} if chips else {}, 'shots': _shots(replay, 12, spread=True), 'lord': '13' in replay['units'], 'monster': MONSTERS[str(foe['meta'].get('name'))], 'foe': foe}

def duel(data, replay, attacking):
    content, side = (data.get('content') or {}, THEIRS if attacking else OURS)
    owner, foe = (11, 12) if attacking else (12, 11)
    units = {str(i): _light(replay['units'][str(i)]) for i in side if str(i) in replay['units']}
    whole = {**data, 'replay': [replay]}
    weapons = replay.get('weapon') or content.get('ext.weapon') or {}
    weapon = weapons.get(str(foe)) or {}
    infos = weapon.get('skillInfos') or {}
    chips = {int(s['skillId']): int(s['skillLv']) for s in (infos.values() if isinstance(infos, dict) else infos)} or cast_chips(whole, foe)
    return {'kind': content.get('ext.battleType'), 'rally': bool(content.get('ext.isMuster')), 'attacking': attacking, 'units': units, 'team': heroes(replay['units'], side), 'chips': {foe: chips}, 'shots': _shots(replay, owner) + _shots(replay, foe, spread=True), 'drones': _drones(weapons), 'lord': str(13 if attacking else 14) in replay['units']}

def cast_chips(data, drone):
    skills = engine.ct.table('lw_hero_skill')
    found = engine.chip_levels(data, skills, drone)
    usual = statistics.mode(found.values()) if found else 0
    cast = {int(a['skillId']) for a in data['replay'][0]['actions'] if int(a['casterIndex']) == drone and str((skills.get(str(a['skillId'])) or {}).get('actionType')) == '2'}
    for chip in sorted({*cast, *found}):
        family, twin = (chip // 1000, chip + (100 if chip // 100 % 10 == 0 else -100))
        level = found.get(chip) or found.get(twin) or usual
        if level:
            found[chip] = level
            if family in PAIRED and str(twin) in skills:
                found[twin] = level
    return found

def _light(unit):
    return {k: copy.deepcopy(unit[k]) for k in ('heroId', 'heroLevel', 'skillLevels', 'effect', 'effects', 'stat', 'maxHp', 'hpBeforeStart', 'initHp', 'maxSoldierCount', 'red', 'black') if k in unit}

def _drones(weapons):
    found = {}
    for k, w in weapons.items():
        if str(k) in ('11', '12') and isinstance(w, dict):
            shot = next((str(i['skillId']) for i in (w.get('skillInfos') or {}).values() if str(i.get('skillId')).startswith('7001')), None)
            found[int(k)] = {**{s: float(v) for s, v in (w.get('effect') or {}).items()}, **({'skill': shot} if shot else {})}
    return found if len(found) == 2 and all((sheet.get('50007') for sheet in found.values())) else {}

def _shots(replay, drone, spread=False):
    seen, volleys, aimed, skill = ({}, {}, [], None)
    for action in replay['actions']:
        if int(action['casterIndex']) == drone and str(action['skillId']).startswith('7001'):
            skill = action['skillId']
            if action.get('phase') == 1:
                aimed.append({t['index'] for t in engine.ct.targets_of(action)})
            for target in engine.ct.targets_of(action):
                if target.get('damage') and (not target.get('crit')):
                    seen.setdefault(target['index'], target['damage'])
                    volleys.setdefault(action['time'], set()).add(target['index'])
    if not seen:
        return []
    middle, targets = (statistics.median(seen.values()), max([*volleys.values(), *aimed], key=len))
    slots = THEIRS if drone == 11 else OURS
    first = [{'index': i, 'damage': seen.get(i, middle)} for i in targets]
    rest = [{'index': i, 'damage': seen.get(i, middle if spread else 0.0)} for i in slots if i not in targets]
    fire = lambda when, aimed: {'casterIndex': drone, 'skillId': skill, 'time': when, 'order': when, 'targets': {str(n): t for n, t in enumerate(aimed)}}
    return [fire(1, first), *(fire(2 + n, [t]) for n, t in enumerate(rest) if t['damage'])]

def lineup(account, duel, team, number, chips, lord, gear=None):
    attacking = duel['attacking']
    role = None if duel.get('monster') else pvp.ROLE_RATES.get(duel['kind'], pvp.ROLE_RATES[pvp.DEFAULT_TYPE])[0 if attacking else 1]
    made = compte.fight(account, team, number, chips=chips, rally=duel['rally'], lord=lord, gear=gear, role=role, cards=duel.get('cards'), protectors=duel.get('protectors'))
    units = made['replay'][0]['units']
    if not attacking:
        units = {str(14 if i == '13' else int(i) + 5): u for i, u in units.items()}
    return (units, made['drone'] if duel.get('monster') else made['drone']['chips'])

def boosted(effect, resistance, extra):
    out = dict(effect) if resistance is None else {**effect, RESISTANCE: float(resistance)}
    for stat, value in extra.items():
        out[stat] = out.get(stat, 0.0) + value
    return out

def play(duel, units, chips, seed=None, detail=False):
    dice = None if seed is None else random.Random(seed)
    if duel.get('monster'):
        if duel.get('effects') or duel.get('resistance') is not None:
            units = {i: {**u, 'effect': boosted(u.get('effect') or {}, duel.get('resistance'), duel.get('effects') or {})} for i, u in units.items()}
        content = {'ext.isMuster': duel['rally'], 'ext.battleType': duel['kind'], 'ext.player': {'2': duel['foe']}}
        data = {'replay': [{'units': {**units, **duel['units']}, 'actions': duel['shots']}], 'summary': {'ext': {}}, 'content': content, 'drone': chips, 'chips_of': duel['chips'], 'foe_drone': duel.get('drone')}
        engine.simulate(data, mode=duel['monster'], rng=dice, detail=detail)
        return engine.simulate.combat
    owner = 11 if duel['attacking'] else 12
    data = {'replay': [{'units': {**units, **duel['units']}, 'actions': duel['shots']}], 'summary': {'ext': {}}, 'content': {'ext.isMuster': duel['rally'], 'ext.battleType': duel['kind']}, 'chips_of': {**duel['chips'], owner: chips}, 'drones': duel.get('drones')}
    engine.simulate(data, mode='pvp', rng=dice, detail=detail)
    return engine.simulate.combat

def left(combat, side):
    slots = [i for i in side[:5] if i in combat.units]
    whole = sum((float(combat.units[i].get('maxHp') or 0) for i in slots))
    return sum((max(combat.hp[i], 0.0) for i in slots if i not in combat.dead)) / whole if whole else 0.0

def score(combat, attacking):
    mine, foe = (OURS, THEIRS) if attacking else (THEIRS, OURS)
    return EVEN * (1.0 + left(combat, mine) - left(combat, foe))

def troops_lost(combat, side=OURS):
    return sum((float(u.get('maxSoldierCount') or 0) * (1.0 - max(combat.hp[i], 0.0) / float(u.get('hpBeforeStart') or u.get('maxHp') or 1.0)) for i, u in combat.units.items() if i in side))

def destroyed(combat):
    slots = [i for i in THEIRS if i in combat.units]
    return 1.0 - sum((max(combat.hp[i], 0.0) for i in slots)) / (sum((float(combat.units[i].get('maxHp') or 0) for i in slots)) or 1.0)

def _first(start, name, duel, units, chips, seed):
    if start is None or seed is None:
        return play(duel, units, chips, seed)
    if name in start:
        return start[name].again(seed)
    start[name] = play(duel, units, chips, seed)
    return start[name]

def raid(duel, units, chips, seed=None, start=None):
    fights = []
    while len(fights) < duel['armies']:
        combat = _first(start, 'raid', duel, units, chips, seed) if not fights else play(duel, units, chips, None if seed is None else seed + 1009 * len(fights))
        fights.append(combat)
        if destroyed(combat) < 1.0:
            break
        rest = {i: 0.0 if int(i) in combat.dead else combat.hp[int(i)] for i in units}
        units = {i: u for i, u in ((i, manches.carried(u, rest[i])) for i, u in units.items()) if u}
        if not any((int(i) in OURS[:5] for i in units)):
            break
    return fights

def monster_score(combat):
    if any((combat.hp[i] > 0 for i in THEIRS if i in combat.units)):
        return EVEN * destroyed(combat)
    return FLAWLESS - troops_lost(combat) + SPEED * max(0.0, 1.0 - combat.clock / combat.end)

def lost(score):
    return max(0.0, FLAWLESS - score)

def raid_result(fights):
    spent, dealt, dead = (0.0, {}, {})
    for combat in fights:
        for i in OURS:
            if i in combat.units:
                hero = 13 if i == 13 else int(combat.units[i]['heroId'])
                dealt[hero] = dealt.get(hero, 0.0) + combat.dealt[i]
                if i in combat.dead:
                    dead[hero] = spent + combat.dead[i] / 1000
        spent += combat.clock / 1000
    return (spent, EVEN * sum(map(destroyed, fights)), dealt, dead)

def one(account, team, number, chips, lord, duel, seed=None, gear=None):
    units, levels = lineup(account, duel, team, number, chips, lord, gear)
    if duel.get('armies'):
        return raid_result(raid(duel, units, levels, seed))
    return told(play(duel, units, levels, seed), duel)

def told(combat, duel):
    side = OURS if duel['attacking'] else THEIRS
    name = lambda i: 13 if i in (13, 14) else int(combat.units[i]['heroId'])
    present = [i for i in side if i in combat.units]
    return (combat.clock / 1000, monster_score(combat) if duel.get('monster') else score(combat, duel['attacking']), {name(i): combat.dealt[i] for i in present}, {name(i): combat.dead[i] / 1000 for i in present if i in combat.dead})
CHAIN, DUELS = ('chaine', 'duels')

def contest(entries, attacking):
    mine, theirs = (OURS, THEIRS) if attacking else (THEIRS, OURS)
    foes, played, seen, met, wins = ([], [], None, None, [])
    for data in entries:
        for replay in data['replay']:
            if not is_players(replay):
                raise ValueError('Rapport incomplet')
            here, there = ({u.get('heroUuid') or u['heroId'] for i, u in replay['units'].items() if int(i) in side[:5]} for side in (mine, theirs))
            if seen is None or len(entries) > 1 or (not here <= seen):
                played.append({'team': heroes(replay['units'], mine), 'lord': str(mine[5]) in replay['units']})
            now = duel(data, replay, attacking)
            if met is None or len(entries) > 1 or (not there <= met):
                foes.append(now)
            else:
                for drone, levels in now['chips'].items():
                    foes[-1]['chips'][drone] = {**levels, **foes[-1]['chips'].get(drone, {})}
                foes[-1]['shots'] = foes[-1]['shots'] or now['shots']
            seen, met = (here, there)
            wins.append(_standing(replay, mine) > _standing(replay, theirs))
    return {'format': DUELS if len(entries) > 1 else CHAIN, 'attacking': attacking, 'foes': foes, 'played': played, 'wins': wins}

def _standing(replay, side):
    return sum((float(replay['units'][str(i)].get('hp') or 0) > 0 for i in side[:5] if str(i) in replay['units']))

class Unsupported(ValueError):
    pass

def _is_mine(unit, account):
    return str(unit.get('heroUuid') or '') == (account['heroes'].get(str(unit.get('heroId'))) or {}).get('uuid')

def _side(entry, account):
    for replay in entry.get('replay') or []:
        for attacking, side in ((True, OURS), (False, THEIRS)):
            found = [u for i, u in (replay.get('units') or {}).items() if int(i) in side[:5]]
            if any((_is_mine(u, account) for u in found)):
                return attacking
    content = entry.get('content') or {}
    if not content.get('ext.isMuster'):
        for key, attacking in (('1', True), ('2', False)):
            if entry.get('account') and str(((content.get('ext.player') or {}).get(key) or {}).get('uid') or '') == str(entry['account']):
                return attacking
    return None

def drill_code(kind, level):
    return str(level) if kind == 'ver' else f'{kind}:{level}'

def drill_boss(code):
    kind, _, level = str(code).rpartition(':')
    return (kind or 'ver', int(level))

def drill_monster(code):
    kind, level = drill_boss(code)
    before, step, _ = DRILL[kind]
    return str(before + level // step)

def load(entries, account, reserve=False):
    first = entries[0]
    if not any(('actions' in r for r in first.get('replay') or [])):
        raise Unsupported('Le déroulé de ce combat n’est pas enregistré.')
    if not all((h.get('uuid') for h in account['heroes'].values())):
        raise Unsupported('Lecture du compte trop ancienne : relancez avec le jeu ouvert.')
    attacking = _side(first, account)
    if attacking is None:
        raise Unsupported('Aucune de vos équipes n’a combattu dans ce rapport.')
    monster = against(first)
    if monster and str(monster['meta'].get('name')) not in MONSTERS:
        raise Unsupported('Ce monstre n’est pas encore simulé.')
    side = OURS if attacking else THEIRS
    ours = lambda r: any((_is_mine(u, account) for i, u in r['units'].items() if int(i) in side[:5]))
    alone = not (first.get('content') or {}).get('ext.isMuster') or all(('actions' in r and ours(r) for r in first['replay']))
    rounds = [r for r in first['replay'] if 'actions' in r and (alone or ours(r))]
    if monster:
        if not attacking:
            raise Unsupported('Ce monstre n’est pas encore simulé.')
        found = rounds[0]
        return {'format': CHAIN, 'attacking': True, 'monster': MONSTERS[str(monster['meta']['name'])], 'foes': [hunt(first, found)], 'played': [{'team': heroes(found['units'], OURS), 'lord': '13' in found['units']}], 'wins': [_standing(found, THEIRS) == 0]}
    if (first.get('content') or {}).get('ext.battleType') not in BETWEEN_PLAYERS:
        raise Unsupported('Ce monstre n’est pas encore simulé.')
    if not alone or (first.get('content') or {}).get('ext.battleType') != ARENA:
        entries = [{**first, 'replay': rounds[:1]}]
    if not all((is_players(r) for e in entries for r in e.get('replay') or [{}])):
        raise Unsupported('Le rapport ne contient pas les statistiques des deux équipes.')
    out = {**contest(entries, attacking), 'monster': None, 'arena': alone and first['content']['ext.battleType'] == ARENA}
    if len(out['foes']) != len(out['played']) and (not reserve):
        raise Unsupported('Une des équipes n’a pas combattu : le rapport ne contient pas ses statistiques.')
    return out
ARENA = 11
BETWEEN_PLAYERS = {8, 9, ARENA, 14, 20}

def total(margins):
    return EVEN * (1.0 + statistics.median(margins))