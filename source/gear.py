import functools
import json
from pathlib import Path
DATA = Path(__file__).with_name('gear.json')

@functools.lru_cache(maxsize=1)
def data():
    return json.loads(DATA.read_text(encoding='utf-8'))

@functools.lru_cache(maxsize=None)
def stats(model, level, stars):
    piece, total = (data()['pieces'].get(str(model)), {})
    if not piece:
        raise ValueError('pièce inconnue %s' % model)
    words = [piece['base'].get(str(level + 1)), piece['stars'].get(str(stars)) if stars > 0 else None, *unlocked(piece, level, stars)]
    for word in words:
        for stat, value in data()['words'].get(str(word), {}).items():
            total[stat] = total.get(stat, 0.0) + value
    return total

def unlocked(piece, level, stars):
    levels, promoted = ([(int(n), w) for n, w in sorted(piece[k].items(), key=lambda x: int(x[0]))] for k in ('unlock', 'unlock_stars'))
    if not promoted:
        return [w for need, w in levels if level >= need]
    out = []
    for i, (need, word) in enumerate(promoted):
        if stars >= need:
            out.append(word)
        elif i < len(levels) and level >= levels[i][0]:
            out.append(levels[i][1])
    return out