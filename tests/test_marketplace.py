import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import requests
from fastapi import HTTPException

from sidecar.api import marketplace as routes
from sidecar.services import instances, marketplace
from sidecar.services.marketplace import cache, client


def response(data):
    result = Mock(status_code=200)
    result.json.return_value = data
    return result


class MarketplaceTests(unittest.TestCase):
    def setUp(self):
        marketplace.clear_project_cache()
        self.addCleanup(marketplace.clear_project_cache)
        self.get = self.enterContext(patch.object(client._SESSION, 'get'))

    def test_search_maps_filters_and_normalizes_provider_ids(self):
        self.get.side_effect = [
            response({'data': [{'id': 42, 'name': 'Example'}]}),
            response({'hits': [{'project_id': '42', 'title': 'Example'}]}),
        ]
        for source, expected in [('CurseForge', 'curseforge'), ('unknown', 'modrinth')]:
            result = routes.search_mods('example', source, '1.21', 'fabric', '', 'downloads', 2, 10)
            self.assertEqual(result['source'], expected)
            self.assertEqual(result['hits'][0]['id'], '42')
            self.assertEqual(result['offset'], 10)
        cf, mr = self.get.call_args_list
        self.assertEqual(cf.kwargs['params']['classId'], 6)
        self.assertEqual(cf.kwargs['params']['sortField'], 6)
        self.assertEqual(cf.kwargs['params']['modLoaderType'], 4)
        self.assertIn(['categories:fabric'], json.loads(mr.kwargs['params']['facets']))

    def test_shader_search_uses_shader_categories_without_mod_loader_filters(self):
        self.get.side_effect = [
            response({'data': [{'slug': 'bsl-shaders'}]}),
            response({'hits': [{'slug': 'bsl-shaders'}]}),
        ]
        for source in ('curseforge', 'modrinth'):
            result = routes.search_mods('BSL', source, '', 'forge', '', 'downloads', 1, 24, 'shader')
            self.assertIn('/shader', result['hits'][0]['web_url'])
        cf, mr = self.get.call_args_list
        self.assertEqual(cf.kwargs['params']['classId'], 6552)
        self.assertEqual(cf.kwargs['params']['sortField'], 6)
        self.assertNotIn('modLoaderType', cf.kwargs['params'])
        self.assertEqual(json.loads(mr.kwargs['params']['facets']), [['project_type:shader']])

    def test_newest_and_popularity_do_not_fall_back_to_default_sort(self):
        self.get.return_value = response({'data': [], 'hits': []})
        for source, sort, field, expected in [
            ('curseforge', 'newest', 'sortField', 11),
            ('modrinth', 'popularity', 'index', 'follows'),
        ]:
            with self.subTest(source=source, sort=sort):
                marketplace.get_provider(source).search(sort=sort)
                self.assertEqual(self.get.call_args.kwargs['params'][field], expected)

    def test_project_cache_separates_sources_and_can_be_cleared(self):
        self.get.side_effect = [
            response({'title': 'First'}), response({'data': {'name': 'Second'}}),
            response({'title': 'Updated'}),
        ]
        self.assertEqual(routes.get_project('modrinth', '7')['title'], 'First')
        self.assertEqual(routes.get_project('curseforge', '7')['title'], 'Second')
        self.assertEqual(marketplace.get_modrinth_project('7')['title'], 'First')
        marketplace.clear_project_cache()
        self.assertEqual(routes.get_project('modrinth', '7')['title'], 'Updated')

    def test_curseforge_resolves_missing_download_links(self):
        self.get.side_effect = [
            response({'data': [
                {'id': 1234567, 'fileName': 'a.jar', 'gameVersions': ['Fabric', '1.21']},
                {'id': 12345008, 'fileName': 'b file.jar'},
            ]}),
            response({'data': 'https://example.org/a.jar'}),
            requests.Timeout(),
        ]
        first, second = routes.get_versions('curseforge', '7', '1.21', 'fabric', '')
        self.assertEqual(first['loaders'], ['fabric'])
        self.assertEqual(first['game_versions'], ['1.21'])
        self.assertEqual(first['files'][0]['download_url'], 'https://example.org/a.jar')
        self.assertEqual(second['files'][0]['download_url'], 'https://edge.forgecdn.net/files/12345/8/b%20file.jar')

    def test_cache_expires_and_evicts_oldest_project(self):
        with patch.object(cache, 'MAX_CACHED_PROJECTS', 1), patch.object(cache.time, 'monotonic') as clock:
            clock.return_value = 0
            cache.cache_project('a', {'title': 'A'})
            cache.cache_project('b', {'title': 'B'})
            self.assertIsNone(cache.get_cached_project('a'))
            self.assertEqual(cache.get_cached_project('b')['title'], 'B')
            clock.return_value = cache.PROJECT_CACHE_TTL
            self.assertIsNone(cache.get_cached_project('b'))

    def test_worker_uses_selected_metadata_and_downloads_without_proxy_headers(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        instance = SimpleNamespace(name='demo', game_dir=root, loader='quilt', version_id='1.21')
        self.get.return_value = Mock(headers={})
        self.get.return_value.iter_content.return_value = [b'mod']
        payload = routes.InstallModPayload(
            instance_name='demo', source='curseforge', project_id='42',
            filename='forge-mc1.18.jar', download_url='https://example.org/mod.jar',
            version_loaders=['fabric'], version_game_versions=['1.21'],
        )
        with (patch.object(instances, 'get_instance', return_value=instance),
              patch.object(instances, 'is_running', return_value=False),
              patch.object(routes, 'start_task', side_effect=lambda fn, **kw: fn(Mock()))):
            routes.install_mod(payload)
        self.assertEqual((root / 'mods' / payload.filename).read_bytes(), b'mod')
        self.assertNotIn('X-PhantomX-Client-Token', self.get.call_args.kwargs['headers'])

    def test_game_starting_during_download_preserves_existing_mod(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        instance = SimpleNamespace(name='demo', game_dir=root, loader='fabric', version_id='1.21')
        target = root / 'mods' / 'example.jar'
        target.parent.mkdir()
        target.write_bytes(b'old')
        self.get.return_value = Mock(headers={})
        def download(**kwargs):
            yield b'new'
            self.enterContext(instances.preparation(instance))

        self.get.return_value.iter_content.side_effect = download
        with (patch.object(instances, 'get_instance', return_value=instance),
              self.assertRaises(instances.InstanceError)):
            marketplace.install_mod_task('demo', target.name, 'https://example.org/mod.jar', 'Example', 'modrinth', Mock())
        self.assertEqual(target.read_bytes(), b'old')
        self.assertEqual(list(target.parent.iterdir()), [target])

    def test_version_service_failure_maps_to_bad_gateway(self):
        self.get.side_effect = requests.Timeout()
        for source in ('modrinth', 'curseforge'):
            with self.assertRaises(HTTPException) as caught:
                routes.get_versions(source, '7', '1.21', 'fabric', '')
            self.assertEqual(caught.exception.status_code, 502)

    def test_compatibility_prefers_metadata_and_allows_fabric_on_quilt(self):
        instance = SimpleNamespace(name='demo', loader='quilt', version_id='1.21')
        marketplace.validate_mod_compat(instance, 'forge-mc1.18.jar', ['fabric'], ['1.21'])
        with self.assertRaises(ValueError):
            marketplace.validate_mod_compat(instance, 'forge-mc1.18.jar')
        with self.assertRaises(ValueError):
            marketplace.validate_mod_compat(instance, 'example.jar', ['fabric'], ['1.20'])
