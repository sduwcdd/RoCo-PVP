"""Check the live view, including attacks whose unmodified numbers look plausible."""
from copy import deepcopy
import unittest

from lab import live_damage, live_inference, trait_runtime
from lab.live_battle import BattleTracker
from tests.test_live_battle import enter, cast
from tests.test_live_power import pet, quote, nominal


def preview(sid, *, other=None, slot=1, **changes):
    rules = live_damage._rules()[1]
    slots = [mid for mid in (7020370, 7020380, 7020390, 7020410, 7020480) if mid != sid][:4]
    slots[slot - 1] = sid
    context = dict(turn=2, chorusCount=1, weather=None, faintedCounts={'self': 0, 'opponent': 0},
                   rosters={side: [dict(member_id=str(i + base), hp=300, types=['草系'], cute_layers=0)
                                   for i in range(6)] for side, base in [('self', 1), ('opponent', 401)]})
    source = pet(side=0, petId=1, battleMode='pvp', energy=6, currentHp=300, battleStatsBasis='natured_base',
                 entryActionCount=1, entryHistoryComplete=True, entryCount=1, departureCount=0,
                 observedEntryCount=1, enteredTurn=1, observedFirstActions=[0, 0], observedAttackRounds=[],
                 skillUseHistoryComplete=True, historyStartRound=1, skillUseCounts={}, skillTypeUseCounts={},
                 statusRounds=[], responseRounds=[], responseHistoryComplete=True, responseSuccessCount=0,
                 waterWaveRounds=0, resistedAttacks=0, directDefeats=0, skillDefeats={}, fireUsesSinceWarm=0,
                 gearMoveCount=0, neighborGrantCounts={}, conditionalPowerCounts={}, carriedSkillIds=slots,
                 carriedSkillCosts=[rules.skill(mid)['energy'] for mid in slots],
                 physical={'weight': {'raw': 10000}}, liveContext=context)
    target = deepcopy(source)
    target.update(side=1, petId=401, carriedSkillIds=None, carriedSkillCosts=None)
    target.update(other or {})
    source.update(changes)
    return quote(sid, source, target, slot=slot, observedOnly=source['side'] == 1)


