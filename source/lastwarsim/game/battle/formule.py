import collections
import functools
from .journal import effect_of, enemy_slot, targets_of
from .regles import SERVER_RATE, TEXT_COEFFICIENT
K1 = 2.5
CAMP_BONUS = {'1': '75957', '2': '75958', '3': '75959'}

def skill_coefficient(row, level):
    if str(row.get('id')) in SERVER_RATE and row.get('bullet_damage_rate'):
        base, gain = SERVER_RATE[str(row['id'])]
        return (base + gain * level) * float(row.get('damage_ratio') or 1) / shared(row)
    if str(row.get('id')) in TEXT_COEFFICIENT:
        from .journal import table
        source, part = TEXT_COEFFICIENT[str(row['id'])]
        return float(str(table('lw_hero_skill')[source]['desc_para']).split('|')[part].split(',')[1])
    if MONSTER and row.get('damage_to_monster') and (str(row.get('desc_para')).count(';') == 0):
        for part in str(row['desc_para']).split('|'):
            if part.startswith('1,') and part.count(',') == 2:
                _, base, gain = map(float, part.split(','))
                return (base + gain * level) * float(row['damage_to_monster'])
    said = said_rate(row)
    if said:
        return (said[0] + said[1] * level) / shared(row)
    for part in row.get('bullet_damage_rate') or []:
        base, gain = map(float, str(part).split(';'))
        if base or gain:
            return (base + gain * level) * float(row.get('damage_ratio') or 1) / shared(row)
    return None

def said_rate(row):
    if not _SAID:
        from .journal import table
        groups = {}
        for skill_id, line in table('lw_hero_skill').items():
            skill_id = str(skill_id)
            if skill_id[:2] == '50' and len(skill_id) in (6, 7) and line.get('bullet_damage_rate') and (str(line.get('actionType')) == '1'):
                part = next((p.split(',') for p in str(line.get('desc_para') or '').split('|') if p.startswith('1,') and p.count(',') == 2), None)
                if part:
                    groups.setdefault(skill_id[:-1], {})[skill_id] = (float(part[1]), float(part[2]))
        _SAID[''] = None
        for lines in groups.values():
            if len(set(lines.values())) > 1:
                _SAID.update(lines)
    return _SAID.get(str(row.get('id')))
_SAID = {}

def shared(row):
    if str(row.get('is_normal_attack')) != '1' or not isinstance(row.get('effect_pvp'), list):
        return 1
    from .journal import table
    effects = table('lw_hero_skill_effect_pvp')
    return max((int((effects.get(str(number)) or {}).get('pvp_pos_num') or 1) for number in row['effect_pvp']), default=1)
MONSTER = True
_LAYERS = {}

def _max_layers(buff_id):
    if buff_id not in _LAYERS:
        from .journal import table
        try:
            _LAYERS[buff_id] = int((table('lw_buff').get(str(buff_id)) or {}).get('max_level') or 1)
        except (TypeError, ValueError):
            _LAYERS[buff_id] = 1
    return _LAYERS[buff_id]

@functools.lru_cache(maxsize=None)
def _raised_by(buff_id):
    from .journal import table
    more_id, _, more = str((table('lw_buff').get(str(buff_id)) or {}).get('max_level_buff') or '').partition(';')
    return (more_id, int(more or 0))

def _dies_with_caster(buff_id):
    from .journal import table
    return str((table('lw_buff').get(str(buff_id)) or {}).get('death_remove') or '0') == '1'

class _Slot(dict):

    def __init__(self):
        super().__init__()
        self.index, self.sums = (None, {})

    def __setitem__(self, key, value):
        old = self.get(key)
        super().__setitem__(key, value)
        if self.index is None:
            return
        touched = {stat for stat, _ in value[0]}
        if old is None:
            for stat, amount in value[0]:
                self.index.setdefault(stat, []).append((value[1], amount))
        else:
            touched.update([stat for stat, _ in old[0]])
            for stat in touched:
                self.index[stat] = [(end, amount) for effects, end in self.values() for name, amount in effects if name == stat]
        for known in [k for k in self.sums if (k in touched if type(k) is str else not touched.isdisjoint(k))]:
            del self.sums[known]

    def pop(self, *args):
        self.index = None
        return super().pop(*args)

    def reindex(self):
        self.index, self.sums = ({}, {})
        for effects, end in self.values():
            for stat, value in effects:
                self.index.setdefault(stat, []).append((end, value))

