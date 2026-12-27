"""Run python -m scripts.build_broadcast to export the standalone spectator page."""
import base64
import hashlib
import html
import json
from pathlib import Path
import subprocess

from lab import live_damage as hud

ROOT = Path(__file__).resolve().parents[1]
ASSETS = {
    "tesseract.js@5.1.1/dist/tesseract.min.js": "a8e29918d098b2b06e1012bdaeffb4aec0445c5d5654709023e0bd1f442a80e8",
    "tesseract.js@5.1.1/dist/worker.min.js": "aca1229639fc9907d86f96e825955a2b7c5716d17f3bc3acd71f9c7ab66181fc",
    "tesseract.js-core@5.1.1/tesseract-core-lstm.wasm.js": "8f04aa0cc81e7bde33f80e92fa01a7a665f0b4884d098acf5de9c7104a11dfaa",
    "@tesseract.js-data/chi_sim@1.0.0/4.0.0/chi_sim.traineddata.gz": "59388039851e4d1293d729c183fd8c1fa9bbbb959eed996e945024671e68c1d6",
}


def assets():
    cache = ROOT / ".tmp"
    cache.mkdir(exist_ok=True)
    result = {}
    for url, digest in ASSETS.items():
        path = cache / (digest[:8] + "-" + Path(url).name)
        if not path.exists():
            subprocess.run(["curl", "-fsSL", "https://cdn.jsdelivr.net/npm/" + url, "-o", str(path)], check=True)
        data = path.read_bytes()
        if hashlib.sha256(data).hexdigest() != digest:
            raise ValueError(f"Checksum mismatch: {path}")
        result[Path(url).name] = base64.b64encode(data).decode()
    return result


def model():
    catalog, rules = hud._rules()
    moves, pets = {}, {}
    for move in catalog["moves"].values():
        profile = hud.skill_math(move["id"], 3001, 3004)
        moves[move["name"]["zh"]] = {k: profile[k] for k in
            ("kind", "power", "hits", "skillType", "ignoreResistance") if k in profile}
    types = {m["skillType"] for m in moves.values() if m}
    for form in catalog["forms"]:
        base = form["id"]
        pet = {"petBaseId": base, "level": 60}
        panels = {key: hud.panel_values(pet, key)[0] for key in ("phyAtk", "magAtk", "phyDef", "magDef")}
        rates = {}
        for element in sorted(types):
            ratio = rules.type_multiplier(element, base)["multiplier"]
            rates[element] = ratio["numerator"] / ratio["denominator"]
        name = form["title"]
        assert name not in pets, name
        pets[name] = dict(panels=panels, rates=rates, types=hud._pet_types_from_base(base))
    return dict(pets=pets, moves=moves, stab=hud.SAME_TYPE_MULTIPLIER, version=catalog["snapshot_id"])


if __name__ == "__main__":
    data = model()
    print(len(data["pets"]), len(data["moves"]))
    page = (ROOT / "web/broadcast.html").read_text("utf-8")
    output = ROOT / "artifacts/洛克直播伤害估计器.html"
    page = page.replace("/*LICENSE*/", html.escape((ROOT / "scripts/Apache-2.0.txt").read_text("utf-8")))
    output.write_text(page.replace("/*MODEL*/", json.dumps(data, ensure_ascii=False, separators=(",", ":")))
                      .replace("/*OCR*/", json.dumps(assets())), "utf-8")
