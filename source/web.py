import collections
import functools
import json
import random
from pathlib import Path
import gear
from lastwarsim.game.boss import account as boss, engine as arena
from lastwarsim.game.battle import cartes, compte, invasion, match, natif, saison5, simulate as combat
from lastwarsim.game.battle import journal as ct
LORD = compte.LORD
CHIPS = range(710000, 750000)
DEPLOYED = {out: kind for kind, pairs in compte.DEPLOYED.items() for _, out in pairs}
FEVER = {'75174': 0.05, '75973': 0.06}
CODES = {'code87': (87, 'codeboss'), 'code64': (64, 'codeboss_64'), 'code39': (39, 'codeboss_39')}
CHIP_TYPES = {1: 2, 2: 3, 3: 1}
INVASION = 'invasion'
DAY = 86400000
SOLDIERS = ('50067', '50068', '50077', '50079', '50080', '50160')
OWN = ('75050', '75150', '75250')
account = {}

def native(run):
    natif.library = lambda: run

def load(text):
    account.clear()
    account.update(json.loads(text))
    account['bare'], account['rates'] = ({}, {})
    for hero, sheet in sorted(account['heroes'].items(), key=lambda item: item[1]['time']):
        team = sheet['team']
        if any((str(h) not in account['heroes'] for h in team)):
            continue
        units = _units(team, sheet['lord'])
        types = collections.Counter((compte.hero_type(h) for h in team))
        for stat, kind in DEPLOYED.items():
            if types[kind]:
                account['rates'][stat] = sheet['stats'].get(stat, 0.0) / types[kind]
        account['bare'][hero] = _wear(_shift(sheet['stats'], _team_part(units, drawn=False)[sheet['slot']], -1), [(p['id'], p['level'], p['stars']) for p in sheet['gear']], -1)
    _undraw()
    _refresh()
    account['squads'] = _squad_bonuses()
    lord = account.get('lord')
    if lord and all((str(h) in account['heroes'] for h in lord['team'])):
        account['bare_lord'] = _shift(lord['stats'], _team_part(_units(lord['team'], True))[LORD], -1)
    return sorted((int(h) for h in account['bare']))

def _undraw():
    if not account.get('lord'):
        return
    for _, stat, value in compte.passives({3: {'skillLevels': {}}, LORD: {'skillLevels': account['lord']['skills']}}, {}):
        floor = min((own.get(stat, 0.0) for own in account['bare'].values()), default=0.0)
        for hero, own in account['bare'].items():
            sheet = account['heroes'][hero]
            if sheet['lord'] and sheet['slot'] in (3, 4, 5) and (own.get(stat, 0.0) - value > floor - 0.0001):
                own[stat] -= value

def _refresh():
    sheets, bare = (account['heroes'], account['bare'])
    duel = [h for h in bare if sheets[h].get('pvp')]
    newest = max((sheets[h]['time'] for h in bare if h not in duel), default=0)
    recent = [h for h in bare if h not in duel and sheets[h]['time'] > newest - DAY]
    if len({compte.hero_type(int(h)) for h in recent}) < 3:
        return
    for stat in {k for h in recent for k in bare[h] if (k.startswith(('75', '76')) or k in SOLDIERS) and k not in OWN}:
        found = [bare[h].get(stat, 0.0) for h in recent]
        if max(found) - min(found) < 1e-05:
            for h in set(bare) - set(recent):
                bare[h][stat] = found[0]

def _squad_bonuses():
    teams = dict.fromkeys((tuple(s['team']) for _, s in sorted(account['heroes'].items(), key=lambda item: (-item[1]['time'], item[0])) if not s.get('pvp')))
    teams = [t for t in teams if all((str(h) in account['bare'] and account['heroes'][str(h)]['team'] == list(t) for h in t))]
    typed, found = ({k for pairs in compte.OWN_TYPE.values() for k in pairs}, {t: {} for t in teams})
    for stat in set(compte.KEYS) - typed - set(DEPLOYED) - set(FEVER):
        seen = {t: [account['bare'][str(h)].get(stat, 0.0) for h in t] for t in teams}
        if all((min(v) > 0 and max(v) - min(v) < 1e-05 for v in seen.values())) and len({round(v[0], 5) for v in seen.values()}) > 1:
            for t, v in seen.items():
                found[t][stat] = v[0]
    return found

