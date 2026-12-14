import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from analyzer import RacingAnalyzer
from database import BettingDatabase
from export_json import build_export
from multibets import best_combinations


class ExportTests(unittest.TestCase):
    def export(self, runners, race_type='Horse Racing', distance=1200, rescrape=None):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, 'test.db')
            db = BettingDatabase(path)
            db.add_race('R1', 'Test Park', race_type, distance, '2025-01-01', 1, '12:00')
            for scrape in (runners, rescrape or []):
                for barrier, (name, odds) in enumerate(scrape, 1):
                    db.add_competitor('R1', name, race_type, barrier, odds, None, False, False, 'J', 'T')
            return build_export(path)['races']

    def test_race_carries_json_safe_multis(self):
        runners = [('A', 2.0), ('B', 4.0), ('C', 6.0), ('D', 8.0)]
        races = self.export(runners)
        json.dumps(races)
        model = RacingAnalyzer(None).calculate_predictions(
            [{'name': n, 'barrier': i, 'odds': o} for i, (n, o) in enumerate(runners, 1)],
            distance=1200, race_type='Horse Racing')
        for kind, combos in races[0]['multis'].items():
            expected = best_combinations(model, kind, top=3)
            self.assertEqual(len(combos), 3)
            self.assertEqual([c['runners'] for c in combos], [e['runners'] for e in expected])
            # The export shows percentages (1 dp) and fair prices (2 dp).
            self.assertEqual([c['probability'] for c in combos], [round(e['probability'] * 100, 1) for e in expected])
            self.assertEqual([c['fair_odds'] for c in combos], [round(e['fair_odds'], 2) for e in expected])

    def test_race_saved_twice_exports_each_runner_once_at_the_latest_odds(self):
        race = self.export([('A', 3.0), ('B', 4.0), ('C', 6.0), ('D', 8.0)],
                           rescrape=[('A', 2.5), ('B', 4.0), ('C', 6.0), ('D', 8.0)])[0]
        self.assertEqual(race['field_size'], 4)
        self.assertEqual(race['top'][0]['odds'], 2.5)

    def test_two_runner_race_has_no_multis(self):
        multis = self.export([('A', 2.0), ('B', 3.0)])[0]['multis']
        self.assertEqual(multis, {'quinella': [], 'exacta': [], 'trifecta': []})

    def test_three_runner_race_has_no_trifecta(self):
        multis = self.export([('A', 2.0), ('B', 3.0), ('C', 5.0)])[0]['multis']
        self.assertEqual(multis['trifecta'], [])
        self.assertEqual(len(multis['quinella']), 3)


if __name__ == '__main__':
    unittest.main()
