#!/usr/bin/env python3
"""Catálogo público MoobiTV -> SS IPTV. Não contorna autenticação ou DRM."""
import argparse
import asyncio
import copy
import hashlib
import json
import re
import shutil
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urljoin, urlparse
import xml.etree.ElementTree as ET

import aiohttp

BASE = 'https://moobitv.com.br'
UA = 'Mozilla/5.0 MoobiCatalogPersonal/1.0'
REMOVER_APOS = 6


def now():
    return datetime.now(timezone.utc).isoformat()


def atomic_json(path, data):
    p = Path(path)
    t = p.with_suffix(p.suffix + '.tmp')
    t.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')
    t.replace(p)


def categories(c):
    v = c.get('categories_json', c.get('categories', []))
    if isinstance(v, str):
        try:
            v = json.loads(v)
        except ValueError:
            v = []
    return list(dict.fromkeys(str(x) for x in v if x)) if isinstance(v, list) else []


def media_url(u):
    if not u or not isinstance(u, str):
        return None
    u = urljoin(BASE, u)
    p = urlparse(u)
    if p.scheme not in ('http', 'https'):
        return None
    if re.search(r'\.(m3u8|mp4|mpd|m4v|ts)(?:$|\?)', u, re.I) or p.path.startswith('/api/catalog/source/'):
        return u
    return None


class Catalogue:
    def __init__(self, session, concurrency=4):
        self.session = session
        self.sem = asyncio.Semaphore(concurrency)
        self.audit = []
        self.complete = True
        self.items = {}
        self.errors = []
        self.visited_details = set()

    async def get(self, path, params=None, json_body=True):
        url = urljoin(BASE + '/', path)
        for attempt in range(3):
            try:
                async with self.sem:
                    async with self.session.get(url, params=params) as r:
                        r.raise_for_status()
                        data = await r.json() if json_body else await r.text()
                        self.audit.append({'url': str(r.url), 'status': r.status,
                                           'items': len(data.get('items', [])) if isinstance(data, dict) else None,
                                           'hasMore': data.get('hasMore') if isinstance(data, dict) else None})
                        return data
            except (aiohttp.ClientError, asyncio.TimeoutError, ValueError) as e:
                if attempt < 2:
                    await asyncio.sleep(1 + attempt * 2)
                else:
                    raise RuntimeError(f'{url}: {type(e).__name__}') from e

    def add(self, items):
        for c in items:
            if isinstance(c, dict) and c.get('slug'):
                self.items[c['slug']] = c

    async def pages(self, kind='all', category=''):
        page = 1
        seen = set()
        while True:
            d = await self.get('/api/catalog/search', {'kind': kind, 'category': category,
                                                     'kids': 0, 'page': page})
            rows = d.get('items')
            if not isinstance(rows, list) or not isinstance(d.get('hasMore'), bool):
                raise RuntimeError('Esquema de paginação mudou; preservando estado')
            fingerprint = tuple(str(x.get('id')) for x in rows)
            if d['hasMore'] and (not rows or fingerprint in seen):
                raise RuntimeError('Paginação repetida ou vazia com hasMore=true')
            seen.add(fingerprint)
            self.add(rows)
            if not d['hasMore']:
                break
            page += 1

    async def safe_pages(self, kind, cat=''):
        try:
            await self.pages(kind, cat)
        except RuntimeError as e:
            self.complete = False
            self.errors.append(str(e))

    async def detail(self, slug):
        if slug in self.visited_details:
            return
        self.visited_details.add(slug)
        try:
            d = await self.get('/api/catalog/' + slug)
            c = d.get('content', {})
            inherited = self.items.get(slug, {})
            if inherited.get('_parent_title'):
                c['_parent_title'] = inherited['_parent_title']
            if not categories(c) and categories(inherited):
                c['categories_json'] = json.dumps(categories(inherited), ensure_ascii=False)
            self.add([c])
            children = d.get('children', [])
            if not isinstance(children, list):
                raise RuntimeError('children deixou de ser uma lista')
            # Herdar categorias/título da série sem inventar gêneros.
            for child in children:
                if not categories(child):
                    child['categories_json'] = json.dumps(categories(c), ensure_ascii=False)
                child['_parent_title'] = c.get('_parent_title') or c.get('title', '')
            self.add(children)
            await asyncio.gather(*(self.detail(x['slug']) for x in children if x.get('slug')))
        except RuntimeError as e:
            self.complete = False
            self.errors.append(str(e))

    async def collect(self):
        home = await self.get('/api/catalog/home')
        for key in ('channels', 'catalog', 'featured', 'popular'):
            self.add(home.get(key, []))
        await asyncio.gather(*(self.safe_pages(k) for k in ('all', 'channel', 'movie', 'series')))
        cats = set()
        for kind in ('all', 'channel', 'movie', 'series'):
            try:
                d = await self.get('/api/catalog/categories', {'kind': kind, 'kids': 0})
                labels = [x['label'] for x in d['items']]
                cats.update(labels)
                await asyncio.gather(*(self.safe_pages(kind, x) for x in labels))
            except (RuntimeError, KeyError) as e:
                self.complete = False
                self.errors.append(str(e))
        # Sitemap público: inclui páginas que não aparecem na home.
        pending = [BASE + '/sitemap.xml']
        visited = set()
        while pending:
            u = pending.pop()
            if u in visited:
                continue
            visited.add(u)
            try:
                text = await self.get(u, json_body=False)
                root = ET.fromstring(text)
                urls = [x.text for x in root.iter() if x.tag.endswith('}loc') and x.text]
                if root.tag.endswith('sitemapindex'):
                    pending.extend(x for x in urls if urlparse(x).netloc == urlparse(BASE).netloc)
                else:
                    slugs = [urlparse(x).path.strip('/').split('/')[-1] for x in urls
                             if '/conteudo/' in x and urlparse(x).netloc == urlparse(BASE).netloc]
                    await asyncio.gather(*(self.detail(s) for s in slugs))
            except (RuntimeError, ET.ParseError) as e:
                self.complete = False
                self.errors.append(str(e))
        await asyncio.gather(*(self.detail(s) for s in list(self.items)))
        return sorted(self.items.values(), key=lambda c: str(c.get('slug')))