def _units(team, lord):
    units = {i: {'heroId': h, 'heroLevel': account['heroes'][str(h)]['level'], 'skillLevels': dict(account['heroes'][str(h)]['skills'])} for i, h in enumerate(team, start=1)}
    if lord:
        units[LORD] = {'heroId': compte.LORD_ID, 'skillLevels': dict(account['lord']['skills'])}
    return units

def _shift(stats, part, sign):
    out = {k: v for k, v in stats.items() if k not in DEPLOYED and k not in FEVER}
    for stat, value in part.items():
        out[stat] = out.get(stat, 0.0) + sign * value
    return out

def _wear(stats, pieces, sign):
    delta, out = (collections.Counter(), dict(stats))
    for piece in pieces:
        delta.update(gear.stats(*piece))
    for flat, rate, base, result, total in (('50008', '75150', '50007', '50016', '50015'), ('50010', '75250', '50009', '50018', '50017')):
        scaled = delta.get(rate, 0.0) * stats.get(base, 0.0)
        out[result] = out.get(result, 0.0) + sign * scaled
        out[total] = out.get(total, 0.0) + sign * (scaled + delta.get(flat, 0.0))
    for stat, value in delta.items():
        out[stat] = out.get(stat, 0.0) + sign * value
    return out

def _team_part(units, drawn=True, cards=None):
    if not drawn and LORD in units:
        units = {**units, LORD: {**units[LORD], 'skillLevels': {}}}
    kinds = {i: str(ct.table('lw_hero').get(str(u['heroId']), {}).get('army_type')) for i, u in units.items()}
    kinds5 = [compte.hero_type(u['heroId']) for i, u in units.items() if i != LORD]
    line = max(compte.lineup(kinds5, cards), arena.formation_bonus(kinds5))
    out = {i: collections.Counter(dict.fromkeys(compte.LINEUP_STATS, line)) for i in units}
    for slot, stat, value in compte.passives(units, kinds):
        out[slot][stat] += value
    return out

def lord_hp(effect):
    lord = account['lord']
    return lord['hp'] * (1.0 + effect.get('75060', 0.0)) / (1.0 + lord['stats'].get('75060', 0.0))

def fight(team, drone=None, fever=False, rally=True, worn=None, cards=None, protectors=None):
    if worn is None:
        worn = [[f"{p['id']}/{p['level']}/{p['stars']}" for p in account['heroes'][str(h)]['gear']] for h in team]
    units = _units(team, 'bare_lord' in account)
    squad = max(account['squads'], key=lambda t: len(set(t) & set(team)), default=None)
    bonus, home = (account['squads'].get(squad, {}), account['squads'].get(tuple((account.get('lord') or {}).get('team', ())), {}))
    parts, types = (_team_part(units, cards=cards), collections.Counter(map(compte.hero_type, team)))
    for slot, unit in units.items():
        if slot == LORD:
            effect = _shift(account['bare_lord'], parts[slot], 1)
            effect.update({k: effect[k] + v - home[k] for k, v in bonus.items() if k in home and k in effect})
            effect.update({'75973': FEVER['75973']} if fever else {})
            before = effect.get('50066', 0.0)
            if protectors is not None:
                compte.soldiers(effect, True)
            more = (1.0 + effect.get('75060', 0.0)) * (1.0 + effect.get('50076', 0.0)) * (effect.get('50066', 0.0) - before)
            unit['effect'], unit['maxHp'], unit['maxSoldierCount'] = (effect, lord_hp(effect) + more, int(effect.get('50079', 0)))
        else:
            effect = _wear(_shift({**account['bare'][str(unit['heroId'])], **bonus}, parts[slot], 1), [tuple(map(int, p.split('/'))) for p in worn[slot - 1] if p], 1)
            effect.update({stat: account['rates'].get(stat, 0.0) * types[kind] for stat, kind in DEPLOYED.items() if types[kind]})
            effect.update(FEVER if fever else {})
            for stat, value in cartes.hero_effects(cards, list(map(compte.hero_type, team))).items():
                effect[stat] = effect.get(stat, 0.0) + value
            if protectors is not None:
                compte.soldiers(effect, True)
                effect['94074'] = protectors
            unit['effect'], unit['maxSoldierCount'] = (effect, int(effect.get('50079', 0)))
            unit['maxHp'] = compte.max_hp(effect, compte.hero_type(unit['heroId']), rally)
        magic = compte.is_magic(unit)
        unit['stat'] = {'magicDamage': float(magic), 'physicalDamage': float(not magic)}
        unit['hpBeforeStart'] = unit['initHp'] = unit['maxHp']
    sheet = account['drones'].get(drone) or {}
    chips = {int(k): v for k, v in sheet.get('skills', {}).items() if int(k) in CHIPS}
    return {'replay': [{'units': {str(i): u for i, u in units.items()}, 'actions': []}], 'summary': {'ext': {}}, 'content': {'ext.isMuster': rally}, 'drone': {'chips': chips, 'attack': max((u['effect'].get('50085', 0.0) for u in units.values())), 'stats': sheet.get('stats') or {}}}

