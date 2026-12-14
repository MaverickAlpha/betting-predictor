import contextlib
import os
import sqlite3
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from database import BettingDatabase


class AddCompetitorTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = os.path.join(tmp.name, 'test.db')
        self.db = BettingDatabase(self.path)
        self.db.add_race('R1', 'Test Park', 'Horse Racing', 1200, '2025-01-01', 1, '12:00')

    def save(self, name='A', barrier=1, odds=3.0, position=None, win=False, place=False,
             jockey='J1', trainer='T1'):
        self.db.add_competitor('R1', name, 'Horse Racing', barrier, odds, position, win, place, jockey, trainer)

    def rows(self):
        with contextlib.closing(sqlite3.connect(self.path)) as conn:
            return conn.execute('SELECT competitor_name, barrier, odds, jockey_name, trainer_name, '
                                'finishing_position, win FROM competitors ORDER BY id').fetchall()

    def test_saving_a_runner_again_refreshes_it_instead_of_duplicating(self):
        self.save(barrier=1, odds=3.0, jockey='J1', trainer='T1')
        self.save(barrier=2, odds=2.5, jockey='J2', trainer='T2')
        self.assertEqual(self.rows(), [('A', 2, 2.5, 'J2', 'T2', None, 0)])

    def test_missing_details_do_not_erase_known_ones(self):
        self.save(odds=3.0, jockey='J1', trainer='T1')
        self.save(odds=None, jockey='Unknown', trainer='Unknown')
        self.assertEqual(self.rows(), [('A', 1, 3.0, 'J1', 'T1', None, 0)])

    def test_recorded_result_survives_a_rescrape(self):
        self.save(position=1, win=True, place=True)
        self.save(odds=2.0)
        self.assertEqual(self.rows()[0][5:], (1, 1))

    def test_different_runners_are_kept_separate(self):
        self.save('A')
        self.save('B', barrier=2)
        self.assertEqual([r[0] for r in self.rows()], ['A', 'B'])

    def test_placeholder_runners_are_all_saved(self):
        for odds in (2.5, 4.0, 6.0):
            self.save('Unknown', barrier=None, odds=odds)
        self.assertEqual([r[2] for r in self.rows()], [2.5, 4.0, 6.0])

    def test_unknown_runner_with_a_barrier_is_still_refreshed(self):
        self.save('Unknown', barrier=3, odds=4.0)
        self.save('Unknown', barrier=3, odds=3.0)
        self.assertEqual([(r[1], r[2]) for r in self.rows()], [(3, 3.0)])


if __name__ == '__main__':
    unittest.main()