def make_signals(items):
    signals = {}
    excluded = []
    for c in items:
        if c.get('requires_login'):
            excluded.append({'slug': c['slug'], 'title': c['title'], 'reason': 'login necessário; não contornado'})
            continue
        sources = c.get('channel_sources') or []
        if not sources and c.get('channel_sources_json'):
            try:
                sources = json.loads(c['channel_sources_json'])
            except ValueError:
                sources = []
        if not sources:
            sources = [{'id': 'principal', 'label': c.get('title'), 'variants': [
                {'url': c.get('source_url')}, {'url': c.get('source_backup_url')}]}]
        for source in sources:
            urls = list(dict.fromkeys(u for x in source.get('variants', [])
                                      if (u := media_url(x.get('url')))))
            # Inclui principal/backup não representados entre os sinais regionais.
            known = {u for src in sources for v in src.get('variants', [])
                     if (u := media_url(v.get('url')))}
            if source is sources[0]:
                urls += [u for v in (c.get('source_url'), c.get('source_backup_url'))
                         if (u := media_url(v)) and u not in known and u not in urls]
            if not urls:
                excluded.append({'slug': c['slug'], 'title': c['title'],
                                 'reason': 'sem URL direta compatível (embed/YouTube ou série sem episódios públicos)'})
                continue
            sid = f"{c['slug']}:{source.get('id') or hashlib.sha256(str(source).encode()).hexdigest()[:12]}"
            title = (c['title'] if len(sources) == 1 and not source.get('state') and not source.get('city')
                     else source.get('label') or c['title'])
            if c.get('_parent_title'):
                title = f"{c['_parent_title']} — {title}"
            signals[sid] = {'id': sid, 'slug': c['slug'], 'title': title, 'channel_title': c['title'],
                            'kind': c.get('kind', 'channel'), 'categories': categories(c),
                            'logo': urljoin(BASE, c.get('poster_url') or ''), 'urls': urls,
                            'number': c.get('channel_number'), 'state': source.get('state', ''),
                            'city': source.get('city', '')}
    return signals, excluded


