from __future__ import annotations
import collections
import json
import re
from functools import lru_cache
from pathlib import Path
from . import damage, gear
SLOTS = (1, 2, 3, 4, 5)
BOSSES = {87: ('tank', 'missile', 80001), 64: ('missile', 'air', 80003), 39: ('air', 'tank', 80002)}
TYPES = {1: 'tank', 2: 'missile', 3: 'air'}
DRONE_BASE = 2
DRONE_EXTRA = {'tank': 2, 'missile': 2, 'air': 3}
FORMATION = {1: 0.0, 2: 0.0, 3: 0.05, 4: 0.15, 5: 0.2}
PLAYER_EFFECTS = ('75949', '75953', '75957', '75958', '75959', '75963', '75964', '75976')

@lru_cache(maxsize=1)
def catalog():
    return json.loads((Path(__file__).with_name('data') / 'catalog.json').read_text(encoding='utf-8'))

@lru_cache(maxsize=1)
def environment():
    return json.loads((Path(__file__).with_name('data') / 'environment.json').read_text(encoding='utf-8'))

def items(value):
    return list(value.values()) if isinstance(value, dict) else value or []

def coefficient(world, skill_id, level):
    skill = world.catalog['skills'].get(str(skill_id), {})
    text = plain(skill.get('desc_fr'))
    value = None
    for part in skill.get('bullet_damage_rate') or []:
        base, gain = map(float, str(part).split(';'))
        if base or gain:
            value = (base + gain * level) * float(skill.get('damage_ratio') or 1)
            break
    if value is None:
        for part in str(skill.get('desc_para') or '').split('|'):
            fields = part.split(',')
            if len(fields) == 3 and fields[0] == '1':
                value = float(fields[1]) + float(fields[2]) * level
                break
    deals = re.search('[Ii]nflige|[Cc]ausant', text)
    if not deals or 'Dégâts' not in text.title() or (not re.search('Attaque|ATQ|attaque', text)):
        return value if skill.get('is_normal_attack') == '1' else None
    if value is None:
        literal = re.search("(\\d+(?:[.,]\\d+)?) ?% (?:de l'|d')(?:Attaque|ATQ|attaque)", text)
        value = float(literal[1].replace(',', '.')) / 100 if literal else None
    return value

def overlord_spec(env, live, player=None):
    stats = {**live['stats'], **env['battle']['bonuses']}
    if player and '75950' in player:
        stats['75950'] = player['75950']
    return {'levels': {str(k): v for k, v in live['levels'].items()}, 'stats': stats}

