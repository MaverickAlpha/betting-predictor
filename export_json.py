"""Export race predictions from the local database to docs/predictions.json.

Reads only the SQLite database and the analyzer, so it needs no GUI or scrapers.
Usage: python3 export_json.py [--db betting_data.db] [--out docs/predictions.json]
"""
import argparse
import json
import os
import sqlite3
from datetime import datetime, timezone

import multibets
from analyzer import RacingAnalyzer
from database import BettingDatabase

TOP_N = 3


def load_races(db_path):
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    races = [dict(r) for r in conn.execute(
        'SELECT race_id, track, race_type, distance, date, race_time, race_number '
        'FROM races ORDER BY date, race_time, race_id')]
    for race in races:
        rows = conn.execute(
            'SELECT competitor_name, barrier, odds, jockey_name, trainer_name '
            'FROM competitors WHERE race_id = ? AND COALESCE(is_scratched, 0) = 0 ORDER BY id',
            (race['race_id'],))
        race['runners'] = [{'name': r['competitor_name'], 'barrier': r['barrier'],
                            'odds': r['odds'], 'jockey': r['jockey_name'],
                            'trainer': r['trainer_name']} for r in rows]
    conn.close()
    return races


def build_export(db_path):
    analyzer = RacingAnalyzer(BettingDatabase(db_path))
    out = []
    for race in load_races(db_path):
        if not race['runners']:
            continue
        preds = analyzer.calculate_predictions(
            race['runners'], distance=race['distance'], race_type=race['race_type'])
        by_name = {r['name']: r for r in race['runners']}
        out.append({
            'id': race['race_id'],
            'track': race['track'],
            'type': race['race_type'],
            'distance': race['distance'],
            'date': race['date'],
            'time': race['race_time'],
            'top': [{
                'rank': i + 1,
                'name': p['name'],
                'barrier': p['barrier'],
                'odds': by_name[p['name']].get('odds') or None,
                'confidence': p['score_pct'],
                'source': 'form' if p['form'] else 'odds',
                'jockey': by_name[p['name']].get('jockey'),
                'trainer': by_name[p['name']].get('trainer'),
                'momentum': p['breakdown']['momentum_label'],
            } for i, p in enumerate(preds[:TOP_N])],
            'field_size': len(preds),
            'multis': {kind: [{'runners': c['runners'],
                               'probability': round(c['probability'] * 100, 1),
                               'fair_odds': round(c['fair_odds'], 2) if c['fair_odds'] else None}
                              for c in combos]
                       for kind, combos in multibets.summary(preds, TOP_N).items()},
        })
    return {'generated_at': datetime.now(timezone.utc).isoformat(timespec='seconds'),
            'races': out}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--db', default='betting_data.db')
    parser.add_argument('--out', default=os.path.join('docs', 'predictions.json'))
    args = parser.parse_args()

    data = build_export(args.db)
    os.makedirs(os.path.dirname(args.out) or '.', exist_ok=True)
    with open(args.out, 'w') as f:
        json.dump(data, f, indent=2)
    print(f"Wrote {len(data['races'])} races to {args.out}")


if __name__ == '__main__':
    main()