async def check_url(session, sem, url, timeout, seconds):
    """HTTP não é prova de playback: FFmpeg precisa produzir frames decodificados."""
    async with sem:
        result = {'status': 'inconclusivo', 'checked_at': now(), 'frames': 0}
        try:
            async with session.get(url, allow_redirects=True) as r:
                result['http'] = r.status
                result['content_type'] = r.headers.get('Content-Type', '')
                if r.status in (401, 403, 429, 451) or r.status >= 500:
                    result['reason'] = f'HTTP {r.status}: acesso/rede/servidor; não conta como inatividade'
                    return result
                if r.status in (404, 410):
                    result.update(status='inativo', reason=f'HTTP {r.status}')
                    return result
                if r.status >= 400:
                    result['reason'] = f'HTTP {r.status}'
                    return result
                body = await r.content.read(8192)
                if b'#EXTM3U' in body and (b'SAMPLE-AES' in body or b'KEYFORMAT=' in body):
                    result['reason'] = 'possível DRM; não contornado'
                    return result
        except (aiohttp.ClientError, asyncio.TimeoutError) as e:
            result['reason'] = f'rede: {type(e).__name__}'
            return result
        if not shutil.which('ffmpeg'):
            result['reason'] = 'ffmpeg ausente: não foi possível verificar vídeo'
            return result
        args = ['ffmpeg', '-hide_banner', '-loglevel', 'error', '-nostdin',
                '-rw_timeout', str(int(timeout * 1000000)), '-user_agent', UA,
                '-i', url, '-map', '0:v:0', '-an', '-t', str(seconds), '-frames:v', '12',
                '-progress', 'pipe:1', '-f', 'null', '-']
        proc = None
        try:
            proc = await asyncio.create_subprocess_exec(*args, stdout=asyncio.subprocess.PIPE,
                                                        stderr=asyncio.subprocess.PIPE)
            out, err = await asyncio.wait_for(proc.communicate(), timeout=timeout)
            frames = [int(x) for x in re.findall(rb'^frame=(\d+)', out, re.M)]
            result['frames'] = max(frames, default=0)
            result['ffmpeg_exit'] = proc.returncode
            if result['frames'] > 0:
                result.update(status='tocando', reason='vídeo decodificado por FFmpeg; áudio/TV não verificados')
            else:
                # Não transformar uma falha de decoder/rede em canal morto.
                reason = err.decode('utf-8', 'replace')[-700:]
                # Redige URLs: log não deve espalhar tokens/credenciais.
                reason = re.sub(r'https?://\S+', '[URL omitida]', reason)
                result['reason'] = 'sem frames: ' + reason
        except asyncio.TimeoutError:
            proc.kill()
            out, err = await proc.communicate()
            frames = [int(x) for x in re.findall(rb'^frame=(\d+)', out, re.M)]
            if frames and max(frames) > 0:
                result.update(status='tocando', frames=max(frames), reason='vídeo decodificado antes do limite de tempo')
            else:
                result['reason'] = 'tempo esgotado; não confirma inatividade'
        except OSError as e:
            result['reason'] = type(e).__name__
        return result


