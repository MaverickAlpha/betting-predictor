import os
import re
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from analyzer import RacingAnalyzer
from multibets import best_combinations, dutch, exacta, quinella, report_lines, trifecta, trifecta_box


class _Fixtures(unittest.TestCase):
    WIN = {'A': 0.5, 'B': 0.3, 'C': 0.2}


class FinishProbabilityTests(_Fixtures):
    def test_known_harville_values(self):
        self.assertAlmostEqual(exacta(self.WIN, 'A', 'B'), 0.3)
        self.assertAlmostEqual(exacta(self.WIN, 'B', 'A'), 0.3 * 0.5 / 0.7)
        self.assertAlmostEqual(trifecta(self.WIN, 'A', 'B', 'C'), 0.3)
        self.assertAlmostEqual(quinella(self.WIN, 'A', 'B'), 0.3 + 0.3 * 0.5 / 0.7)

    def test_all_orders_sum_to_one(self):
        win = {'A': 0.4, 'B': 0.25, 'C': 0.2, 'D': 0.1, 'E': 0.05}
        rest = {'A': 0.3, 'B': 0.2, 'C': 0.2, 'D': 0.2, 'E': 0.1}
        for strengths in (None, rest):
            names = list(win)
            pairs = sum(exacta(win, a, b, strengths) for a in names for b in names if a != b)
            triples = sum(trifecta(win, a, b, c, strengths) for a in names for b in names
                          for c in names if len({a, b, c}) == 3)
            self.assertAlmostEqual(pairs, 1.0)
            self.assertAlmostEqual(triples, 1.0)

    def test_three_runner_field_box_is_certain(self):
        self.assertAlmostEqual(trifecta_box(self.WIN, ['A', 'B', 'C']), 1.0)

    def test_a_runner_cannot_fill_two_places(self):
        self.assertEqual(exacta(self.WIN, 'A', 'A'), 0.0)
        self.assertEqual(trifecta(self.WIN, 'A', 'B', 'A'), 0.0)
        # Listing A twice must not count the same finishing orders twice.
        self.assertAlmostEqual(trifecta_box(self.WIN, ['A', 'B', 'C', 'A']), 1.0)

    def test_place_strength_changes_later_places_only(self):
        rest = {'A': 0.2, 'B': 0.2, 'C': 0.6}
        self.assertGreater(exacta(self.WIN, 'A', 'C', rest), exacta(self.WIN, 'A', 'C'))
        # The winner's chance is untouched: exactas starting with A still add up to A's win probability.
        self.assertAlmostEqual(exacta(self.WIN, 'A', 'B', rest) + exacta(self.WIN, 'A', 'C', rest), 0.5)


class CombinationTests(_Fixtures):
    def preds(self):
        comps = [{'name': n, 'odds': o} for n, o in (('A', 2.5), ('B', 4.0), ('C', 6.0), ('D', 9.0))]
        return RacingAnalyzer(None).calculate_predictions(comps)

    def test_best_combinations_are_sorted_with_fair_odds(self):
        for kind, size in (('quinella', 2), ('exacta', 2), ('trifecta', 3)):
            combos = best_combinations(self.preds(), kind, top=3)
            self.assertEqual(len(combos), 3)
            probs = [c['probability'] for c in combos]
            self.assertEqual(probs, sorted(probs, reverse=True))
            self.assertTrue(all(len(c['runners']) == size for c in combos))
            for combo in combos:
                self.assertAlmostEqual(combo['fair_odds'], 1 / combo['probability'])

    def test_favourites_make_the_best_quinella(self):
        self.assertEqual(set(best_combinations(self.preds(), 'quinella', 1)[0]['runners']), {'A', 'B'})

    def test_field_too_small_returns_nothing(self):
        analyzer = RacingAnalyzer(None)
        two = analyzer.calculate_predictions([{'name': 'A', 'odds': 2.0}, {'name': 'B', 'odds': 3.0}])
        for kind in ('quinella', 'exacta', 'trifecta'):
            self.assertEqual(best_combinations(two, kind), [])
        three = analyzer.calculate_predictions([{'name': n, 'odds': o} for n, o in (('A', 2.0), ('B', 3.0), ('C', 5.0))])
        self.assertEqual(len(best_combinations(three, 'quinella')), 3)
        self.assertEqual(best_combinations(three, 'trifecta'), [])


