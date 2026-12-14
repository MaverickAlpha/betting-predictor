from database import BettingDatabase
import sqlite3
import os
import re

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
    
    def calculate_predictions(self, race_competitors, track_condition: str = ''):
        """
        Score each runner and return all predictions sorted by score descending.
        Uses Sportsbet form stats when available (form_stats key on competitor),
        falls back to implied probability only when no form data exists.

        Scoring weights (sum = 1.0):
          recent form (last 10) 0.30  — strongest predictor, horses in form win more
          implied probability   0.25  — market wisdom (smart money)
          distance win%         0.15  — horse must suit the trip
          track condition win%  0.10  — surface matters
          barrier/box win%      0.10  — draw is critical especially greyhounds
          career win%           0.05  — long-term baseline
          spell win%            0.05  — fitness indicator

        Momentum bonus:  +10% score if last-10 win% beats last-12m win% by 5+ pts (peaking)
        Momentum penalty: -8% score if last-10 win% trails last-12m win% by 5+ pts (declining)
        Box 1 greyhound bonus: +5 pts (statistically wins ~18% — best of any box)
        """
        predictions = []

        for comp in race_competitors:
            comp_name = comp.get('name', '')
            if not comp_name:
                continue

            odds = float(comp.get('odds') or 0) or 10.0
            implied_prob = (1.0 / odds * 100.0) if odds > 0 else 0.0

            form = comp.get('form_stats') or {}
            source = '📊 Form' if form else '📉 Odds only'

            # ── career baseline ──────────────────────────────────────────
            career = form.get('career') or {}
            career_win = career.get('win_rate', 0.0)
            career_place = career.get('place_rate', 0.0)

            # ── recent form: last 10 starts (strongest signal) ───────────
            last_10 = form.get('last_10') or {}
            last_12m = form.get('last_12m') or {}
            last_12m_win = last_12m.get('win_rate', career_win)
            recent_win = last_10.get('win_rate', last_12m_win or career_win)

            # ── momentum: is this horse peaking or fading? ───────────────
            # Positive = improving recently vs 12-month baseline
            momentum = recent_win - last_12m_win

            # ── track condition ──────────────────────────────────────────
            cond_win = career_win
            tc = form.get('track_conditions', {})
            if tc and track_condition:
                tc_key = None
                for k in tc:
                    if track_condition.lower() in k.lower():
                        tc_key = k
                        break
                if tc_key:
                    cond_win = tc[tc_key].get('win_rate', career_win)
            elif tc:
                rates = [v.get('win_rate', 0) for v in tc.values() if v.get('starts', 0) > 0]
                cond_win = sum(rates) / len(rates) if rates else career_win

            # ── distance ─────────────────────────────────────────────────
            dist_win = career_win
            dist_buckets = form.get('distance', {})
            if dist_buckets:
                best = max(dist_buckets.values(), key=lambda x: x.get('starts', 0), default={})
                dist_win = best.get('win_rate', career_win)

            # ── barrier / box ─────────────────────────────────────────────
            barrier_win = career_win
            barrier_val = comp.get('barrier')
            barrier_buckets = form.get('barrier', {})
            if barrier_buckets and barrier_val is not None:
                try:
                    b = int(barrier_val)
                    for bkey, bdata in barrier_buckets.items():
                        parts = re.findall(r'\d+', bkey)
                        if len(parts) >= 2 and int(parts[0]) <= b <= int(parts[1]):
                            barrier_win = bdata.get('win_rate', career_win)
                            break
                except (TypeError, ValueError):
                    pass

            # ── box 1 greyhound statistical edge ──────────────────────────
            # Box 1 wins ~18% of all greyhound races — highest of any box
            box1_bonus = 0.0
            try:
                if barrier_val is not None and int(barrier_val) == 1:
                    box1_bonus = 5.0
            except (TypeError, ValueError):
                pass

            # ── spells (first-up / second-up fitness) ─────────────────────
            spell_win = career_win
            spells = form.get('spells', {})
            if spells:
                rates = [v.get('win_rate', 0) for v in spells.values() if v.get('starts', 0) > 0]
                spell_win = sum(rates) / len(rates) if rates else career_win

            # ── combined score ─────────────────────────────────────────────
            if form:
                score = (
                    recent_win    * 0.30 +
                    implied_prob  * 0.25 +
                    dist_win      * 0.15 +
                    cond_win      * 0.10 +
                    barrier_win   * 0.10 +
                    career_win    * 0.05 +
                    spell_win     * 0.05
                )
                # Momentum adjustment — reward horses peaking, penalise faders
                if momentum >= 5.0:
                    score *= 1.10   # horse is peaking — 10% boost
                elif momentum <= -5.0:
                    score *= 0.92   # horse is declining — 8% penalty

                # Box 1 greyhound flat bonus
                score += box1_bonus
            else:
                # No form data — rely entirely on market
                score = implied_prob

            # Momentum arrow for display
            if momentum >= 5.0:
                momentum_label = f'↑ +{momentum:.0f}%'
            elif momentum <= -5.0:
                momentum_label = f'↓ {momentum:.0f}%'
            else:
                momentum_label = f'→ {momentum:+.0f}%'

            predictions.append({
                'name': comp_name,
                'barrier': comp.get('barrier', '?'),
                'odds': odds,
                'win_rate': career_win,
                'place_rate': career_place,
                'implied_probability': implied_prob,
                'combined_score': score,
                'score_pct': round(score, 1),
                'source': source,
                'form': form,
                'breakdown': {
                    'recent_form': round(recent_win, 1),
                    'momentum': round(momentum, 1),
                    'momentum_label': momentum_label,
                    'market': round(implied_prob, 1),
                    'distance': round(dist_win, 1),
                    'condition': round(cond_win, 1),
                    'barrier': round(barrier_win, 1),
                    'career': round(career_win, 1),
                    'spell': round(spell_win, 1),
                }
            })

        predictions.sort(key=lambda x: x['combined_score'], reverse=True)
        # Normalise scores to sum to 100% across field
        total = sum(p['combined_score'] for p in predictions)
        if total > 0:
            for p in predictions:
                p['score_pct'] = round(p['combined_score'] / total * 100, 1)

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
