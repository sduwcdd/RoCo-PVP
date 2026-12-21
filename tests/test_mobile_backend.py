"""Ordered stream boundary and shared HUD contract checks; no fabricated capture."""
import sys
import threading
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from collections import deque
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "vendor/rkpp"))
from mobile.python.roco_mobile import OrderedMirror, ProtocolProbe, _Backend
from mobile.python import roco_mobile
from rkpp_network import DirectionState
from lab import release_paths
from lab.world_pets import WorldPets


def frame(cmd, extra=b"", body=b"", seq=1):
    return (b"\x33\x66" + b"\0" * 4 + cmd.to_bytes(2, "big") + b"\0"
            + seq.to_bytes(4, "big") + (21 + len(extra)).to_bytes(4, "big")
            + len(body).to_bytes(4, "big") + extra + body)


class MobileStreamTests(unittest.TestCase):
    def test_decode_diagnostics_keep_structure_without_secrets(self):
        backend = object.__new__(_Backend)
        backend.decode_issues = deque(maxlen=12)
        packet = SimpleNamespace(direction="c2s", cmd=0x4013, seq=7,
                                 body=b"private encrypted content", header_extra=b"secret")
        for _ in range(15):
            backend.record_decode_issue({"decrypt_status": "parse_error:PRIVATE PAYLOAD",
                                         "decrypted_body_hex": b"PRIVATE PAYLOAD".hex()}, packet)
        self.assertEqual(len(backend.decode_issues), 12)
        issue = backend.decode_issues[-1]
        self.assertEqual(issue["category"], "parse_error")
        self.assertEqual(issue["body_bytes"], len(packet.body))
        self.assertEqual(issue["cipher_remainder"], len(packet.body) % 16)
        self.assertFalse(issue["trailer_valid"])
        self.assertNotIn("PRIVATE", str(issue))
        self.assertNotIn("secret", str(issue))

    def test_decode_diagnostics_include_opaque_header_word(self):
        backend = object.__new__(_Backend)
        backend.decode_issues = deque(maxlen=12)
        plain = bytearray(48)
        plain[20:24] = (0x700101).to_bytes(4, "big")
        plain[24:26] = b"\x01\x01"
        packet = SimpleNamespace(direction="c2s", cmd=0x4013, seq=4, body=b"", header_extra=b"")
        backend.record_decode_issue({"decrypt_status": "ok_unparsed", "decrypted_body_hex": plain.hex()}, packet)
        issue = backend.decode_issues[-1]
        self.assertEqual(issue["candidate_raw_c2s_opcode"], "0x00700101")
        self.assertEqual(issue["candidate_c2s_prefix"], "0x0070")
        self.assertEqual(issue["candidate_c2s_opcode"], "0x0101")
        self.assertNotIn("decrypted_body_hex", issue)

    def test_protocol_probe_replays_fragmented_header_and_both_directions(self):
        seen = []
        probe = ProtocolProbe(lambda direction, data: seen.append((direction, data)))
        request = frame(0x1001)
        acknowledgement = frame(0x1002, b"\0\0" + b"1234567890abcdef")
        probe.feed("c2s", request[:1])
        probe.feed("s2c", acknowledgement[:12])
        self.assertEqual(probe.protocol, "pending")
        probe.feed("s2c", acknowledgement[12:])
        probe.feed("c2s", request[1:])
        self.assertEqual(probe.protocol, "tgcp")
        self.assertEqual(seen, [("c2s", request[:1]), ("s2c", acknowledgement[:12]),
                               ("s2c", acknowledgement[12:]), ("c2s", request[1:])])
        self.assertFalse(probe.pending)

    def test_non_game_transports_are_bounded_and_never_reach_decoder(self):
        for first, kind in [(b"\x16\x03\x03", "tls"), (b"GET / HTTP/1.1\r\n", "http"),
                            (b"x" * 65536, "other")]:
            with self.subTest(kind=kind):
                probe = ProtocolProbe(lambda *_: self.fail("Not a game protocol"))
                for byte in first[:2]:
                    probe.feed("c2s", bytes([byte]))
                probe.feed("c2s", first[2:])
                probe.feed("s2c", b"x" * 65536)
                self.assertEqual(probe.protocol, kind)
                self.assertFalse(probe.prefix)
                self.assertFalse(probe.pending)

    def test_diagnostics_counters_remain_after_a_flow_closes(self):
        class Flow:
            def __init__(self, *_):
                self.analyzer = SimpleNamespace(key_hits=0, parsed_business_records=0)
                self.probe = SimpleNamespace(protocol="pending")
            def feed(self, *_):
                self.probe.protocol = "tgcp"
                self.analyzer.key_hits += 1
                self.analyzer.parsed_business_records += 2
        mirror = OrderedMirror(Flow, lambda: None, lambda *_: None)
        mirror.thread.start()
        try:
            mirror.submit("game", "192.0.2.1", 17000, "s2c", b"fixture")
            mirror.close_flow("game")
            mirror.pending.join()
            self.assertEqual(mirror.queued_bytes, 0)
            self.assertFalse(mirror.flows)
            self.assertEqual(mirror.totals["key_hits"], 1)
            self.assertEqual(mirror.totals["parsed_business_records"], 2)
            self.assertEqual(mirror.protocol_counts["tgcp"], 1)
        finally:
            mirror.stop()

    def test_last_queued_event_is_published_before_flow_close(self):
        pending, published = [], []
        class Flow:
            def __init__(self, *_):
                pass
            def feed(self, direction, data):
                pending.append(data)
        def publish():
            published.extend(pending)
            pending.clear()
        mirror = OrderedMirror(Flow, publish, lambda *_: pending.clear())
        mirror.submit('game', '192.0.2.1', 17000, 's2c', b'entry')
        mirror.submit('game', '192.0.2.1', 17000, 's2c', b'finish')
        mirror.close_flow('game')
        mirror.thread.start()
        try:
            mirror.pending.join()
            self.assertEqual(published, [b'entry', b'finish'])
        finally:
            mirror.stop()

    def test_real_frame_chunking_and_closed_flow_key_lifetime(self):
        observed = []
        class Flow:
            def __init__(self, flow_id, address, port):
                self.flow_id = flow_id
                self.states = {d: DirectionState(d) for d in ("c2s", "s2c")}
                self.seq = {"c2s": 1, "s2c": 1}
            def feed(self, direction, chunk):
                for parsed in self.states[direction].feed(self.seq[direction], chunk):
                    observed.append((self.flow_id, parsed.cmd, parsed.header_extra, parsed.body))
                self.seq[direction] += len(chunk)
        mirror = OrderedMirror(Flow, lambda: None, lambda *args: None)
        mirror.thread.start()
        try:
            one = frame(0x1002, b"\0\0" + b"1234567890abcdef")
            two = frame(0x4013, body=b"x" * 16)
            for index in range(len(one)):
                self.assertTrue(mirror.submit("one", "192.0.2.1", 17000, "s2c", one[index:index + 1]))
            self.assertTrue(mirror.submit("two", "192.0.2.1", 17000, "s2c", two[:11]))
            self.assertTrue(mirror.submit("one", "192.0.2.1", 17000, "c2s", two))
            self.assertTrue(mirror.close_flow("two"))
            self.assertTrue(mirror.submit("two", "192.0.2.1", 17000, "s2c", two))
            mirror.pending.join()
            self.assertEqual(observed, [("one", 0x1002, b"\0\0" + b"1234567890abcdef", b""),
                ("one", 0x4013, b"", b"x" * 16), ("two", 0x4013, b"", b"x" * 16)])
        finally:
            mirror.stop()

    def test_full_queue_is_explicit_and_capture_fails_closed(self):
        mirror = OrderedMirror(None, None, lambda: None, capacity=1)
        self.assertTrue(mirror.submit("one", "192.0.2.1", 17000, "c2s", b"first"))
        self.assertFalse(mirror.submit("one", "192.0.2.1", 17000, "c2s", b"second"))
        self.assertFalse(mirror.accepting)
        self.assertIn("queue full", mirror.error)
        self.assertFalse(mirror.close_flow("one"))

    def test_byte_budget_and_small_fragment_bursts_are_both_bounded(self):
        mirror = OrderedMirror(None, None, lambda: None, byte_capacity=4)
        self.assertTrue(mirror.submit("one", "192.0.2.1", 17000, "c2s", b"abc"))
        self.assertEqual(mirror.queued_bytes, 3)
        self.assertFalse(mirror.submit("one", "192.0.2.1", 17000, "c2s", b"de"))
        self.assertIn("byte budget", mirror.error)
        self.assertEqual(mirror.queued_bytes, 3)
        burst = OrderedMirror(None, None, lambda: None)
        for _ in range(460):
            self.assertTrue(burst.submit("one", "192.0.2.1", 17000, "c2s", b"x"))
        self.assertEqual(burst.queued_bytes, 460)

    def test_mobile_payload_policy_keeps_battle_and_unknown_messages(self):
        self.assertTrue(roco_mobile.should_decode_mobile_payload(0x1316))
        from lab.world_pets import SCENE_CODES
        for opcode in SCENE_CODES:
            self.assertTrue(roco_mobile.should_decode_mobile_payload(opcode))
        self.assertFalse(roco_mobile.should_decode_mobile_payload(0x0103))
        with patch("rkpp_analysis.lookup_opcode", return_value={}):
            self.assertTrue(roco_mobile.should_decode_mobile_payload(0xFFFF))

    def test_signed_java_bytes_keep_the_original_octets(self):
        mirror = OrderedMirror(None, None, lambda: None)
        self.assertTrue(mirror.submit("one", "2001:db8::1", 17000, "c2s", [-128, -1, 0, 127]))
        self.assertEqual(mirror.pending.get_nowait()[-1], b"\x80\xff\0\x7f")

    def test_unrelated_socket_close_preserves_battle_and_active_close_clears_it(self):
        backend = object.__new__(_Backend)
        resets = []
        backend.battle_flow = "game"
        backend.scene_flow = None
        backend.feed = SimpleNamespace(tracker=SimpleNamespace(reset=lambda: resets.append(True)),
                                       rows=[{"fixture": True}], _published_snapshot={"fixture": True},
                                       world=WorldPets())
        backend.server_module = SimpleNamespace(HUD_LOCK=threading.Lock(), HUD_SNAPSHOT={"payload": {"fixture": True}})
        backend.clear("auth-http")
        self.assertEqual(backend.feed._published_snapshot, {"fixture": True})
        self.assertFalse(resets)
        backend.clear("game")
        self.assertEqual(resets, [True])
        self.assertIsNone(backend.feed._published_snapshot)
        self.assertIsNone(backend.server_module.HUD_SNAPSHOT["payload"])

    def test_pvp_bad_settlement_waits_for_entry_and_late_socket_cannot_erase_next_battle(self):
        import json
        import os
        from lab import server
        from lab.catalog_store import runtime_catalog
        from rkpp_analyzer import RkppAnalyzer
        from tests.test_live_battle import pet_record

        def entry(battle):
            return {'init_info': {'battle_id': battle,
                    'player_team': [{'pets': [pet_record(1, 3463)]}],
                    'enemy_team': [{'pets': [pet_record(401, 3001, enemy=True)]}]}}

        # Inject only the decoded record. The real queue, listener, tracker and HUD
        # must handle a failed settlement and a new entry even in a single read.
        records = {}
        def record(code, content, quality='ok'):
            seq = len(records) + 1
            data = {'opcode_hex': f'0x{code:04X}', 'decoded_json': json.dumps(content), 'decrypt_status': 'ok'}
            info = {'record': {'opcode': code, '_schema_decoded': True, '_schema_found': True,
                               'payload_schema_status': quality}}
            if quality == 'parse_error':
                data, info = {'decrypt_status': 'parse_error:fixture'}, None
            records[seq] = (data, info)
            return frame(0x4013, body=b'fixture', seq=seq)

        def decoded(analyzer, flow, packet, *args):
            return records[packet.seq]

        def send(flow, data):
            self.assertTrue(backend.mirror.submit(flow, '192.0.2.1', 8195, 's2c', data))
            backend.mirror.pending.join()
            self.assertTrue(backend.mirror.accepting, backend.mirror.error)

        catalog = runtime_catalog()
        backend = object.__new__(_Backend)
        backend.root, backend.release_id = ROOT, 'test'
        backend.mount = SimpleNamespace(uninstall=lambda: None)
        with (tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {'ROCO_RELAY_LINK': ''}),
              patch.object(sys, 'path', list(sys.path)), patch.object(server, 'HUD_SNAPSHOT', {'payload': None}),
              patch('lab.catalog_store.runtime_catalog', return_value=catalog),
              patch.object(RkppAnalyzer, '_decode_be21_core', decoded)):
            backend.files_root = Path(tmp)
            backend._initialize(backend.files_root)
            try:
                backend.capture_running = True
                send('a', record(0x1316, entry(101)))
                self.assertEqual(server.HUD_SNAPSHOT['payload']['runtime']['sessionId'], '101')
                finish = {'settle_info': {'battle_id': 101, 'result': 1}}
                send('a', record(0x132C, finish, 'unknown_fields'))
                self.assertTrue(backend.diagnostics()['waiting_for_battle'])
                self.assertEqual(backend.decode_issues[-1]['category'], 'battle_schema_incomplete')
                self.assertIsNone(server.HUD_SNAPSHOT['payload'])
                self.assertFalse(server.HUD_SNAPSHOT.get('frames'))
                send('a', record(0x131A, {'state_info': {'round': 8}}))
                self.assertIsNone(backend.feed.snapshot())
                send('a', record(0x1316, entry(202)))
                self.assertFalse(backend.diagnostics()['waiting_for_battle'])
                self.assertEqual(server.HUD_SNAPSHOT['payload']['runtime']['sessionId'], '202')
                send('a', record(0x132C, {}, 'parse_error') + record(0x1316, entry(303)))
                self.assertEqual(backend.feed.tracker.battle_id, 303)
                send('b', record(0x1316, entry(404)))
                send('a', record(0x132C, finish) + record(0x132C, finish, 'unknown_fields'))
                backend.mirror.close_flow('a')
                backend.mirror.pending.join()
                send('b', record(0x131A, {'state_info': {'battle_id': 404, 'round': 2}}))
                runtime = server.HUD_SNAPSHOT['payload']['runtime']
                self.assertEqual((runtime['sessionId'], runtime['round'], runtime['finished']), ('404', 2, False))
                send('b', record(0x132C, {'settle_info': {'battle_id': 404, 'result': 1}}))
                self.assertTrue(backend.feed.tracker.finished)
                send('b', record(0x1316, entry(505)))
                self.assertFalse(backend.feed.tracker.finished)
                self.assertEqual(backend.feed.tracker.battle_id, 505)
            finally:
                backend.stop()

    def test_parser_error_clears_publication_and_stops_accepting(self):
        cleared = threading.Event()
        class Flow:
            def __init__(self, *args):
                pass
            def feed(self, *args):
                raise ValueError("Rejected real stream")
        mirror = OrderedMirror(Flow, lambda: None, cleared.set)
        mirror.thread.start()
        try:
            self.assertTrue(mirror.submit("one", "192.0.2.1", 17000, "c2s", b"data"))
            self.assertTrue(cleared.wait(2))
            self.assertFalse(mirror.accepting)
            self.assertIn("Rejected real stream", mirror.error)
        finally:
            mirror.stop()

    def test_analysis_pause_clears_estimates_without_claiming_vpn_stopped(self):
        cleared = threading.Event()
        mirror = OrderedMirror(None, lambda: None, cleared.set)
        backend = SimpleNamespace(mirror=mirror, capture_running=True, native_error="")
        mirror.thread.start()
        try:
            with patch.object(roco_mobile, "_backend", backend):
                self.assertTrue(roco_mobile.pause_analysis("decoder overloaded"))
                self.assertTrue(roco_mobile.pause_analysis("generic queue rejection"))
                self.assertTrue(cleared.wait(2))
                self.assertFalse(mirror.accepting)
                self.assertTrue(backend.capture_running)
                self.assertIn("overloaded", mirror.error)
                self.assertTrue(roco_mobile.set_capture_state(True))
                self.assertFalse(roco_mobile.feed("game", "192.0.2.1", 17000, "s2c", b"incomplete"))
                self.assertTrue(roco_mobile.set_capture_state(False))
                self.assertFalse(backend.capture_running)
        finally:
            mirror.stop()


