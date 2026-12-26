from . import formule as fm
from .journal import table
BASE_RATES = ('50', '56')
REINFORCED = 'renfort'
BASE, BASE_REINFORCED = ('base', 'base_renfort')
ROLE_RATES = {11: (('72', '77'), ('73', '77')), 9: (('72', '59', '61'), ('73', '52')), REINFORCED: (('72', '59', '61'), ('73', '58')), 10: (('72',), ('73', '58')), 20: (('72',), ('73', '58')), 8: (('72',), ('73',)), BASE: (('72', '59', '61'), ('73', '52')), BASE_REINFORCED: (('72', '59', '61'), ('73', '58'))}
CAMP_RATES = {8: ('75350', '75351'), **dict.fromkeys((BASE, BASE_REINFORCED), (None, '94043'))}
ZONE_ATTACK = {kind: ('75170', '75976') for kind in (9, REINFORCED, 10, 20)}
ZONE_ATTACK |= dict.fromkeys((BASE, BASE_REINFORCED), ('75174', '75176'))
WAR_FEVER = '75973'
RALLY_RATE = '57'
FIELD_RATES = {'90154': 1.0, '90155': -1.0}
GARRISON_BONUS = '94044'
DEFAULT_TYPE = 11
CONTEXT = DEFAULT_TYPE
LORDS = (13, 14)
LORD_ATTACK, LORD_DEFENCE = (('52014', '50068'), ('52024', '50070'))
VERSUS_MONSTERS = ('75170', '75174', '75175', '75178', '75270', '75274', '75275', '75278', '75953', '75956', '75973', '76053', '76056')
IGNORED_BONUS = ('75953', '75956', '75973')
TYPE_SUFFIX = {'tank': ('53', '66'), 'missile': ('54', '67'), 'air': ('55', '68')}

def reinforced(content):
    owner, defender = (content.get('ext.battlePointOwnerUid'), content.get('ext.defenderUid'))
    return content.get('ext.battleType') in (9, None) and bool(owner and defender) and (str(owner) != str(defender))

def battle_type(content):
    kind = content.get('ext.battleType')
    return BASE if kind is None and content.get('ext.battlePointOwnerUid') else kind

def set_context(battle_type, reinforcement=False):
    global CONTEXT
    battle_type = {9: REINFORCED, BASE: BASE_REINFORCED}.get(battle_type, battle_type) if reinforcement else battle_type
    CONTEXT = battle_type if battle_type in ROLE_RATES else DEFAULT_TYPE
    return CONTEXT

def _rate(stats, family, spot, hero_type):
    suffixes = BASE_RATES + TYPE_SUFFIX[hero_type] + ROLE_RATES[CONTEXT][1 if fm.enemy_slot(spot) else 0]
    if CONTEXT in (BASE, BASE_REINFORCED) and (not fm.enemy_slot(spot)) and stats.get(GARRISON_BONUS):
        suffixes += (RALLY_RATE,)
    zone = ZONE_ATTACK.get(CONTEXT, ()) if family == '751' else ()
    own = CAMP_RATES[CONTEXT][1 if fm.enemy_slot(spot) else 0] if CONTEXT in CAMP_RATES else None
    return 1.0 + stats.get(own, 0.0) + sum((stats.get(k, 0.0) for k in (*(family + s for s in suffixes), *zone))) + sum((sign * stats.get(k, 0.0) for k, sign in FIELD_RATES.items()))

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
            keys = [k for k in cb.COMMON_ADD + (cb.MAGIC_ADD if magic else cb.PHYSICAL_ADD) + cb.REPORT_TYPE_ADD.get(mine, ()) if k not in IGNORED_BONUS or (k == WAR_FEVER and CONTEXT in (BASE, BASE_REINFORCED))]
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
            found = (flat, scaled, 1 + get('75260', 0.0), fm.SOLDIER_SHARE.get(target, 1.0), get('50009', 0.0), get('76050', 0.0), get('76052' if magic else '76051', 0.0), get('76100', 0.0), get('76102' if magic else '76101', 0.0), get('76057', 0.0), get('76059' if magic else '76058', 0.0), get('76150', 0.0), by_type, get(by_type, 0.0) if by_type else 0.0, get('50152', 0.0), cb.COUNTERED_BY.get(foe))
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