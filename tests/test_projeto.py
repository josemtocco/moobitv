import asyncio
import copy
import unittest
from unittest.mock import AsyncMock
from gerar_m3u import Catalogue, make_signals, playlist, reconcile


def signal():
    return {'id': 'x', 'slug': 'x', 'title': 'Canal Teste', 'channel_title': 'Canal Teste',
            'kind': 'channel', 'categories': ['Notícias', 'Públicos'],
            'logo': '', 'urls': ['https://example.org/live.m3u8']}


class StateTests(unittest.TestCase):
    def test_six_failures_and_return(self):
        s = signal()
        bad = {s['urls'][0]: {'status': 'inativo'}}
        state = {'entries': {}}
        for n in range(1, 7):
            state, _ = reconcile(state, {'x': s}, bad, True)
            self.assertEqual('x' in state['entries'], n < 6)
            if n < 6:
                self.assertEqual(state['entries']['x']['failures'], n)
        for _ in range(3):
            state, _ = reconcile(state, {'x': s}, bad, True)
            self.assertNotIn('x', state['entries'])
        self.assertIn('x', state['removed_entries'])
        state, events = reconcile(state, {'x': s}, {s['urls'][0]: {'status': 'tocando'}}, True)
        self.assertIn('x', events['added'])
        self.assertEqual(state['entries']['x']['failures'], 0)

    def test_success_resets_and_new_added(self):
        s = signal()
        state, _ = reconcile({}, {'x': s}, {s['urls'][0]: {'status': 'inativo'}}, True)
        old = copy.deepcopy(state)
        state, _ = reconcile(state, {'x': s}, {s['urls'][0]: {'status': 'tocando'}}, True)
        self.assertEqual(state['entries']['x']['failures'], 0)
        self.assertEqual(old['entries']['x']['failures'], 1)

    def test_source_failure_does_not_count(self):
        s = signal()
        state, _ = reconcile({}, {'x': s}, {s['urls'][0]: {'status': 'inativo'}}, True)
        for _ in range(8):
            state, _ = reconcile(state, {}, {}, False)
        self.assertEqual(state['entries']['x']['failures'], 1)

    def test_timeout_and_forbidden_reset_streak(self):
        s = signal()
        state, _ = reconcile({}, {'x': s}, {s['urls'][0]: {'status': 'inativo'}}, True)
        for _ in range(8):
            state, _ = reconcile(state, {'x': s}, {s['urls'][0]: {'status': 'inconclusivo'}}, True)
        self.assertIn('x', state['entries'])
        self.assertEqual(state['entries']['x']['failures'], 0)

    def test_missing_six_full_rounds(self):
        s = signal()
        state, _ = reconcile({}, {'x': s}, {s['urls'][0]: {'status': 'tocando'}}, True)
        for n in range(1, 7):
            state, _ = reconcile(state, {}, {s['urls'][0]: {'status': 'inativo'}}, True)
            self.assertEqual('x' in state['entries'], n < 6)

    def test_missing_but_playing_preserved(self):
        s = signal()
        state, _ = reconcile({}, {'x': s}, {s['urls'][0]: {'status': 'tocando'}}, True)
        for _ in range(8):
            state, _ = reconcile(state, {}, {s['urls'][0]: {'status': 'tocando'}}, True)
        self.assertIn('x', state['entries'])

    def test_one_good_backup_prevents_removal(self):
        s = signal()
        s['urls'].append('https://example.org/backup.m3u8')
        checks = {s['urls'][0]: {'status': 'inativo'}, s['urls'][1]: {'status': 'tocando'}}
        state, _ = reconcile({}, {'x': s}, checks, True)
        self.assertEqual(state['entries']['x']['url'], s['urls'][1])
        self.assertEqual(state['entries']['x']['failures'], 0)

    def test_m3u_categories_and_vod(self):
        s = signal()
        s.update(url=s['urls'][0], status='tocando')
        text = playlist({'x': s})
        self.assertEqual(text.count('#EXTINF:'), 2)
        self.assertIn('#EXTSIZE: medium', text)
        self.assertIn('group-title="Notícias"', text)
        s['kind'] = 'movie'
        self.assertIn('content-type="video"', playlist({'x': s}))
        self.assertEqual(playlist({'x': s}, vod=False).count('#EXTINF:'), 0)
        s['status'] = 'inconclusivo'
        self.assertEqual(playlist({'x': s}, confirmed=True).count('#EXTINF:'), 0)

    def test_login_not_bypassed_and_regions_preserved(self):
        c = {'slug': 'c', 'title': 'C', 'kind': 'channel', 'requires_login': True,
             'source_url': 'https://example.org/a.m3u8'}
        signals, excluded = make_signals([c])
        self.assertFalse(signals)
        c['requires_login'] = False
        c['channel_sources'] = [{'id': 'a', 'label': 'C A', 'variants': [{'url': 'https://example.org/a.m3u8'}]},
                                {'id': 'b', 'label': 'C B', 'variants': [{'url': 'https://example.org/b.m3u8'}]}]
        signals, _ = make_signals([c])
        self.assertEqual(len(signals), 2)


class PaginationTests(unittest.IsolatedAsyncioTestCase):
    async def test_load_more_until_end(self):
        c = Catalogue(None)
        c.get = AsyncMock(side_effect=[{'items': [{'id': 1, 'slug': 'a'}], 'hasMore': True},
                                      {'items': [{'id': 2, 'slug': 'b'}], 'hasMore': True},
                                      {'items': [{'id': 3, 'slug': 'c'}], 'hasMore': False}])
        await c.pages('all', 'Notícias')
        self.assertEqual(len(c.items), 3)
        self.assertEqual(c.get.call_count, 3)
        self.assertEqual(c.get.call_args.args[1]['page'], 3)

    async def test_repeated_pagination_is_partial(self):
        c = Catalogue(None)
        c.get = AsyncMock(return_value={'items': [{'id': 1, 'slug': 'a'}], 'hasMore': True})
        await c.safe_pages('all')
        self.assertFalse(c.complete)
        self.assertEqual(c.get.call_count, 2)


if __name__ == '__main__':
    unittest.main()
