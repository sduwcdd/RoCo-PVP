import unittest
from unittest.mock import patch
from scripts.sync_bwiki_skill_icons import catalog_icons

CARD = '''<div class="nrc-skill-catalog-card" data-skill-catalog-id="skill_000001">
<span class="nrc-skill-catalog-card-icon"><img alt="麦芒" src="https://patchwiki.biligame.com/images/nrc/thumb/a/ab/example.png/96px-Skill_102046.png"></span>
<img alt="草系" src="https://patchwiki.biligame.com/type.png"></div>'''
CATALOG = {'moves': {'7030620': {'wiki_id': 'skill_000001', 'name': {'zh': '麦芒'}}}}


class SkillIconTests(unittest.TestCase):
    def test_wiki_ids_select_the_skill_image_and_reject_inconsistent_sources(self):
        result = catalog_icons(CARD, CATALOG)['7030620']
        self.assertEqual(result['file'], '102046.png')
        self.assertEqual(result['url'], 'https://patchwiki.biligame.com/images/nrc/a/ab/example.png')
        for bad in ('', CARD+CARD, CARD.replace('麦芒','别的技能'), CARD.replace('patchwiki.biligame.com','example.com')):
            with self.subTest(html=bad[:60]), self.assertRaises(ValueError):
                catalog_icons(bad, CATALOG)

    def test_wire_id_uses_the_current_manifest_without_historical_raw_data(self):
        from lab import server
        with patch.object(server, '_SKILL_ICON_ALIAS', {'7030620': '102046.png'}), \
                patch('lab.battle_data._skills', side_effect=AssertionError('旧表不应覆盖新映射')):
            self.assertEqual(server.skill_icon_alias('703062000'), '102046.png')

    def test_every_current_skill_has_a_local_image_and_wire_mapping(self):
        from lab.catalog_store import runtime_catalog
        from lab import server
        catalog = runtime_catalog()[0]
        with patch.object(server, '_SKILL_ICON_ALIAS', None):
            for sid in catalog['moves']:
                alias = server.skill_icon_alias(sid)
                self.assertIsNotNone(alias, sid)
                path = server.WEB_ASSETS / 'skill-icons' / alias
                self.assertTrue(path.is_file(), sid + ': ' + str(alias))
                self.assertEqual(path.read_bytes()[:8], b'\x89PNG\r\n\x1a\n', sid)
                self.assertEqual(server.skill_icon_alias(str(int(sid)*100)), alias, sid)


if __name__ == '__main__':
    unittest.main()
