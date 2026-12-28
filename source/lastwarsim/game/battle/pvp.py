from . import formule as fm
from .journal import table
BASE_RATES = ('50', '56')
REINFORCED = 'renfort'
GARRISON = '94043'
BASE, BASE_REINFORCED = ('base', 'base_renfort')
FIELD = 'terrain'
UNNAMED_BUILDING = 45
THRONE = 13
ROLE_RATES = {11: (('72', '77'), ('73', '77')), 9: (('72', '59', '61'), ('73', '52')), REINFORCED: (('72', '59', '61'), ('73', '58')), 10: (('72',), ('73', '58')), 20: (('72',), ('73', '58')), UNNAMED_BUILDING: (('72',), ('73', '58')), FIELD: (('72',), ('73',)), THRONE: (('72',), ('73', '58')), 8: (('72',), ('73',)), 14: (('72',), ('73',)), BASE: (('72', '59', '61'), ('73', '52')), BASE_REINFORCED: (('72', '59', '61'), ('73', '58'))}
TRIAL = 53
ROLE_RATES[TRIAL] = ROLE_RATES[11]
CAMP_RATES = {8: ('75350', '75351'), **dict.fromkeys((9, REINFORCED, BASE, BASE_REINFORCED, THRONE), (None, GARRISON))}
TRAIN, TRAIN_RATE = (14, {'751': 1.0, '752': 2.0})
ZONE_ATTACK = {kind: ('75170', '75976') for kind in (9, REINFORCED, 10, 20, UNNAMED_BUILDING)}
ZONE_ATTACK |= dict.fromkeys((BASE, BASE_REINFORCED, FIELD, THRONE), ('75174',))
ZONED = (BASE, BASE_REINFORCED, FIELD, THRONE)
ZONE_DEFENCE = '75274'
HOME_ATTACK, AWAY_ATTACK = ('75175', '75176')
AWAY = ('ext.attackerAway', 'ext.defenderAway')
ACTIVE_GARRISON = 'ext.garrison'
SERVER = '100105'
WAR_FEVER = '75973'
RALLY_RATE = '57'
FIELD_RATES = {'90154': 1.0, '90155': -1.0}
GARRISON_BONUS = '94044'
DEFAULT_TYPE = 11
LOCAL = (False, False, True)
CONTEXT = DEFAULT_TYPE
LORDS = (13, 14)
LORD_ATTACK, LORD_DEFENCE = (('52014', '50068'), ('52024', '50070'))
VERSUS_MONSTERS = ('75170', '75174', '75175', '75178', '75270', '75274', '75275', '75278', '75953', '75956', '75973', '76053', '76056')
IGNORED_BONUS = ('75953', '75956', '75973')
TYPE_SUFFIX = {'tank': ('53', '66'), 'missile': ('54', '67'), 'air': ('55', '68')}

def reinforced(content):
    owner, defender = (content.get('ext.battlePointOwnerUid'), content.get('ext.defenderUid'))
    return content.get('ext.battleType') in (9, None, 0) and bool(owner and defender) and (str(owner) != str(defender))

def battle_type(content):
    kind = content.get('ext.battleType')
    if kind in (None, 0) and 'ext.battlePointOwnerUid' in content:
        return BASE if content['ext.battlePointOwnerUid'] else FIELD
    return kind

def content_of(data):
    return data.get('content') or {'ext.battleType': ((data.get('summary') or {}).get('ext') or {}).get('battleType')}

def local(content):
    return (*(bool(content.get(k)) for k in AWAY), content.get(ACTIVE_GARRISON, battle_type(content) != 9))

def garrison(unit, hero_type, role='58'):
    from .compte import max_hp
    from .journal import effect_of
    effect = effect_of(unit)
    without = max_hp(effect, hero_type, False, ('73', role))
    extra = effect.get('50006', 0.0) * (1.0 + effect.get('75060', 0.0)) * effect.get(GARRISON, 0.0)
    return not extra or abs(unit['maxHp'] - without - extra) < abs(unit['maxHp'] - without)

def place(units, homes, role='58'):
    from .journal import effect_of
    out = {}
    for name, home, slots in zip(AWAY, homes, (range(1, 6), range(6, 11))):
        here = next((effect_of(u).get(SERVER) for i, u in units.items() if int(i) in slots), None)
        out[name] = bool(home and here and (int(here) != int(home)))
    held = next(((u, _hero_type(u)) for i, u in units.items() if 6 <= int(i) <= 10 and u.get('maxHp') and ('50066' in effect_of(u))), None)
    return {**out, ACTIVE_GARRISON: garrison(*held, role) if held else True}

def _hero_type(unit):
    return {'1': 'tank', '2': 'missile', '3': 'air'}.get(str((table('lw_hero').get(str(unit.get('heroId'))) or {}).get('army_type')))

def set_context(battle_type, reinforcement=False, where=(False, False, True)):
    global CONTEXT, LOCAL
    battle_type = {9: REINFORCED, BASE: BASE_REINFORCED}.get(battle_type, battle_type) if reinforcement else battle_type
    CONTEXT, LOCAL = (battle_type if battle_type in ROLE_RATES else DEFAULT_TYPE, tuple(where))
    return CONTEXT

