import array
import collections
import functools
import hashlib
import marshal
import random
from pathlib import Path
from ..journal import Kept as _Kept
HERE = Path(__file__).parent
DLL, SEAL = (HERE / 'combat.dll', HERE / 'combat.dll.json')
FORMAT = 10
RULE = {'pvp': 0, 'saison': 1, 'codeboss': 2}
STATS = ('75151', '75200', '75950', '75951', '75952', '76000', '76001', '76002', '75251', '75300', '76050', '76051', '76052', '76100', '76101', '76102', '76057', '76058', '76059', '76150', '76151', '76152', '76153', '50011', '50012', '50153', '50154', '75968', '75971', '75974', '75977', '75650', '75750', '75150', '76053', '76056', '75953')
SOLDIERS = ('50066', '50068', '50070')
CHANGING = {'maxHp', 'hpBeforeStart', 'initHp', 'maxSoldierCount', 'red', 'black', 'source', 'entamee'}
ROW, HEAD = (9, 27)
SHEETS = 400
TYPES = {'tank': 1, 'missile': 2, 'air': 3}

class Unsupported(Exception):
    pass

def source():
    return hashlib.sha256((HERE / 'combat.c').read_bytes().replace(b'\r\n', b'\n')).hexdigest()

def library():
    return None

class Fight:

    def __init__(self, units, out, sheet, factors, end, rows=(), prepare=None, values=None):
        self.units, self.clock, self.end, self.dead = (units, out[0], end, {})
        self.factor_ours, self.factor_theirs, self.moral = factors
        self.hp, self.dealt, self.taken = ({i: out[4 * i - 3 + n] for i in units} for n in range(3))
        for i in units:
            if out[4 * i] >= 0:
                self.dead[i] = out[4 * i]
        self.drones = {i: out[4 * i - 2] for i in (11, 12) if out[4 * i - 2]}
        self._out, self._sheet, self._rows, self._prepare, self._values = (out, sheet, rows, prepare, values)

    def again(self, seed):
        values = self._values[:]
        del values[-(626 if values[self._sheet.dice] else 1):]
        values.extend(_dice(random.Random(seed)))
        return _run(values, self._sheet, self.units, (self.factor_ours, self.factor_theirs, self.moral), self._prepare, False)

    @property
    def stats(self):
        return self._sheet.stats.values()

    def _lines(self, *kinds):
        rows = self._rows
        return ((rows[k + 1], int(rows[k + 2]), int(rows[k + 3]), int(rows[k + 4]), rows[k + 5], rows[k + 6], rows[k + 7]) for k in range(0, len(rows), ROW) if rows[k] in kinds)
    shots = functools.cached_property(lambda self: [row[:4] for row in self._lines(0)])
    timeline = functools.cached_property(lambda self: [(when, who, skill, value) for when, who, skill, _, value, _, _ in self._lines(1, 2)])
    hits = functools.cached_property(lambda self: [(who, skill, target, plain, rate) for _, who, skill, target, _, plain, rate in self._lines(2)])

    def result(self):
        return (self.units, self.dealt, self.taken, self.dead, self.clock, (self.factor_ours, self.factor_theirs, self.moral))

class Sheet:

    def __init__(self, values, places, power, grants, dice, skills, end, stats):
        self.values, self.places, self.power, self.grants, self.dice, self.skills, self.end, self.stats = (array.array('d', values), places, power, grants, dice, skills, end, stats)
_sheets, _known = (collections.OrderedDict(), collections.OrderedDict())
_sheets_of = _Kept(4000)
_forces = {}

def play(data, mode, monster_id, settings, rng, prepare, detail=False):
    from .. import simulate as sim
    key = _key(data, (mode and mode.name, monster_id, *settings))
    sheet = _sheets.get(key) if key else None
    if sheet:
        _sheets.move_to_end(key)
        units, *factors = sim.build(data, monster_id)
        sim.settle(mode, units)
        values = _refresh(sheet, data, monster_id, units, factors, settings, rng)
    else:
        combat = prepare()
        units, factors, sheet = (combat.units, (combat.factor_ours, combat.factor_theirs, combat.moral), pack(combat))
        if key:
            _sheets[key] = sheet
            if len(_sheets) > SHEETS:
                _sheets.popitem(last=False)
        values = sheet.values
    return _run(values, sheet, units, factors, prepare, detail)

