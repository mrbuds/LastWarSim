from __future__ import annotations
import collections
from . import engine
SOLDIER_TIER = 20.0
ALWAYS = {'75156': 0.05, '75954': 0.05, '75955': 0.05, '75956': 0.05}
FEVER = {'75174': 0.05, '75973': 0.06}
PER_HERO = {'tank': ('75163', '75166', None, '75965'), 'missile': ('75164', '75167', '75963', '75966'), 'air': ('75165', '75168', '75964', '75967')}
CALM = 'sans_frenesie'
BOSS_HERO = {'missile': 250025, 'air': 270025, 'tank': 260025}
IMMORTAL = 1000000000000.0
SOLDIERS_BOSS = 20000
BOSS_SKILLS = {'600000': 1, '600001': 1, '501320': 1, '501330': 1}

def soldiers(effect, player):
    effect['50067'], effect['50077'] = (player['50067'], player.get('50077', 0.0))
    effect['50080'], effect['50160'] = (player.get('50080', 0.0), player.get('50160', 0.0))
    effect['50068'] = effect['50079'] * (SOLDIER_TIER + player['50067'])

def team_bonuses(types, player):
    out = dict(ALWAYS) if player.get(CALM) else {**ALWAYS, **FEVER}
    for kind, count in collections.Counter(types.values()).items():
        attack, attack_out, hit, hit_out = PER_HERO[kind]
        out[attack_out] = count * player.get(attack, 0.0)
        if hit and player.get(hit):
            out[hit_out] = count * player[hit]
    return out

def hero_effects(world, team, kits, stats, player):
    types = {slot: world.hero_type(hero) for slot, hero in team.items()}
    common, lineup, out = (team_bonuses(types, player), engine.formation_bonus(types.values()), {})
    for slot, hero in team.items():
        mine, effect = (world.heroes[hero], dict(stats[hero]))
        parts = mine['parts']
        bare = effect['50016'] - mine['base'] * (1.0 + mine['percent'])
        effect.update(common)
        effect.update({key: parts.get(key, 0.0) for key in ('50079', '51051', '52015', '75153', '75154', '75155')})
        effect['50015'] = stats[hero]['50015']
        effect['75150'] = mine['bare_percent'] + kits[hero]['own_boost'] + (bare / mine['base'] if mine['base'] else 0.0) + sum((kits[h]['type_boost'] for giver, h in team.items() if types[giver] == types[slot]))
        effect['50012'] = parts.get('50012') or effect['50012']
        effect['75160'], effect['75175'] = (lineup, player.get('75175', player.get('75170', 0.0)))
        soldiers(effect, player)
        out[slot] = effect
    for hero in team.values():
        for kind, stat, value in kits[hero]['auras']:
            for slot in team:
                if slot > 2 and types[slot] == kind:
                    out[slot][stat] = out[slot].get(stat, 0.0) + value
    return (out, types, lineup)