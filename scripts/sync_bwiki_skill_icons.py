"""Fill missing local skill icons from BWIKI, matched by its stable skill IDs."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from html.parser import HTMLParser
import hashlib
import json
from pathlib import Path
import re
import sys
from urllib.parse import urlencode, urlsplit, urlunsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.snapshot_bwiki import BASE, read_url, save


class SkillIcons(HTMLParser):
    def __init__(self):
        super().__init__()
        self.cards, self.card, self.icon = {}, None, False

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        classes = attrs.get('class', '').split()
        if 'nrc-skill-catalog-card' in classes:
            self.card, self.icon = attrs.get('data-skill-catalog-id'), False
        if 'nrc-skill-catalog-card-icon' in classes:
            self.icon = True
        if tag != 'img' or not self.icon:
            return
        self.icon = False
        if not self.card or self.card in self.cards:
            raise ValueError('BWIKI技能图片编号缺失或重复')
        url = urlsplit(attrs.get('src', ''))
        if url.scheme != 'https' or url.netloc != 'patchwiki.biligame.com' or url.query or url.fragment:
            raise ValueError('BWIKI技能图片来源不受支持')
        resource = re.search(r'/Skill_(\d+)\.png$|/\d+px-Skill_(\d+)\.png$', url.path)
        if not resource:
            raise ValueError('BWIKI技能图片没有可核对的资源编号')
        original = url.path.replace('/thumb/', '/', 1).rsplit('/', 1)[0] if '/thumb/' in url.path else url.path
        self.cards[self.card] = {'name': attrs.get('alt'), 'url': urlunsplit(url._replace(path=original)),
                                 'file': (resource[1] or resource[2]) + '.png'}


def catalog_icons(html, catalog):
    parser = SkillIcons()
    parser.feed(html)
    result = {}
    for sid, skill in catalog['moves'].items():
        icon = parser.cards.get(skill['wiki_id'])
        if not icon or icon['name'] != skill['name']['zh']:
            raise ValueError('BWIKI技能图片与当前图鉴不匹配：' + sid)
        result[sid] = {**icon, 'wiki_id': skill['wiki_id']}
    return result


def sync_skill_icons(catalog, root=ROOT):
    params = {'action': 'parse', 'page': '技能图鉴', 'prop': 'text|revid', 'format': 'json'}
    parsed = json.loads(read_url(BASE + 'api.php?' + urlencode(params)))['parse']
    html = parsed['text']['*']
    icons = catalog_icons(html, catalog)
    assets = Path(root) / 'web/assets/roco'
    folder = assets / 'skill-icons'
    folder.mkdir(parents=True, exist_ok=True)
    by_file = {row['file']: row for row in icons.values()}
    missing = [row for name, row in by_file.items() if not (folder / name).is_file()]

    def download(row):
        raw = read_url(row['url'])
        if not raw.startswith(b'\x89PNG\r\n\x1a\n') or len(raw) < 24:
            raise ValueError('BWIKI未返回PNG技能图片：' + row['file'])
        target = folder / row['file']
        temporary = target.with_suffix('.png.tmp')
        temporary.write_bytes(raw)
        temporary.replace(target)
        return row['file']

    with ThreadPoolExecutor(max_workers=6) as executor:
        downloaded = list(executor.map(download, missing))
    manifest_path = assets / 'manifest.json'
    manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
    manifest.setdefault('skill_icons', {}).update({sid: row['file'] for sid, row in icons.items()})
    manifest['skill_icon_bwiki'] = {
        'page': BASE + '技能图鉴', 'revision_id': parsed['revid'],
        'html_sha256': hashlib.sha256(html.encode('utf-8')).hexdigest(),
        'snapshot_id': catalog['snapshot_id'], 'synced_at': datetime.now(timezone.utc).isoformat(timespec='seconds'),
        'downloaded_files': downloaded,
        'icons': {sid: {**row, 'sha256': hashlib.sha256((folder / row['file']).read_bytes()).hexdigest()}
                  for sid, row in icons.items()}}
    save(manifest_path, manifest)
    return {'skills': len(icons), 'downloaded': len(downloaded), 'missing': 0, 'revision_id': parsed['revid']}


if __name__ == '__main__':
    from lab.catalog_store import runtime_catalog
    print(json.dumps(sync_skill_icons(runtime_catalog()[0]), ensure_ascii=False))
