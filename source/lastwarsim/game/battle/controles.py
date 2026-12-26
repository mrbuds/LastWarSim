import collections
import heapq
import re
STUN, SHIELD, GUARD, DISTRACT, SILENCE = ('4', '9', '20', '25', '29')
DISTRACT_CHANCE = 0.2
STUN_CHANCE = 0.15
SHOCKWAVE_SURE, NEEDLE = (501860, 501845)

def effect_ids(skill_id, row):
    ids = [str(i) for i in row.get('effect_pvp') or []]
    if 500750 <= int(skill_id) <= 500755 and ids:
        ids[0] = str(5007100 + 10 * (int(skill_id) % 10))
    return ids

class Controls:

    def __init__(self, combat, skills, effects, buff_rows, texts):
        self.fight, self.skills, self.effects, self.buff_rows = (combat, skills, effects, buff_rows)
        self.on_normal, self.on_cast = (collections.defaultdict(list), collections.defaultdict(list))
        for i, unit in combat.units.items():
            if not combat.plays(i):
                continue
            known = {int(s) for s in unit.get('skillLevels') or {}}
            for skill_id in known:
                row = skills.get(str(skill_id)) or {}
                rows = [effects.get(e) or {} for e in effect_ids(skill_id, row)]
                trigger = str(row.get('pvp_triggerType') or '0')
                if trigger in ('6', '8') and row.get('triggerParam'):
                    base = next((s for s in known if s != skill_id and str((skills.get(str(s)) or {}).get('group')) == str(row['triggerParam'])), None)
                    if base:
                        every = max(round(float(row.get('attack_interval') or 0) / float(skills[str(base)].get('attack_interval') or 1)), 1) if trigger == '8' else 1
                        said = re.search('chaque \\{(\\d)\\} attaques', str((texts.get(str(base)) or {}).get('desc_fr')))
                        if trigger == '8' and said:
                            every = int(float(str(texts[str(base)]['desc_para']).split('|')[int(said.group(1))].split(',')[1]))
                        (self.on_normal if trigger == '8' else self.on_cast)[i, base] += [(every, e) for e in rows if self._kind(e) in (GUARD, SILENCE)]
                        self.on_cast[i, base] += [(every, e) for e in rows if self._kind(e) == SHIELD]
                elif trigger == '0':
                    self.on_cast[i, skill_id] += [(1, e) for e in rows[1:] if self._kind(e) == SILENCE]
        self.stuns = {}
        for i, unit in combat.units.items():
            for skill_id in {int(s) for s in unit.get('skillLevels') or {}} - {SHOCKWAVE_SURE}:
                for effect in (effects.get(e) or {} for e in effect_ids(skill_id, skills.get(str(skill_id)) or {})):
                    if self._kind(effect) == STUN:
                        sure = str(effect.get('pvp_buff_condition')) == '1'
                        self.stuns[i, skill_id] = (1.0 if sure else STUN_CHANCE, self._lasts(str(effect['pvp_buff_ID'])), not sure, str(effect.get('pvp_buff_condition')) == '11')
        self.surges = []
        for i, unit in combat.units.items():
            row = skills.get(str(SHOCKWAVE_SURE)) or {}
            if row and combat.plays(i) and (str(SHOCKWAVE_SURE) in {str(s) for s in unit.get('skillLevels') or {}}):
                heapq.heappush(self.surges, (float(row['pre_cd']) / (1 + combat.effects[i].get('75750', 0.0)) + 1.0, i))
        self.due = []
        for i, skill_id in self.on_cast:
            row = skills[str(skill_id)]
            if str(row.get('actionType')) == '2' and self.on_cast[i, skill_id]:
                period = float(row.get('pre_cd') or 0) / (1 + combat.effects[i].get('75750', 0.0))
                if period > 0:
                    heapq.heappush(self.due, (period + 0.001, i, skill_id, period))

    def _kind(self, effect):
        return str((self.buff_rows.get(str(effect.get('pvp_buff_ID'))) or {}).get('type'))

    def _lasts(self, buff_id):
        return float(self.buff_rows[buff_id]['buff_time'][0])