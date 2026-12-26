import math
PLACES = {1: (-2.5, 0.0), 2: (2.5, 0.0), 3: (-5.0, 6.1), 4: (0.0, 6.1), 5: (5.0, 6.1)}
LORD_AIMED = (-5.0, 0.0)
LORD_PLACE = {13: (5.0, 8.4), 14: (-5.0, 0.0)}
DRONE_PLACE = (0.0, 10.74)
GAP = 22.4
SUMMON_PLACE = {True: (-2.9, 14.63), False: (-2.9, -6.24)}
SPEED = 20.0
SPEED_UNIT = 1.25

def _enemy(index):
    return 6 <= index <= 10 or index == 14

def _between(a, b, across):
    return math.hypot(a[0] - b[0], GAP + a[1] + b[1] if across else a[1] - b[1])

def _place(index, lords):
    return lords[index] if index in lords else PLACES[index - 5 if index > 5 else index]
_AIMED = {13: LORD_AIMED, 14: LORD_AIMED}
_AIMING = {4: (-2.5, 6.1), 9: (-2.5, 6.1)}
_KNOWN = {}

def slot_distance(caster, target):
    return _between(_AIMING.get(caster) or _place(caster, _AIMED), _place(target, _AIMED), _enemy(caster) != _enemy(target))

def flight_ms(caster, target, speed=SPEED):
    key = (caster, target, speed)
    if key not in _KNOWN:
        _KNOWN[key] = 1000.0 * _between(_place(caster, LORD_PLACE), _place(target, LORD_PLACE), _enemy(caster) != _enemy(target)) / (SPEED_UNIT * speed)
    return _KNOWN[key]

def drone_flight_ms(target, speed=SPEED):
    return 1000.0 * _between(DRONE_PLACE, _place(target, LORD_PLACE), False) / (SPEED_UNIT * speed)

def summon_flight_ms(attacker, target, speed=SPEED):
    return 1000.0 * _between(SUMMON_PLACE[attacker], _place(target, LORD_PLACE), True) / (SPEED_UNIT * speed)

def arrival_ms(effect, caster, targets, dice=None):
    speed = float(effect.get('horizontal_speed') or 0)
    if not speed:
        return float(effect.get('damage_delay') or 0)
    if dice:
        return flight_ms(caster, dice.choice(list(targets)), speed)
    return sum((flight_ms(caster, i, speed) for i in targets)) / len(targets)