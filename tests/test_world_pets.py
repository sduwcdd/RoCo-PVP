import unittest
from copy import deepcopy

from lab.world_pets import WorldPets, _npc_forms
from lab.live_battle import LiveBattleFeed


FIRST = 9007199254740993
SECOND = FIRST + 1
AVATAR = SECOND + 1
ORIGIN = {"x": 0, "y": 0, "z": 0}
DESTINATION = {"x": 15000, "y": 0, "z": 0}


def actor(key=FIRST, *, cfg=10333, height=58, voice=99, born=100, position=None):
    return {"npc": {"base": {"actor_id": key, "born_time": born, "lv": 43,
                             "pt": {"pos": {"x": 100, "y": 200, "z": 0} if position is None else position}},
                    "npc_base": {"npc_cfg_id": cfg, "height": height, "weight": 12345, "voice": voice}}}


def enter_scene():
    return {"ret_info": {"ret_code": 0}, "scene_inst_id": 700,
            "self_info": {"avatar": {"base": {"actor_id": AVATAR, "pt": {"pos": ORIGIN}}}}}


class WorldPetTests(unittest.TestCase):
    def setUp(self):
        self.world = WorldPets()
        self.world.handle("0x0152", enter_scene())

    def spawn(self, *actors):
        return self.world.handle("0x0413", {"acts": [{"acts": [{"actor_enter": {"actors": list(actors)}}]}]})

    def test_same_species_keep_exact_64bit_instances_and_medals(self):
        self.spawn(actor(voice=99), actor(SECOND, height=60, voice=-99))
        data = self.world.snapshot()
        first, second = data["pets"]
        self.assertEqual((first["actorId"], second["actorId"]), (str(FIRST), str(SECOND)))
        self.assertEqual(first["formId"], 3307)
        self.assertEqual(first["name"], "矿晶虫")
        self.assertEqual(first["physical"]["weight"]["text"], "12.35千克")
        self.assertEqual(first["physical"]["voice"]["text"], "+99")
        self.assertEqual(second["physical"]["voice"]["text"], "-99")
        self.assertIn("婉转声", [m["name"] for m in first["physical"]["medals"]])
        self.assertIn("粗嗓门", [m["name"] for m in second["physical"]["medals"]])
        self.assertTrue(all(m["status"] != "confirmed" for p in data["pets"] for m in p["physical"]["medals"]))
        self.assertIsNone(data["selectedActorId"])
        data["pets"].clear()
        self.assertEqual(len(self.world.snapshot()["pets"]), 2)

    def test_detail_requires_explicit_scene_id_and_never_uses_last_request(self):
        self.spawn(actor(), actor(SECOND, voice=0))
        self.world.handle("0x02F1", {"target_pet_npc_id": FIRST})
        self.world.handle("0x02F2", {"target_pet_data": {"base_conf_id": 3307, "voice": -100}})
        self.assertEqual(self.world.snapshot()["pets"][0]["physical"]["voice"]["text"], "+99")
        self.world.handle("0x02F2", {"target_pet_data": {"scene_info": {"npc_id": SECOND},
            "base_conf_id": 3307, "voice": -100, "wear_medal_conf_id": 1025}})
        pets = self.world.snapshot()["pets"]
        self.assertEqual(pets[1]["physical"]["medals"][-1]["status"], "confirmed")
        self.assertEqual(pets[0]["physical"]["voice"]["text"], "+99")
        self.assertEqual(self.world.snapshot()["selectedActorId"], str(FIRST))

    def test_partial_updates_removal_respawn_and_scene_reset(self):
        self.spawn(actor())
        self.world.handle("0x0137", {"npc_id": FIRST})
        partial = {"npc": {"base": {"actor_id": FIRST}, "npc_base": {"weight": 999}}}
        self.spawn(partial)
        self.assertEqual(self.world.snapshot()["pets"][0]["physical"]["voice"]["text"], "+99")
        respawn = actor(born=101)
        del respawn["npc"]["npc_base"]["voice"]
        self.spawn(respawn)
        self.assertIsNone(self.world.snapshot()["selectedActorId"])
        self.assertNotIn("voice", self.world.snapshot()["pets"][0]["physical"])
        self.world.handle("0x014A", {"deleted_other_actor_ids": [FIRST]})
        self.assertEqual(self.world.snapshot()["pets"], [])
        self.spawn(actor())
        self.world.handle("0x0152", {"scene_inst_id": 701})
        self.assertEqual(self.world.snapshot()["pets"], [])

    def test_ambiguous_mapping_never_selects_a_height_range(self):
        cfg = next(k for k, v in _npc_forms().items() if len(v) > 1)
        self.spawn(actor(cfg=cfg, height=1))
        pet = self.world.snapshot()["pets"][0]
        self.assertIsNone(pet["formId"])
        self.assertGreater(len(pet["candidateFormIds"]), 1)
        self.assertFalse(any(m["attribute"] == "height" for m in pet["physical"]["medals"]))

    def test_owned_pets_and_failed_responses_cannot_replace_wild_data(self):
        self.spawn(actor())
        before = self.world.snapshot()
        self.world.handle("0x02F2", {"ret_info": {"ret_code": 1}, "target_pet_data": {
            "scene_info": {"npc_id": FIRST}, "voice": -99}})
        self.assertEqual(self.world.snapshot(), before)
        follower = actor(SECOND)
        follower["npc"]["pet_info"] = {"gid": 123, "pet_base_conf_id": 3307}
        self.spawn(follower)
        self.assertEqual(len(self.world.snapshot()["pets"]), 1)

    def test_movement_and_repeated_enter_do_not_rebuild_publication(self):
        item = actor()
        self.spawn(item)
        before = self.world._snapshot
        self.assertFalse(self.spawn(deepcopy(item)))
        self.assertFalse(self.world.handle("0x0414", {"acts": [{"client_move": {"actor_id": FIRST}}]}))
        self.assertIs(before, self.world._snapshot)

    def test_nearby_radius_includes_3d_boundary_and_excludes_unknown_pet_position(self):
        boundary = {"x": 3000, "y": 0, "z": 4000}
        self.spawn(actor(position=boundary), actor(SECOND, position={**boundary, "z": 4001}),
                   actor(SECOND + 10, position={"x": 100, "y": 200}))
        snapshot = self.world.snapshot()
        self.assertEqual(snapshot["radiusMeters"], 50)
        self.assertTrue(snapshot["positionKnown"])
        self.assertEqual([(p["actorId"], p["distanceMeters"]) for p in snapshot["pets"]], [(str(FIRST), 50)])

    def test_local_movement_can_reveal_cached_pets_and_hide_out_of_range_selection(self):
        self.spawn(actor(), actor(SECOND, position=DESTINATION))
        self.world.handle("0x02F1", {"target_pet_npc_id": FIRST})
        self.world.handle("0x0133", {"to_pos": DESTINATION})
        snapshot = self.world.snapshot()
        self.assertEqual([p["actorId"] for p in snapshot["pets"]], [str(SECOND)])
        self.assertIsNone(snapshot["selectedActorId"])
        self.world.handle("0x0133", {"to_pos": {"x": 30000, "y": 0, "z": 0}})
        before = self.world._snapshot
        self.assertFalse(self.world.handle("0x0133", {"to_pos": {"x": 31000, "y": 0, "z": 0}}))
        self.assertIs(before, self.world._snapshot)

    def test_teleport_request_hides_old_pets_until_destination_response(self):
        for request, response, point in ((0x01D7, 0x01D8, "target_pt"), (0x01D9, 0x01DA, "target_pt"),
                                         (0x184D, 0x184E, "target_pt"), (0x18A4, 0x18A5, "point")):
            with self.subTest(request=request):
                self.world.handle("0x0152", enter_scene())
                self.spawn(actor(), actor(SECOND, position=DESTINATION))
                self.world.handle(request, {})
                self.world.handle("0x0133", {"to_pos": ORIGIN})
                waiting = self.world.snapshot()
                self.assertFalse(waiting["positionKnown"])
                self.assertEqual(waiting["pets"], [])
                self.assertTrue(waiting["notice"])
                self.world.handle(response, {point: {"pos": DESTINATION}})
                self.assertEqual([p["actorId"] for p in self.world.snapshot()["pets"]], [str(SECOND)])

    def test_cross_scene_teleport_discards_cached_pets_at_same_coordinates(self):
        self.spawn(actor())
        self.world.handle("0x1507", {})
        self.world.handle("0x1508", {"ret_info": {"ret_code": 0}})
        self.assertFalse(self.world.snapshot()["positionKnown"])
        self.world.handle("0x015D", {"to_scene_inst_id": 701, "to_pt": {"pos": ORIGIN}})
        self.assertEqual(self.world.snapshot()["pets"], [])
        self.world.handle("0x015C", {"to_scene_inst_id": 701, "to_pt": {"pos": ORIGIN}})
        snapshot = self.world.snapshot()
        self.assertTrue(snapshot["positionKnown"])
        self.assertEqual(snapshot["sceneId"], "701")
        self.assertEqual(snapshot["pets"], [])

    def test_movement_actions_update_self_and_known_npcs_without_following_other_players(self):
        self.spawn(actor(), actor(SECOND, position=DESTINATION))
        move = {"actor_id": AVATAR + 100, "to_pos": DESTINATION}
        self.assertFalse(self.world.handle("0x0414", {"acts": [{"client_move": move}]}))
        self.assertEqual([p["actorId"] for p in self.world.snapshot()["pets"]], [str(FIRST)])
        self.world.handle("0x0414", {"acts": [{"set_npc_pos": {**move, "actor_id": FIRST}}]})
        self.assertEqual(self.world.snapshot()["pets"], [])
        self.world.handle("0x0414", {"acts": [{"client_move": {**move, "actor_id": AVATAR}}]})
        self.assertEqual(len(self.world.snapshot()["pets"]), 2)
        self.world.handle("0x0414", {"acts": [{"same_cell_teleport": {"actor_id": SECOND, "to_pt": {"pos": ORIGIN}}}]})
        self.assertEqual([p["actorId"] for p in self.world.snapshot()["pets"]], [str(FIRST)])
        self.world.handle("0x03F4", {})
        self.world.handle("0x03F5", {"ret_info": {"ret_code": 0}})
        self.world.handle("0x0414", {"acts": [{"same_cell_teleport": {"actor_id": AVATAR, "to_pt": {"pos": ORIGIN}}}]})
        self.assertEqual([p["actorId"] for p in self.world.snapshot()["pets"]], [str(SECOND)])

    def test_missing_position_never_centers_at_origin_or_reuses_pre_teleport_position(self):
        content = enter_scene()
        del content["self_info"]["avatar"]["base"]["pt"]
        self.world.handle("0x0152", content)
        self.spawn(actor())
        self.assertEqual(self.world.snapshot()["pets"], [])
        self.assertFalse(self.world.snapshot()["positionKnown"])
        self.world.handle("0x0133", {"to_pos": ORIGIN})
        self.assertEqual(len(self.world.snapshot()["pets"]), 1)
        self.world.handle("0x01D8", {"ret_info": {"ret_code": 0}})
        self.assertEqual(self.world.snapshot()["pets"], [])
        self.assertFalse(self.world.snapshot()["positionKnown"])

    def test_live_feed_consumes_scene_events_without_publishing_a_battle(self):
        feed = LiveBattleFeed()
        feed._get = lambda path: [{"_relay_event_id": 1, "opencode": "0x0152", "content": enter_scene()},
                                  {"_relay_event_id": 2, "opencode": "0x014B",
                                  "content": {"other_actors": [actor()]}}]
        self.assertIsNone(feed.poll_once())
        self.assertIsNone(feed.snapshot())
        self.assertEqual(feed.battle_events, 0)
        self.assertEqual(feed.world.snapshot()["pets"][0]["actorId"], str(FIRST))


if __name__ == "__main__":
    unittest.main()
