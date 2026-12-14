import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from database import BettingDatabase
from export_json import build_export


class ExportTests(unittest.TestCase):
    def export(self, runners, race_type='Horse Racing', distance=1200):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, 'test.db')
            db = BettingDatabase(path)
            db.add_race('R1', 'Test Park', race_type, distance, '2025-01-01', 1, '12:00')
            for barrier, (name, odds) in enumerate(runners, 1):
                db.add_competitor('R1', name, race_type, barrier, odds, None, False, False, 'J', 'T')
            return build_export(path)['races']

    def test_race_carries_json_safe_multis(self):
        races = self.export([('A', 2.0), ('B', 4.0), ('C', 6.0), ('D', 8.0)])
        json.dumps(races)
        multis = races[0]['multis']
        self.assertEqual([len(multis[k][0]['runners']) for k in ('quinella', 'exacta', 'trifecta')], [2, 2, 3])
        for combos in multis.values():
            self.assertEqual(len(combos), 3)
            self.assertTrue(all(0 < c['probability'] <= 100 and c['fair_odds'] > 1 for c in combos))

    def test_two_runner_race_has_no_multis(self):
        multis = self.export([('A', 2.0), ('B', 3.0)])[0]['multis']
        self.assertEqual(multis, {'quinella': [], 'exacta': [], 'trifecta': []})

    def test_three_runner_race_has_no_trifecta(self):
        multis = self.export([('A', 2.0), ('B', 3.0), ('C', 5.0)])[0]['multis']
        self.assertEqual(multis['trifecta'], [])
        self.assertEqual(len(multis['quinella']), 3)


if __name__ == '__main__':
    unittest.main()
