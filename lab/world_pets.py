"""Read-only scene pet instances; body data never joins by species or proximity."""
from copy import deepcopy
from functools import lru_cache

from . import battle_data


SCENE_CODES = {0x0102, 0x0152, 0x014A, 0x014B, 0x0413, 0x0414, 0x02F1, 0x02F2, 0x0137, 0x013B}


@lru_cache(maxsize=1)
def _npc_forms():
    mapping = {}
    for form, row in battle_data._petbase().items():
        for npc in row.get("pet_track_npc_id") or []:
            mapping.setdefault(npc, set()).add(int(form))
    return {npc: sorted(forms) for npc, forms in mapping.items()}


def _id(value):
    if type(value) is int and value > 0:
        return str(value)
    if isinstance(value, str) and value.isdecimal() and 0 < int(value) < 2**64:
        return str(int(value))
    return None


class WorldPets:
    def __init__(self):
        self.scene = None
        self.epoch = 0
        self.revision = 0
        self.pets = {}
        self.selected = None
        self.selection_source = None
        self._dirty = False
        self._snapshot = self._view()

    def _reset(self, scene=None):
        self.scene = scene
        self.epoch += 1
        self.pets.clear()
        self.selected = self.selection_source = None
        self._dirty = True

    def handle(self, opcode, content):
        try:
            code = int(opcode, 16) if isinstance(opcode, str) else opcode
        except ValueError:
            return False
        if code not in SCENE_CODES or not isinstance(content, dict):
            return False
        self._dirty = False
        if code in (0x0102, 0x0152):
            if (content.get("ret_info") or {}).get("ret_code", 0) != 0:
                return False
            self._reset(_id(content.get("scene_inst_id")))
        elif code in (0x014A, 0x014B):
            if (content.get("ret_info") or {}).get("ret_code", 0) != 0:
                return False
            self._leave(content.get("deleted_other_actor_ids") or [])
            for actor in content.get("other_actors") or []:
                self._actor(actor)
        elif code in (0x0413, 0x0414):
            self._actions(content, batch=code == 0x0413)
        elif code in (0x02F1, 0x0137):
            target = _id(content.get("target_pet_npc_id" if code == 0x02F1 else "npc_id"))
            # Gaze/proximity updates are not evidence of the user's selected pet.
            selected = target if target in self.pets else None
            source = ("资料查询目标" if code == 0x02F1 else "最近交互目标") if selected else None
            self._dirty = (selected, source) != (self.selected, self.selection_source)
            self.selected, self.selection_source = selected, source
        elif code == 0x013B:
            if _id(content.get("npc_id")) == self.selected:
                self.selected = self.selection_source = None
                self._dirty = True
        elif code == 0x02F2:
            if (content.get("ret_info") or {}).get("ret_code", 0) == 0:
                self._detail(content.get("target_pet_data") or {})
        if not self._dirty:
            return False
        view = self._view()
        if view == self._snapshot:
            return False
        self.revision += 1
        view["revision"] = self.revision
        self._snapshot = view
        return True

    def _leave(self, ids):
        for value in ids:
            key = _id(value)
            self._dirty = self.pets.pop(key, None) is not None or self._dirty
            if self.selected == key:
                self.selected = self.selection_source = None

    def _actor(self, actor):
        npc = actor.get("npc") or {}
        base, info = npc.get("base") or {}, npc.get("npc_base") or {}
        key = _id(base.get("actor_id"))
        if not key:
            return
        old = self.pets.get(key)
        if not any(k in info for k in ("height", "weight", "voice")) and old is None:
            return
        # Owned followers have a separate PetData identity, not a wild spawn.
        if (npc.get("pet_info") or {}).get("gid", 0) > 0:
            self._leave([key])
            return
        replaced = old and any(k in src and k in old and src[k] != old[k]
                              for src in (base, info) for k in ("born_time", "npc_cfg_id"))
        row = {} if old is None or replaced else dict(old)
        for src in (base, info):
            row.update({k: src[k] for k in ("born_time", "lv", "pt", "npc_cfg_id", "height", "weight", "voice") if k in src})
        if "pet_base_conf_id" in (npc.get("pet_info") or {}):
            row["form_id"] = npc["pet_info"]["pet_base_conf_id"]
            row["identity_source"] = "ActorInfo_Pet.pet_base_conf_id"
        if row != old:
            self.pets[key] = row
            self._dirty = True
        if replaced and key == self.selected:
            self.selected = self.selection_source = None

    def _actions(self, content, *, batch=False):
        for action in content.get("acts") or []:
            if batch:
                self._actions(action)
                continue
            self._leave((action.get("actor_leave") or {}).get("actor_ids") or [])
            for actor in (action.get("actor_enter") or {}).get("actors") or []:
                self._actor(actor)

    def _detail(self, pet):
        key = _id((pet.get("scene_info") or {}).get("npc_id"))
        # Never attach a response to the most recent request: replies can overlap.
        if key not in self.pets:
            return
        row = dict(self.pets[key])
        form = pet.get("base_conf_id")
        if type(form) is int and form > 0:
            row.update(form_id=form, identity_source="PetData.scene_info.npc_id")
        row.update({k: pet[k] for k in ("height", "weight", "voice", "wear_medal_conf_id") if k in pet})
        if row != self.pets[key]:
            self.pets[key] = row
            self._dirty = True

    def _view(self):
        pets = []
        for key, row in self.pets.items():
            candidates = _npc_forms().get(row.get("npc_cfg_id"), [])
            form = row.get("form_id") or (candidates[0] if len(candidates) == 1 else None)
            identity = battle_data.pet_form(form) if form else {}
            physical = battle_data.physical_info(form, **{k: row.get(k) for k in ("height", "weight", "voice")},
                                                 worn_medal_id=row.get("wear_medal_conf_id"))
            point = (row.get("pt") or {}).get("pos") or {}
            pets.append({"actorId": key, "instanceKey": f"{self.epoch}:{key}:{row.get('born_time', '')}",
                         "npcConfigId": row.get("npc_cfg_id"), "formId": form,
                         "name": identity.get("name") or "身份未确认的场景精灵",
                         "identitySource": row.get("identity_source") or ("petbase.pet_track_npc_id（历史映射）" if form else "unresolved"),
                         "candidateFormIds": candidates, "level": row.get("lv"),
                         "position": {k: point[k] for k in ("x", "y", "z") if type(point.get(k)) in (int, float)},
                         "physical": physical})
        return {"revision": self.revision, "sceneId": self.scene, "epoch": self.epoch,
                "selectedActorId": self.selected, "selectionSource": self.selection_source,
                "pets": pets}

    def snapshot(self):
        return deepcopy(self._snapshot)