class SkillCoverageTests(unittest.TestCase):
    def test_active_catalog_live_path(self):
        # Exercise every current row. A new attack must return damage or have a reviewed blocker.
        moves = live_damage._rules()[0]['moves']
        pending = {7020990: '体重', 7021000: '体重', 7100140: '蓄力', 7120310: '中毒'}
        with trait_runtime.query_scope():
            for key, row in moves.items():
                sid = int(key)
                with self.subTest(skill=sid, name=row['name']['zh']):
                    other = {'carriedSkillCosts': [1, 2, 3, 4]} if sid == 7090360 else None
                    result = preview(sid, slot=2 if sid in (7070030, 7070200) else 1, other=other)
                    if row['kind'] in ('status', 'defense'):
                        self.assertTrue(result.get('nonDamaging') or result.get('counterPreview'), result.get('reason'))
                    elif sid in pending:
                        self.assertIn(pending[sid], result.get('reason', ''))
                    else:
                        self.assertNotIn('reason', result)
                        self.assertGreaterEqual(result['normalMax'], result['normalMin'])
                        self.assertGreaterEqual(result['normalMin'], 0)

    def test_response_damage_and_target(self):
        for sid, normal, counter in ((7020460, 2, 4), (7020470, 1, 3), (7140070, 2, 6)):
            q = preview(sid)
            self.assertEqual((q['hits'], q['response']['hits']), (normal, counter))
            self.assertEqual(q['response']['normal'], q['response']['perHit'] * counter)
        self.assertEqual(preview(7100130)['response']['normal'], nominal(7100130, 340))
        door = preview(7140180)
        self.assertTrue(door['nonDamaging'])
        self.assertEqual(door['response']['normal'], nominal(7140181, 90))
        curse = preview(7180140, currentHp=1, other={'battleStats': {'phyDef': 200}})
        self.assertEqual(curse['damageLabel'], '自伤')
        self.assertFalse(curse['oneShot'])
        self.assertEqual(curse['normal'], nominal(7180140, 60))
        self.assertLess(curse['response']['normal'], nominal(7180140, 180))

    def test_health_threshold_stacks_and_hit_modifiers(self):
        for hp, hits in ((199, 5), (200, 3), (201, 3)):
            self.assertEqual(preview(7180110, currentHp=hp)['hits'], hits)
        self.assertIn('reason', preview(7180110, currentHp=None, hpPercent=50))
        for sid, buff in ((7120280, 20070010), (7190260, 20940011)):
            target = {'battleBuffs': [{'id': buff, 'layers': 2}]}
            self.assertEqual(preview(sid, other=target)['hits'], 3)
            self.assertEqual(preview(sid)['hits'], 1)
        buffs = [{'id': 20450050, 'layers': 2}, {'id': 20450030, 'layers': 1}]
        self.assertEqual(preview(7020460, battleBuffs=buffs)['hits'], 8)
        self.assertEqual(preview(7020360, battleBuffs=buffs)['hits'], 1)
        self.assertEqual(preview(7020460, battleBuffs=[{'id': 20450090, 'layers': 6}])['hits'], 1)
        self.assertEqual(preview(7130160, liveContext={'chorusCount': 3})['hits'], 3)
        self.assertIn('reason', preview(7130160, side=1))

    def test_history_and_missing_evidence(self):
        for sid, changes, hits in (
            (7020510, {'skillUseCounts': {'7020510': 2}}, 3),
            (7030450, {'skillUseCounts': {'7030450': 2}}, 6),
            (7140270, {'responseSuccessCount': 2}, 6),
            (7180340, {'skillDefeats': {'7180340': 2}}, 6),
        ):
            with self.subTest(sid=sid):
                self.assertEqual(preview(sid, **changes)['hits'], hits)
                self.assertIn('reason', preview(sid, skillUseHistoryComplete=False, **changes))
        for sid, changes, power in (
            (7040210, {'directDefeats': 2}, 255), (7040620, {'skillDefeats': {'7040620': 2}}, 300),
            (7040250, {'skillTypeUseCounts': {'7040370': {'火系': 2}, '7040250': {'火系': 1}}}, 60),
            (7040690, {'fireUsesSinceWarm': 2}, 185), (7050300, {'waterWaveRounds': 2}, 130),
            (7070280, {'resistedAttacks': 2}, 125), (7020430, {'statusRounds': [1]}, 120),
            (7020580, {'responseRounds': [1]}, 260),
        ):
            with self.subTest(sid=sid):
                self.assertEqual(preview(sid, **changes)['normal'], nominal(sid, power))
                self.assertIn('reason', preview(sid, skillUseHistoryComplete=False, **changes))

    def test_selected_cost_and_measured_weight(self):
        for sid, cost, power in ((7020440, 6, 215), (7021150, 2, 105), (7050390, 5, 100), (7050480, 2, 20)):
            q = preview(sid, slot=2, carriedSkillCosts=[1, cost, 1, 1])
            self.assertEqual(q['perHit'], nominal(sid, power))
        self.assertIn('reason', preview(7050390, side=1))
        self.assertIn('reason', preview(7090360))
        self.assertEqual(preview(7170120, other={'energy': 0})['normal'], nominal(7170120, 180))
        self.assertEqual(preview(7060130)['normal'], nominal(7060130, 60))
        self.assertIn('reason', preview(7060130, side=1))
        weight = lambda raw: preview(7160150, other={'physical': {'weight': {'raw': raw}}})
        self.assertEqual(weight(41000)['normal'], nominal(7160150, 80))
        self.assertLess(weight(40000)['normalMin'], weight(40000)['normalMax'])
        self.assertIn('reason', preview(7160150, physical={}))

    def test_conditions_are_separate_from_current_state(self):
        for sid, weak, strong in ((7021010, 80, 180), (7140360, 80, 160), (7130350, 75, 165),
                                  (7110470, 65, 95), (7160440, 110, 140)):
            with self.subTest(sid=sid):
                branches = preview(sid)['conditionScenarios']
                self.assertEqual([b['normal'] for b in branches], [nominal(sid, p) for p in (weak, strong)])
        for sid, hits in ((7021140, [3, 6]), (7170230, [3, 6]), (7170380, [3, 4])):
            self.assertEqual([b['hits'] for b in preview(sid)['conditionScenarios']], hits)
        self.assertEqual(preview(7100390)['hits'], 5)
        self.assertEqual(preview(7100390)['damageLabel'], '蓄力后')
        self.assertEqual(preview(7110210, entryActionCount=0)['normal'], nominal(7110210, 55) * 2)
        self.assertEqual(preview(7020980, entryActionCount=0)['normal'], nominal(7020980, 90))
        self.assertIn('reason', preview(7110240, entryActionCount=0))
        self.assertEqual(preview(7110350, entryActionCount=0)['hits'], 1)
        self.assertIn('两次', preview(7110350, entryActionCount=0)['damageLabel'])
        self.assertIn('3次', preview(7110380, departureCount=2)['damageLabel'])
        for sid in (7021230, 7150360):
            self.assertIn('reason', preview(sid, skillUseCounts={str(sid): 1}))

    def test_observed_choice_growth_and_devotion_are_scoped(self):
        buffs = [{'id': 20640010, 'layers': 2}, {'id': 20640020, 'layers': 1}]
        for sid, base in ((7130100, 40), (7130130, 20)):
            q = preview(sid, battleBuffs=buffs)
            self.assertEqual((q['perHit'], q['hits']), (nominal(sid, base + 40), 2))
        self.assertEqual(preview(7020360, battleBuffs=buffs)['normal'], preview(7020360)['normal'])
        flight = preview(7150360, skillUseCounts={'7150360': 3},
                         battleBuffs=[{'id': 20641690, 'layers': 2}, {'id': 20641700, 'layers': 1}])
        self.assertEqual((flight['perHit'], flight['hits']), (nominal(7150360, 40), 3))
        friend = preview(7021230, skillUseCounts={'7021230': 1}, battleBuffs=[{'id': 20641710, 'layers': 1}])
        self.assertEqual(friend['normalMin'], nominal(7021230, 90))
        self.assertEqual(friend['choices'][1]['response']['normal'], nominal(7021230, 180))
        for sid in (7080320, 7150250):
            q = preview(sid, battleBuffs=[{'id': 20640130, 'layers': 1}])
            self.assertGreater(q['normalMax'], preview(sid)['normalMax'])

    def test_packet_history_counts_casts_not_segments_or_duplicate_deaths(self):
        t = BattleTracker()
        enter(t, 1, 3001)
        p, opponent = t.teams[0][0], t.teams[1][0]
        opponent.apply_hp(100)
        cast(t, 1, 704037000)
        self.assertEqual(p.fire_uses_since_warm, 1)
        cast(t, 1, 704069000)
        self.assertEqual(p.fire_uses_since_warm, 0)
        for source, hp in ((705030000, 80), (718034000, 0)):
            cast(t, 1, source)
            item = {'type': 4, 'damage_info': {'caster_id': 1, 'target_id': 401, 'source_id': source},
                    'sync_data': {'pet_sync_info': [{'pet_id': 401, 'damage_result': 20, 'hp_result': hp}]}}
            t._apply_perform_item(item)
            t._apply_perform_item(item)
        t._set_round(3)
        self.assertEqual(opponent.resisted_attacks, 1)
        self.assertEqual(p.skill_defeats, {'7180340': 1})
        self.assertEqual(p.water_wave_rounds, 2)
        _, event = live_inference.damage_observation(p, opponent, 702101000, 100, False, 3)
        self.assertIn('换宠', event['blocker'])
        enter(t, 2, 3001)
        self.assertEqual(t.teams[0][0].skill_defeats, {})
        self.assertEqual(t.teams[0][0].water_wave_rounds, 0)