def _run(values, sheet, units, factors, prepare, detail):
    run, out, lines = (library(), array.array('d', bytes(8 * (58 + 30 + 2 * len(sheet.skills)))), 8000 if detail else 0)
    while True:
        rows = array.array('d', bytes(8 * ROW * lines))
        refused = run(values.buffer_info()[0], len(values), out.buffer_info()[0], len(out), rows.buffer_info()[0] if lines else None, lines)
        if refused:
            raise Unsupported('combat refusé par le moteur (code %d)' % refused)
        if not detail or out[57] <= lines:
            return Fight(units, out, sheet, factors, sheet.end, rows[:ROW * int(out[57])] if detail else (), prepare, values)
        lines = int(out[57])

def _key(data, settings):
    from .. import manches
    if len(data['replay']) != 1:
        return None
    replay, rest = (data['replay'][0], {k: v for k, v in data.items() if k != 'replay'})
    sources, chips = ([(i, manches.source(u)) for i, u in replay['units'].items()], data.get('chips_of') or {})
    near = None
    if set(data) == {'replay', 'summary', 'content', 'chips_of', 'drones'} and data['summary'] == {'ext': {}}:
        near = (tuple(((i, id(u)) for i, u in sources)), tuple(((owner, id(levels)) for owner, levels in chips.items())), id(replay['actions']), id(data['drones']), settings, tuple(data['content'].items()))
        if near in _known:
            return _known[near][0]
    try:
        words = [(i, {k: v for k, v in u.items() if k not in CHANGING and k not in ('effect', 'effects')}, [(k, v) for k, v in (u.get('effect') or u.get('effects')).items() if str(k) not in SOLDIERS]) for i, u in sources]
        far = marshal.dumps((words, rest, settings, replay['actions']), 2)
    except (ValueError, AttributeError):
        return None
    if near:
        _known[near] = (far, ([u for _, u in sources], replay['actions'], data['drones'], list(chips.values())))
        if len(_known) > 4 * SHEETS:
            _known.popitem(last=False)
    return far

def _kind(i):
    from .. import formule as fm, pvp
    return 'overlord' if i in pvp.LORDS else fm.VICTIM_TYPES.get(i)

def _force(i, unit, stats, original, units):
    from .. import formule as fm, pvp
    key = (i, id(original), pvp.CONTEXT, pvp.LOCAL, fm.SOLDIER_SHARE.get(i))
    if original is not None and fm.FORMULA == 'pvp' and (key in _forces):
        return _forces[key][0]
    whole = (i, unit.get('heroId'), unit.get('maxHp'), unit.get('hpBeforeStart') or unit.get('initHp'), tuple(stats.items()), fm.FORMULA, pvp.CONTEXT, pvp.LOCAL, fm.SOLDIER_SHARE.get(i), fm.VICTIM_TYPES.get(i), fm.RALLY, fm.BOSS_TYPE, tuple(fm.IGNORED), fm.TEAM_SCALE.get(i), _immortal)
    if whole not in _sheets_of:
        _sheets_of.keep(whole, _forced(i, unit, stats))
    found = _sheets_of[whole]
    if original is not None and fm.FORMULA == 'pvp':
        if len(_forces) > 4 * SHEETS:
            _forces.clear()
        _forces[key] = (found, original)
    return found

def _forced(i, unit, stats):
    from .. import formule as fm, pvp
    kind, top, block, buffs = (_kind(i), float(unit.get('maxHp') or 0), [], fm.Buffs())
    for magic in (False, True):
        ours = pvp._attack_fixed(buffs, stats, i, kind, magic) if kind == 'overlord' or kind in TYPES else None
        theirs = pvp._defence_fixed(buffs, stats, i, kind, magic) if kind == 'overlord' or kind in TYPES else None
        block += [1.0, *ours[:10]] if ours else [0.0]
        block += [1.0, *theirs[:12], *theirs[13:15]] if theirs else [0.0]
    if fm.FORMULA != 'pvp':
        block += _pve(i, unit, stats)
    return (array.array('d', (float(unit.get('hpBeforeStart') or unit.get('initHp') or 0), top, top % 97 / 97)), array.array('d', block))