def reconcile(old, signals, checks, complete):
    state = copy.deepcopy(old)
    entries = state.setdefault('entries', {})
    tombstones = state.setdefault('removed_entries', {})
    events = {'added': [], 'removed': [], 'retained': [], 'reset': []}
    for sid, signal in signals.items():
        was_removed = sid in tombstones
        prev = entries.get(sid) or tombstones.get(sid, {})
        fresh = copy.deepcopy(signal)
        fresh['failures'] = prev.get('failures', 0)
        fresh['last_ok'] = prev.get('last_ok')
        fresh['first_seen'] = prev.get('first_seen', now())
        fresh['missing_runs'] = 0
        results = [checks.get(u, {'status': 'inconclusivo'}) for u in signal['urls']]
        good = [u for u in signal['urls'] if checks.get(u, {}).get('status') == 'tocando']
        old_url = prev.get('url')
        fresh['url'] = (old_url if old_url in good else good[0]) if good else (
            old_url if old_url in signal['urls'] else signal['urls'][0])
        if good:
            fresh['status'] = 'tocando'
            fresh['failures'] = 0
            fresh['last_ok'] = now()
            if prev.get('failures'):
                events['reset'].append(sid)
        elif results and all(x['status'] == 'inativo' for x in results):
            fresh['status'] = 'inativo'
            if complete:
                fresh['failures'] += 1
        else:
            fresh['status'] = 'inconclusivo'
            # Rodada inconclusiva interrompe a sequência de inatividade confirmada.
            if complete:
                fresh['failures'] = 0
        fresh['checked_at'] = now()
        if fresh['failures'] >= REMOVER_APOS or (was_removed and not good):
            entries.pop(sid, None)
            fresh['failures'] = max(REMOVER_APOS, fresh['failures'])
            tombstones[sid] = fresh
            if not was_removed:
                events['removed'].append(sid)
        else:
            tombstones.pop(sid, None)
            entries[sid] = fresh
            events['added' if not prev or was_removed else 'retained'].append(sid)
    for sid in list(entries):
        if sid in signals:
            continue
        e = entries[sid]
        result = checks.get(e.get('url'), {'status': 'inconclusivo'})
        if result['status'] == 'tocando':
            e.update(failures=0, status='tocando', last_ok=now(), missing_runs=0)
        elif complete:
            e['missing_runs'] = e.get('missing_runs', 0) + 1
            # Ausência em uma coleta completa é evidência de remoção do catálogo.
            e['failures'] = e.get('failures', 0) + 1
            e['status'] = 'ausente_do_catalogo'
            if e['failures'] >= REMOVER_APOS:
                tombstones[sid] = copy.deepcopy(e)
                del entries[sid]
                events['removed'].append(sid)
    state.update(version=1, updated_at=now(), last_collection_complete=complete)
    return state, events


def clean(s):
    return str(s or '').replace('\r', ' ').replace('\n', ' ').replace('"', "'")


def playlist(entries, confirmed=False, vod=None):
    lines = ['#EXTM3U', '#EXTSIZE: medium']
    rows = []
    for e in entries.values():
        if confirmed and e.get('status') != 'tocando':
            continue
        if vod is not None and (e.get('kind') != 'channel') != vod:
            continue
        cats = e.get('categories') or ['Sem categoria']
        # Uma entrada por categoria: preserva todos os gêneros do site no SS IPTV.
        for cat in cats:
            rows.append((cat, e))
    for cat, e in sorted(rows, key=lambda p: (p[0].casefold(), p[1]['title'].casefold(), p[1]['id'])):
        is_vod = e.get('kind') != 'channel'
        attrs = f'tvg-id="{clean(e["id"])}" tvg-name="{clean(e["title"])}" tvg-logo="{clean(e.get("logo"))}" group-title="{clean(cat)}"'
        attrs += ' content-type="video"' if is_vod else ' content-type="stream"'
        lines += [f'#EXTINF:{-1} {attrs},{clean(e["title"])}', '#EXTSIZE: medium',
                  '#EXTGRP:' + clean(cat), e['url']]
    return '\n'.join(lines) + '\n'