class World:

    def __init__(self, code, snapshot, maxed=False):
        self.catalog = catalog()
        self.favoured, self.boss_type, _ = BOSSES[code]
        self.pieces = snapshot['pieces']
        self.heroes = {int(k): gear.naked(v, self.pieces) for k, v in snapshot['heroes'].items()}
        self.maxed = maxed
        fixed = environment()[str(code)]
        self.boss_stats = {int(k): v for k, v in fixed['boss'].items()}
        self.externals = [(t, unit, buff, collections.Counter(stats), expires) for t, unit, buff, stats, expires in fixed['externals']]
        self.drone_sets = {kind: [(t, unit, buff, collections.Counter(stats), expires) for t, unit, buff, stats, expires in events] for kind, events in environment().get('drone_sets', {}).items()}
        drone = fixed['drone']
        hit = drone['hit'] * (damage.COUNTER_FACTOR if damage.COUNTERED_BY[drone['type']] == self.boss_type else 1.0)
        self.drone_hit, self.volleys = (hit, environment().get('drone_volleys', []))
        env = environment().get('overlord')
        seen = snapshot.get('overlord') or {}
        if '50079' in seen.get('stats', {}) and (not seen['stats']['50079']):
            env = None
        live = {'levels': seen['levels'], 'stats': seen['stats']} if seen.get('levels') and seen.get('stats') else env['default']
        self.overlord = overlord_spec(env, live, snapshot.get('effects', {})) if env else None
        self._use_chips(snapshot)
        self.common = dict(fixed['common'])
        mine = snapshot.get('effects', {})
        self.common.update({k: mine[k] for k in PLAYER_EFFECTS if mine.get(k)})
        for key, rest in fixed.get('common_base', {}).items():
            if key in mine:
                self.common[key] = rest + mine[key]
    worn_chips = None

    def _use_chips(self, snapshot):
        sets = snapshot.get('drone') or {}
        if not sets:
            return
        table = self.catalog.get('drone', {})
        level = snapshot.get('effects', {}).get('50231') or 3

        def values(chips, kind):
            wanted = next((number for number, name in TYPES.items() if name == kind))
            found = {'75151': 0.0, '75950': 0.0}
            for hero_type, skill in chips:
                if hero_type == wanted and str(skill) in table:
                    stat, base, gain = table[str(skill)]
                    found[stat] = max(found[stat], base + gain * level)
            return found
        self.externals = chip_values(self.externals, max((values(chips, self.favoured) for chips in sets.values()), key=lambda found: sum(found.values())))
        self.chip_values = [{kind: values(chips, kind) for kind in TYPES.values()} for chips in sets.values()]
        extra = self.catalog.get('drone_targets', {})
        wide = lambda chips, kind: max([extra.get(str(skill), 0) for hero_type, skill in chips if TYPES.get(hero_type) == kind] or [0])
        self.chip_extra = [{kind: wide(chips, kind) for kind in TYPES.values()} for chips in sets.values()]

    def _active_chips(self, types):
        chosen = getattr(self, 'chip_values', None)
        if not chosen:
            return None
        if self.worn_chips is not None:
            return self.worn_chips
        heroes = {slot: kind for slot, kind in types.items() if slot in SLOTS}
        score = lambda found: sum((found[kind]['75151'] + (found[kind]['75950'] if slot > 2 else 0.0) for slot, kind in heroes.items() if kind in found))
        return max(range(len(chosen)), key=lambda number: score(chosen[number]))

    def drone_for(self, types):
        number = self._active_chips(types)
        if number is None:
            return self.drone_sets
        best = self.chip_values[number]
        return {kind: chip_values(events, best[kind]) for kind, events in self.drone_sets.items() if kind in best}

    def drone_pieces(self, types):
        number = self._active_chips(types)
        kinds = [kind for slot, kind in types.items() if slot in SLOTS]
        if number is None:
            extra = DRONE_EXTRA[max(set(kinds), key=kinds.count)] if kinds else 2
        else:
            extra = max([self.chip_extra[number].get(kind, 0) for kind in kinds] or [0])
        return min(DRONE_BASE + extra, 5)

    def hero_type(self, hero):
        return TYPES.get(self.heroes[hero]['type'], 'tank')

    def name(self, hero):
        return self.heroes[hero]['name']

def values(para, level):
    out = {}
    for part in re.split('[,|]', str(para or '')):
        fields = part.split(';')
        if len(fields) == 3 and fields[0].isdigit():
            out[fields[0]] = float(fields[1]) + float(fields[2]) * level
    return out

def plain(text):
    return re.sub('<[^>]+>', '', str(text or '')).replace('\n', ' ')

def team_boost(entry):
    stats = values(entry.get('property'), 1)
    return stats.get('75150', 0.0) if '75050' in stats and '75250' in stats else 0.0

def own_boost(entry, level):
    stats = values(entry.get('property'), level)
    return stats.get('75150', 0.0) if not team_boost(entry) else 0.0

def chip_values(events, best):
    replaced = []
    for time, unit, buff, stats, expires in events:
        key = next((k for k in best if unit in SLOTS and k in stats), None)
        if key is None:
            replaced.append((time, unit, buff, stats, expires))
        elif best[key]:
            replaced.append((time, unit, buff, collections.Counter({key: best[key]}), expires))
    return replaced

def external_targets(events, types, favoured, drone_sets=None):
    out, drone = ([], {kind: {} for kind in drone_sets or {}})
    for time, unit, buff, stats, expires in events:
        if unit in SLOTS:
            drone.setdefault(favoured, {})[time, buff] = (stats, expires)
        else:
            out.append((time, unit, buff, stats, expires))
    for kind, events in (drone_sets or {}).items():
        for time, unit, buff, stats, expires in events:
            drone[kind].setdefault((time, buff), (stats, expires))
    for kind, effects in drone.items():
        for (time, buff), (stats, expires) in effects.items():
            for slot in sorted(types):
                if types[slot] == kind and (slot > 2 or '75950' not in stats):
                    out.append((time, slot, buff, stats, expires))
    return sorted(out, key=lambda event: event[0])

def formation_bonus(types):
    top = collections.Counter(types).most_common(2)
    return 0.1 if top[0][1] == 3 and len(top) > 1 and (top[1][1] == 2) else FORMATION[top[0][1]]