def name_of(i, units):
    return i if i == LORD else int(units[i]['heroId'])

def simulated(data, seed, **options):
    combat.simulate(data, rng=None if seed is None else random.Random(seed), **options)
    return combat.simulate.combat

def _fight(start, seed, first):
    if 'fight' in start:
        return start['fight'].again(seed)
    start['fight'] = first()
    return start['fight']

def combat_of(target, team, drone=None, fever=False, worn=None, seed=None, start=None):
    kind, level, start = (target['kind'], int(target.get('level') or 0), {} if start is None else start)
    if kind in saison5.KINDS or kind in foes() or kind == INVASION:
        return season(target, team, drone, fever, worn, seed, start)
    if kind in CODES:
        return codeboss(kind, team, drone, fever, worn, seed, start)
    crystal = kind == 'cristal'
    played = _fight(start, seed, lambda: simulated(fight(team, drone, fever, rally=not crystal, worn=worn), seed, mode=kind if crystal else 'ver', monster_id=kind if crystal else match.drill_monster(match.drill_code(kind, level))))
    units, dealt, dead = (played.units, played.dealt, played.dead)
    ours = [i for i in units if i <= 5]
    seconds = (30.0 if crystal else 180.0) if any((i not in dead for i in ours)) else max((dead[i] for i in ours)) / 1000
    damage = {name_of(i, units): dealt[i] for i in (*ours, LORD) if i in units}
    return {'result': [sum(damage.values()), seconds, 0.0, 0.0], 'damage': damage, 'falls': {name_of(i, units): dead[i] / 1000 for i in (*ours, LORD) if i in dead}, 'troops': 0}

