from .journal import table
RESISTANCE = '41001'

def resistance_row(have, need, kind=0, base=250):
    if need <= 0:
        return (1.0, 1.0, 0)
    if kind == 2:
        rows = sorted(table('lw_season_damage_new').values(), key=lambda r: -float(r['resistance_ratio']))
        value = int((need - have) / base + 0.5) if need > have else 0
        scale = 1.0
    else:
        rows = sorted(table('lw_season_damage').values(), key=lambda r: -float(r['resistance_ratio']))
        value, scale = (have / need, 10000.0)
    for row in rows:
        if value >= float(row['resistance_ratio']) / scale:
            suffix = '_1' if kind == 1 else ''
            return (float(row['damage_reduction' + suffix]) / 10000, float(row['monster_damage' + suffix]) / 10000, row.get('poisoned_layers', 0))
    return (1.0, 1.0, 0)

def monster(content_id):
    if content_id is None:
        return None
    return table('lw_world_monster').get(str(content_id))