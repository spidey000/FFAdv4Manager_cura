"""Regression coverage for cache headers on the bridge's UI and API responses."""
from pathlib import Path
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from server import ad4_bridge as bridge


class StaticCacheHeaderTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tempdir = tempfile.TemporaryDirectory()
        root = Path(cls.tempdir.name)
        (root / 'index.html').write_text('<html>test</html>', encoding='utf-8')
        (root / 'app.js').write_text('window.test = true;', encoding='utf-8')
        cls.dist_patch = patch.object(bridge, 'DIST', root)
        cls.dist_patch.start()
        cls.httpd = ThreadingHTTPServer(('127.0.0.1', 0), bridge.Handler)
        cls.thread = threading.Thread(target=cls.httpd.serve_forever, daemon=True)
        cls.thread.start()
        cls.base_url = 'http://127.0.0.1:' + str(cls.httpd.server_address[1])

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()
        cls.thread.join(timeout=3)
        cls.dist_patch.stop()
        cls.tempdir.cleanup()

    def headers_for(self, path):
        with urlopen(self.base_url + path, timeout=3) as response:
            return response.headers

    def test_static_ui_responses_are_private_and_not_cached(self):
        for path in ('/', '/app.js'):
            with self.subTest(path=path):
                cache_headers = self.headers_for(path).get_all('Cache-Control')
                self.assertEqual(cache_headers, ['private, no-store'])

    def test_api_json_retains_single_no_store_header(self):
        headers = self.headers_for('/api/printer/session')
        self.assertEqual(headers.get_content_type(), 'application/json')
        self.assertEqual(headers.get_all('Cache-Control'), ['no-store'])

    def test_static_revalidation_response_cannot_keep_a_stale_bundle(self):
        modified = self.headers_for('/app.js').get('Last-Modified')
        request = Request(self.base_url + '/app.js', headers={'If-Modified-Since': modified})
        with self.assertRaises(HTTPError) as response:
            urlopen(request, timeout=3)
        self.assertEqual(response.exception.code, 304)
        self.assertEqual(response.exception.headers.get_all('Cache-Control'), ['private, no-store'])


if __name__ == '__main__':
    unittest.main()
