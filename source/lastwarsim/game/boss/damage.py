TYPE_TAKEN = {'tank': '76103', 'missile': '76104', 'air': '76105'}
DEFAULT_CRIT_DAMAGE = 2.12
COUNTERED_BY = {'missile': 'tank', 'air': 'missile', 'tank': 'air'}
COUNTER_FACTOR = 0.8
BOSS_UNIT_TYPE = 'missile'
COUNTER_DAMAGE = '50151'
COMMON_ADD = ('75948', '75949', '75950', '75973', '75953', '75956')
PHYSICAL_ADD = ('75954', '75951')
MAGIC_ADD = ('75955', '75952')
TYPE_ADD = {'tank': ('75957',), 'missile': ('75958',), 'air': ('75959', '75964')}
ATTACK_UP, ATTACK_DOWN, CRIT_RATE, CRIT_DAMAGE = ('75151', '75200', '50011', '50012')
VICTIM_CRIT_REDUCTION, VICTIM_TAKEN_UP, VICTIM_REDUCTION = ('50154', '76100', '76050')
VICTIM_CRIT_RESIST = '50153'
DEFENSE, DEFENSE_PARAM = ('50009', 112.0)
REPORT_DEFENSE_PARAM = 2.5
BASE_ATTACK, HERO_ATTACK = ('50007', '50016')
WEAPON_ATTACK, OVERLORD_ATTACK = ('51051', '52015')
SOLDIER_ATTACK, SOLDIERS = ('50068', '50079')
SOLDIER_BONUS, PROTECTOR_ATTACK = ('50077', '94074')
BASE_RATES = ('75150', '75156', '75175', '75174', '75178')
RALLY_RATE = '75157'
TYPE_RATES = {'tank': ('75153', '75166'), 'missile': ('75154', '75167'), 'air': ('75155', '75168')}
OVERLORD_BASE = ('52011', '52012', '52016')
REPORT_TYPE_ADD = {'tank': ('75948', '75957', '75965'), 'missile': ('75948', '75958', '75966'), 'air': ('75948', '75959', '75967')}

def damage_bonus(stats, hero_type, magic, extra=0.0):
    keys = COMMON_ADD + (MAGIC_ADD if magic else PHYSICAL_ADD) + TYPE_ADD.get(hero_type, ())
    return 1.0 + sum((stats.get(key, 0.0) for key in keys)) + extra

def full_report(stats):
    return SOLDIER_ATTACK in stats and '50015' in stats

def attack_terms(stats, hero_type, rally=False):
    share = 1.0 + stats.get(SOLDIER_BONUS, 0.6) + (stats.get(PROTECTOR_ATTACK, 0.0) if stats.get(SOLDIERS, 0.0) < 100 else 0.0)
    scaled = stats['50015'] + share * stats[SOLDIER_ATTACK]
    if hero_type not in TYPE_RATES:
        base, grown, rate = (stats.get(key, 0.0) for key in OVERLORD_BASE)
        return (scaled + rate * (base + grown), 0.0)
    flat = stats.get(WEAPON_ATTACK, 0.0) + stats.get(OVERLORD_ATTACK, 0.0)
    rates = 1.0 + sum((stats.get(key, 0.0) for key in BASE_RATES + TYPE_RATES[hero_type] + ((RALLY_RATE,) if rally else ())))
    return (scaled - flat + rates * stats.get(BASE_ATTACK, 0.0) - stats.get(HERO_ATTACK, 0.0), flat)

def report_bonus(stats, hero_type, magic):
    keys = COMMON_ADD + (MAGIC_ADD if magic else PHYSICAL_ADD) + REPORT_TYPE_ADD.get(hero_type, ())
    return 1.0 + sum((stats.get(key, 0.0) for key in keys))

def fixed_part(stats, hero_type, magic, boss_stats, boss_type):
    countered_by_boss = COUNTERED_BY[boss_type] == hero_type
    exact = full_report(stats)
    base, flat = attack_terms(stats, hero_type) if exact else (stats['50015'], 0.0)
    return (stats, base, flat, (report_bonus if exact else damage_bonus)(stats, hero_type, magic), 1.0 + boss_stats.get(TYPE_TAKEN.get(hero_type), 0.0), boss_stats.get(VICTIM_REDUCTION, 0.0), boss_stats.get(DEFENSE, 0.0) * (REPORT_DEFENSE_PARAM if exact else DEFENSE_PARAM), COUNTERED_BY.get(hero_type) == boss_type, 1.0 + stats.get(COUNTER_DAMAGE, 0.0) if countered_by_boss else None, stats.get(CRIT_DAMAGE, DEFAULT_CRIT_DAMAGE), stats.get(CRIT_RATE, 0.0) - boss_stats.get(VICTIM_CRIT_RESIST, 0.0))

def hit(stats, hero_type, magic, favoured, boss_stats, effects, caster, victim, coefficient, now, power=1.0, boss_type=BOSS_UNIT_TYPE, lineup=0.0, share=1.0):
    key = (id(stats), id(boss_stats), hero_type, magic, boss_type)
    fixed = effects.fixed.get(key)
    if fixed is None or fixed[0] is not stats:
        fixed = effects.fixed[key] = fixed_part(stats, hero_type, magic, boss_stats, boss_type)
    _, base, flat, bonus, taken_base, reduction, defense, counters, countered, crit_base, rate_base = fixed
    total = effects.total
    attack = (base * (1.0 + lineup + total(caster, ATTACK_UP, now) - total(caster, ATTACK_DOWN, now)) + flat) * share
    extra = total(caster, '75950', now) + total(caster, '75953', now) + total(caster, '75951' if not magic else '75952', now)
    taken = taken_base + total(victim, VICTIM_TAKEN_UP, now) - reduction
    attack *= attack / (attack + defense)
    value = power * attack * coefficient * (bonus + extra) * taken
    if counters:
        value *= COUNTER_FACTOR
    if countered is not None:
        value *= countered
    crit = crit_base + total(caster, CRIT_DAMAGE, now) - total(victim, VICTIM_CRIT_REDUCTION, now)
    rate = min(max(rate_base + total(caster, CRIT_RATE, now) - total(victim, VICTIM_CRIT_RESIST, now), 0.0), 1.0)
    return (value, crit, rate)