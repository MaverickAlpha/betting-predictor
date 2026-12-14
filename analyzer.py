from database import BettingDatabase
import math
import sqlite3
import os
import re

# Pseudo-starts of "average" form added to every win rate, so a 1-for-1 debut
# is not read as a 20-for-20 record. Larger = more cautious with small samples.
# 20 beat 10 on quinella/exacta/trifecta hit rate in a simulation (see README);
# it is not tuned on real results.
SHRINK_STARTS = 20
# Share of each runner's 2nd/3rd-place strength that comes from its place rate
# (the rest comes from its win probability). Used by multibets.py.
PLACE_WEIGHT = 0.5
# Box 1 wins ~18% of greyhound races (vs ~12.5% for an even 8-dog field).
BOX1_GREYHOUND_BONUS = 5.0

_NO_FORM = {'recent': 0.0, 'momentum': 0.0, 'distance': 0.0, 'condition': 0.0,
            'barrier': 0.0, 'career': 0.0, 'spell': 0.0, 'place': 0.0}


def _to_int(value):
    try:
        return int(value)
    except (TypeError, ValueError, OverflowError):
        return None


def _num(value, default=None):
    """float(value), or `default` when it is missing, not a number, or not finite."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    return number if math.isfinite(number) else default


def _pct(value):
    """A percentage as a float limited to 0-100, or None when missing or not a number."""
    number = _num(value)
    return None if number is None else min(max(number, 0.0), 100.0)


def _rows(form, key):
    """The (label, row) pairs under form[key], or nothing if it is absent or malformed."""
    rows = form.get(key)
    return list(rows.items()) if isinstance(rows, dict) else []


def distinct_runners(competitors):
    """One entry per runner: rows sharing a name and barrier (a race saved twice) count once.

    The latest row wins, since it carries the newest odds, and keeps the runner's first position.
    Rows named "Unknown" (the scraper's placeholder) with no barrier cannot be told apart,
    so they are never merged.
    """
    latest = {}
    for position, comp in enumerate(competitors):
        name, barrier = str(comp['name']), _to_int(comp.get('barrier'))
        key = position if name == 'Unknown' and barrier is None else (name, barrier)
        latest[key] = comp
    return list(latest.values())


def _form_dict(comp):
    """The runner's form_stats when it is a dict; anything else counts as no form."""
    form = comp.get('form_stats')
    return form if isinstance(form, dict) else {}


def _shrink(rate, starts, prior):
    """Pull a rate (%) towards `prior` in proportion to how few starts back it."""
    starts = _num(starts)
    if starts is None:
        return rate  # no sample size to judge by - take the rate as given
    return (rate * max(starts, 0.0) + SHRINK_STARTS * prior) / (max(starts, 0.0) + SHRINK_STARTS)


def _stat_rate(stat, prior, key='win_rate'):
    """Shrunk rate of one form_stats row, or `prior` when the row is missing."""
    rate = _pct(stat.get(key)) if isinstance(stat, dict) else None
    if rate is None:
        return prior
    return _shrink(rate, stat.get('starts'), prior)


def _distance_stat(rows, distance):
    """The distance row covering today's trip (the most-run one if rows overlap)."""
    parts = re.findall(r'\d+', str(distance or ''))
    metres = int(parts[0]) if parts else 0
    if metres <= 0:
        return None
    hits = []
    for label, stat in rows:
        if not isinstance(stat, dict):
            continue
        nums = [int(n) for n in re.findall(r'\d+', str(label))]
        text = str(label).lower()
        if len(nums) >= 2:
            low, high = nums[0], nums[1]
        elif nums and ('+' in text or 'over' in text or '>' in text):
            low, high = nums[0], float('inf')
        elif nums and ('under' in text or '<' in text):
            low, high = 0, nums[0]
        elif nums:
            low = high = nums[0]
        else:
            continue
        if low <= metres <= high:
            hits.append(stat)
    return max(hits, key=lambda s: _num(s.get('starts'), 0.0), default=None)


def _form_features(form, comp, prior, track_condition, distance):
    """Shrunk win rates (%) that feed the score, from one runner's scraped form_stats."""
    career_win = _stat_rate(form.get('career'), prior)
    last_12m_win = _stat_rate(form.get('last_12m'), career_win)
    recent_win = _stat_rate(form.get('last_10'), last_12m_win)

    # Momentum is measured against the raw 12-month rate, so equal raw rates give exactly 0.
    last_12m = form.get('last_12m')
    raw_12m = _pct(last_12m.get('win_rate')) if isinstance(last_12m, dict) else None
    baseline = career_win if raw_12m is None else raw_12m
    momentum = _stat_rate(form.get('last_10'), baseline) - baseline

    # Unknown conditions/distance/barrier say nothing about this runner: use its career rate.
    cond_win = career_win
    if track_condition:
        for label, stat in _rows(form, 'track_conditions'):
            if track_condition.lower() in str(label).lower():
                cond_win = _stat_rate(stat, career_win)
                break

    dist_win = _stat_rate(_distance_stat(_rows(form, 'distance'), distance), career_win)

    barrier_win = career_win
    barrier = _to_int(comp.get('barrier'))
    if barrier is not None:
        for label, stat in _rows(form, 'barrier'):
            nums = re.findall(r'\d+', str(label))
            if len(nums) >= 2 and int(nums[0]) <= barrier <= int(nums[1]):
                barrier_win = _stat_rate(stat, career_win)
                break

    spell_rates = [_stat_rate(s, career_win) for _, s in _rows(form, 'spells')
                   if isinstance(s, dict) and _num(s.get('starts'), 0.0) > 0]
    spell_win = sum(spell_rates) / len(spell_rates) if spell_rates else career_win

    return {
        'recent': recent_win,
        'momentum': momentum,  # + = improving vs 12-month baseline
        'distance': dist_win,
        'condition': cond_win,
        'barrier': barrier_win,
        'career': career_win,
        'spell': spell_win,
        'place': _stat_rate(form.get('career'), min(100.0, 3 * prior), 'place_rate'),
    }


class RacingAnalyzer:
    def __init__(self, db):
        self.db = db
        self.db_path = getattr(db, 'db_path', 'betting_data.db')
    
    def get_real_racing_stats(self, comp_name, comp_type):
        """Get stats from real racing data if available"""
        try:
            conn = sqlite3.connect(self.db_path)
            c = conn.cursor()
            
            if comp_type.lower() in ['horse', 'horse racing']:
                c.execute('''SELECT win_percentage, place_percentage 
                           FROM racing_horses WHERE name = ? LIMIT 1''', (comp_name,))
            else:
                c.execute('''SELECT win_percentage, place_percentage 
                           FROM racing_greyhounds WHERE name = ? LIMIT 1''', (comp_name,))
            
            result = c.fetchone()
            conn.close()
            return result
        except sqlite3.Error:
            return None
    
    def calculate_predictions(self, race_competitors, track_condition: str = '',
                              distance=None, race_type: str = ''):
        """
        Score each runner and return all predictions sorted by score descending.
        Uses Sportsbet form stats when available (form_stats key on competitor),
        falls back to implied probability only when no runner has form data.

        distance (metres, e.g. 1200 or '1200m') selects the matching distance row;
        race_type ('Greyhound', ...) enables greyhound-only adjustments.
        Rows repeating a runner (same name and barrier) are collapsed into the latest one.

        Scoring weights (sum = 1.0):
          recent form (last 10) 0.30  — strongest predictor, horses in form win more
          implied probability   0.25  — market wisdom (smart money)
          distance win%         0.15  — horse must suit the trip
          track condition win%  0.10  — surface matters
          barrier/box win%      0.10  — draw is critical especially greyhounds
          career win%           0.05  — long-term baseline
          spell win%            0.05  — fitness indicator

        Every win rate is shrunk towards the field average by SHRINK_STARTS
        pseudo-starts, so small samples count for less. A runner with no form data
        in a field that otherwise has it is scored with the field-average form.

        Momentum bonus:  +10% score if last-10 win% beats last-12m win% by 5+ pts (peaking)
        Momentum penalty: -8% score if last-10 win% trails last-12m win% by 5+ pts (declining)
        Box 1 greyhound bonus: +5 pts (statistically wins ~18% — best of any box)

        Each prediction also carries win_probability (the normalised score, 0-1) and
        place_strength (blend of win probability and place rate) for multibets.py.
        """
        comps = distinct_runners(c for c in race_competitors if c.get('name'))
        if not comps:
            return []
        prior = 100.0 / len(comps)  # field-average win rate (%)
        greyhound = 'greyhound' in (race_type or '').lower()

        forms = [_form_dict(c) for c in comps]
        feats = [_form_features(form, c, prior, track_condition, distance) if form else None
                 for c, form in zip(comps, forms)]
        with_form = [f for f in feats if f]
        field_avg = None
        if with_form:
            field_avg = {k: sum(f[k] for f in with_form) / len(with_form) for k in _NO_FORM}
            field_avg['momentum'] = 0.0

        predictions = []

        for comp, form, feat in zip(comps, forms, feats):
            comp_name = comp['name']

            raw_odds = _num(comp.get('odds'), 0.0)
            odds = raw_odds if raw_odds > 0 else 10.0  # placeholder price for a runner with no odds
            implied_prob = 100.0 / odds

            source = '📊 Form' if form else '📉 Odds only'

            f = feat or field_avg or _NO_FORM
            momentum = f['momentum']

            # ── combined score ─────────────────────────────────────────────
            if field_avg:
                score = (
                    f['recent']    * 0.30 +
                    implied_prob   * 0.25 +
                    f['distance']  * 0.15 +
                    f['condition'] * 0.10 +
                    f['barrier']   * 0.10 +
                    f['career']    * 0.05 +
                    f['spell']     * 0.05
                )
                # Momentum adjustment — reward horses peaking, penalise faders
                if momentum >= 5.0:
                    score *= 1.10   # horse is peaking — 10% boost
                elif momentum <= -5.0:
                    score *= 0.92   # horse is declining — 8% penalty

                # Box 1 greyhound flat bonus (greyhounds only)
                if greyhound and _to_int(comp.get('barrier')) == 1:
                    score += BOX1_GREYHOUND_BONUS
            else:
                # No form data anywhere in the field — rely entirely on market
                score = implied_prob

            # Momentum arrow for display
            if momentum >= 5.0:
                momentum_label = f'↑ +{momentum:.0f}%'
            elif momentum <= -5.0:
                momentum_label = f'↓ {momentum:.0f}%'
            else:
                momentum_label = f'→ {round(momentum):+d}%'

            career = form.get('career')
            career = career if isinstance(career, dict) else {}
            predictions.append({
                'name': comp_name,
                'barrier': comp.get('barrier', '?'),
                'odds': odds,
                'has_odds': raw_odds > 0,
                'win_rate': career.get('win_rate', 0.0),
                'place_rate': career.get('place_rate', 0.0),
                'place_rate_adj': f['place'] if field_avg else None,
                'implied_probability': implied_prob,
                'combined_score': score,
                'score_pct': round(score, 1),
                'source': source,
                'form': form,
                'form_imputed': bool(field_avg) and not feat,
                'breakdown': {
                    'recent_form': round(f['recent'], 1),
                    'momentum': round(momentum, 1),
                    'momentum_label': momentum_label,
                    'market': round(implied_prob, 1),
                    'distance': round(f['distance'], 1),
                    'condition': round(f['condition'], 1),
                    'barrier': round(f['barrier'], 1),
                    'career': round(f['career'], 1),
                    'spell': round(f['spell'], 1),
                }
            })

        predictions.sort(key=lambda x: x['combined_score'], reverse=True)
        # Normalise scores to sum to 100% across field
        total = sum(p['combined_score'] for p in predictions)
        for p in predictions:
            p['win_probability'] = p['combined_score'] / total if total > 0 else 1.0 / len(predictions)
            if total > 0:
                p['score_pct'] = round(p['win_probability'] * 100, 1)

        # Strength for finishing 2nd/3rd: part win probability, part (shrunk) place rate
        place_total = sum(p['place_rate_adj'] or 0.0 for p in predictions)
        for p in predictions:
            if place_total > 0:
                p['place_strength'] = ((1 - PLACE_WEIGHT) * p['win_probability']
                                       + PLACE_WEIGHT * p['place_rate_adj'] / place_total)
            else:
                p['place_strength'] = p['win_probability']

        return predictions
    
    def get_top_performers(self, limit=10):
        stats = self.db.get_all_stats()
        rows = []
        for stat in stats:
            rows.append({
                'name': stat[1],
                'type': stat[2],
                'total_races': stat[3],
                'wins': stat[4],
                'places': stat[5],
                'win_percentage': stat[6] or 0,
                'place_percentage': stat[7] or 0,
            })
        rows.sort(key=lambda x: x['win_percentage'], reverse=True)
        return rows[:limit]
    
    def analyze_distance_performance(self, competitor_name):
        stats = self.db.get_competitor_stats(competitor_name)
        
        if not stats:
            return None
        
        return {
            'competitor': competitor_name,
            'short_distance_races': stats[8] if len(stats) > 8 else 0,
            'short_distance_wins': stats[9] if len(stats) > 9 else 0,
            'long_distance_races': stats[10] if len(stats) > 10 else 0,
            'long_distance_wins': stats[11] if len(stats) > 11 else 0
        }