async def run(args):
    root = Path(args.output).resolve()
    root.mkdir(parents=True, exist_ok=True)
    old_path = root / 'estado_canais.json'
    old = json.loads(old_path.read_text(encoding='utf-8')) if old_path.exists() else {'version': 1, 'entries': {}}
    timeout = aiohttp.ClientTimeout(total=args.timeout, connect=min(8, args.timeout))
    async with aiohttp.ClientSession(timeout=timeout, headers={'User-Agent': UA},
                                    connector=aiohttp.TCPConnector(limit=12)) as session:
        catalogue = Catalogue(session)
        try:
            items = await catalogue.collect()
        except RuntimeError as e:
            atomic_json(root / 'ultima_execucao.json', {'time': now(), 'error': str(e), 'preserved': True})
            print('Fonte indisponível: estado e listas anteriores preservados.')
            return 2
        signals, excluded = make_signals(items)
        if not signals:
            atomic_json(root / 'ultima_execucao.json', {'time': now(), 'error': 'Nenhum sinal compatível; arquivos preservados'})
            return 2
        urls = list(dict.fromkeys([u for e in signals.values() for u in e['urls']] +
                                [e['url'] for e in old.get('entries', {}).values() if e.get('url')]))
        print(f'Catálogo: {len(items)} itens; {len(signals)} sinais; {len(urls)} URLs. Testando vídeo...', flush=True)
        sem = asyncio.Semaphore(args.workers)
        checks = {}
        async def check(u):
            checks[u] = await check_url(session, sem, u, args.timeout, args.seconds)
            if len(checks) % 25 == 0:
                print(f'Testados {len(checks)}/{len(urls)}', flush=True)
        await asyncio.gather(*(check(u) for u in urls))
    state, events = reconcile(old, signals, checks, catalogue.complete)
    # Commit lógico preparado antes da gravação; Actions publica tudo em um commit.
    for name, conf, vod in [('moobitv.m3u', False, None), ('tv.m3u', False, False),
                            ('vod.m3u', False, True), ('lista_confirmada.m3u', True, None)]:
        text = playlist(state['entries'], conf, vod)
        p = root / name
        t = p.with_suffix('.m3u.tmp')
        t.write_text(text, encoding='utf-8')
        t.replace(p)
    atomic_json(old_path, state)
    atomic_json(root / 'catalogo.json', {'collected_at': now(), 'items': items, 'excluded': excluded})
    atomic_json(root / 'auditoria_coleta.json', {'complete': catalogue.complete, 'pages': catalogue.audit,
                                                'errors': catalogue.errors})
    summary = {'time': now(), 'complete': catalogue.complete, 'catalogue_items': len(items),
               'channel_titles': sum(c.get('kind') == 'channel' for c in items),
               'signals_found': len(signals), 'urls_tested': len(checks),
               'url_status': dict(Counter(x['status'] for x in checks.values())),
               'signals_in_state': len(state['entries']),
               'signal_status': dict(Counter(x['status'] for x in state['entries'].values())),
               'playlist_entries': playlist(state['entries']).count('#EXTINF:'),
               'excluded_items': len(excluded), 'events': events,
               'notes': ['Vídeo decodificado, não teste em TV/SS IPTV.',
                         'Áudio não foi decodificado neste teste.',
                         '401/403/451, timeouts e falhas inconclusivas não contam como canal morto.',
                         'Categorias múltiplas geram entradas repetidas intencionais.']}
    atomic_json(root / 'relatorio.json', {'summary': summary, 'checks': checks})
    atomic_json(root / 'ultima_execucao.json', summary)
    print(json.dumps({k: v for k, v in summary.items() if k not in ('events', 'notes')}, ensure_ascii=False, indent=2))
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', default='.')
    parser.add_argument('--workers', type=int, default=6)
    parser.add_argument('--timeout', type=float, default=25)
    parser.add_argument('--seconds', type=float, default=4)
    args = parser.parse_args()
    if not 1 <= args.workers <= 12 or not 5 <= args.timeout <= 120 or not 1 <= args.seconds <= 20:
        parser.error('workers: 1–12; timeout: 5–120; seconds: 1–20')
    raise SystemExit(asyncio.run(run(args)))


if __name__ == '__main__':
    main()