class MobileStorageTests(unittest.TestCase):
    def test_closing_scene_flow_keeps_another_active_battle(self):
        backend=object.__new__(_Backend)
        backend.scene_flow,backend.battle_flow='scene','battle'
        backend.feed=SimpleNamespace(world=WorldPets(),_published_snapshot={'retained':True})
        from tests.test_world_pets import enter_scene, actor
        backend.feed.world.handle(0x0152, enter_scene())
        backend.feed.world.handle(0x014B, {'other_actors': [actor(cfg=0)]})
        before = backend.feed.world.snapshot()
        self.assertTrue(before['pets'])
        _Backend.clear(backend,'scene')
        self.assertEqual(backend.battle_flow,'battle')
        self.assertEqual(backend.feed._published_snapshot,{'retained':True})
        after = backend.feed.world.snapshot()
        self.assertIsNone(after['sceneId'])
        self.assertEqual(after['pets'], [])
        self.assertGreater(after['revision'], before['revision'])

    def test_closing_battle_flow_keeps_another_active_scene(self):
        from lab.live_battle import LiveBattleFeed
        from tests.test_world_pets import enter_scene, actor
        backend = object.__new__(_Backend)
        backend.scene_flow, backend.battle_flow = 'scene', 'battle'
        backend.feed = LiveBattleFeed()
        backend.feed.rows = []
        backend.server_module = SimpleNamespace(HUD_LOCK=threading.Lock(), HUD_SNAPSHOT={'payload': {}})
        backend.feed.world.handle(0x0152, enter_scene())
        backend.feed.world.handle(0x014B, {'other_actors': [actor(cfg=0)]})
        before = backend.feed.world.snapshot()
        backend.clear('battle')
        self.assertEqual(backend.scene_flow, 'scene')
        self.assertEqual(backend.feed.world.snapshot(), before)
        self.assertIsNone(backend.server_module.HUD_SNAPSHOT['payload'])

    def test_world_updates_in_light_mode_without_initializing_battle_programs(self):
        from lab import live_battle
        from tests.test_world_pets import enter_scene, actor
        backend = object.__new__(_Backend)
        backend.mode = 'pve'
        backend.mode_generation = backend.applied_mode_generation = 0
        backend.pvp_ready = False
        backend.live_battle = live_battle
        backend.feed = live_battle.LiveBattleFeed()
        backend.feed.rows = [{'opencode':'0x0152','content':enter_scene()},
                             {'opencode':'0x014B','content':{'other_actors':[actor()]}}]
        def read(_):
            result, backend.feed.rows = backend.feed.rows, []
            return result
        backend.feed._get = read
        _Backend.publish(backend)
        self.assertEqual(len(backend.feed.world.snapshot()['pets']),1)
        self.assertIsNone(backend.feed._published_snapshot)
        self.assertFalse(backend.pvp_ready)

    def test_rejects_invalid_identity_and_relative_storage(self):
        identity = {"release_id": "mobile-test", "source_hash": "a" * 64}
        with patch.object(release_paths, "_MOBILE_CONTEXT", None), tempfile.TemporaryDirectory() as temp:
            for invalid in ({}, {**identity, "release_id": "invalid.id"},
                            {**identity, "source_hash": "not-a-sha256"}, {**identity, "extra": True}):
                with self.subTest(identity=invalid), self.assertRaises(ValueError):
                    release_paths.configure_mobile(temp, invalid)
            with self.assertRaises(ValueError):
                release_paths.configure_mobile("relative-storage", identity)
            self.assertIsNone(release_paths._MOBILE_CONTEXT)

    def test_binding_is_repeatable_but_immutable_and_identity_is_detached(self):
        identity = {"release_id": "mobile-test", "source_hash": "a" * 64}
        with patch.object(release_paths, "_MOBILE_CONTEXT", None), tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / "private"
            release_paths.configure_mobile(root, identity)
            release_paths.configure_mobile(root, dict(identity))
            self.assertEqual(release_paths.user_root(), root.resolve())
            actual = release_paths.build_identity()
            self.assertEqual(actual, identity)
            actual["source_hash"] = "b" * 64
            identity["release_id"] = "changed-by-caller"
            self.assertEqual(release_paths.build_identity(),
                             {"release_id": "mobile-test", "source_hash": "a" * 64})
            with self.assertRaises(RuntimeError):
                release_paths.configure_mobile(root, {"release_id": "different-build", "source_hash": "a" * 64})


if __name__ == "__main__":
    unittest.main()
