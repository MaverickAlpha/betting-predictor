import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from analyzer import RacingAnalyzer


def form(win, place=None, starts=40, last_10=None, **extra):
    stats = {
        'career': {'win_rate': win, 'place_rate': win * 3 if place is None else place, 'starts': starts},
        'last_10': {'win_rate': win if last_10 is None else last_10, 'starts': 10},
        'last_12m': {'win_rate': win, 'starts': starts},
    }
    stats.update(extra)
    return stats


def runner(name, odds, stats=None, barrier=4):
    comp = {'name': name, 'odds': odds, 'barrier': barrier}
    if stats is not None:
        comp['form_stats'] = stats
    return comp


class CalculatePredictionsTests(unittest.TestCase):
    def setUp(self):
        self.analyzer = RacingAnalyzer(None)

    def predict(self, comps, **kwargs):
        return {p['name']: p for p in self.analyzer.calculate_predictions(comps, **kwargs)}

    def test_one_start_winner_does_not_outrank_proven_runner(self):
        debut = {'career': {'win_rate': 100.0, 'place_rate': 100.0, 'starts': 1},
                 'last_10': {'win_rate': 100.0, 'starts': 1},
                 'last_12m': {'win_rate': 100.0, 'starts': 1}}
        fillers = [runner('F%d' % i, 12.0, form(8, 25, starts=30)) for i in range(6)]
        preds = self.predict([runner('Debut', 8.0, debut),
                              runner('Proven', 3.0, form(22, 55, starts=60))] + fillers)
        self.assertGreater(preds['Proven']['win_probability'], preds['Debut']['win_probability'])
        # A 1-for-1 record must not be read as a 100% win rate.
        self.assertLess(preds['Debut']['breakdown']['career'], 25.0)

    def test_runner_without_form_is_scored_like_an_equal_runner(self):
        preds = self.predict([
            runner('A', 4.0, form(10)), runner('B', 4.0, form(10)),
            runner('C', 4.0, form(10)), runner('NoForm', 4.0),
        ])
        self.assertTrue(preds['NoForm']['form_imputed'])
        self.assertFalse(preds['A']['form_imputed'])
        for p in preds.values():
            self.assertAlmostEqual(p['win_probability'], 0.25)

    def test_field_with_no_form_uses_the_market(self):
        preds = self.predict([runner('A', 2.0), runner('B', 4.0), runner('C', 4.0)])
        self.assertAlmostEqual(preds['A']['win_probability'], 0.5)
        self.assertAlmostEqual(preds['B']['win_probability'], 0.25)
        for p in preds.values():
            self.assertEqual(p['place_strength'], p['win_probability'])

    def test_distance_uses_the_row_covering_the_race_distance(self):
        rows = {'0 - 1000m': {'starts': 12, 'win_rate': 4.0},
                '1400m+': {'starts': 10, 'win_rate': 45.0}}
        comps = [runner('Stayer', 4.0, form(12, distance=rows)),
                 runner('B', 4.0, form(12)), runner('C', 4.0, form(12)), runner('D', 4.0, form(12))]

        def dist(distance):
            return self.predict(comps, distance=distance)['Stayer']['breakdown']['distance']

        self.assertGreater(dist('1600m'), dist(None))
        self.assertGreater(dist(None), dist(1000))
        # The database stores 0 when the distance is unknown - it must not match '0 - 1000m'.
        self.assertEqual(dist(0), dist(None))

    def test_box_one_bonus_applies_to_greyhounds_only(self):
        comps = [runner('Box1', 5.0, form(10), barrier=1), runner('Box2', 5.0, form(10), barrier=2)]
        for race_type in ('Horse Racing', ''):
            preds = self.predict(comps, race_type=race_type)
            self.assertAlmostEqual(preds['Box1']['win_probability'], preds['Box2']['win_probability'])
        preds = self.predict(comps, race_type='Greyhound')
        self.assertGreater(preds['Box1']['win_probability'], preds['Box2']['win_probability'])

    def test_place_rate_shifts_place_strength_not_win_probability(self):
        preds = self.predict([
            runner('PlaceKing', 8.0, form(5, place=70)),
            runner('WinOnly', 8.0, form(6, place=10)),
        ])
        king, win_only = preds['PlaceKing'], preds['WinOnly']
        self.assertGreater(king['place_strength'], king['win_probability'])
        self.assertLess(win_only['place_strength'], win_only['win_probability'])
        self.assertAlmostEqual(sum(p['place_strength'] for p in preds.values()), 1.0)
        # Place rate alone must not move the win probability.
        same_wins = self.predict([runner('High', 8.0, form(5, place=70)), runner('Low', 8.0, form(5, place=10))])
        self.assertAlmostEqual(same_wins['High']['win_probability'], same_wins['Low']['win_probability'])
        self.assertGreater(same_wins['High']['place_strength'], same_wins['Low']['place_strength'])

    def test_missing_starts_leaves_rate_unshrunk(self):
        preds = self.predict([runner('A', 4.0, {'career': {'win_rate': 30.0}}), runner('B', 4.0)])
        self.assertEqual(preds['A']['breakdown']['career'], 30.0)

    def test_flat_form_gives_zero_momentum_and_a_clean_label(self):
        flat = self.predict([runner('A', 4.0, form(40, last_10=40)), runner('B', 4.0, form(10)),
                             runner('C', 4.0, form(10)), runner('D', 4.0, form(10))])['A']['breakdown']
        self.assertEqual((flat['momentum'], flat['momentum_label']), (0.0, '→ +0%'))
        # A slightly lower last-10 must not render as "-0%".
        dip = self.predict([runner('A', 4.0, form(10, last_10=9.8)), runner('B', 4.0, form(10)),
                            runner('C', 4.0, form(10)), runner('D', 4.0, form(10))])['A']['breakdown']
        self.assertEqual(dip['momentum_label'], '→ +0%')

    def test_momentum_flags_a_hot_runner_but_not_one_lucky_start(self):
        def label(last_10_rate, starts):
            stats = form(15)
            stats['last_10'] = {'win_rate': last_10_rate, 'starts': starts}
            filler = [runner(n, 4.0, form(15)) for n in 'BCD']
            return self.predict([runner('A', 4.0, stats)] + filler)['A']['breakdown']['momentum_label']

        self.assertTrue(label(40.0, 10).startswith('↑'))
        self.assertTrue(label(100.0, 1).startswith('→'))

    def test_missing_odds_are_flagged(self):
        preds = self.predict([runner('A', 2.0), runner('B', None)])
        self.assertTrue(preds['A']['has_odds'])
        self.assertFalse(preds['B']['has_odds'])

    def test_empty_field_returns_nothing(self):
        self.assertEqual(self.analyzer.calculate_predictions([]), [])

    def test_rescraped_runners_count_once_with_their_latest_odds(self):
        # A race saved twice leaves two rows per runner; the second save has A's newer price.
        first = [runner('A', 3.0, barrier=1), runner('B', 4.0, barrier=2), runner('C', 6.0, barrier=3)]
        second = [runner('A', 2.5, barrier=1), runner('B', 4.0, barrier=2), runner('C', 6.0, barrier=3)]
        saved_twice = self.analyzer.calculate_predictions(first + second)
        saved_once = self.analyzer.calculate_predictions(second)
        self.assertEqual([p['name'] for p in saved_twice], [p['name'] for p in saved_once])
        for twice, once in zip(saved_twice, saved_once):
            self.assertAlmostEqual(twice['win_probability'], once['win_probability'])
        self.assertAlmostEqual(sum(p['win_probability'] for p in saved_twice), 1.0)
        self.assertEqual(next(p for p in saved_twice if p['name'] == 'A')['odds'], 2.5)

    def test_same_name_on_different_barriers_is_not_a_repeat(self):
        preds = self.analyzer.calculate_predictions(
            [runner('Unknown', 3.0, barrier=1), runner('Unknown', 4.0, barrier=2)])
        self.assertEqual(len(preds), 2)

    def test_unusable_barriers_do_not_break_the_field(self):
        preds = self.analyzer.calculate_predictions(
            [runner('A', 2.0, barrier=float('inf')), runner('B', 3.0, barrier='x'), runner('C', 4.0, barrier=None)])
        self.assertEqual(len(preds), 3)

    def test_unidentifiable_placeholder_runners_are_never_merged(self):
        preds = self.analyzer.calculate_predictions(
            [runner('Unknown', 3.0, barrier=None), runner('Unknown', 4.0, barrier=None), runner('A', 5.0)])
        self.assertEqual(len(preds), 3)

    def test_malformed_form_data_is_treated_as_no_form(self):
        for bad in ('oops', ['career'], {'career': 'oops'}, {'career': ['x'], 'last_10': 5}):
            preds = self.predict([runner('Bad', 3.0, bad), runner('A', 4.0, form(10)), runner('B', 5.0, form(10))])
            self.assertEqual(len(preds), 3)
            self.assertAlmostEqual(sum(p['win_probability'] for p in preds.values()), 1.0)

    def test_out_of_range_rates_are_limited_to_0_100(self):
        def probabilities(rate):
            preds = self.predict([runner('X', 20.0, form(rate, rate, last_10=rate)),
                                  runner('A', 4.0, form(10)), runner('B', 5.0, form(10))])
            return {name: p['win_probability'] for name, p in preds.items()}

        self.assertEqual(probabilities(250), probabilities(100))
        self.assertEqual(probabilities(-90), probabilities(0))
        self.assertTrue(all(p >= 0 for p in probabilities(-90).values()))


if __name__ == '__main__':
    unittest.main()
