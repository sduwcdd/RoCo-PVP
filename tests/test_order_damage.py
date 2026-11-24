from copy import deepcopy
import unittest

from lab.live_damage import estimate_moves
from tests.test_live_power import pet


class OrderDamageTests(unittest.TestCase):
    def screenshot(self):
        attacker = pet(side=0, petBaseId=3798, level=99, effectiveTraitId=200327,
                       battleMode='pvp', currentHp=576, maxHp=576,
                       battleStats={'phyAtk':295,'magAtk':116,'phyDef':181,'magDef':154,'spd':241},
                       moves=[{'slot':3,'skillId':7150060}])
        defender = pet(side=1, petBaseId=3035, level=60, effectiveTraitId=200082, currentHp=355, maxHp=355,
                       battleStats={}, battleStatsRanges={'phyDef':[172,254],'magDef':[205,296]})
        return attacker, defender

    def test_current_screenshot_requires_a_distinct_first_attack_power_branch(self):
        attacker, defender = self.screenshot(); before = deepcopy((attacker, defender))
        result = estimate_moves(attacker, defender)[0]
        ordinary, first = result['conditionScenarios']
        self.assertEqual((ordinary['normalMin'],ordinary['normalMax']), (231,342))
        self.assertEqual((first['normalMin'],first['normalMax']), (347,513))
        self.assertEqual(first['branches'][0]['powerRange'], [112.5,112.5])
        self.assertLessEqual(first['normalMin'],407)
        self.assertGreaterEqual(first['normalMax'],407)
        self.assertEqual((attacker,defender),before)
        for flag, expected in ((False,ordinary),(True,first)):
            quote=estimate_moves({**attacker,'_resolved_first_attack':flag},defender)[0]
            self.assertNotIn('conditionScenarios',quote)
            self.assertEqual(quote['normalMin'],expected['normalMin'])

    def test_conditional_hit_counts_preserve_per_hit_and_total_damage(self):
        for sid, counts in ((7150090,(1,3)),(7140100,(2,3))):
            with self.subTest(skill=sid):
                q=estimate_moves(pet(moves=[{'slot':1,'skillId':sid}]),pet())[0]
                self.assertEqual([b['hits'] for b in q['conditionScenarios']],list(counts))
                self.assertIsNone(q['hits'])
                for branch in q['conditionScenarios']:
                    self.assertEqual(branch['normalMin'],branch['perHitMin']*branch['hits'])
                    self.assertEqual(branch['normalMax'],branch['perHitMax']*branch['hits'])
                self.assertEqual(q['normalMin'],min(b['normalMin'] for b in q['conditionScenarios']))
                self.assertEqual(q['normalMax'],max(b['normalMax'] for b in q['conditionScenarios']))

    def test_journey_applies_this_forecast_bonus_once_without_rewriting_history(self):
        attacker=pet(moves=[{'slot':1,'skillId':7150350}],carriedSkillIds=[7150350,0,0,0],
                     skillUseHistoryComplete=True,observedFirstActions=[2,0])
        before=deepcopy(attacker)
        rows=estimate_moves(attacker,pet())[0]['conditionScenarios']
        self.assertEqual(rows[0]['branches'][0]['powerRange'],[100,100])
        self.assertEqual(rows[1]['branches'][0]['powerRange'],[125,125])
        self.assertEqual(attacker,before)
        unknown={**attacker,'skillUseHistoryComplete':False}
        rows=estimate_moves(unknown,pet())[0]['conditionScenarios']
        self.assertTrue(all(row.get('reason') for row in rows))

    def test_protocol_slot_encoding_changes_keep_last_living_forecasts(self):
        from tests.test_live_battle import enter
        from lab.live_battle import BattleTracker
        tracker=BattleTracker();enter(tracker,998)
        own=tracker._pet_by_id['1']
        for member in tracker._pet_by_id.values():
            member.attr_stats.update(phyAtk=200,magAtk=200,phyDef=100,magDef=100)
        own.skills[0]['skill_id']=7150060
        own.skills[0]['skillId']=7150060
        before=tracker.snapshot()['runtime']['myTeam'][0]['moves'][0]
        self.assertGreater(before['damageNormalMin'],0)
        self.assertEqual(len(before['damageConditionScenarios']),2)
        for move in own.skills:
            move['skill_id']*=100;move['skillId']=move['skill_id']
        tracker._pet_by_id['401'].apply_hp(0,'test knockout')
        after=tracker.snapshot()['runtime']['myTeam'][0]['moves'][0]
        self.assertTrue(after['damageBeforeKnockout'])
        self.assertEqual(after.get('damageNormalMin',after.get('damageNormal')),before.get('damageNormalMin',before.get('damageNormal')))
        self.assertEqual(after['damageConditionScenarios'],before['damageConditionScenarios'])


if __name__=='__main__':unittest.main()
