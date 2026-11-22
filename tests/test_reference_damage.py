"""Reference predictions are explicit hypotheses, not midpoint interpolation."""
from copy import deepcopy
import unittest

from lab.live_damage import _race_stats, wish_scenarios
from lab.numeric_candidates import captured_stat60
from tests.test_live_power import pet, quote


class ReferenceDamageTests(unittest.TestCase):
    def baseline(self, stat, multiplier):
        return captured_stat60(_race_stats(3001)[0][stat], 0, multiplier, stat)["stat_values"][0]

    def test_outgoing_reference_removes_negative_nature_and_investment(self):
        attacker = pet(side=0)
        defender = pet(side=1, natureUp="patk", natureDown="pdef")
        defender["battleStats"]["phyDef"] = 0
        before = deepcopy(defender)
        result = quote(7040370, attacker=attacker, defender=defender)
        baseline = pet(side=1, battleStatsBasis="natured_base")
        baseline["battleStats"]["phyDef"] = self.baseline("pdef", 1)
        expected = quote(7040370, attacker=attacker, defender=baseline)
        self.assertEqual(result["referenceMin"], expected["normalMin"])
        self.assertEqual(result["referenceMax"], expected["normalMax"])
        self.assertNotEqual(result["referenceMin"], (result["normalMin"] + result["normalMax"]) / 2)
        self.assertEqual(defender, before)

    def test_known_positive_nature_and_stat_buffs_are_preserved(self):
        attacker = pet(side=0)
        defender = pet(side=1, natureUp="pdef", natureDown="spd", battleStatsBasis="natured_base",
                       battleBuffs=[{"id": 20010030, "layers": 2}])
        defender["battleStats"]["phyDef"] = 0
        result = quote(7040370, attacker=attacker, defender=defender)
        baseline = deepcopy(defender)
        baseline["battleStats"]["phyDef"] = self.baseline("pdef", 1.2)
        expected = quote(7040370, attacker=attacker, defender=baseline)
        self.assertEqual((result["referenceMin"], result["referenceMax"]),
                         (expected["normalMin"], expected["normalMax"]))

    def test_incoming_reference_uses_enemy_attack_and_keeps_response_hit_units(self):
        attacker = pet(side=1, natureUp="matk", natureDown="spd", battleStatsBasis="natured_base",
                       battleBuffs=[{"id": 20010020, "layers": 2}])
        attacker["battleStats"]["magAtk"] = 0
        defender = pet(side=0)
        result = quote(7020470, attacker=attacker, defender=defender)
        baseline = deepcopy(attacker)
        baseline["battleStats"]["magAtk"] = self.baseline("matk", 1.2)
        expected = quote(7020470, attacker=baseline, defender=defender)
        self.assertEqual(result["referenceMin"], expected["normalMin"])
        self.assertEqual(result["referencePerHitMin"] * result["hits"], result["referenceMin"])
        self.assertEqual(result["response"]["referenceMin"], expected["response"]["normalMin"])

    def test_block_uses_constrained_enemy_magic_attack_without_an_incompatible_reference(self):
        attacker = pet(side=1, petBaseId=3197, configurationInference={
            "status": "conditional", "panel_ranges": {"magAtk": [182, 184]},
        })
        attacker["battleStats"]["magAtk"] = 0
        defender = pet(side=0)
        defender["battleStats"]["magDef"] = 207

        result = quote(7020520, attacker=attacker, defender=defender)
        self.assertEqual(result["atkRange"], [182, 184])
        self.assertEqual((result["normalMin"], result["normalMax"]), (59, 60))
        self.assertNotIn("referenceMin", result)
        self.assertIn("推断范围冲突", result["referenceUnavailable"])

    def test_outgoing_reference_respects_the_reported_defense_and_known_investment(self):
        attacker = pet(side=0)
        attacker["battleStats"]["phyAtk"] = 0
        baseline = self.baseline("pdef", 1)
        defender = pet(side=1, natureUp="matk", natureDown="spd")
        for panel, points, issue in ((baseline, None, None),
                                     (baseline + 20, 0, None),
                                     (baseline + 20, None, "下发面板"),
                                     (baseline, 5, "已知个体值")):
            with self.subTest(panel=panel, points=points):
                defender["battleStats"]["phyDef"] = panel
                defender["individuals"] = {"pdef": points}
                result = quote(7040370, attacker=attacker, defender=defender)
                self.assertEqual(result["defRange"], [panel, panel])
                if issue:
                    self.assertNotIn("referenceMin", result)
                    self.assertIn(issue, result["referenceUnavailable"])
                else:
                    self.assertEqual((result["referenceMin"], result["referenceMax"]),
                                     (result["normalMin"], result["normalMax"]))

    def test_excluded_incoming_reference_reaches_the_response(self):
        attacker = pet(side=1, individuals={"matk": 6})
        attacker["battleStats"]["magAtk"] = 0
        defender = pet(side=0)
        defender["battleStats"]["magDef"] = 0

        result = quote(7020470, attacker=attacker, defender=defender)
        for branch in (result, result["response"]):
            self.assertLess(branch["normalMin"], branch["normalMax"])
            self.assertNotIn("referenceMin", branch)
            self.assertIn("已知个体值", branch["referenceUnavailable"])

    def test_wish_uses_the_reference_attack_type_and_propagates_joint_constraints(self):
        attacker = pet(side=1, petBaseId=3197, natureUp="spd", natureDown="hp")
        attacker["battleStats"].update(phyAtk=0, magAtk=0)
        defender = pet(side=0)
        defender["battleStats"]["magDef"] = 220
        baseline = deepcopy(attacker)
        attack = captured_stat60(_race_stats(3197)[0]["patk"], 0, 1, "patk")["stat_values"][0]
        baseline["battleStats"].update(phyAtk=attack, magAtk=attack)

        actual = wish_scenarios(attacker, defender)["rows"]
        expected = wish_scenarios(baseline, defender)["rows"]
        for row, fixed in zip(actual, expected, strict=True):
            if not row["types"]:
                continue
            for branch, fixed_branch in ((row, fixed), (row["response"], fixed["response"])):
                self.assertLessEqual(branch["normalMin"], branch["referenceMin"])
                self.assertLessEqual(branch["referenceMin"], branch["referenceMax"])
                self.assertLessEqual(branch["referenceMax"], branch["normalMax"])
                self.assertEqual((branch["referenceMin"], branch["referenceMax"]),
                                 (fixed_branch["normalMin"], fixed_branch["normalMax"]))

        attacker["configurationInference"] = {
            "status": "conditional",
            "talent_value_options": {"patk": [0, 3], "matk": [0, 3]},
            "groups": [{"directions": {"up": "spd", "down": "hp"}, "selection_cases": [
                {"value_options": {"patk": [3], "mdef": [2], "spd": [8]}},
                {"value_options": {"matk": [3], "mdef": [2], "spd": [8]}},
            ]}],
        }
        for row in wish_scenarios(attacker, defender)["rows"]:
            if not row["types"]:
                continue
            for branch in (row, row["response"]):
                self.assertNotIn("referenceMin", branch)
                self.assertIn("配置约束", branch["referenceUnavailable"])


    def test_temporary_abu_level_below_sixty_keeps_the_pvp_star_policy(self):
        from lab.live_stat_model import stat_candidates, star_candidates
        subject = pet(petBaseId=5068, level=54)
        self.assertEqual(star_candidates(subject), [5])
        values = stat_candidates(subject, _race_stats(5068)[0], "patk", 0, None, None, 5)
        self.assertTrue(values)
        standard = stat_candidates({**subject, "level": 60}, _race_stats(5068)[0], "patk", 0, None, None, 5)
        self.assertLess(max(values), min(standard))
        self.assertEqual(star_candidates({**subject, "battleMode": "world"}), [0])
        self.assertEqual(quote(7040370, attacker=subject)["levelDamageCandidate"]["attackerLevel"], 54)

    def test_abu_reference_uses_battle_level_and_guardian_stacks(self):
        from lab.numeric_candidates import captured_abu_panel_values
        attacker = pet(side=1, petBaseId=5068, level=82, effectiveTraitId=280041,
                       natureUp="patk", natureDown="mdef", battleStatsBasis="natured_base",
                       battleBuffs=[{"id": 23000030, "layers": 22}])
        attacker["battleStats"]["phyAtk"] = 0
        defender = pet(side=0)
        before = deepcopy(attacker)
        result = quote(7040370, attacker=attacker, defender=defender)
        baseline = deepcopy(attacker)
        baseline["battleStats"]["phyAtk"] = captured_abu_panel_values(105, 0, 1.2, "patk", 82)[0]
        expected = quote(7040370, attacker=baseline, defender=defender)
        self.assertEqual(result["referenceMin"], expected["normalMin"])
        self.assertEqual(result["referenceMax"], expected["normalMax"])
        self.assertEqual(attacker, before)


if __name__ == "__main__":
    unittest.main()