class ReportTests(unittest.TestCase):
    def report(self, comps):
        return '\n'.join(report_lines(RacingAnalyzer(None).calculate_predictions(comps)))

    def test_lists_every_bet_type_and_a_cover_bet(self):
        text = self.report([{'name': n, 'odds': o} for n, o in (('A', 2.5), ('B', 4.0), ('C', 6.0), ('D', 9.0))])
        for label in ('Quinella', 'Exacta', 'Trifecta', 'Cover the top 3'):
            self.assertIn(label, text)

    def test_cover_bet_needs_real_prices(self):
        # B has no price, so it is scored at the $10 placeholder and lands in the top three.
        text = self.report([{'name': 'A', 'odds': 2.5}, {'name': 'B'},
                            {'name': 'C', 'odds': 50.0}, {'name': 'D', 'odds': 60.0}])
        self.assertIn('Trifecta', text)
        self.assertNotIn('Cover the top', text)

    def test_cover_bet_never_backs_the_whole_field(self):
        text = self.report([{'name': n, 'odds': o} for n, o in (('A', 2.5), ('B', 4.0), ('C', 6.0))])
        self.assertIn('Quinella', text)
        self.assertNotIn('Cover the top', text)

    def test_two_runner_report_is_empty(self):
        self.assertEqual(self.report([{'name': 'A', 'odds': 2.5}, {'name': 'B', 'odds': 3.0}]), '')

    def test_single_runner_has_no_report(self):
        self.assertEqual(self.report([{'name': 'A', 'odds': 2.5}]), '')


class SharedNameTests(unittest.TestCase):
    """Two runners with one name (the scraper's "Unknown" placeholder) are still two runners."""

    def preds(self):
        comps = [{'name': 'Unknown', 'barrier': 1, 'odds': 2.5}, {'name': 'Unknown', 'barrier': 2, 'odds': 4.0},
                 {'name': 'C', 'barrier': 3, 'odds': 6.0}, {'name': 'D', 'barrier': 4, 'odds': 9.0}]
        return RacingAnalyzer(None).calculate_predictions(comps)

    def test_every_finishing_order_is_counted_once(self):
        preds = self.preds()
        self.assertEqual(len(preds), 4)
        for kind, count in (('quinella', 6), ('exacta', 12), ('trifecta', 24)):
            combos = best_combinations(preds, kind, top=100)
            self.assertEqual(len(combos), count)
            self.assertAlmostEqual(sum(c['probability'] for c in combos), 1.0)

    def test_cover_bet_stakes_each_runner_with_the_name(self):
        # The top three by odds are Unknown ($2.50), Unknown ($4.00) and C ($6.00); stakes are proportional to 1/odds.
        text = '\n'.join(report_lines(self.preds()))
        shares = [1 / 2.5, 1 / 4.0, 1 / 6.0]
        expected = [f'{100 * s / sum(shares):.2f}' for s in shares[:2]]
        self.assertEqual(re.findall(r'Unknown \$(\d+\.\d\d)', text), expected)


class DutchTests(unittest.TestCase):
    def test_equal_returns_and_fair_price_has_no_edge(self):
        preds = [{'name': 'A', 'odds': 2.0, 'win_probability': 0.5},
                 {'name': 'B', 'odds': 4.0, 'win_probability': 0.25}]
        result = dutch(preds, total_stake=100.0)
        stake_a, stake_b = result['stakes']
        self.assertAlmostEqual(stake_a + stake_b, 100.0)
        self.assertAlmostEqual(stake_a * 2.0, result['payout'])
        self.assertAlmostEqual(stake_b * 4.0, result['payout'])
        self.assertAlmostEqual(result['expected_return'], 0.0)
        # Equal returns mean the bet only pays for itself when the runners' implied chances (0.5 + 0.25) land.
        self.assertAlmostEqual(result['break_even'], 0.75)
        self.assertAlmostEqual(100.0 / result['payout'], result['break_even'])


if __name__ == '__main__':
    unittest.main()
