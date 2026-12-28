import collections
import heapq
import itertools
import re
from . import formule as fm
from .camp import LORDS, Camp, buff_slots, camp_slots, foe_slots, in_front, turns
from .controles import Controls, effect_ids
from . import geometrie as geo
from . import journal
from . import modes
from . import moral
from . import moral as moral_rules
from . import noyau as ct
from . import pvp
from . import regles as rules
from . import resistance as st

def army_row(army_id):
    top, parts = journal.army_tables()
    columns = {key: meta[1] for key, meta in top['index'].items()}
    for part in parts:
        row = part[int(army_id)]
        if row is None:
            continue
        pool = top['vExt']
        heroes, props = ([], [])
        for slot in range(1, 7):
            hero = row[columns['hero%d' % slot]]
            if hero:
                heroes.append(tuple((int(float(x)) for x in str(hero).split('|')[:5])))
                props.append(row[columns['hero%d_property' % slot]])

        def parse(ref, pairs=True):
            text = str(pool[ref]) if isinstance(ref, (int, float)) else str(ref or '')
            return {p[0]: float(p[1]) for p in (part.split(';') for part in text.split('|')) if len(p) > 1}
        return (heroes, [parse(x) for x in props], parse(row[columns['uav_property']]), {int(k): int(v) for k, v in parse(row[columns['uav_skill']]).items()})
    return None

def monster_units(monster_id):
    ready = ct.packed('monsters').get(str(monster_id))
    if ready:
        return ({int(i): dict(unit) for i, unit in ready['units'].items()}, dict(ready['row']), {int(k): v for k, v in ready['chips'].items()})
    return monster_from_tables(monster_id)

def soldier_factor(row):
    if 'soldier_factor' in row:
        return float(row['soldier_factor'])
    soldiers = ct.army(str(row['army']).strip("[]' ").split(',')[0].strip("' "))
    return float((ct.table('lw_soldier').get(soldiers[0][2]) or {}).get('level_factor') or 600.0) if soldiers else 600.0