def _pve(i, unit, stats):
    from .. import formule as fm
    from ...boss import damage as cb
    get, ours = (lambda stat: float(stats.get(stat, 0.0)), i <= 5 or i == 13)
    attack, monster, struck = ([0.0] * 15, [0.0] * 9, [0.0] * 19)
    if ours:
        camp = fm.CAMP_BONUS.get(str((_table('lw_hero').get(str(unit.get('heroId'))) or {}).get('army_type')))
        kind = 'overlord' if i == 13 else {v: k for k, v in zip(TYPES, fm.CAMP_BONUS.values())}.get(camp)
        if kind != _kind(i) or not stats.get('50015') or ('50068' not in stats and fm.FORMULA != 'codeboss'):
            raise Unsupported('fiche incomplète : unité %s (héros %s)' % (i, unit.get('heroId')))
        if kind:
            exact = fm.FORMULA != 'codeboss' or cb.full_report(stats)
            base, flat = cb.attack_terms(stats, kind, fm.RALLY and fm.FORMULA != 'codeboss') if exact else (stats['50015'], 0.0)
            bonus = [(cb.report_bonus if exact else cb.damage_bonus)(stats, kind, magic) for magic in (False, True)]
            attack = [1.0, base, flat, 1 + get('75160'), *bonus, get('76000'), get('76001'), get('76002'), sum((stats.get(k, 0.0) for k in fm.IGNORED)), fm.SOLDIER_SHARE.get(i, 1.0), fm.TEAM_SCALE.get(i, 1.0), get('71058'), get(cb.COUNTER_DAMAGE), cb.REPORT_DEFENSE_PARAM if exact else cb.DEFENSE_PARAM]
        foe, lord = (fm.VICTIM_TYPES.get(i), i == 13)
        if '50070' in stats and (stats.get('50017') or stats.get('52024')) and (foe in fm._BY_TYPE or (lord and stats.get('52024'))):
            _, scaled, flat = fm._defence_fixed(fm.Buffs(), stats, foe, lord)
            struck = [1.0, scaled, flat, 1 + get('75260'), get('75251'), fm.SOLDIER_SHARE.get(i, 1.0), get('76050'), get('76051'), get('76052'), get('76053'), get('76056'), get('76100'), get('76101'), get('76102'), get('76057'), get('76058'), get('76059'), get('76150'), get(fm._BY_TYPE.get(foe, ('', '', ''))[2])]
        elif not _harmless():
            raise Unsupported('fiche incomplète : unité %s (héros %s)' % (i, unit.get('heroId')))
        struck += [get('50152'), get('71059')]
    else:
        struck += [0.0, 0.0]
        if stats.get('50007'):
            monster = [1.0, 1 + get('75150'), 1 + get('75160'), get('75950'), get('75951'), get('75952'), get('76000'), get('76001'), get('76002')]
        elif stats.get('50015') and (not _harmless()):
            raise Unsupported('fiche incomplète : unité %s (héros %s)' % (i, unit.get('heroId')))
    target = [fm.K1 * get('50009') * (1 + get('75250')), get('50009'), get('76050'), get('76051'), get('76052'), get('76100'), get('76101'), 0.0, get('76103'), get('76104'), get('76105'), get('76057'), get('76058'), get('76059'), get('76150'), 1.0, 1.0 + get('76103'), 1.0 + get('76104'), 1.0 + get('76105')]
    return attack + target + monster + struck

def _harmless():
    return _immortal
_immortal = False

def _table(name):
    from .. import noyau as ct
    return ct.table(name)

def _mults(units, factors, settings):
    from .. import formule as fm, moral as moral_rules
    ours, theirs, moral = factors
    enemy_const, _, ours_const, ours_cap = settings
    foe = theirs * enemy_const / (1.0 / min(max(1.0 / moral, 1.0), 2.0) if moral else 1.0)
    lord = ours * (ours_cap * ours_const)
    out = {}
    for i, unit in units.items():
        if not (i <= 5 or i == 13):
            alone = theirs * enemy_const
            out[i] = (alone, alone, alone) if fm.FORMULA == 'pvp' else (foe, foe, alone)
        elif fm.FORMULA == 'pvp':
            out[i] = (ours * ours_const, ours * ours_const, ours)
        else:
            out[i] = (ours * (min(max(moral * moral_rules.card_share(unit), 1.0), ours_cap) * ours_const), lord, ours)
    return out

def _morales(units, moral):
    from .. import formule as fm, moral as moral_rules, pvp
    if fm.FORMULA != 'pvp':
        return dict.fromkeys(units, (0.0, 1.0))
    cards = {i: 1.0 if pvp.CONTEXT == moral_rules.ARENA else moral_rules.card_share(unit) for i, unit in units.items()}
    return {i: ((moral if i <= 5 or i == 13 else 1.0 / moral if moral else 0.0) * card, card) for i, card in cards.items()}