@functools.lru_cache(maxsize=32)
def _arena(kind, chips, level):
    sets = {'0': [[CHIP_TYPES[chip % 100 // 20], str(chip)] for chip in chips if chip % 100 // 20 in CHIP_TYPES]}
    return arena.World(CODES[kind][0], {'pieces': {}, 'heroes': {}, 'drone': sets, 'effects': {'50231': level}})

def codeboss(kind, team, drone, fever, worn, seed, start):
    if 'shots' not in start:
        start['data'], start['shots'] = boss_fight(kind, team, drone, fever, worn)
    dealt = _fight(start, seed, lambda: simulated(start['data'], seed, mode=CODES[kind][1])).dealt
    damage = {slot if slot == LORD else team[slot - 1]: value for slot, value in dealt.items() if slot <= 5 or slot == LORD}
    return {'result': [sum(damage.values()) + start['shots'], 90.0, 0.0, 0.0], 'damage': damage, 'falls': {}, 'troops': 0}

def boss_fight(kind, team, drone, fever, worn):
    made = fight(team, drone, fever, rally=False, worn=worn)
    units, chips = (made['replay'][0]['units'], made['drone']['chips'])
    world = _arena(kind, tuple(sorted(chips)), max(chips.values(), default=3))
    types = {slot: compte.hero_type(h) for slot, h in enumerate(team, start=1)}
    for part in range(6, 11):
        units[str(part)] = {'heroId': boss.BOSS_HERO[world.boss_type], 'effect': dict(world.boss_stats[part]), 'skillLevels': dict(boss.BOSS_SKILLS), 'stat': {}, 'maxSoldierCount': boss.SOLDIERS_BOSS}
    for unit in units.values():
        unit['hpBeforeStart'] = unit['initHp'] = unit['maxHp'] = boss.IMMORTAL
    events = [(float(time), 11, int(buff), [(k, float(v)) for k, v in found.items()], float(expires), (slot,)) for time, slot, buff, found, expires in arena.external_targets(world.externals, types, world.favoured, world.drone_for(types))]
    pieces = world.drone_pieces(types)
    for time, expires in world.volleys:
        for part in range(6, 11):
            share = 1.0 if part < 8 else max(pieces - 2, 0) / 3
            if share:
                events.append((float(time), 11, 700105, [('76100', 0.25 * share)], float(expires), (part,)))
    data = {'replay': [{'units': units, 'actions': []}], 'summary': {'ext': {}}, 'content': {}, 'chip_buffs': sorted(events), 'immortal': True}
    return (data, world.drone_hit * made['drone']['attack'] * pieces * len(world.volleys))

def play(*args, **more):
    return combat_of(*args, **more)['result']

@functools.lru_cache(maxsize=1)
def foes():
    return json.loads(Path(__file__).with_name('foes.json').read_text(encoding='utf-8'))

def duel(kind, level, resistance, coffee=None, cards=None, field=None):
    if kind in saison5.KINDS:
        return saison5.duel(kind, level, resistance, coffee, cards, field)
    if kind == INVASION:
        return {**invasion.duel(level), 'armies': 0}
    found = foes()[kind][str(level)]
    chips = {int(k): v for k, v in found['chips'].items() if not k.startswith('7001')}
    return {'kind': 1, 'rally': True, 'attacking': True, 'units': found['units'], 'chips': {12: chips} if chips else {}, 'shots': [], 'lord': True, 'monster': kind, 'armies': found['row']['armies'], 'drone': found['row'].get('drone') or None, 'foe': {'monsterId': None, 'level': level, 'soldier_factor': found['row']['soldier_factor'], 'meta': {}}}

def sides(target, team, drone, fever, worn):
    foe = duel(target['kind'], int(target['level']), float(target.get('resistance') or 0), target.get('coffee'), target.get('cards'), target.get('field'))
    made = fight(team, drone, fever, rally=foe['rally'], worn=worn, cards=foe.get('cards'), protectors=foe.get('protectors'))
    return (foe, made['replay'][0]['units'], made['drone'])

def season(target, team, drone, fever, worn, seed, start):
    kind = target['kind']
    if 'sides' not in start:
        start['sides'] = sides(target, team, drone, fever, worn)
    foe, units, chips = start['sides']
    fights = match.raid(foe, units, chips, seed, start) if foe['armies'] else [_fight(start, seed, lambda: match.play(foe, units, chips, seed))]
    killed, lost, troops = (sum(map(match.destroyed, fights)), sum(map(match.troops_lost, fights)), sum((float(u.get('maxSoldierCount') or 0) for u in units.values())))
    seconds, score, damage, falls = match.raid_result(fights)
    if not foe['armies']:
        score = match.monster_score(fights[0])
    elif kind in foes() and killed >= foe['armies']:
        score += match.EVEN * (1.0 - lost / troops)
    return {'result': [score, seconds, lost, killed], 'damage': damage, 'falls': falls, 'troops': troops}

def batch(text):
    job = json.loads(text)
    each = [(job['target'], team, drone, job.get('fever', False), worn[0] if worn else None) for team, drone, *worn in job['teams']]
    if job.get('detail'):
        return json.dumps([combat_of(*one) for one in each])
    if 'seeds' in job:
        return json.dumps([[play(*one, seed=seed, start=start) for seed in job['seeds']] for one, start in ((one, {}) for one in each)])
    return json.dumps([play(*one) for one in each])