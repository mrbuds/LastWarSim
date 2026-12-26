from dataclasses import dataclass, replace

@dataclass(frozen=True)
class Mode:
    name: str
    enemy_const: float | None
    ours_const: float = 1.0
    ours_cap: float = 2.0
    limit_ms: float | None = None
    season_resistance: bool = True
    formula: str = 'saison'
    enemy_level: float | None = None
    boss_type: str = 'missile'
    score: str = 'victoire'
    ignored: tuple = ()
    helpers: tuple = ()
    helper_share: float = 0.0
    lineup_share: float = 0.0
    versus_monster: bool = True
    counters: bool = True
    note: str = ''
MODES = {m.name: m for m in (Mode('danseur', enemy_const=1.0, limit_ms=180000), Mode('elite', enemy_const=1.0, limit_ms=180000), Mode('ver', enemy_const=1.0, limit_ms=180000, season_resistance=False, score='degats'), Mode('codeboss', enemy_const=1.0, ours_const=1.0, ours_cap=1.0, limit_ms=90000, season_resistance=False, score='degats', formula='codeboss', enemy_level=9.375), Mode('codeboss_64', enemy_const=1.0, ours_const=1.0, ours_cap=1.0, limit_ms=90000, season_resistance=False, score='degats', formula='codeboss', boss_type='air', enemy_level=9.375), Mode('codeboss_39', enemy_const=1.0, ours_const=1.0, ours_cap=1.0, limit_ms=90000, season_resistance=False, score='degats', formula='codeboss', boss_type='tank', enemy_level=9.375), Mode('pvp', enemy_const=1.0, season_resistance=False, formula='pvp', limit_ms=180000), Mode('cristal', enemy_const=1.0, ours_const=2.0, ours_cap=1.0, limit_ms=30000, season_resistance=False, score='degats', ignored=('75953', '75956'), helpers=('50007', '50006', '50019', '50021', '50013', '50022'), helper_share=0.2, lineup_share=0.3, counters=False), Mode('zombie', enemy_const=1.0, season_resistance=False, limit_ms=180000), Mode('faux_joueur', enemy_const=1.0, season_resistance=False, limit_ms=180000, versus_monster=False), Mode('oninjas', enemy_const=1.0, limit_ms=180000), Mode('marcheur', enemy_const=1.0, limit_ms=180000))}

def get(name):
    if name not in MODES:
        raise SystemExit('mode inconnu %r ; modes : %s' % (name, ', '.join(MODES)))
    return MODES[name]