def owned_skill(base, star):
    table = ct.table('lw_hero_skill')
    return str(int(base) + star) if str(int(base) + star) in table else str(int(base) // 10 * 10)

def passive_slots(skill_id, row, caster, units):
    if str(row.get('target_type')) in ('1', '3'):
        return (caster,)
    if caster == LORDS[1]:
        return tuple((i for i in units if 8 <= i <= 10))
    said = re.search('Héros (Tank|Missile|Avion)', re.sub('<[^>]+>', '', str((CATALOG['skills'].get(str(skill_id)) or {}).get('desc_fr') or '')))
    troop = {'Tank': '1', 'Missile': '2', 'Avion': '3'}[said[1]] if said else str(row.get('troop_condition') or '0')
    place, kinds = (str(row.get('pos_condition') or '0'), unit_types(units))
    slots = [i for i in units if i <= 10 and (troop in ('0', 'None') or kinds[i] == troop)]
    if place in ('1', '5', '7'):
        return (*(i for i in slots if i <= 7), *((LORDS[1],) if place == '5' and LORDS[1] in units else ()))
    return tuple((i for i in slots if place != '6' or i >= 8))

def monster_from_tables(monster_id, army=None):
    row = {'id': 0, 'army': str(army), 'level': 0} if army else st.monster(monster_id)
    army_id = str(row['army']).strip("[]' ").split(',')[0].strip("' ")
    heroes, props, _, uav = army_row(army_id)
    table = ct.table('lw_hero')
    units = {}
    for n, ((hero, level, star, skill_level, rank), effect) in enumerate(zip(heroes, props), start=6):
        base = table[str(hero)]
        units[n if n <= 10 else LORDS[1]] = {'heroId': hero, 'heroLevel': level, 'rankLv': rank, 'effect': effect, 'stat': {}, 'skillLevels': {owned_skill(b, star): skill_level for b in base.get('skills') or []}, 'maxSoldierCount': int(effect.get('50079', 0))}
    skills = ct.table('lw_hero_skill')
    for n, unit in units.items():
        for skill_id, level in unit['skillLevels'].items():
            prop = (skills.get(skill_id) or {}).get('property')
            if not prop or prop == 'None' or float(skills[skill_id].get('attack_interval') or 0) < 90000:
                continue
            for part in str(prop).split('|'):
                stat, base, gain = part.split(';')[:3]
                for target in passive_slots(skill_id, skills[skill_id], n, units):
                    units[target]['effect'][stat] = units[target]['effect'].get(stat, 0.0) + float(base) + float(gain) * level
    for n, unit in units.items():
        effect = unit['effect']
        life = effect.get('50006', 0.0) * (1 + effect.get('75050', 0.0)) if n <= 10 else effect.get('52000', 0.0)
        if n > 10:
            effect['52004'] = life
        unit.update(hpBeforeStart=life, initHp=life, maxHp=life)
    return (units, row, uav)

def build(data, monster_id=None):
    _, enemy, meta = ct.header(data)
    replay = [r for r in data['replay'] if 'units' in r][0]
    units = {int(k): v for k, v in replay['units'].items() if int(k) <= 10 or int(k) == 13 or (int(k) == 14 and fm.FORMULA != 'codeboss')}
    if monster_id:
        units = {i: u for i, u in units.items() if i <= 5 or i == 13}
        found, row, _ = monster_units(monster_id)
        units.update(found)
    else:
        row = st.monster(enemy.get('monsterId')) or {}
    if fm.DROPPED:
        units = {i: {**u, 'effect': {k: v for k, v in ct.effect_of(u).items() if k not in fm.DROPPED}} if ours_slot(i) else u for i, u in units.items()}
    need = float(meta.get('monster_resistance') or row.get('monster_resistance') or 0)
    kind = int(row.get('resistance_type') or meta.get('resistance_type') or 0)
    have = max((ct.stat_of(u, st.RESISTANCE, 0) for i, u in units.items() if i <= 5), default=0)
    ours, theirs, _ = st.resistance_row(have, need, kind) if need > 0 else (1.0, 1.0, 0)
    for lord in [i for i in LORDS if i in units]:
        e = dict(units[lord].get('effect') or {})
        if '50015' not in e and '52014' in e:
            e['50015'], e['52016'] = (float(e['52014']), 0.0)
        e.setdefault('50009', float(e.get('52013', 0.0)))
        if lord == 14 and '50015' not in e and e.get('52010'):
            e.setdefault('50007', float(e['52010']))
        units[lord] = {**units[lord], 'effect': e}
    fm.RALLY = bool(ct.header(data)[0].get('ext.isMuster'))
    fm.SOLDIER_SHARE = moral_rules.start_share(units)
    fm.VICTIM_TYPES = {i: {'1': 'tank', '2': 'missile', '3': 'air'}.get(str((ct.table('lw_hero').get(str(u.get('heroId'))) or {}).get('army_type'))) for i, u in units.items() if i not in LORDS}
    if fm.FORMULA == 'pvp':
        content = pvp.content_of(data)
        pvp.set_context(pvp.battle_type(content), pvp.reinforced(content), pvp.local(content))
    if monster_id:
        factor = soldier_factor(row)
    else:
        factor = moral_rules.enemy_factor(enemy)
    moral = ct.morale_ratio(units, factor, False)
    return (units, ours, theirs, moral)

def burst_coefficient(unit, row, level):
    if int(row['id']) >= rules.MONSTER_LORD:
        return monster_lord_coefficient(row, level)
    return ct.skill_coefficient(row, level) or 0.0

def lord_group(row):
    group = str(row.get('group') or '')
    return str(int(group) - rules.MONSTER_LORD) if group.isdigit() and rules.MONSTER_LORD <= int(group) - 800000 < rules.MONSTER_LORD + 100 else group

def monster_lord_coefficient(row, level):
    said = next((part.split(',') for part in str(row.get('desc_para') or '').split('|') if part.startswith('1,') and part.count(',') == 2), None)
    return float(said[1]) + float(said[2]) * level if said else None

def embedded_damage(row, level):
    if row.get('power') == [0]:
        return (row, None)
    effects = (CATALOG['skills'].get(str(row.get('id'))) or {}).get('effects', {})
    overwhelms = lambda e: str((ct.table('lw_buff').get(str(e.get('pvp_buff_ID'))) or {}).get('type')) == '29'
    attack = next((e for e in effects.values() if e.get('pvp_actionType') == 1 and e.get('pvp_bullet') and (not overwhelms(e))), None)
    parts = str(row.get('desc_para') or '').split('|')
    if not attack or not parts or (not parts[0].startswith('1,')):
        return (row, None)
    base, gain = map(float, parts[0].split(',')[1:3])
    if str(row.get('id')) in rules.SERVER_RATE:
        base, gain = (value * float(row['damage_ratio']) for value in rules.SERVER_RATE[str(row['id'])])
    return ({**row, 'bullet': str(attack['pvp_bullet'])}, base + gain * level)

def harmless(row):
    lines = [ct.table('lw_hero_skill_effect_pvp').get(str(i)) for i in row.get('effect_pvp') or []]
    return any(lines) and (not any((e and e.get('pvp_bullet') for e in lines))) and (embedded_damage(row, 1)[1] is None)

def rebounds(row):
    return int(str(row['desc_para']).split('|')[0].split(',')[1]) - 1 if str(row.get('id')).startswith(rules.LIGHTNING) and len(str(row['id'])) == 7 else 0

def dispels(row):
    if not str(row.get('id')).startswith('5014'):
        return (0, 0, 0, 0.0)
    line = next((e for e in (ct.table('lw_hero_skill_effect_pvp').get(str(i)) or {} for i in row.get('effect_pvp') or []) if str(e.get('pvp_actionType')) == '6'), None)
    if not line:
        return (0, 0, 0, 0.0)
    step, most = (int(p.split(',')[1]) for p in str(ct.table('lw_hero_skill')['501480']['desc_para']).split('|')) if str(row['id']).startswith('50146') else (0, 0)
    return (int(str(row['desc_para']).split('|')[1].split(',')[1]), step, most, float(line.get('damage_delay') or 0))

def given(skill_id):
    row = ct.table('lw_hero_skill').get(str(skill_id)) or {}
    lines = (ct.table('lw_hero_skill_effect_pvp').get(str(i)) or {} for i in row.get('effect_pvp') or [])
    return {b for text in (row.get('buff'), *(e.get('pvp_buff_ID') for e in lines)) for b in str(text or '').split('|') if b.isdigit() and b != '0'}

def clearable(buff_id):
    row = ct.table('lw_buff').get(str(buff_id)) or {}
    return str(buff_id).startswith('50') and str(row.get('type')) == '1' and (str(row.get('is_debuff')) != '1')

def clear_order(buff_id):
    stat = str(ct.table('lw_buff')[str(buff_id)].get('para')).split(';')[0]
    return 0.0 if stat in ('76051', '75251') else 2.0 if stat == '76052' else 1.0

def per_layer(row):
    if len(str(row.get('id'))) != 7:
        return (0, 0.0)
    line = ct.table('lw_hero_skill_effect_pvp').get(str((row.get('effect_pvp') or [''])[0])) or {}
    return (int(str(line.get('pvp_cast_count_buff') or '|0').split('|')[1]), float(line.get('pvp_cast_first_interval') or 0))
_schedules, _supports = (ct.Kept(), ct.Kept())

def schedule(unit, skills, bullets):
    stat = unit.get('stat') or {}
    magic, levels = ((stat.get('magicDamage') or 0) > (stat.get('physicalDamage') or 0), tuple((unit.get('skillLevels') or {}).items()))
    key = (levels, magic, ct.stat_of(unit, '75750'), ct.stat_of(unit, '75650'), fm.FORMULA, fm.MONSTER, _loaded, id(skills), id(bullets))
    return _schedules[key] if key in _schedules else _schedules.keep(key, _schedule(unit, magic, skills, bullets))

def _schedule(unit, magic, skills, bullets):
    out = []
    cd = ct.stat_of(unit, '75750')
    for skill_id, level in (unit.get('skillLevels') or {}).items():
        row = skills.get(str(skill_id))
        if not row or (fm.FORMULA == 'pvp' and str(row.get('pvp_triggerType') or '0') not in ('0', 'None')):
            continue
        if (fm.FORMULA == 'pvp' or len(str(skill_id)) == 7) and harmless(row) or (str(skill_id).startswith(rules.FLIGHT) and len(str(skill_id)) == 7):
            continue
        coefficient = monster_lord_coefficient(row, level) if int(skill_id) >= rules.MONSTER_LORD and lord_group(row) == '800000' else ct.skill_coefficient(row, level)
        if not coefficient:
            row, coefficient = embedded_damage(row, level)
        if not coefficient and str(skill_id) in rules.BOSS_SHOTS and (fm.FORMULA == 'codeboss'):
            out.append((float(row.get('pre_cd') or 0), float(row['attack_interval']), int(skill_id), 1e-06, magic, False, (1, False, 0.0)))
            continue
        if not coefficient:
            continue
        if str(row.get('is_normal_attack')) == '1':
            period = float(row.get('attack_interval') or 0) / (1 + ct.stat_of(unit, '75650'))
        else:
            period = float(row.get('pre_cd') or 0) / (1 + cd)
            if not period and str(row.get('actionType')) == '1' and (str(row.get('triggerType') or '0') == str(row.get('pvp_triggerType') or '0') == '0') and float(row.get('attack_interval') or 0):
                out.append((0.0, float(row['attack_interval']) / (1 + cd), int(skill_id), coefficient, magic, False, shots(row, bullets)))
        if period > 0:
            first = 0.0 if fm.FORMULA == 'codeboss' and str(skill_id) in rules.BOSS_NORMAL else period
            if str(row.get('is_normal_attack')) == '1' and float(row.get('pre_cd') or 0):
                first = period * float(row['pre_cd']) / float(row['attack_interval'])
            if len(str(skill_id)) == 7 and float(row.get('attack_interval') or 0) >= rules.ONCE_MS:
                period = 1000000000.0
            out.append((first, period, int(skill_id), coefficient, magic, str(row.get('is_normal_attack')) == '1'))
            out[-1] += (shots(row, bullets),)
    return out
CATALOG = ct.packed('catalog')

def complete_catalog(known):
    table = ct.table('lw_hero_skill_effect_pvp')
    for skill_id, row in ct.table('lw_hero_skill').items():
        skill_id = str(skill_id)
        if len(skill_id) != 6 or not skill_id.startswith('50') or (known.get(skill_id) or {}).get('effects'):
            continue
        lines = {i: table[i] for i in effect_ids(skill_id, row) if i in table}
        near = known.get(skill_id) or known.get(skill_id[:5] + '5') or known.get(skill_id[:5] + '0')
        if lines and near:
            known[skill_id] = {**near, **{k: row[k] for k in near if row.get(k) is not None}, 'effects': lines}
    return known
complete_catalog(CATALOG['skills'])
HITS = ct.packed('hits').get('', {})

def alias_by_group(measured):
    groups, table = (collections.defaultdict(list), ct.table('lw_hero_skill'))
    lines = ct.table('lw_hero_skill_effect_pvp')
    aim = lambda skill_id: [tuple((str((lines.get(str(i)) or {}).get(k)) for k in ('pvp_pos_condition', 'pvp_pos_num', 'pvp_cast_count'))) for i in (table.get(skill_id) or {}).get('effect_pvp') or []]
    for skill_id, row in table.items():
        groups[str(row.get('group'))].append(skill_id)
    for skill_id in list(measured):
        for other in groups.get(str((table.get(skill_id) or {}).get('group')), ()):
            if other not in measured and aim(other) == aim(skill_id):
                measured[other] = measured[skill_id]
    return measured
HITS = alias_by_group(HITS)
HITS_CB = {}
_LOADED = {}
_loaded = None

def load_hits(mode_name):
    global _loaded
    if mode_name not in _LOADED:
        _read_hits(mode_name)
        _LOADED[mode_name] = dict(HITS_CB)
    if _loaded != mode_name:
        HITS_CB.clear()
        HITS_CB.update(_LOADED[mode_name])
        _loaded = mode_name

def _read_hits(mode_name):
    measured = ct.packed('hits')
    HITS_CB.clear()
    if mode_name.startswith('codeboss'):
        for other in ('codeboss', 'codeboss_64', 'codeboss_39'):
            if other != mode_name:
                HITS_CB.update(measured.get(other, {}))
    HITS_CB.update(measured.get(mode_name, {}))
    alias_by_group(HITS_CB)
    for skill_id in list(HITS_CB):
        if any((int(e.get('pvp_cast_count') or 1) > 1 for e in (CATALOG['skills'].get(skill_id) or {}).get('effects', {}).values())):
            del HITS_CB[skill_id]
USE_MEASURED_HITS = True

def shots(row, bullets):
    meta = bullets.get(str(row.get('bullet') or ''))
    effect = next(iter((CATALOG['skills'].get(str(row.get('id'))) or {}).get('effects', {}).values()), {})
    if len(str(row.get('id'))) == 7 and str(row.get('actionType')) == '1':
        effect = ct.table('lw_hero_skill_effect_pvp').get(str((row.get('effect_pvp') or [''])[0])) or {}
    if effect.get('pvp_cast_count') and int(effect['pvp_cast_count']) > 1:
        return (int(effect['pvp_cast_count']), False, float(effect.get('pvp_cast_interval') or 0))
    if fm.FORMULA == 'codeboss' and str(row.get('id')) in HITS_CB and (str(row.get('is_normal_attack')) == '1' or meta):
        return (max(int(round(HITS_CB[str(row['id'])]['hits'])), 1), False, float((meta or {}).get('bullet_wave_diff_time') or 0))
    if str(row.get('is_normal_attack')) == '1' or not meta:
        return (1, False, 0.0)
    waves, rows = (int(meta.get('bullet_wave_count') or 1), int(meta.get('bullet_row_count') or 1))
    everyone = str(meta.get('bullet_damage_count')) == '-1'
    if (everyone or str(row.get('id')) not in HITS) and str(row.get('id')).startswith('50') and (str(effect.get('pvp_pos_condition')) in ('4', '9', '10', '14')) and (int(effect.get('pvp_pos_num') or 0) > 0):
        return (int(effect['pvp_pos_num']), False, float(meta.get('bullet_wave_diff_time') or 0))
    if fm.FORMULA == 'codeboss':
        text = re.sub('<[^>]+>', '', str((CATALOG['skills'].get(str(row.get('id'))) or {}).get('desc_fr') or ''))
        found = re.search('à (\\d+) ennemis|(\\d+) unités? de devant|(\\d+) unités? de derrière', text)
        if found:
            return (min(int(next((g for g in found.groups() if g))), 5), False, float(meta.get('bullet_wave_diff_time') or 0))
        if re.search('à 1 ennemi|1 ennemi', text):
            return (1, False, 0.0)
    measured = HITS.get(str(row.get('id')))
    if measured and (not everyone) and USE_MEASURED_HITS and (str(row.get('id')) != '500955'):
        return (int(round(measured['hits'])), everyone, float(meta.get('bullet_wave_diff_time') or 0))
    if not everyone and USE_MEASURED_HITS and (str(row.get('id')) != '500955'):
        return (min(waves, rules.WAVES_CAP), everyone, float(meta.get('bullet_wave_diff_time') or 0))
    return (1 if everyone else waves * rows, everyone, float(meta.get('bullet_wave_diff_time') or 0))

def buff_para(buff):
    stat, base = str(buff['para']).split(';')[:2]
    return (stat, float(base))

def buff_lasts(buff, level):
    base, gain = (list(buff.get('buff_time') or [0]) + [0])[:2]
    if str(buff.get('id') or '')[:5] == '80001':
        base = rules.LORD_ARMOR_MS
    return float(base) + (float(gain or 0) * float(level) if float(base) >= 0 else 0.0)
SHELLS = 'tirs:'
STRONGEST = ('strongest',)

def effect_part(effect, key, rank):
    value = effect.get(key)
    value = value if isinstance(value, list) else str('0' if value in (None, '') else value).split('|')
    return value[min(rank, len(value) - 1)] if value else '0'

class Landing(float):
    flies = 0

    @classmethod
    def chip(cls, when, flies):
        made = cls(when)
        made.sent, made.flies = (float(when), flies)
        return made

class Watched(dict):
    touched = False

    def get(self, key, default=None):
        self.touched = True
        return dict.get(self, key, default)

def hero_buffs(units, skills, end):
    types, attacks, out = (Watched(unit_types(units)), Watched({i: ct.stat_of(u, '50015') for i, u in units.items()}), [])
    here, kinds, order = (tuple(units), tuple(types.items()), None)
    for caster, unit in units.items():
        key = (caster, tuple((unit.get('skillLevels') or {}).items()), ct.stat_of(unit, '75750'), fm.FORMULA, here, end, id(skills))
        found = _supports.get(key)
        if found is None or isinstance(found, frozenset):
            if found and 'attacks' in found and (order is None):
                order = tuple(sorted(units, key=lambda i: (-attacks[i], i)))
            more = found and (key, kinds if 'types' in found else None, order if 'attacks' in found else None)
            made = _supports.get(more) if more else None
            if made is None:
                types.touched = attacks.touched = False
                made = _hero_buffs({caster: unit}, units, types, attacks, skills, end)
                needs = frozenset((name for name, table in (('types', types), ('attacks', attacks)) if table.touched)) | (found or frozenset())
                if not needs:
                    _supports.keep(key, made)
                elif needs == found:
                    _supports.keep(more, made)
                else:
                    _supports.keep(key, needs)
            found = made
        out += found
    return sorted(out)

def _hero_buffs(casters, units, types, attacks, skills, end):
    buff_table, out = (ct.table('lw_buff'), [])
    players = fm.FORMULA == 'pvp'
    for caster, unit in casters.items():
        cd = ct.stat_of(unit, '75750')
        for skill_id, level in (unit.get('skillLevels') or {}).items():
            row = skills.get(str(skill_id))
            entry = CATALOG['skills'].get(str(skill_id)) or {}
            if 'dégâts de Contre-Attaque infligés par toute votre équipe' in re.sub('<[^>]+>', '', str(entry.get('desc_fr') or '')):
                part = str(entry.get('desc_para') or '').split('|')[-1].split(',')
                if len(part) == 3 and (caster <= 5 or fm.FORMULA == 'pvp'):
                    out.append((0.0, caster, 502260, [('75971', float(part[1]) + float(part[2]) * level)], 10 ** 9, camp_slots(caster)))
            if str(skill_id) in ('500861', rules.MARSHALL_ARM):
                continue
            awakened = row and len(str(skill_id)) == 7 and str(skill_id).startswith('50') and harmless(row)
            if not row or (str(row.get('actionType')) != '2' and (not awakened)) or (not (row.get('buff') or awakened)) or (str(row.get('is_normal_attack')) == '1') or (players and str(row.get('pvp_triggerType') or '0') not in ('0', '6', 'None')):
                continue
            period = (float(row.get('pre_cd') or 0) or (float(row.get('attack_interval') or 0) if caster in LORDS else 0.0)) / (1 + cd)
            if str(row.get('triggerType')) == '6' and row.get('triggerParam') and (not float(row.get('pre_cd') or 0)):
                base = next((v for s2, v in (unit.get('skillLevels') or {}).items() if str((skills.get(str(s2)) or {}).get('group')) == str(row['triggerParam']) and str(s2) != str(skill_id)), None)
                base_row = next((skills[str(s2)] for s2 in unit.get('skillLevels') or {} if str((skills.get(str(s2)) or {}).get('group')) == str(row['triggerParam']) and str(s2) != str(skill_id)), None)
                if base_row:
                    period = float(base_row.get('pre_cd') or base_row.get('attack_interval') or 0) / (1 + cd)
            lines = [e for e in (ct.table('lw_hero_skill_effect_pvp').get(i) for i in effect_ids(skill_id, row)) if e and e.get('pvp_buff_ID')] if players or str(skill_id).startswith('50') else []
            from_table = bool(lines)
            lines = lines or [next(iter(entry.get('effects', {}).values()), {})]
            for effect, number, buff_id in [(e, n, b) for e in lines for n, b in enumerate(str(e.get('pvp_buff_ID') or row['buff']).split('|'))]:
                troops = str(effect.get('pvp_troop_condition') or '').split('|')
                kinds = str(row.get('target_type')).split('|')
                kind = str(effect_part(effect, 'target_type', number)) if from_table and effect.get('target_type') else kinds[number] if number < len(kinds) else kinds[0]
                troop = troops[number] if number < len(troops) and troops[number] != '0' else ''
                buff = buff_table.get(buff_id)
                stance = kind == '3' and fm.FORMULA != 'codeboss' and buff and (awakened and str(buff.get('type')) == '1' or (str(buff.get('type')) == '12' and str(buff.get('sub_type')) == '5') or (str(buff.get('type')) == '1' and ',' in str(buff['para'])))
                if not stance and (not buff or str(buff.get('type')) != '1') or buff_id in ('501740', '800040', '800041', '800042', '800043', '800044', '800045', '800046'):
                    continue
                if stance:
                    parts = [p.split(';') for p in str(buff['para']).split(',')]
                    stats = [(SHELLS + parts[0][0], float(parts[0][1]))] if str(buff['type']) == '12' else [(p[0], float(p[1]) + float(p[2]) * level) for p in parts]
                    when, lasts = (period, buff_lasts(buff, level))
                    if awakened:
                        crew = min(sum((types.get(i) == '3' for i in camp_slots(caster) if i in units and i not in LORDS)), int(buff.get('max_level') or 1)) if str(skill_id).startswith(rules.FLIGHT_BOOST) else 1
                        out += [(when + 0.001, caster, int(buff_id), stats, when + 0.001 + lasts, (caster,))] * crew
                        continue
                    while period > 0 and when <= end:
                        out.append((when + 0.001, caster, int(buff_id), stats, when + 0.001 + lasts, (caster,)))
                        when += period
                    continue
                stat, base, gain = str(buff['para']).split(';')[:3]
                try:
                    value, lasts = (float(base) + float(gain) * level, buff_lasts(buff, level))
                except ValueError:
                    continue
                when, aim, flies = (period if fm.FORMULA == 'codeboss' or caster not in LORDS else 0.0, None, lambda struck: 0.0)
                targets = (caster,) if kind == '3' else camp_slots(caster)
                if kind == '0' and str(buff.get('is_debuff')) == '1':
                    targets = foe_slots(caster)
                    if 'Provoque' in str(entry.get('desc_fr') or ''):
                        targets = ('taunt',)
                place_row = effect if from_table else ct.table('lw_hero_skill_effect_pvp').get(str((row.get('effect_pvp') or [''])[0])) or {}
                lines = str(place_row.get('pvp_pos_condition') or '0').split('|')
                line = lines[number] if number < len(lines) else lines[0]
                if kind in ('0', '4') and line in ('5', '6') and (targets != ('taunt',)):
                    targets = tuple((t for t in targets if in_front(t) == (line == '5')))
                if caster == 13 and fm.FORMULA == 'codeboss':
                    targets = {'0': {80002: (8, 9, 10), 80003: (6, 7)}.get(int(buff_id) // 10, (6, 7, 8, 9, 10)), '4': (13,)}.get(kind, targets)
                if troop and kind == '4':
                    targets = tuple((t for t in targets if (t <= 5 or (fm.FORMULA == 'pvp' and t not in LORDS)) and types.get(t) == troop))
                if (players or fm.FORMULA == 'saison' or caster <= 5) and targets != ('taunt',):
                    place = effect if from_table else ct.table('lw_hero_skill_effect_pvp').get((effect_ids(skill_id, row) or [''])[0]) or {}
                    aim = lambda turn: buff_slots(place, number, caster, units, types, attacks, turn)
                    targets = aim(0)
                    flies = lambda struck: geo.arrival_ms(place, caster, struck) if struck else 0.0
                if targets != ('taunt',) and str(effect_part(place_row, 'pvp_other_condition', number)) == '6' and (str(effect_part(place_row, 'target_type', number)) == '4'):
                    targets, aim, period = (STRONGEST, None, period or float(row.get('attack_interval') or 0) / (1 + cd))
                if targets == ('taunt',):
                    out.append((when, caster, int(buff_id), [(stat, value)], lasts, targets))
                    continue
                struck, flight, moving = (targets, None, aim is not None and turns(place))
                for turn in itertools.count():
                    if moving:
                        struck, flight = (aim(turn), None)
                    if flight is None:
                        flight = max(flies(struck) if struck is not STRONGEST else 0.0, 0.001)
                    lands = when + flight
                    lands = Landing(lands)
                    lands.sent = when
                    out.append((lands, caster, int(buff_id), [(stat, value)], 10 ** 9 if lasts < 0 else lands + lasts, struck))
                    if lasts < 0 and int(buff.get('max_level') or 1) <= 1 and (struck is not STRONGEST) or period <= 0 or when + period > end:
                        break
                    when += period
    return out

def unit_types(units):
    heroes = ct.table('lw_hero')
    return {int(i): str((heroes.get(str(u.get('heroId'))) or {}).get('army_type')) for i, u in units.items()}

def chip_targets(row, rank, owner, types):
    effect = ct.table('lw_hero_skill_effect_pvp').get(str((row.get('effect_pvp') or [''])[0])) or {}

    def part(key, default):
        value = effect.get(key)
        value = value if isinstance(value, list) else str(default if value is None else value).split('|')
        return str(value[min(rank, len(value) - 1)]) if value else default
    side, line, troop = (part('target_type', '4'), part('pvp_pos_condition', '0'), part('pvp_troop_condition', '0'))
    if side == '3':
        return ()
    ours = (owner == 11) == (side == '4')
    first = 1 if ours else 6
    slots = {'5': [first, first + 1], '6': [first + 2, first + 3, first + 4]}.get(line, list(range(first, first + 5)))
    if line != '6' and (ours or fm.FORMULA == 'pvp' or 14 in types):
        slots.append(13 if ours else 14)
    wanted = {'7': '1', '8': '2', '9': '3'}.get(troop)
    return tuple((i for i in slots if not wanted or types.get(i) == wanted or i in LORDS))

def drone_skill(drone):
    return str(drone.get('skill') or rules.DRONE_SHOT)

def drone_mark(skill_id):
    row = ct.table('lw_buff')[str(ct.table('lw_hero_skill')[skill_id]['buff'])]
    stat, base, _ = str(row['para']).split(';')[:3]
    return (int(row['id']), stat, float(base), float(row['buff_time'][0]))

def drone_attack(sheet):
    return sheet['50007'] * (1 + sheet.get('75150', 0.0)) + sheet.get('50085', 0.0) + (sheet.get('50085', 0.0) - sheet.get('50095', 0.0)) * (1 + sheet.get('50088', 0.0))

def drone_shot(drone, units):
    buffs, stats = (ct.table('lw_buff'), drone.get('stats') or {})
    extra = [int(str(buff['para']).split(';')[1]) for buff in (buffs.get(str(chip)) or {} for chip in drone['chips']) if str(buff.get('type')) == '12']
    attack = drone_attack(stats) if stats.get('50007') else drone['attack'] * rules.DRONE_ATTACK
    bonus = stats.get('75948') or max((ct.stat_of(u, '75948') for i, u in units.items() if int(i) <= 5), default=0.0)
    return (min(2 + max(extra, default=0), 5), ('nôtre', attack, bonus, drone_skill(drone)))

def foe_drone(attack, units, chips):
    buffs = ct.table('lw_buff')
    extra = [int(str(buff['para']).split(';')[1]) for buff in (buffs.get(str(chip)) or {} for chip in chips) if str(buff.get('type')) == '12']
    return (12, min(2 + max(extra, default=0), 5), ('monstre', attack), drone_mark(rules.DRONE_SHOT))

def ours_slot(i):
    return i <= 5 or i == 13

def drone_volleys(data, monster_id=None, units=None):
    seen, aimed, out = ({}, {}, [])
    if data.get('drone'):
        count, values = drone_shot(data['drone'], units or build(data, monster_id)[0])
        if data.get('foe_drone'):
            out.append(foe_drone(data['foe_drone'], units or build(data, monster_id)[0], (data.get('chips_of') or {}).get(12) or ct.header(data)[2].get('uav_skill') or {}))
        out.append((11, count, values, drone_mark(drone_skill(data['drone']))))
    if data.get('drones'):
        buffs, out = (ct.table('lw_buff'), [])
        weapons = ct.header(data)[0].get('ext.weapon') or {}
        for owner, weapon in data['drones'].items():
            chips = (data.get('chips_of') or {}).get(owner)
            if chips is None:
                infos = (weapons.get(str(owner)) or {}).get('skillInfos') or {}
                chips = [i['skillId'] for i in (infos.values() if isinstance(infos, dict) else infos)]
            extra = [int(str(buff['para']).split(';')[1]) for buff in (buffs.get(str(chip)) or {} for chip in chips) if str(buff.get('type')) == '12']
            out.append((owner, min(2 + max(extra, default=0), 5), ('joueur', weapon), drone_mark(drone_skill(weapon))))
        return out
    for action in [r for r in data['replay'] if 'units' in r][0]['actions']:
        if int(action['casterIndex']) in ((12,) if data.get('drone') else (11, 12)) and str(action['skillId']).startswith('7001'):
            shooter = (int(action['casterIndex']), str(action['skillId']))
            if action.get('phase') == 1:
                aimed[shooter] = max(aimed.get(shooter, 0), len(ct.targets_of(action)))
            volley = seen.setdefault(shooter, {}).setdefault(action['time'], {})
            volley.update({t['index']: t['damage'] for t in ct.targets_of(action) if t.get('damage') and (not t.get('crit'))})
    for (owner, skill_id), volleys in seen.items():
        values = {}
        for volley in volleys.values():
            for spot, damage in volley.items():
                values.setdefault(spot, damage)
        known = sorted((v for spot, v in values.items() if spot not in LORDS))
        for spot in ([*range(6, 11)] if owner == 11 else [*range(1, 6)]) if known else ():
            values.setdefault(spot, known[len(known) // 2])
        count = max((len(v) for v in volleys.values()), default=0)
        count = count and max(count, aimed.get((owner, skill_id), 0))
        row = ct.table('lw_buff').get(str(ct.table('lw_hero_skill')[skill_id].get('buff'))) or {}
        if count and row.get('para'):
            stat, base, _ = str(row['para']).split(';')[:3]
            out.append((owner, count, {} if monster_id and owner == 11 else values, (int(row['id']), stat, float(base), float(row['buff_time'][0]))))
    return out

def chip_levels(data, skills, owner):
    table, out = (ct.table('lw_buff'), {})
    for action in [r for r in data['replay'] if 'units' in r][0]['actions']:
        if int(action['casterIndex']) != owner or int(action['skillId']) in out or str((skills.get(str(action['skillId'])) or {}).get('actionType')) != '2':
            continue
        shield = next((b for b in str(skills[str(action['skillId'])].get('buff') or '').split('|') if str((table.get(b) or {}).get('type')) == '9'), None)
        for target in ct.targets_of(action):
            if shield and (target.get('shieldChange') or 0) > 0 and (int(action['skillId']) not in out):
                base, gain = map(float, str(table[shield]['para']).split(';')[:2])
                out[int(action['skillId'])] = round((target['shieldChange'] - base) / gain) if gain else 1
            for change in (target.get('buffChanges') or {}).values():
                para = str((table.get(str(change['buffId'])) or {}).get('para')).split(';')
                value = next((c['value'] for c in (change.get('effectChanges') or {}).values() if str(c['effectId']) == para[0]), None)
                if value is not None and len(para) >= 3 and (not change.get('remove')):
                    out[int(action['skillId'])] = round((abs(value) - abs(float(para[1]))) / abs(float(para[2]))) if float(para[2]) else 1
    return out

def foe_chips(data, skills, monster_id=None):
    fixed = data.get('chips_of') or {}
    if 12 in fixed:
        return fixed[12]
    levels = monster_units(monster_id)[2] if monster_id else {int(k): int(v) for k, v in (ct.header(data)[2].get('uav_skill') or {}).items()}
    return levels or chip_levels(data, skills, 12)

def drone_buffs(data, skills, end, monster_id=None):
    content, _, _ = ct.header(data)
    mine = (data.get('drone') or {}).get('chips') or {int(i['skillId']): int(i['skillLv']) for i in ((content.get('ext.weapon') or {}).get('11', {}).get('skillInfos') or {}).values()}
    mine = (data.get('chips_of') or {}).get(11, mine)
    theirs = foe_chips(data, skills, monster_id)
    out = []
    types = unit_types({**[r for r in data['replay'] if 'units' in r][0]['units'], **(monster_units(monster_id)[0] if monster_id else {})})
    for owner, levels in ((11, mine), (12, theirs)):
        key = (owner, tuple(levels.items()), tuple(types.items()), end, id(skills), fm.FORMULA)
        out += _supports[key] if key in _supports else _supports.keep(key, _drone_buffs(owner, levels, types, skills, end))
    return sorted(out)

def _drone_buffs(owner, levels, types, skills, end):
    buff_table, out = (ct.table('lw_buff'), [])
    for skill_id, level in levels.items():
        row = skills.get(str(skill_id))
        if not row or str(row.get('actionType')) != '2' or (not row.get('buff')):
            continue
        pre, interval = (float(row.get('pre_cd') or 0), float(row.get('attack_interval') or 0))
        dates = [pre] if pre > 0 else [1.0] if interval >= 90000 else list(range(rules.DRONE_PERIOD_MS, int(end) + 1, rules.DRONE_PERIOD_MS))
        if pre > 0 and float((ct.table('lw_hero_skill_effect_pvp').get((effect_ids(skill_id, row) or [''])[0]) or {}).get('horizontal_speed') or 0):
            dates = [Landing.chip(pre, 2)]
        for rank, buff_id in enumerate(str(row['buff']).split('|')):
            buff = buff_table.get(buff_id)
            if not buff or str(buff.get('type')) != '1':
                continue
            stat, base, gain = str(buff['para']).split(';')[:3]
            value, lasts = (float(base) + float(gain) * level, float((buff.get('buff_time') or [0])[0]))
            for when in dates:
                out.append((when, owner, int(buff_id), [(stat, value)], 10 ** 9 if lasts < 0 else when + lasts, chip_targets(row, rank, owner, types)))
    return out

def logged_chip_buffs(data, end):
    out = {}
    for replay in [r for r in data['replay'] if 'units' in r][:1]:
        for action in replay['actions']:
            if int(action['casterIndex']) != 11:
                continue
            for target in ct.targets_of(action):
                for change in (target.get('buffChanges') or {}).values():
                    stats = [(c['effectId'], c['value']) for c in (change.get('effectChanges') or {}).values() if not change.get('remove')]
                    if stats and 0 < change.get('buffDuration', 0) < 2 * 10 ** 8 and (action['time'] <= end):
                        key = (action['time'], change['buffId'], tuple(((str(s), v) for s, v in stats)), change['buffDuration'])
                        out.setdefault(key, []).append(int(target['index']))
    return sorted(((when, 11, buff, [(str(s), v) for s, v in stats], lasts, tuple(sorted(set(aim)))) for (when, buff, stats, lasts), aim in out.items()))

def shield_events(units, skills, data, end, monster_id=None):
    buff_table, places, out = (ct.table('lw_buff'), ct.table('lw_hero_skill_effect_pvp'), [])
    for caster, unit in units.items():
        cd = ct.stat_of(unit, '75750')
        for skill_id in unit.get('skillLevels') or {}:
            row = skills.get(str(skill_id))
            if not row or str(row.get('actionType')) != '2' or (not row.get('buff')):
                continue
            for rank, buff_id in enumerate(str(row['buff']).split('|')):
                buff = buff_table.get(buff_id)
                if not buff or str(buff.get('type')) != '9':
                    continue
                part = float(str(buff['para']).split(';')[0])
                amount = part * float(unit.get('maxHp') or 0) if part < 1 else part
                lasts = float((buff.get('buff_time') or [0])[0])
                if str(row.get('pvp_triggerType')) == '8':
                    continue
                period = max(float(row.get('pre_cd') or 0), float(row.get('attack_interval') or 0)) / (1 + cd)
                place = places.get((effect_ids(skill_id, row) or [''])[0])
                allies = buff_slots(place, rank, caster, units, {}, {}) if place else tuple((i for i in units if i in camp_slots(caster)))
                when = period
                while when <= end:
                    out.append((when, caster, allies, amount, when + lasts, False))
                    when += period
    chips = (data.get('drone') or {}).get('chips') or {}
    known = {**(data.get('chips_of') or {}), **({11: chips} if chips else {})}
    theirs = foe_chips(data, skills, monster_id)
    if theirs:
        known[12] = theirs
    for owner, chip, level in [(owner, chip, level) for owner, levels in known.items() for chip, level in levels.items()]:
        row = skills.get(str(chip)) or {}
        for rank, buff_id in enumerate(str(row.get('buff') or '').split('|')):
            buff = buff_table.get(buff_id) or {}
            if str(buff.get('type')) == '9':
                base, gain = map(float, str(buff['para']).split(';')[:2])
                for when in range(0, int(end) + 1, rules.CHIP_SHIELD_PERIOD_MS):
                    out.append((Landing.chip(when, 1), owner, tuple((i for i in chip_targets(row, rank, owner, unit_types(units)) if i in units)), base + gain * level, when + rules.CHIP_SHIELD_MS, False))
    for drone in () if chips else (11, 12) if fm.FORMULA == 'pvp' else (11,):
        if drone in known:
            continue
        first, chip = next(((t, str(a['skillId'])) for a in [r for r in data['replay'] if 'units' in r][0]['actions'] if int(a['casterIndex']) == drone for t in ct.targets_of(a) if t.get('shieldChange', 0) > 0), (None, None))
        row = skills.get(chip) or {}
        rank = next((n for n, b in enumerate(str(row.get('buff') or '').split('|')) if str((buff_table.get(b) or {}).get('type')) == '9'), 0)
        allies = [i for i in (chip_targets(row, rank, drone, unit_types(units)) if first else ()) if i in units]
        for when in range(0, int(end) + 1, rules.CHIP_SHIELD_PERIOD_MS) if first else ():
            out.append((Landing.chip(when, 1), drone, tuple(allies), float(first['shieldChange']), when + rules.CHIP_SHIELD_MS, False))
    return sorted(out)

class Combat:

    def __init__(self, data, enemy_const, limit, monster_id, ours_const, ours_cap, rng=None):
        self.dot_parts = data.get('dot_parts') or {}
        self.immortal = bool(data.get('immortal'))
        self.rng = rng
        self.skills, self.heroes, self.bullets = (ct.table('lw_hero_skill'), ct.table('lw_hero'), ct.table('lw_bullet'))
        self.units, self.factor_ours, self.factor_theirs, self.moral = build(data, monster_id)
        units = self.units
        self.both = fm.FORMULA == 'pvp'
        self.awake = not self.both and (14 in units or any((int(s) % 100 >= 40 for i in units if 6 <= i <= 10 for s in units[i].get('skillLevels') or {})))
        kinds = unit_types(units)
        self.camps = {ours: Camp(ours, units, collections.Counter((kinds[i] for i in units if i in (range(1, 6) if ours else range(6, 11)))), ours or self.both or self.awake) for ours in (True, False)}
        self.camp_of = {i: self.camps[self.mine(i)] for i in (*units, 11, 12)}
        self.enemy_const, self.ours_const, self.ours_cap = (enemy_const, ours_const, ours_cap)
        self.effects = {i: ct.effect_of(u) for i, u in units.items()}
        self.buffs = ct.Buffs()
        if self.both:
            for i, unit in units.items():
                for stat, value in pvp.permanent_stats(unit):
                    self.buffs.active[i]['passif', i, stat] = ([(stat, value)], 10 ** 9)
        self.queue = []
        self.shot_info, self.normal_of, self.followers = ({}, {}, collections.defaultdict(list))
        self.texts = {}
        self.normal_info = {}
        self.end = limit or ((data.get('summary') or {}).get('ext') or {}).get('totalTime') or 10 ** 9
        self.horizon = min(self.end, rules.HORIZON_MS)
        self.heavy = {}
        self._schedule_skills()
        self.summons = self._pebbles()
        self.layered = {i for i, unit in units.items() if any((next(iter((CATALOG['skills'].get(str(k)) or {}).get('effects', {}).values()), {}).get('pvp_cast_count_buff') for k in unit.get('skillLevels') or {}))}
        self.raised = {}
        for i in self.layered:
            more_id, more = str(ct.table('lw_buff')['500940']['max_level_buff']).split(';')
            if any((more_id in given(s) for s in units[i].get('skillLevels') or {} if len(str(s)) == 7)):
                self.raised[i] = (float(more), float(ct.table('lw_buff')[more_id]['buff_time'][0]))
        self.data = data
        chip = drone_buffs(data, self.skills, self.horizon, monster_id)
        if data.get('chip_buffs') is not None:
            chip = list(data['chip_buffs'])
        elif 11 not in (data.get('chips_of') or {}) and (not any((m[1] == 11 for m in chip))):
            chip += logged_chip_buffs(data, self.horizon)
        self.volleys = drone_volleys(data, monster_id, units) if data.get('chip_buffs') is None else []
        if self.volleys:
            chip = [m for m in chip if not str(m[2]).startswith('7001')]
        self.next_volley = rules.DRONE_PERIOD_MS
        self.made = sorted(hero_buffs(units, self.skills, self.horizon) + chip, key=lambda m: m[:3])
        self.taunt_debuffs = collections.defaultdict(list)
        for _, who, buff_id, stats, lasts, aimed_at in [m for m in self.made if m[5] == ('taunt',)]:
            self.taunt_debuffs[who].append((buff_id, stats, lasts))
        self.made = [m for m in self.made if m[5] != ('taunt',)]
        self._init_dominator()
        self.grants = shield_events(units, self.skills, data, self.horizon, monster_id)
        self.breakers = {c for c, u in units.items() if '502190' in (u.get('skillLevels') or {})}
        self.buff_rows, self.dot_cache, self.self_cache = (ct.table('lw_buff'), {}, {})
        self._init_targeting()
        self.vortex = {}
        self._init_vortex()
        self.controls = Controls(self, self.skills, ct.table('lw_hero_skill_effect_pvp'), self.buff_rows, CATALOG['skills'])

    @staticmethod
    def mine(i):
        return i <= 5 or i == 11 or i == 13

    def plays(self, i):
        return self.both or i <= 5 or i == 13 or (self.awake and (6 <= i <= 10 or i == 14))

    def _turn(self, hero, skill_id):
        place = 5 if hero in LORDS else (hero - 1) % 5
        return ((9 - int(self.skills[str(skill_id)].get('priority') or 0)) * 20 + 2 * place + (not self.mine(hero))) * 1e-06

    def _schedule_skills(self):
        skills = self.skills
        for i, unit in self.units.items():
            for skill_id, level in (unit.get('skillLevels') or {}).items():
                row = skills.get(str(skill_id)) or {}
                if str(row.get('triggerType')) == '6' and row.get('triggerParam') and (not float(row.get('pre_cd') or 0)):
                    base = next((s for s in unit['skillLevels'] if str((skills.get(str(s)) or {}).get('group')) == str(row['triggerParam']) and s != skill_id), None)
                    last = str((skills.get(str(base)) or {}).get('desc_para') or '').split('|')[-1].split(',')
                    coefficient = float(last[1]) if len(last) == 2 and last[0] == '1' else ct.skill_coefficient(row, level)
                    if base and coefficient:
                        stat = unit.get('stat') or {}
                        magic = (stat.get('magicDamage') or 0) > (stat.get('physicalDamage') or 0)
                        if str(row.get('pvp_triggerType')) == '6':
                            self.followers[i, int(base)].append((int(skill_id), coefficient, magic, 1, rules.FOLLOW_UP_DELAY_MS, 0, False))
                        elif float(row.get('attack_interval') or 0):
                            self.shot_info[i, int(skill_id)], self.normal_of[i, int(skill_id)] = (shots(row, self.bullets), False)
                            heapq.heappush(self.queue, (self._turn(i, skill_id), i, int(skill_id), coefficient, magic, float(row['attack_interval'])))
            for first, period, skill_id, coefficient, magic, normal, shot in schedule(unit, skills, self.bullets):
                self.shot_info[i, skill_id] = shot
                self.normal_of[i, skill_id] = normal
                if normal:
                    self.normal_info.setdefault(i, (skill_id, coefficient, magic))
                heapq.heappush(self.queue, (first + self._turn(i, skill_id), i, skill_id, coefficient, magic, period))
            if self.plays(i):
                self._shells_and_flight(i, unit)

    def _shells_and_flight(self, i, unit):
        levels, stat = (unit.get('skillLevels') or {}, unit.get('stat') or {})
        magic = (stat.get('magicDamage') or 0) > (stat.get('physicalDamage') or 0)
        for skill_id, level in levels.items():
            row = self.skills.get(str(skill_id)) or {}
            if str(skill_id) in rules.HEAVY_ROOF and fm.FORMULA != 'codeboss':
                base = next((s for s in levels if str((self.skills.get(str(s)) or {}).get('group')) == str(row['triggerParam'])), None)
                parts = str((self.skills.get(str(base)) or {}).get('desc_para') or '').split('|')
                if base and parts[-1].startswith('7,'):
                    every = int([p for p in parts if p.startswith('10,')][-1].split(',')[1]) if str(self.skills[str(base)].get('is_normal_attack')) == '1' else 1
                    self.heavy[i, int(skill_id)] = (float(parts[-1].split(',')[1]), rules.HEAVY_ROOF[str(skill_id)])
                    self.followers[i, int(base)].append((int(skill_id), 1.0, magic, every, 0.0, 0, False))
            elif str(skill_id).startswith(rules.FLIGHT) and len(str(skill_id)) == 7:
                base = next((s for s in levels if str((self.skills.get(str(s)) or {}).get('is_normal_attack')) == '1'), None)
                boost = next((int(b) for s in levels if str(s).startswith(rules.FLIGHT_BOOST) and len(str(s)) == 7 for b in given(s) if clearable(b)), None)
                if base and boost:
                    self.followers[i, int(base)].append((int(skill_id), ct.skill_coefficient(row, level), magic, 1, 0.0, boost, False))
            elif str(skill_id) == rules.EM_CHARGE and fm.FORMULA != 'codeboss':
                base = next((s for s in levels if str((self.skills.get(str(s)) or {}).get('is_normal_attack')) == '1'), None)
                if base:
                    self.followers[i, int(base)].append((int(skill_id), float(str(row['desc_para']).split('|')[1].split(',')[1]), magic, int(ct.table('lw_buff')['501050']['max_level']), 0.0, 0, True))

    def _pebbles(self):
        out = []
        for i, unit in self.units.items():
            levels = unit.get('skillLevels') or {}
            if rules.PEBBLE_OWNER in {str(k) for k in levels} and self.plays(i):
                group = str(self.skills[rules.PEBBLE]['triggerParam'])
                tactic = next((int(k) for k in levels if str((self.skills.get(str(k)) or {}).get('group')) == group), None)
                stat = unit.get('stat') or {}
                if tactic:
                    out.append((i, tactic, ct.skill_coefficient(self.skills[rules.PEBBLE], 1), (stat.get('magicDamage') or 0) > (stat.get('physicalDamage') or 0)))
        return out

    def _init_vortex(self):
        buff = self.buff_rows['501740']
        for i, unit in self.units.items():
            if '501745' in {str(k) for k in unit.get('skillLevels') or {}} and i in self.normal_info and self.plays(i):
                self.vortex[i] = min(2 * self.camp_of[i].types['3'], int(buff['max_level']))
                self._vortex(i)

    def _vortex(self, hero):
        stat, value = buff_para(self.buff_rows['501740'])
        self.buffs.active[hero][501740, hero] = ([(stat, value * self.vortex[hero])], 10 ** 9 if self.vortex[hero] else 0)

    def _init_targeting(self):
        self.assaults = []
        self.last_target, self.marks, self.mark_layers = ({}, {}, collections.Counter())
        self.tactic_marks, self.taunts, self.taunted, self.taunt_count = ({}, {}, {}, collections.Counter())
        self.last_counter = {}
        self.taunt_buffs, self.immune = ({}, {})
        for i, unit in self.units.items():
            for skill_id in unit.get('skillLevels') or {}:
                row = self.skills.get(str(skill_id)) or {}
                for buff_id in str(row.get('buff') or '').split('|'):
                    if str((self.buff_rows.get(buff_id) or {}).get('type')) == '24':
                        self.immune[i] = (float(row.get('pre_cd') or 0) / (1 + self.effects[i].get('75750', 0.0)), set(str(self.buff_rows[buff_id]['para']).split(';')))
        self._init_taunts()
        for i, unit in self.units.items():
            for skill_id, level in (unit.get('skillLevels') or {}).items():
                row = self.skills.get(str(skill_id)) or {}
                if not self.plays(i) or str(row.get('actionType')) != '2':
                    continue
                place, state = (ct.table('lw_hero_skill_effect_pvp').get((effect_ids(skill_id, row) or [''])[0]) or {}, 0)
                for rank, buff_id in enumerate(str(place.get('pvp_buff_ID') or '').split('|')):
                    buff = self.buff_rows.get(buff_id) or {}
                    if str(buff.get('type')) != '8':
                        continue
                    lasts, holders = (buff_lasts(buff, level), buff_slots(place, rank, i, self.units, unit_types(self.units), {}))
                    ratio, gap = (str(buff.get('para')).split(';') + ['1000'])[:2]
                    camp = self.camp_of[i]
                    camp.counter_ratio, camp.counter_gap = (float(ratio), float(gap))
                    period = float(row.get('pre_cd') or 0) / (1 + ct.stat_of(unit, '75750'))
                    when = period
                    while period > 0 and when < self.horizon:
                        camp.counter_casts.append((when, lasts, i, holders, place, state))
                        when += period
                    state += 1
        for i, unit in self.units.items():
            if i in LORDS or not self.plays(i):
                continue
            for skill_id, level in (unit.get('skillLevels') or {}).items():
                entry = CATALOG['skills'].get(str(skill_id)) or {}
                text = re.sub('<[^>]+>', '', str(entry.get('desc_fr') or ''))
                if "ayant l'Attaque la plus élevée ciblera en priorité la cible" in text:
                    row = self.skills.get(str(skill_id)) or {}
                    cd = ct.stat_of(unit, '75750')
                    period = float(row.get('pre_cd') or 0) / (1 + cd)
                    if period > 0:
                        self.assaults.append([period, period, i, 0])
                if str((self.skills.get(str(skill_id)) or {}).get('is_normal_attack')) == '1':
                    for effect in (entry.get('effects') or {}).values():
                        buff = self.buff_rows.get(str(effect.get('pvp_buff_ID')))
                        if buff and str(buff.get('type')) == '1' and (str(buff.get('is_debuff')) == '1') and (int(buff.get('max_level') or 1) > 1):
                            stats = []
                            for part in str(buff['para']).split(','):
                                stat, base, gain = (part.split(';') + ['0', '0'])[:3]
                                stats.append((stat, float(base) + float(gain) * level))
                            tanks = self.camp_of[i].types['1']
                            cap = max(1, min(int(buff['max_level']), tanks)) if int(buff['id']) in rules.MARK_PER_TANK else int(buff['max_level'])
                            self.marks[i, int(skill_id)] = (int(buff['id']), stats, cap)
                if 'Provoque' in text and 'charge' in text:
                    count = re.search('Provoque (\\d+) ennemis', text)
                    for effect in (entry.get('effects') or {}).values():
                        for buff_id in str(effect.get('pvp_buff_ID')).split('|'):
                            buff = self.buff_rows.get(buff_id)
                            if count and buff and (str(buff.get('type')) == '1') and (str(buff.get('is_debuff')) == '1') and (int(buff.get('max_level') or 1) > 1):
                                stats = [(p.split(';')[0], float(p.split(';')[1])) for p in str(buff['para']).split(',')]
                                self.tactic_marks[i, int(skill_id)] = (int(buff_id), stats, int(buff['max_level']))

    def _init_taunts(self):
        queued = {(who, skill_id) for _, who, skill_id, *_ in self.queue}
        for i, unit in self.units.items():
            for skill_id in unit.get('skillLevels') or {}:
                for effect in ((CATALOG['skills'].get(str(skill_id)) or {}).get('effects') or {}).values():
                    found = next((self.buff_rows[b] for b in str(effect.get('pvp_buff_ID')).split('|') if str((self.buff_rows.get(b) or {}).get('type')) == '7'), None)
                    if not found:
                        continue
                    key = (i, int(skill_id))
                    self.taunt_buffs[key] = str(found['id'])
                    self.taunts[key] = (int(str(effect.get('pvp_pos_num') or 1).split('|')[0]), float(found['buff_time'][0]), str(effect.get('pvp_pos_condition')).split('|')[0] == '9')
                    period = float((self.skills.get(str(skill_id)) or {}).get('pre_cd') or 0) / (1 + self.effects[i].get('75750', 0.0))
                    if key not in queued and period > 0:
                        self.shot_info[key] = (1, False, 0.0)
                        heapq.heappush(self.queue, (period + self._turn(i, skill_id), i, int(skill_id), 0.0, False, period))

    def _init_dominator(self):
        for camp in self.camps.values():
            unit = self.units.get(camp.lord) if camp.plays else None
            for skill_id, level in ((unit or {}).get('skillLevels') or {}).items():
                row = self.skills.get(str(skill_id))
                if row and lord_group(row) in ('800000', '800010', '800020', '800030', '800040'):
                    camp.dom[lord_group(row)] = (str(skill_id), level, row)
            if '800030' in camp.dom and '800000' in camp.dom:
                hunt = camp.dom['800030'][2]
                camp.need, camp.rest = (float(part.split(',')[1]) * scale for part, scale in zip(str(hunt['desc_para']).split('|')[::2], (1, 1000)))
                camp.burst = burst_coefficient(unit, hunt, camp.dom['800030'][1])
                if '800020' in camp.dom:
                    star, level, _ = camp.dom['800020']
                    star = str(int(star) % rules.MONSTER_LORD)
                    rows, gain = (ct.table('lw_buff'), str(int(star) + 20))
                    _, base, grown = (float(v) for v in str(rows[star]['para']).split(';'))
                    crit = self.data.get('dominator_crit') or -rules.DOMINATOR_DRAINED * (base + grown * level)
                    lasts = float(rows[gain]['buff_time'][0])
                    self.made = sorted(self.made + [(t, camp.lord, int(gain), [('50011', crit)], t + lasts, (camp.lord,)) for t in range(0, int(self.horizon) + 1, rules.DOMINATOR_CRIT_EVERY_MS)])

    def _energy(self, skill_id):
        key = ('énergie', skill_id)
        if key not in self.self_cache:
            row = self.skills.get(str(skill_id)) or {}
            effect = ct.table('lw_hero_skill_effect_pvp').get(str((row.get('effect_pvp') or [''])[0])) or {}
            self.self_cache[key] = str(row.get('display_type')) == '2' or (str(row.get('actionType')) == '1' and str(effect.get('pvp_damage_type')) == '1')
        return self.self_cache[key]

    def _charge_spec(self, caster, skill_id):
        key = ('charges', caster, skill_id)
        if key not in self.self_cache:
            self.self_cache[key] = None
            group = str((self.skills.get(str(skill_id)) or {}).get('group'))
            for owned in self.units[caster].get('skillLevels') or {}:
                for buff_id in str((self.skills.get(str(owned)) or {}).get('buff') or '').split('|') if group == rules.CHARGED_TACTIC else ():
                    if buff_id == rules.CHARGED_BUFF:
                        _, charge, gain = str(self.buff_rows[buff_id]['para']).split(';')
                        self.self_cache[key] = (int(charge), float(gain))
        return self.self_cache[key]

    def _owns_buff(self, caster, buff_id):
        key = ('porte', caster, buff_id)
        if key not in self.self_cache:
            self.self_cache[key] = any((buff_id in str((self.skills.get(str(owned)) or {}).get('buff') or '').split('|') for owned in self.units[caster].get('skillLevels') or {}))
        return self.self_cache[key]

    def _salvo(self, skill_id):
        return any((int(e.get('pvp_cast_count') or 1) > 1 for e in (CATALOG['skills'].get(str(skill_id)) or {}).get('effects', {}).values()))

    def _aim_rule(self, skill_id):
        key = ('visée', skill_id)
        if key not in self.self_cache:
            table = ct.table('lw_hero_skill_effect_pvp')
            rows = [table.get(str(i)) or {} for i in (self.skills.get(str(skill_id)) or {}).get('effect_pvp') or []]
            row = next((e for e in rows if e.get('pvp_bullet')), None)
            self.self_cache[key] = row and (row, str(row.get('pvp_pos_condition') or '0').split('|')[0], str(row.get('pvp_other_condition') or '0').split('|')[0], int(str(row.get('pvp_pos_num') or 1).split('|')[0]))
        return self.self_cache[key]

    def _text(self, skill_id):
        if skill_id not in self.texts:
            self.texts[skill_id] = re.sub('<[^>]+>', '', str((CATALOG['skills'].get(str(skill_id)) or {}).get('desc_fr') or ''))
        return self.texts[skill_id]

    @staticmethod
    def _posed(skill_id, row):
        effects = [e for e in (ct.table('lw_hero_skill_effect_pvp').get(i) for i in effect_ids(skill_id, row)) if e]
        posed = {b for e in effects for b in str(e.get('pvp_buff_ID') or '').split('|')}
        return sorted(posed - {''}) if str(skill_id) in rules.HEAVY_ROOF else [b for b in str(row.get('buff') or '').split('|') if not effects or b in posed]

    def _self_specs(self, caster, skill_id, level):
        key = (caster, skill_id)
        if key not in self.self_cache:
            self.self_cache[key] = []
            row = self.skills.get(str(skill_id)) or {}
            if str(row.get('actionType')) == '1' and row.get('buff') and (str(row.get('is_normal_attack')) != '1'):
                for buff_id in Combat._posed(skill_id, row):
                    buff = self.buff_rows.get(buff_id)
                    if buff and str(buff.get('type')) == '1' and (buff_id != '500940'):
                        stat, base, gain = (str(buff['para']).split(';') + ['0', '0'])[:3]
                        lasts = float((buff.get('buff_time') or [0])[0])
                        if stat in rules.SELF_STATS and (lasts > 0 or (lasts < 0 and str(buff.get('is_debuff') or '0') != '1')):
                            self.self_cache[key].append((int(buff_id), stat, float(base) + float(gain) * float(level), lasts if lasts > 0 else 1000000000.0, int(buff.get('max_level') or 1)))
        return self.self_cache[key]

    def _weaken_specs(self, caster, skill_id):
        key = ('coup', caster, skill_id)
        if key not in self.self_cache:
            row, self.self_cache[key] = (self.skills.get(str(skill_id)) or {}, [])
            if str(row.get('actionType')) == '1' and str(row.get('is_normal_attack')) != '1':
                level = (self.units[caster].get('skillLevels') or {}).get(str(skill_id), 1)
                for buff_id in Combat._posed(skill_id, row):
                    buff = self.buff_rows.get(buff_id)
                    if buff and str(buff.get('type')) == '1' and (str(buff.get('is_debuff')) == '1') and (',' not in str(buff['para'])) and ((caster, skill_id) not in self.tactic_marks):
                        stat, base, gain = (str(buff['para']).split(';') + ['0', '0'])[:3]
                        self.self_cache[key].append((int(buff_id), stat, float(base) + float(gain) * float(level), buff_lasts(buff, level), int(buff.get('max_level') or 1)))
        return self.self_cache[key]

    def _dot_spec(self, caster, skill_id):
        key = (caster, skill_id)
        if key not in self.dot_cache:
            self.dot_cache[key] = None
            for buff_id in sorted(given(skill_id)) if len(str(skill_id)) == 7 else str((self.skills.get(str(skill_id)) or {}).get('buff') or '').split('|'):
                row = self.buff_rows.get(buff_id)
                if row and str(row.get('type')) == '2' and (str(row.get('para')).count(';') >= 3):
                    para = str(row['para']).split(';')
                    cap = int(row.get('max_level') or 1)
                    per_hero = rules.DOT_PER_HERO.get(int(buff_id))
                    if per_hero:
                        cap = min(cap, per_hero * self.camp_of[caster].types[str((self.heroes.get(str(self.units[caster].get('heroId'))) or {}).get('army_type'))])
                    self.dot_cache[key] = (int(buff_id), float(self.dot_parts.get(buff_id, para[2])), float(para[3]), float((row.get('buff_time') or [0])[0]) or rules.DOT_DEFAULT_MS, cap)
        return self.dot_cache[key]

def settle(mode, units):
    if mode is not None and (not mode.counters):
        fm.VICTIM_TYPES = {i: kind for i, kind in fm.VICTIM_TYPES.items() if not 6 <= i <= 10}
    if mode is not None and mode.helpers:
        fm.TEAM_SCALE = fm.team_scale(units, mode.helpers, mode.helper_share, mode.lineup_share)
    if mode is not None and mode.enemy_level:
        fm.POWER = moral.boss_morale(units, mode.enemy_level)

def simulate(data, enemy_const=1.0, limit=None, monster_id=None, ours_const=1.0, ours_cap=2.0, mode=None, rng=None, detail=False):
    if mode is not None:
        mode = modes.get(mode) if isinstance(mode, str) else mode
        for need in ('enemy_const', 'ours_const'):
            if getattr(mode, need) is None:
                raise SystemExit('mode %s : %s pas encore mesuré (%s)' % (mode.name, need, mode.note))
        enemy_const, ours_const, ours_cap = (mode.enemy_const, mode.ours_const, mode.ours_cap)
        limit = limit or mode.limit_ms
        fm.FORMULA, fm.BOSS_TYPE = (mode.formula, mode.boss_type)
        load_hits(mode.name)
    else:
        fm.FORMULA = 'saison'
    fm.IGNORED, fm.TEAM_SCALE = (mode.ignored if mode is not None else (), {})
    fm.DROPPED = () if mode is None or mode.versus_monster else pvp.VERSUS_MONSTERS

    def prepare():
        combat = Combat(data, enemy_const, limit, monster_id, ours_const, ours_cap, rng)
        settle(mode, combat.units)
        return combat
    from . import natif
    simulate.combat = natif.play(data, mode, monster_id, (enemy_const, limit, ours_const, ours_cap), rng, prepare, detail)
    return simulate.combat.result()