"""Source-backed restrictions apply to specific ranked carried combinations."""
import copy
import unittest

from lab.bwiki import WikiDataError
from lab.catalog_store import runtime_catalog
from lab.server import form_skill_pool
from lab.live_damage import preview_target
from scripts.snapshot_bwiki import ranked_skill_bans


class RankedSkillBansTests(unittest.TestCase):
    def test_normalizer_preserves_specific_pairs_and_checks_both_indexes(self):
        modules = {'Catalog': {'p': {'game_id': 1}}, 'Skills': {'s': {'game_id': 2}},
                   'RankedSkillBans': {'by_pet': {'p': ['s']}, 'by_skill': {'s': ['p']}}}
        self.assertEqual(ranked_skill_bans(modules)['by_form'], {'1': [2]})
        modules['RankedSkillBans']['by_skill'] = {}
        with self.assertRaises(WikiDataError):
            ranked_skill_bans(modules)

    def test_live_catalog_keeps_all_skills_with_exact_ranked_pair_flags(self):
        catalog = runtime_catalog()[0]
        self.assertEqual(sum(map(len, catalog['ranked_skill_bans']['by_form'].values())), 11)
        for form in (3168, 5068):
            self.assertEqual(next(f for f in catalog['forms'] if f['id'] == form)['stats']['spd'], 90)
        for form, forbidden in catalog['ranked_skill_bans']['by_form'].items():
            skills = form_skill_pool(catalog, int(form))['skills']
            self.assertEqual({s['skillId'] for s in skills if s['rankedBanned']}, set(forbidden))
            self.assertTrue(any(not s['rankedBanned'] for s in skills))
        self.assertFalse(any(s['rankedBanned'] for s in form_skill_pool(catalog, 3001)['skills']))

    def test_ranked_preview_blocks_pair_but_nonranked_and_observed_preserve_it(self):
        pet = {'petBaseId': 3033, 'petId': 401, 'level': 60, 'energy': 10,
               'currentHp': 400, 'maxHp': 400, 'effectiveTraitId': 0,
               'battleStats': {'phyAtk': 100, 'magAtk': 200, 'phyDef': 100, 'magDef': 100},
               'moves': [{'slot': 1, 'skillId': 7050220}]}
        target = {**pet, 'petBaseId': 3001, 'petId': 1}
        snapshot = {'runtime': {'sessionId': 'ranked', 'snapshotToken': 1,
                    'myTeam': [target], 'enemyTeam': [pet],
                    'active': {'my': {'rosterIndex': 0}, 'enemy': {'rosterIndex': 0}}}}
        request = {'sessionId': 'ranked', 'snapshotToken': 1, 'side': 'enemy',
                   'actorPetId': 401, 'targetPetId': 1, 'skillId': 7050220,
                   'previewMode': 'skill-pool', 'slot': None, 'rankedOnly': True}
        before = copy.deepcopy(snapshot)
        with self.assertRaisesRegex(ValueError, '排位模式禁止'):
            preview_target(snapshot, request)
        result = preview_target(snapshot, {**request, 'rankedOnly': False})
        self.assertTrue(result['hypothetical'])
        self.assertIn('非排位假设', result['note'])
        observed = preview_target(snapshot, {**request, 'previewMode': None, 'slot': 1})
        self.assertFalse(observed['hypothetical'])
        self.assertEqual(snapshot, before)


if __name__ == '__main__':
    unittest.main()