class Buffs:

    def __init__(self):
        self.active = collections.defaultdict(_Slot)
        self.fixed = {}

    def apply(self, action):
        for target in targets_of(action):
            changes = target.get('buffChanges') or {}
            for key, buff in changes.items() if isinstance(changes, dict) else enumerate(changes):
                slot = self.active[int(target['index'])]
                name = (buff['buffId'], action['casterIndex'])
                if buff.get('remove'):
                    held = [k for k in slot if k[:2] == name] or [k for k in slot if k[0] == buff['buffId']]
                    for key in held[-1:] if _max_layers(buff['buffId']) > 1 else held:
                        slot.pop(key)
                    continue
                effects = buff.get('effectChanges') or {}
                effects = effects.values() if isinstance(effects, dict) else effects
                end = buff.get('buffDuration') or 10 ** 9
                layers = _max_layers(buff['buffId'])
                if layers > 1:
                    now = action.get('time', 0)
                    more_id, more = _raised_by(buff['buffId'])
                    if more and any((str(k[0]) == more_id and v[1] > now for k, v in slot.items())):
                        layers += more
                    taken = {k[2] for k, v in slot.items() if len(k) == 3 and k[:2] == name and (v[1] > now)}
                    index = next((i for i in range(layers) if i not in taken), 0)
                    name = name + (index,)
                slot[name] = ([(str(e['effectId']), float(e['value'])) for e in effects], end)

    def total(self, unit, stat, now):
        slot = self.active[unit]
        if slot.index is None:
            slot.reindex()
        found = slot.index.get(stat)
        if found is None:
            return 0
        known = slot.sums.get(stat)
        if known is None or not known[1] <= now < known[2]:
            known = slot.sums[stat] = (sum([value for end, value in found if end > now]), max([end for end, _ in found if end <= now], default=float('-inf')), min([end for end, _ in found if end > now], default=float('inf')))
        return known[0]
FORMULA = 'saison'
POWER = 1.0
BOSS_TYPE = 'missile'
IGNORED = ()
DROPPED = ()
TEAM_SCALE = {}

def team_scale(units, helpers, share, lineup):
    from .journal import table
    heroes = {i: str(u.get('heroId')) for i, u in units.items() if i <= 5}
    extra = share * sum((h in helpers for h in heroes.values()))
    kinds = [str((table('lw_hero').get(h) or {}).get('army_type')) for h in heroes.values()]
    same = lineup if len(kinds) == 5 and len(set(kinds)) == 1 else 0.0
    return {**{i: 1.0 + extra + same for i in heroes}, 13: 1.0 + extra / OVERLORD_TO_MONSTER}
OVERLORD_TO_MONSTER = 1.75
RALLY = False
SOLDIER_SHARE = {}
VICTIM_TYPES = {}
_BY_TYPE = {'tank': ('75253', '75266', '76151'), 'missile': ('75254', '75267', '76152'), 'air': ('75255', '75268', '76153')}

def _defence_fixed(buffs, victim, foe, lord):
    key = (id(victim), foe, lord, RALLY)
    known = buffs.fixed.get(key)
    if known is None:
        rate, rate_type, _ = _BY_TYPE.get(foe, ('', '', ''))
        if lord:
            flat, scaled = (0.0, victim['52024'] + (1 + victim.get('50078', 0.0)) * victim['50070'])
        else:
            flat = victim.get('51101', 0.0) + victim.get('52025', 0.0)
            rates = 1 + sum((victim.get(k, 0.0) for k in ('75250', '75256', '75270', '75274', '75278', rate, rate_type) + (('75257',) if RALLY else ())))
            scaled = victim['50017'] - flat + (1 + victim.get('50078', 0.0)) * victim['50070'] + rates * victim.get('50009', 0.0) - victim.get('50018', 0.0)
        known = buffs.fixed[key] = (victim, scaled, flat)
    return known