def _refresh(sheet, data, monster_id, units, factors, settings, rng):
    from .. import formule as fm, journal, manches, regles as rules, simulate as sim
    values, given, mults = (array.array('d', sheet.values), data['replay'][0]['units'], _mults(units, factors, settings))
    morales = _morales(units, factors[2])
    global _immortal
    _immortal = bool(data.get('immortal'))
    for i, at, length in sheet.places:
        unit = given.get(str(i)) or given.get(i)
        life, block = _force(i, units[i], journal.effect_of(units[i]), unit if unit and manches.source(unit) is unit else None, units)
        if len(block) != length:
            raise ValueError('fiche %d' % i)
        values[at + 3], values[at + 4], values[at + 5] = mults[i]
        values[at + HEAD - 4], values[at + HEAD - 3] = morales[i]
        values[at + 8:at + 11], values[at + HEAD:at + HEAD + length] = (life, block)
    values[sheet.power] = fm.POWER
    if sheet.grants:
        values[sheet.grants:sheet.dice] = array.array('d', _grants(sim.shield_events(units, sim.ct.table('lw_hero_skill'), data, min(sheet.end, rules.HORIZON_MS), monster_id)))
    del values[-(626 if values[sheet.dice] else 1):]
    values.extend(_dice(rng))
    return values

def _grants(events):
    out = [len(events)]
    for when, who, aimed_at, amount, ends, bare in events:
        out += [when, amount, ends, who, bool(bare), len(aimed_at), *aimed_at, *_flights(when, aimed_at)]
    return out

def _flights(when, targets):
    from .. import geometrie as geo
    flies = getattr(when, 'flies', 0)
    return [flies, *(geo.drone_flight_ms(i) for i in targets)] if flies else [0]

def _dice(rng):
    if not rng:
        return (0,)
    _, state, _ = rng.getstate()
    return (1, state[-1], *state[:-1])

class _Numbers(dict):

    def __missing__(self, key):
        self[key] = len(self)
        return self[key]

class _Ref(tuple):
    pass
_poses = _Kept(40000)
_blocks = _Kept(4000)

