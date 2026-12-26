import gzip
import json
from pathlib import Path
DATA = Path(__file__).resolve().parent / 'data' / 'combat.json.gz'
_packed = {}
_tables = {}

def packed(part):
    if not _packed:
        _packed.update(json.loads(gzip.decompress(DATA.read_bytes())))
    return _packed[part]

def table(name):
    if name not in _tables:
        known = packed('tables')[name]
        _tables[name] = known
    return _tables[name]
BURN, BURN_BEFORE, BURN_CHANGED = ('501520', 0.08, 1450417120000000000)

class Kept(dict):

    def __init__(self, most=20000):
        super().__init__()
        self.most = most

    def keep(self, key, value):
        if len(self) >= self.most:
            self.clear()
        self[key] = value
        return value

def load(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))

def targets_of(action):
    found = action.get('targets') or {}
    return list(found.values()) if isinstance(found, dict) else found

def effect_of(unit):
    return {str(k): float(v) for k, v in (unit.get('effect') or {}).items()}

def stat_of(unit, stat, default=0.0):
    effect = unit.get('effect') or {}
    value = effect.get(stat)
    if value is None:
        value = effect.get(int(stat))
    return default if value is None else float(value)

def enemy_slot(index):
    return 6 <= int(index) <= 10 or int(index) == 14

def header(data):
    content = data.get('content') or {}
    enemy = (content.get('ext.player') or {}).get('2') or {}
    meta = enemy.get('meta') or {}
    return (content, enemy, meta)

def army_tables():
    raise LookupError

def army(army_id):
    top, parts = army_tables()
    columns = {key: meta[1] for key, meta in top['index'].items()}
    for part in parts:
        row = part[int(army_id)]
        if row is None:
            continue
        out = []
        for slot in range(1, 7):
            hero = row[columns['hero%d' % slot]]
            if hero:
                soldier, _, count = str(row[columns['hero%d_soldier' % slot]] or '').partition('|')
                out.append((int(str(hero).split('|')[0]), int(str(hero).split('|')[1]), soldier, int(count or 0)))
        return out
    return None