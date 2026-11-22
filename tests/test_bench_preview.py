from copy import deepcopy
import unittest

from lab.live_damage import estimate_moves, preview_bench
from tests.test_live_power import pet


class BenchPreviewTests(unittest.TestCase):
    def fixture(self):
        active = pet(petId=1, name='在场', moves=[{'slot': 1, 'skillId': 7040370}])
        reserve = pet(petId=2, name='备战', moves=[{'slot': 4, 'skillId': 7040370},
            {'slot': 1, 'skillId': 7020410}, {'slot': 3, 'skillId': 7100260}, {'slot': 2, 'skillId': 7020690}],
            skillUseHistoryComplete=True, previousRoundUsedStatus=True,
            conditionalPowerCounts={'7100260': 1},
            battleStats={'phyAtk': 320, 'magAtk': 300, 'phyDef': 120, 'magDef': 130},
            battleBuffs=[{'id': 20010010, 'layers': 2}])
        enemy = pet(petId=401, name='敌方场上')
        snapshot = {'runtime': {'mode': 'pvp', 'sessionId': 'bench', 'snapshotToken': 10,
            'myTeam': [active, reserve], 'enemyTeam': [enemy, pet(petId=402)],
            'active': {'my': {'rosterIndex': 0}, 'enemy': {'rosterIndex': 0}}}}
        request = {'sessionId': 'bench', 'snapshotToken': 10, 'actorPetId': 2, 'targetPetId': 401}
        return snapshot, request

    def test_four_real_slots_reuse_own_stats_status_and_shared_damage_without_mutation(self):
        snapshot, request = self.fixture()
        before = deepcopy(snapshot)
        own = snapshot['runtime']['myTeam']
        enemy = snapshot['runtime']['enemyTeam'][0]
        expected = {q['slot']: q for q in estimate_moves(own[1], enemy)}
        result = preview_bench(snapshot, {**request, 'moves': [{'slot': 1, 'skillId': 999}]})
        self.assertEqual([row['slot'] for row in result['moves']], [1, 2, 3, 4])
        self.assertEqual([row['skillId'] for row in result['moves']], [7020410, 7020690, 7100260, 7040370])
        for row in result['moves']:
            self.assertEqual(row['estimate'], expected[row['slot']])
        self.assertTrue(result['moves'][1]['estimate']['nonDamaging'])
        active_quote = estimate_moves(own[0], enemy)[0]
        self.assertGreater(result['moves'][3]['estimate']['normalMin'], active_quote['normalMin'])
        self.assertEqual(snapshot, before)

    def test_unknown_defense_preserves_damage_range_and_missing_slots_stay_unknown(self):
        snapshot, request = self.fixture()
        enemy = snapshot['runtime']['enemyTeam'][0]
        enemy['battleStats'] = {}
        enemy['panelStatRanges'] = {'phyDef': [100, 200], 'magDef': [100, 200]}
        reserve = snapshot['runtime']['myTeam'][1]
        reserve['moves'] = [m for m in reserve['moves'] if m['slot'] == 4]
        rows = preview_bench(snapshot, request)['moves']
        self.assertEqual(len(rows), 4)
        self.assertTrue(all(row['skillId'] is None and '未下发' in row['estimate']['reason'] for row in rows[:3]))
        self.assertLess(rows[3]['estimate']['normalMin'], rows[3]['estimate']['normalMax'])

    def test_rejects_stale_targets_active_or_dead_actors_world_mode_and_slot_conflicts(self):
        edits = [({'snapshotToken': 9}, None, '状态已更新'),
                 ({'actorPetId': 1}, None, '场下备战'),
                 ({'actorPetId': 401}, None, '场下备战'),
                 ({'targetPetId': 402}, None, '在场精灵已变化'),
                 ({}, lambda r: r['myTeam'][1].update(alive=False), '已经倒下'),
                 ({}, lambda r: r['enemyTeam'][0].update(currentHp=0), '已经倒下'),
                 ({}, lambda r: r.update(mode='world'), 'PVP'),
                 ({}, lambda r: r.update(finished=True), 'PVP'),
                 ({}, lambda r: r['active']['enemy'].update(rosterIndex=None), '尚未确认'),
                 ({}, lambda r: r['myTeam'][1]['moves'].append({'slot': 1, 'skillId': 7040370}), '槽位冲突')]
        for changes, edit, message in edits:
            with self.subTest(message=message):
                snapshot, request = self.fixture()
                if edit: edit(snapshot['runtime'])
                with self.assertRaisesRegex(ValueError, message):
                    preview_bench(snapshot, {**request, **changes})

    def test_defense_and_status_are_non_damaging_without_erasing_listening_counter(self):
        source = pet(moves=[{'slot': 1, 'skillId': 7020780}, {'slot': 2, 'skillId': 7020690},
                            {'slot': 3, 'skillId': 7140190}])
        rows = estimate_moves(source, pet())
        self.assertTrue(all(q['nonDamaging'] for q in rows[:2]))
        self.assertTrue(rows[2]['counterPreview'])
        self.assertFalse(rows[2].get('nonDamaging', False))


if __name__ == '__main__':
    unittest.main()