def pack(c):
    from .. import controles, pvp, regles as rules, simulate as sim
    fm, k = (sim.fm, c.controls)
    global _immortal
    _immortal = c.immortal
    saison = fm.FORMULA == 'saison'
    units, buff_rows, effect_table = (c.units, c.buff_rows, sim.ct.table('lw_hero_skill_effect_pvp'))
    stat_at = {s: -1 if s in fm.IGNORED else n for n, s in enumerate(STATS)}
    if fm.FORMULA == 'pvp' and pvp.CONTEXT != pvp.TRIAL:
        stat_at['76053'] = stat_at['75953'] = -1
    stacks, layers, mark_layers, slots, turns, counters, marks, applies, number = (_Numbers() for _ in range(9))

    def stat(name):
        if name not in stat_at:
            stat_at[name] = max(len(STATS) - 1, *stat_at.values()) + 1 if name.startswith(sim.SHELLS) else -1
        return stat_at[name]
    row_of = lambda buff_id: buff_rows.get(str(buff_id)) or {}
    dies = functools.cache(lambda buff_id: int(fm._dies_with_caster(buff_id)))
    debuff = functools.cache(lambda buff_id: int(str(row_of(buff_id).get('is_debuff')) == '1'))
    pairs = lambda stats: [len(stats), *(v for name, value in stats for v in (stat(name), value))]
    layer = lambda spec, stack: [spec[0], stat(spec[1]), *spec[2:5], debuff(spec[0]), dies(spec[0]), stack]
    posed = lambda spec, stack: [spec[0], _Ref(('stat', spec[1])), *spec[2:5], debuff(spec[0]), dies(spec[0]), stack]
    marker = lambda buff_id, stats, cap, at=0: [int(buff_id), dies(buff_id), cap, at, *pairs(stats)]
    marked = lambda found: _Ref(('mark', (found[0], tuple(found[1]), found[2]))) if found else -1
    first_row = lambda row: effect_table.get(str((row.get('effect_pvp') or [''])[0])) or {}
    made, here = ([len(c.made)], tuple(units))
    for pose in c.made:
        known = _poses.get((id(pose), here))
        if known is None or known[0] is not pose:
            lands, who, buff_id, stats, ends, aimed_at = pose
            cap = int(row_of(buff_id).get('max_level') or 1)
            targets = [t for t in aimed_at if t in units] if aimed_at is not sim.STRONGEST else ()
            known = _poses.keep((id(pose), here), (pose, [lands, getattr(lands, 'sent', lands), ends, buff_id, who, cap, debuff(buff_id), dies(buff_id), 0, int(aimed_at is sim.STRONGEST), *pairs(stats), len(targets), *targets, *_flights(lands, targets)], (buff_id, who) if cap > 1 else None, [(11 + 2 * n, name) for n, (name, _) in enumerate(stats) if name.startswith(sim.SHELLS)]))
        _, numbers, layered, shells = known
        at = len(made)
        made += numbers
        if layered:
            made[at + 8] = layers[layered]
        for n, name in shells:
            made[at + n] = stat(name)

    def applied(caster, effect):
        buff_id, kind = (str(effect['pvp_buff_ID']), k._kind(effect))
        row = buff_rows[buff_id]
        return _Ref(('apply', ((int(buff_id), {controles.SILENCE: 0, controles.SHIELD: 1, controles.GUARD: 2}[kind], int(effect.get('pvp_pos_num') or 1), int(str(effect.get('pvp_pos_condition') or '0') == '5'), {'8': 8, '2': 2}.get(str(effect.get('pvp_other_condition') or '0'), 0), int(str((effect.get('target_type') or [4])[0]) != '0'), k._lasts(buff_id), float(str(row['para']).split(';')[0]) if kind == controles.SHIELD else 0.0, int(row.get('max_level') or 1), pvp.block_factor([buff_id]), float(effect.get('horizontal_speed') or 0)), ('égalité' if kind == controles.SILENCE else 'tour', caster, buff_id))))
    for i, unit in units.items():
        for skill_id in unit.get('skillLevels') or {}:
            number[i, int(skill_id)]
    for key in (*c.shot_info, *((i, int(rules.PEBBLE)) for i, *_ in c.summons), *((i, found[0]) for (i, _), several in c.followers.items() for found in several)):
        number[key]

    def block(who, skill_id):
        row, rule = (c.skills.get(str(skill_id)) or {}, c._aim_rule(skill_id))
        flying, key = (first_row(row), (who, skill_id))
        level = (units[who].get('skillLevels') or {}).get(str(skill_id), 1)
        normal, shot = (bool(c.normal_of.get(key)), c.shot_info.get(key))
        silent = (c.plays(who) or saison) and str(row.get('actionType')) == '2' and (not row.get('bullet')) and (not sim.embedded_damage(row, 1)[1])
        legacy = not rule or not (c.both or saison)
        if shot and legacy and c.both and (not silent):
            raise Unsupported('combat que combat.c ne sait pas jouer')
        aims = next((e for e in (effect_table.get(str(i)) or {} for i in row.get('effect_pvp') or []) if e.get('pvp_bullet')), None) if legacy and shot else None
        spot = [str(aims.get(name) or '0') for name in ('pvp_pos_condition', 'pvp_other_condition')] if aims else ('0', '0')
        mean = (sim.HITS_CB.get(str(skill_id), {}).get('mean') if fm.FORMULA == 'codeboss' and shot and (not shot[1]) else None) or 0.0
        stun, charge, dot, taunt = (k.stuns.get(key) or (0.0, 0.0, False, False), c._charge_spec(*key) if fm.FORMULA != 'codeboss' else None, c._dot_spec(*key) if c.plays(who) else None, c.taunts.get(key))
        grant = 1
        if dot:
            entry = sim.CATALOG['skills'].get(str(skill_id)) or {}
            parts = str(entry.get('desc_para') or '').split('|')
            if '{1} charge' in str(entry.get('desc_fr') or '') and len(parts) > 1 and parts[1].startswith('0,'):
                grant = int(float(parts[1].split(',')[1]))
            if len(str(skill_id)) == 7:
                grant = int(flying.get('pvp_buff_level') or 1)
        salvo = sim.per_layer(row) if shot and (not legacy) else (0, 0.0)
        ward = rules.TESLA_BARRIER[2] if normal and c.plays(who) and (fm.FORMULA != 'codeboss') and (rules.TESLA_BARRIER[0] in (units[who].get('skillLevels') or {})) else 0
        dispel = sim.dispels(row) if c.plays(who) and (not legacy) else (0, 0, 0, 0.0)
        place = rule[1] if rule else '0'
        skills = [skill_id, shot[2] if shot else 0.0, float(flying.get('horizontal_speed') or 0), float(flying.get('damage_delay') or 0), c.effects[who].get('75650' if normal else '75750', 0.0), c._turn(who, skill_id) if row else 0.0, stun[0], stun[1], charge[1] if charge else 0.0, *(dot[1:4] if dot else (0.0, 0.0, 0.0)), taunt[1] if taunt else 0.0, mean if abs(mean - round(mean)) > 0.1 else 0.0, rules.BOSS_SHOTS.get(str(skill_id), 1.0), *c.heavy.get(key, (0.0, 0.0)), dispel[3], 0.0 if fm.FORMULA == 'codeboss' or not str(skill_id).startswith(rules.SHATTER) else float(str(flying.get('damage_to_shield') or '0').split(';')[0]), rules.TESLA_BARRIER[1] if ward else 0.0, salvo[1], who, normal, bool(c._energy(skill_id)), bool(rule), int(place) if place in ('0', '4', '5', '6', '9', '10', '12', '14') else 3, 2 if rule and rule[2] == '2' else 6 if rule and rule[2] == '6' and (str(rule[0].get('pvp_other_condition_para')) == '50015') else 11 if key in c.heavy else 0, rule[3] if rule else 1, int(rule[0].get('pvp_cast_count') or 1) if rule else 1, shot[0] if shot else 1, silent, _Ref(('shell', sim.SHELLS + str(row.get('group')))), str(skill_id)[-2:-1] == '5' and (not normal), key in k.stuns, stun[2], stun[3], skill_id == controles.NEEDLE and c.plays(who), _Ref(('slot', charge[0])) if charge else -1, bool(dot and c._owns_buff(who, rules.ECHO_BUFF)), who in c.layered and (not normal) and ('500960' in (units[who].get('skillLevels') or {})), bool(str(row.get('is_normal_attack')) == '1' and int(flying.get('damage_delay') or 0)), c.camp_of[who].types['3'] if 'pour chaque héros Avion' in c._text(skill_id) else -1, bool(dot), _Ref(('slot', dot[0])) if dot else 0, dot[4] if dot else 0, grant, bool(shot and shot[1]), bool(legacy and shot and c._salvo(skill_id)), str(row.get('is_normal_attack')) == '1', bool(aims), int(spot[0]) if spot[0] in ('3', '4', '9', '10', '14') else 0, 2 if spot[1] == '2' else 0, int(aims.get('pvp_pos_num') or 1) if aims else 1, legacy, bool(taunt), taunt[0] if taunt else 0, taunt[2] if taunt else 0, marked(c.tactic_marks.get(key)), marked(c.marks.get(key)), sim.rebounds(row) if shot and (not legacy) else 0, *dispel[:3], ward, salvo[0]]
        if taunt:
            for i in range(1, 15):
                skills.append(_Ref(('immune', (i, c.taunt_buffs[key]))))
        weak, own = (c._weaken_specs(*key) if fm.FORMULA != 'codeboss' else (), c._self_specs(who, skill_id, level) if c.plays(who) else ())
        skills.append(len(weak))
        for spec in weak:
            skills += posed(spec, _Ref(('stack', ('coup', spec[0], who))))
        skills.append(len(own))
        for spec in own:
            skills += posed(spec, _Ref(('stack', ('soi', spec[0], who))))
        cast, landed, after = (k.on_cast.get(key, ()), k.on_normal.get(key, ()), c.followers.get(key, ()))
        skills.append(len(cast))
        for every, effect in cast:
            skills += [every, applied(who, effect)]
        skills.append(len(landed))
        for every, effect in landed:
            skills += [every, applied(who, effect), _Ref(('counter', (who, effect.get('id'))))]
        skills.append(len(after))
        for follow_id, coefficient, magic, every, delay, needs, wide in after:
            aim = first_row(c.skills[str(follow_id)])
            skills += [_Ref(('skill', (who, follow_id))), coefficient, magic, _Ref(('slot', int(aim['pvp_other_condition_para']))) if str(aim.get('pvp_other_condition')) == '7' else -1, every, delay, needs, wide]
        return skills
    since = lambda i, buff: c.immune[i][0] if i in c.immune and buff in c.immune[i][1] else float('inf')
    numbered = {'stat': stat, 'shell': lambda name: stat_at.get(name, -1), 'stack': stacks.__getitem__, 'slot': slots.__getitem__, 'counter': counters.__getitem__, 'mark': marks.__getitem__, 'skill': number.__getitem__, 'immune': lambda key: since(*key), 'apply': lambda key: applies[*key[0], turns[key[1]]]}
    kept = {}
    for i, unit in units.items():
        nature, types = (unit.get('stat') or {}, c.camp_of[i].types)
        kept[i] = _blocks.setdefault((i, unit.get('heroId'), tuple((unit.get('skillLevels') or {}).items()), c.effects[i].get('75650', 0.0), c.effects[i].get('75750', 0.0), nature.get('magicDamage'), nature.get('physicalDamage'), types['1'], types['2'], types['3'], fm.FORMULA, fm.MONSTER, sim._loaded, c.awake, c.plays(i), tuple(c.dot_parts.items())), {})
    if len(_blocks) > _blocks.most:
        _blocks.clear()
    skills = []
    for who, skill_id in number:
        if skill_id not in kept[who]:
            numbers = block(who, skill_id)
            kept[who][skill_id] = (numbers, [(n, *v) for n, v in enumerate(numbers) if type(v) is _Ref])
        numbers, refs = kept[who][skill_id]
        at = len(skills)
        skills += numbers
        for n, kind, key in refs:
            skills[at + n] = numbered[kind](key)
    settings = (c.enemy_const, None, c.ours_const, c.ours_cap)
    out = [FORMAT, RULE[fm.FORMULA], c.awake, c.immortal, TYPES[fm.BOSS_TYPE], fm.POWER, len(units)]
    power, mults, places, near = (5, _mults(units, (c.factor_ours, c.factor_theirs, c.moral), settings), [], {})
    morales = _morales(units, c.moral)
    for i, unit in units.items():
        stats, kind = (c.effects[i], _kind(i))
        shot = c.normal_info.get(i)
        life, block = _force(i, unit, stats, None, units)
        head = [i, c.plays(i), float(stats.get('50007') or 0.0), *mults[i], kind == 'overlord' or kind in TYPES, TYPES.get(kind, 0), *life, stats.get('50015') or stats.get('50007', 0.0) * (1 + stats.get('75150', 0.0)), stats.get('50011', 0.0), stats.get('50012', 2.0 if saison else 2.12), stats.get('50153', 0.0), stats.get('50154', 0.0), i in c.layered, i in c.breakers, number.get((i, int(rules.ARMOR_BREAKER)), -1), number[i, shot[0]] if shot and c.plays(i) else -1, shot[1] if shot else 0.0, bool(shot and shot[2]), c.vortex.get(i, 0), *morales[i], *c.raised.get(i, (0.0, 0.0))]
        places.append((i, len(out), len(block)))
        out += head
        out += block
        near.setdefault(i <= 5, bool(block[0])) if 1 <= i <= 10 else None
        held = c.buffs.active[i]
        own = [(key[2], stats[0][1]) for key, (stats, _) in held.items() if key[0] == 'passif']
        if len(held) != len(own) + (i in c.vortex):
            raise Unsupported('combat que combat.c ne sait pas jouer')
        out.append(len(own))
        for name, value in own:
            out += [stat(name), int(name), value]
    here = sorted(units)
    for a in here:
        for b in here:
            out += _distances(a, b)
    lasts = lambda buff_id: float((buff_rows.get(buff_id) or {}).get('buff_time', [9000])[0])
    blast = str(buff_rows['500941']['para']).split(';')
    vortex = sim.buff_para(buff_rows['501740'])
    breaker = c.skills[rules.ARMOR_BREAKER]
    out += [c.factor_theirs, c.factor_ours, c.end, rules.LAYER_BONUS, rules.LAYER_MAX, rules.BLAST_AT, rules.BLAST_DELAY_MS, float(blast[3]), rules.ECHO_DELAY_MS, lasts('500831'), rules.CHARGED_CAP, rules.DRONE_PERIOD_MS, controles.DISTRACT_CHANCE, k._lasts('501820'), k._lasts('501821'), rules.MARSHALL_RESET_MS, k._lasts('501810'), vortex[1], float(str(breaker['desc_para']).split('|')[1].split(',')[1]), float(effect_table[controles.effect_ids(rules.ARMOR_BREAKER, breaker)[0]]['horizontal_speed'])]
    out += [int(blast[2]), stat(vortex[0]), dies(501740), dies(500940), rules.MARSHALL_EVERY, rules.ARMOR_BREAKER_EVERY, near.get(False, False), near.get(True, False)]
    haste = buff_rows['502124']
    name, amount = str(haste['para']).split(';')[:2]
    base = len(stacks)
    for giver in range(15):
        stacks['vitesse', giver]
    out += layer((502124, name, float(amount), float(haste['buff_time'][0]), int(haste['max_level'])), base)
    clear = sorted({int(b) for b in [502124, *(m[2] for m in c.made)] if sim.clearable(b)} | {int(b) for u in units.values() for s in u.get('skillLevels') or {} for b in sim.given(s) if sim.clearable(b)}) if any((sim.dispels(c.skills.get(str(s)) or {})[0] for u in units.values() for s in u.get('skillLevels') or {})) else []
    out += [len(clear), *(x for b in clear for x in (b, sim.clear_order(b)))]
    for buff_id in rules.MARSHALL_BUFFS:
        name, amount = str(buff_rows[buff_id]['para']).split(';')[:2]
        out += [-int(buff_id), dies(buff_id), float(buff_rows[buff_id]['buff_time'][0]), 0, *pairs([(name, float(amount))])]
    for side in (False, True):
        camp = c.camps[side]
        hunt, riot = (camp.dom.get('800030'), camp.dom.get('800000'))
        parts = str(riot[2].get('desc_para')).split('|') if riot else ()
        full = len(parts) >= 3
        out += [camp.layer_cap, camp.counter_ratio, camp.counter_gap, camp.need, camp.rest, camp.burst, number[camp.lord, int(hunt[0])] if hunt else -1, int(first_row(hunt[2]).get('pvp_cast_count') or 2) if hunt else 0, full, float(parts[1].split(',')[1]) if full else 0.0, float(parts[2].split(',')[1]) if full else 0.0, len(camp.counter_casts)]
        for when, lasting, giver, holders, place, state in sorted(camp.counter_casts, key=lambda cast: cast[0]):
            out += [when, lasting, giver, state, float(place.get('horizontal_speed') or 0), float(place.get('damage_delay') or 0), len(holders), *holders]
    known_marks = [marker(buff_id, stats, cap, mark_layers[buff_id]) for buff_id, stats, cap in marks]
    out += [len(stacks), len(layers), len(mark_layers), len(slots), len(turns), len(counters), len(known_marks), *(v for m in known_marks for v in m), len(applies), *(v for a in applies for v in a)]
    taunts = {i: found for i, found in c.taunt_debuffs.items() if found}
    out.append(len(taunts))
    for i, found in taunts.items():
        out += [i, len(found)]
        for buff_id, stats, lasting in found:
            out += marker(buff_id, stats, lasting)
    out += [len(number), *skills, len(c.queue)]
    for when, who, skill_id, coefficient, magic, period in c.queue:
        out += [when, number[who, skill_id], coefficient, magic, period]
    out.append(len(k.due))
    for when, who, skill_id, period in k.due:
        out += [when, number[who, skill_id], period]
    out += [len(k.surges), *(v for surge in sorted(k.surges) for v in surge), len(c.assaults)]
    for when, period, leader, _ in c.assaults:
        out += [when, period, leader, rules.MARSHALL_ARM in (units[leader].get('skillLevels') or {})]
    out.append(len(c.summons))
    for who, tactic, coefficient, magic in c.summons:
        name, amount = sim.buff_para(buff_rows[rules.PEBBLE_AURA])
        less = sum((float(c.effects[who].get(k, 0.0)) for k in rules.PEBBLE_LACKS if k not in fm.IGNORED)) if fm.FORMULA != 'pvp' and who <= 5 else 0.0
        out += [who, number[who, tactic], number[who, int(rules.PEBBLE)], magic, coefficient, less, int(rules.PEBBLE_AURA), stat(name), amount, debuff(rules.PEBBLE_AURA), dies(rules.PEBBLE_AURA), *_summon_flights(who <= 5)]
    out += [c.next_volley, rules.DRONE_FLIGHT_MS, len(c.volleys)]
    for owner, count, values, (buff_id, name, value, lasting) in c.volleys:
        kind = {'joueur': 1, 'nôtre': 2, 'monstre': 3}[values[0]] if isinstance(values, tuple) else 0
        out += [owner, count, buff_id, stat(name), value, lasting, dies(buff_id), kind]
        shot = c.skills[values[3] if kind == 2 else sim.drone_skill(values[1]) if kind == 1 else rules.DRONE_SHOT]
        rate = float(str(shot['bullet_damage_rate'][0]).split(';')[0]) * float(shot['damage_ratio'])
        if kind == 1:
            weapon = values[1]
            out += [sim.drone_attack(weapon), rate * (1 + weapon.get('75948', 0.0))]
        elif kind:
            out += [values[1], rate * float(shot['damage_to_monster']) * (1 + values[2]) if kind == 2 else rate]
        else:
            out += [float(values.get(i) or 0.0) for i in range(1, 15)]
    out += made
    grants = len(out)
    out += _grants(c.grants)
    dice = len(out)
    out += _dice(c.rng)
    if len(stat_at) - sum((n == -1 for n in stat_at.values())) > 64:
        raise Unsupported('combat que combat.c ne sait pas jouer')
    return Sheet(out, places, power, grants if any((who not in (11, 12) for _, who, *_ in c.grants)) else 0, dice, list(number), c.end, {n: s for s, n in stat_at.items() if n >= 0})

@functools.cache
def _summon_flights(attacker):
    from .. import geometrie as geo
    return tuple((geo.summon_flight_ms(attacker, i) if i <= 10 or i in (13, 14) else 0.0 for i in range(1, 15)))

@functools.cache
def _distances(a, b):
    from .. import geometrie as geo
    across = geo._enemy(a) != geo._enemy(b)
    return (geo._between(geo._place(a, geo.LORD_PLACE), geo._place(b, geo.LORD_PLACE), across), geo.slot_distance(a, b))