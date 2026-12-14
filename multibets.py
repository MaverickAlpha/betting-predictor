"""Same-race multi-bet maths: quinella, exacta, trifecta and covering several runners.

Finishing orders use the Harville model: the winner is drawn in proportion to
win probability, then each later place is drawn from the runners left, in
proportion to their `place_strength` (which falls back to the win probability).
All inputs come from RacingAnalyzer.calculate_predictions(). The probabilities
are model estimates, not validated against results; "fair odds" are 1/probability.
"""
from itertools import combinations, permutations

KINDS = {'quinella': 2, 'exacta': 2, 'trifecta': 3}


def finish_probability(order, win, rest=None):
    """Probability the runners in `order` fill the first places in exactly that order.

    win:  {name: win probability}, used for the winner.
    rest: {name: strength} used for 2nd place onwards (defaults to `win`).
    """
    rest = rest or win
    if len(set(order)) != len(order):
        return 0.0  # a runner cannot fill two places
    remaining = sum(rest.values())
    prob = win[order[0]]
    for previous, name in zip(order, order[1:]):
        remaining -= rest[previous]
        if remaining <= 0:
            return 0.0
        prob *= rest[name] / remaining
    return prob


def exacta(win, first, second, rest=None):
    return finish_probability([first, second], win, rest)


def quinella(win, a, b, rest=None):
    """Either order of the first two."""
    return exacta(win, a, b, rest) + exacta(win, b, a, rest)


def trifecta(win, first, second, third, rest=None):
    return finish_probability([first, second, third], win, rest)


def trifecta_box(win, names, rest=None):
    """Any order of three runners filling the first three places (a name listed twice counts once)."""
    return sum(finish_probability(list(p), win, rest) for p in permutations(dict.fromkeys(names), 3))


def best_combinations(predictions, kind, top=3):
    """Most likely `kind` combinations as [{'runners', 'probability', 'fair_odds'}].

    Empty unless at least one runner is left out of the bet, so a quinella in a
    two-runner race (certain by definition) is not offered.
    """
    size = KINDS[kind]
    if len(predictions) <= size:
        return []
    # Keyed by position, not name, so runners sharing a name are never merged or paired together.
    slots = range(len(predictions))
    win = {i: p['win_probability'] for i, p in enumerate(predictions)}
    rest = {i: p['place_strength'] for i, p in enumerate(predictions)}

    if kind == 'quinella':
        scored = [(c, quinella(win, *c, rest=rest)) for c in combinations(slots, 2)]
    else:
        scored = [(c, finish_probability(list(c), win, rest)) for c in permutations(slots, size)]
    scored.sort(key=lambda item: item[1], reverse=True)
    return [{'runners': [predictions[i]['name'] for i in c], 'probability': p,
             'fair_odds': 1.0 / p if p > 0 else None}
            for c, p in scored[:top]]


def summary(predictions, top=3):
    """best_combinations() for every kind, keyed by kind."""
    return {kind: best_combinations(predictions, kind, top) for kind in KINDS}


def dutch(runners, total_stake=100.0):
    """Equal-return stakes for backing several runners (prediction dicts) to win the same race.

    `stakes` lines up with `runners`. break_even is the chance that one of them must win
    for the bet to pay for itself (the sum of their implied probabilities, so it includes
    the bookmaker's margin).
    """
    inverse = [1.0 / p['odds'] for p in runners]
    denominator = sum(inverse)
    payout = total_stake / denominator
    win_probability = sum(p['win_probability'] for p in runners)
    return {
        'stakes': [total_stake * share / denominator for share in inverse],
        'payout': payout,
        'break_even': denominator,
        'win_probability': win_probability,
        'expected_return': win_probability * payout - total_stake,
    }


_REPORT = (('quinella', 'Quinella (either order)', ' + '),
           ('exacta', 'Exacta (in order)', ' > '),
           ('trifecta', 'Trifecta (in order)', ' > '))


def report_lines(predictions, top=3, stake=100.0):
    """Text block for the desktop analysis tab; [] when the field is too small."""
    found = summary(predictions, top)
    if not any(found.values()):
        return []
    lines = ['', '  SAME-RACE MULTIS (model estimates, not betting advice):']
    for kind, label, joiner in _REPORT:
        if not found[kind]:
            continue
        lines.append(f'  {label}:')
        for combo in found[kind]:
            fair = f"${combo['fair_odds']:.2f}" if combo['fair_odds'] else '-'
            lines.append(f"    {joiner.join(combo['runners'])}  -  "
                         f"{combo['probability'] * 100:.1f}%  (fair {fair})")
    cover = predictions[:3]
    # Dutching needs real prices (the analyzer fills in a placeholder when odds are missing),
    # and backing every runner in the race is not a bet.
    if 2 <= len(cover) < len(predictions) and all(p.get('has_odds') for p in cover):
        d = dutch(cover, stake)
        split = ', '.join(f"{p['name']} ${s:.2f}" for p, s in zip(cover, d['stakes']))
        lines.append(f'  Cover the top {len(cover)} to win (${stake:.0f}, equal return): {split}')
        lines.append(f"    pays ${d['payout']:.2f} if one wins; it breaks even at a "
                     f"{d['break_even'] * 100:.1f}% chance, the model says {d['win_probability'] * 100:.1f}%")
    return lines
