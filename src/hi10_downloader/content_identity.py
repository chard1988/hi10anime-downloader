"""Conservative episode identity, separate from release and mirror identity."""
import hashlib
import json
import re
import unicodedata
from urllib.parse import unquote, urlsplit
from pathlib import PurePosixPath

from .parsing import RESOLUTION, select_files

EPISODE = re.compile(r'^(.*?)\s*[_ .]*-[_ .]*(\d{1,4})(?:v\d+)?(?=[_ .(\[]|$)', re.I)
SEASON_EPISODE = re.compile(r'^(.*?)[_ .-]*S(\d{1,3})E(\d{1,4})(?:v\d+)?(?=[_ .(\[]|$)', re.I)
KIND = re.compile(r'\b(specials?|ovas?|oads?|movies?|openings?|endings?|op|ed)\b', re.I)
EDITION = re.compile(r'\b(uncut|uncensored|censored|extended|theatrical|director\s*s?\s*cut|dual\s*audio|duala|multi\s*audio|dubbed|subbed|english|japanese|german|french|spanish|italian|russian|portuguese|chinese|korean|hindi|jpn|eng|dub)\b', re.I)


def normalize(value):
    return re.sub(r'[^\w]+', ' ', unicodedata.normalize('NFKC', value).casefold().replace('_', ' ')).strip()


def describe(item):
    name = re.sub(r'^\s*[([]h[iIl]10[)\]][_ .-]*', '', item['filename'], flags=re.I)
    matched = SEASON_EPISODE.match(name)
    season = 0
    if matched:
        title, season, episode = matched[1], int(matched[2]), int(matched[3])
    else:
        matched = EPISODE.match(name)
        if matched:
            title, episode = matched[1], int(matched[2])
        else:
            matched = re.match(r'^(\d{1,4})(?:v\d+)?[_ .-]+.*?(?:\d{3,4}p)', name, re.I)
            if not matched:
                return None  # Unknown layouts keep their conservative legacy identity.
            title, episode = '', int(matched[1])
    title = normalize(title)
    full_label = normalize(name)
    season_values = {int(match[1]) for match in re.finditer(r'\b(?:season\s*|s)(\d+)\b', full_label, re.I)}
    if season:
        season_values.add(season)
    if len(season_values) > 1:
        return None
    if season_values:
        season = next(iter(season_values))
    season_match = re.search(r'\b(?:season\s*|s)(\d+)\b', title, re.I)
    if season_match:
        season = int(season_match[1])
        title = (title[:season_match.start()] + title[season_match.end():]).strip()
    kinds = {match[1].casefold().rstrip('s') for match in KIND.finditer(full_label)}
    kinds = {{'op': 'opening', 'ed': 'ending'}.get(value, value) for value in kinds}
    if len(kinds) > 1:
        return None
    kind = next(iter(kinds)) if kinds else 'episode'
    kind_match = KIND.search(title)
    if kind_match:
        title = (title[:kind_match.start()] + title[kind_match.end():]).strip()
    editions = sorted(set(normalize(m[0]) for m in EDITION.finditer(full_label)))
    return {'title': title, 'season': season, 'episode': episode, 'kind': kind, 'edition': editions}


def content_id(project_id, item, aliases=None):
    descriptor = describe(item)
    if descriptor is None:
        values = [1, project_id, item.get('section_id', ''), 'legacy', item.get('key', item['filename'])]
    else:
        descriptor['title'] = (aliases or {}).get(descriptor['title'], descriptor['title'])
        generic_scope = ''
        if not descriptor['title'] and not item.get('section_id') and item.get('url'):
            parent = PurePosixPath(unquote(urlsplit(item['url']).path)).parent.name
            parent = re.sub(r'[([]h[iIl]10[)\]]', '', parent, flags=re.I)
            generic_scope = normalize(re.sub(r'\b(?:bd|tv|dvd|hevc|x264|x265)\b', '', normalize(RESOLUTION.sub('', parent)), flags=re.I))
        values = [1, project_id, item.get('section_id', ''), descriptor, generic_scope]
    return 'v1:' + hashlib.sha256(json.dumps(values, sort_keys=True).encode()).hexdigest()


def selection_issue(project, aliases=None):
    sections = {s['id'] for s in project.get('sections', [])}
    if any(sid not in sections for sid in project.get('selected_sections', [])):
        return 'Saved section choices no longer map to this scan. Review the project sections before downloading.'
    keys = {item.get('key') for item in project.get('variants', [])}
    keys.update(content_id(project['id'], item, aliases) for item in project.get('variants', []))
    if any(value and key not in keys for key, value in project.get('choices', {}).items()):
        return 'Saved file quality choices no longer map to this scan. Review the project quality choices before downloading.'
    for key, choice in project.get('choices', {}).items():
        identities = {content_id(project['id'], item, aliases) for item in project.get('variants', []) if item.get('key') == key}
        if choice and len(identities) > 1:
            return 'A saved file quality choice matches several collections. Review individual content choices before downloading.'
    return None


def select_content(candidates, project_id, preferred=0, choices=None, section_qualities=None, aliases=None):
    """Choose logical content first; mirrors remain confined to one release."""
    groups = {}
    for item in candidates:
        groups.setdefault(content_id(project_id, item, aliases), []).append(item)
    selected = []
    for identity, variants in groups.items():
        logical_choice = int((choices or {}).get(identity, 0))
        quality = logical_choice or int((section_qualities or {}).get(variants[0].get('section_id'), 0)) or preferred
        releases = select_files(variants, quality, choices, section_qualities)
        explicit = [v for v in releases if (choices or {}).get(v.get('key'))] if not logical_choice else []
        matching = [v for v in releases if v['resolution'] == quality] if quality else []
        item = dict(max(explicit or matching or releases, key=lambda v: (v['resolution'], v['filename'])))
        mirrors = list(dict.fromkeys([item['url'], *(v['url'] for v in variants if v['filename'] == item['filename'] and v['resolution'] == item['resolution'])]))
        item.pop('mirrors', None)
        if len(mirrors) > 1:
            item['mirrors'] = mirrors
        selected.append(dict(item, content_id=identity, release_filename=item['filename']))
    collisions = {}
    for identity, variants in groups.items():
        for variant in variants:
            collisions.setdefault((variant.get('subfolder', '').casefold(), variant['filename'].casefold()), set()).add(identity)
    for item in selected:
        key = (item.get('subfolder', '').casefold(), item['filename'].casefold())
        if len(collisions.get(key, set())) > 1:
            item['filename'] = item['filename'][:-4] + '--' + item['content_id'].split(':', 1)[1][:12] + '.mkv'
    return selected