def _rate(stats, family, spot, hero_type):
    enemy, base = (fm.enemy_slot(spot), CONTEXT in (BASE, BASE_REINFORCED))
    suffixes = BASE_RATES + TYPE_SUFFIX[hero_type] + ROLE_RATES[CONTEXT][1 if enemy else 0]
    if base and (not enemy) and stats.get(GARRISON_BONUS):
        suffixes += (RALLY_RATE,)
    zone = ZONE_ATTACK.get(CONTEXT, ()) if family == '751' else (ZONE_DEFENCE,) if CONTEXT in ZONED else ()
    if CONTEXT in ZONED and family == '751':
        zone += (AWAY_ATTACK if LOCAL[enemy] else HOME_ATTACK,)
    own = CAMP_RATES[CONTEXT][1 if enemy else 0] if CONTEXT in CAMP_RATES else None
    camp = 0.0 if own == GARRISON and (not LOCAL[2]) else stats.get(own, 0.0)
    if CONTEXT == TRAIN and enemy:
        camp = TRAIN_RATE[family] * stats.get('75352', 0.0)
    return 1.0 + camp + sum((stats.get(k, 0.0) for k in (*(family + s for s in suffixes), *zone))) + sum((sign * stats.get(k, 0.0) for k, sign in FIELD_RATES.items()))

def _attack_fixed(buffs, attacker, caster, mine, magic):
    from ..boss import damage as cb
    key = ('attaque', caster, mine, magic)
    known = buffs.fixed.get(key)
    if known is None or known[0] is not attacker:
        get, found = (attacker.get, None)
        if all((get(k) for k in (LORD_ATTACK if mine == 'overlord' else ('50007', '50015', '50068')))):
            if mine == 'overlord':
                flat, scaled = (0.0, attacker['52014'] + (1 + get(cb.SOLDIER_BONUS, 0.6)) * attacker['50068'])
            else:
                flat = get(cb.WEAPON_ATTACK, 0.0) + get(cb.OVERLORD_ATTACK, 0.0)
                scaled = attacker['50015'] - flat + (1 + get(cb.SOLDIER_BONUS, 0.6)) * attacker['50068'] + _rate(attacker, '751', caster, mine) * attacker['50007'] - get(cb.HERO_ATTACK, 0.0)
            keys = [k for k in cb.COMMON_ADD + (cb.MAGIC_ADD if magic else cb.PHYSICAL_ADD) + cb.REPORT_TYPE_ADD.get(mine, ()) if k not in IGNORED_BONUS or (k == WAR_FEVER and CONTEXT in ZONED) or (k == '75953' and CONTEXT == TRIAL and (not fm.enemy_slot(caster)))]
            found = (flat, scaled, 1 + get('75160', 0.0), fm.SOLDIER_SHARE.get(caster, 1.0), get('50007', 0.0), 1 + sum((get(k, 0.0) for k in keys)) + get(GARRISON_BONUS, 0.0), get('76000', 0.0), get('76002' if magic else '76001', 0.0), get('71058', 0.0), get(cb.COUNTER_DAMAGE, 0.0), cb.COUNTERED_BY.get(mine), cb.COUNTER_FACTOR)
        known = buffs.fixed[key] = (attacker, found)
    return known[1]

def _defence_fixed(buffs, victim, target, foe, magic):
    from ..boss import damage as cb
    key = ('défense', target, foe, magic)
    known = buffs.fixed.get(key)
    if known is None or known[0] is not victim:
        get, found = (victim.get, None)
        if all((get(k) for k in (LORD_DEFENCE if foe == 'overlord' else ('50009', '50017', '50070')))):
            if foe == 'overlord':
                flat, scaled = (0.0, victim['52024'] + (1 + get('50078', 0.0)) * victim['50070'])
            else:
                flat = get('51101', 0.0) + get('52025', 0.0)
                scaled = victim['50017'] - flat + (1 + get('50078', 0.0)) * victim['50070'] + _rate(victim, '752', target, foe) * victim['50009'] - get('50018', 0.0)
            by_type = fm._BY_TYPE[foe][2] if foe in fm._BY_TYPE else None
            found = (flat, scaled, 1 + get('75260', 0.0), fm.SOLDIER_SHARE.get(target, 1.0), get('50009', 0.0), get('76050', 0.0) + (get('76053', 0.0) if CONTEXT == TRIAL and (not fm.enemy_slot(target)) else 0.0), get('76052' if magic else '76051', 0.0), get('76100', 0.0), get('76102' if magic else '76101', 0.0), get('76057', 0.0), get('76059' if magic else '76058', 0.0), get('76150', 0.0), by_type, get(by_type, 0.0) if by_type else 0.0, get('50152', 0.0), cb.COUNTERED_BY.get(foe))
        known = buffs.fixed[key] = (victim, found)
    return known[1]

def block_factor(held):
    parts = [float(str(row['para']).split(';')[1]) for row in (table('lw_buff').get(str(b)) or {} for b in set(held)) if str(row.get('type')) == '20']
    return 1.0 - max(parts) if parts else 1.0

def permanent_stats(unit):
    out = []
    for skill, level in (unit.get('skillLevels') or {}).items():
        text = str((table('lw_hero_skill').get(str(skill)) or {}).get('property') or '')
        for part in filter(None, text.split('|')):
            fields = part.split(';')
            if len(fields) == 3 and fields[0] in ('75151', '75251'):
                out.append((fields[0], float(fields[1]) + float(fields[2]) * float(level)))
    return out