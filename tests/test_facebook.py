import unittest
from types import SimpleNamespace
from unittest.mock import patch
from fastapi import HTTPException
from fastapi.testclient import TestClient
from backend import main, providers


class FacebookTests(unittest.TestCase):
    def setUp(self):
        main.REQUESTS.clear()
        main.MEDIA_CACHE.clear()
        self.client = TestClient(main.app)

    def test_direct_urls_and_tracking_parameters(self):
        cases = {
            'https://facebook.com/reel/123/?tracking=x': 'https://www.facebook.com/reel/123/',
            'https://facebook.com/watch/?v=123&tracking=x': 'https://www.facebook.com/watch/?v=123',
            'https://facebook.com/photo/?fbid=123': 'https://www.facebook.com/photo/?fbid=123',
            'https://facebook.com/person/posts/abc': 'https://www.facebook.com/person/posts/abc',
            'https://fb.watch/abc/': 'https://fb.watch/abc/',
            'https://facebook.com/share/v/abc/': 'https://facebook.com/share/v/abc/',
        }
        for supplied, expected in cases.items():
            self.assertEqual(main.parse_link(supplied), ('facebook', expected))

    def test_rejects_untrusted_url_and_redirect(self):
        for url in ('https://facebook.com.evil.test/reel/123/', 'https://facebook.com@evil.test/reel/123/', 'https://facebook.com:8080/reel/123/', 'https://facebook.com/flx/warn/?u=evil'):
            with self.assertRaises(HTTPException):
                main.parse_link(url)
        response = SimpleNamespace(status_code=302, headers={'location':'http://127.0.0.1/admin'})
        with patch.object(main.httpx, 'get', return_value=response):
            with self.assertRaises(HTTPException):
                main.resolve_facebook_redirect('https://fb.watch/abc/')

    def test_share_redirect_and_resolve(self):
        response = SimpleNamespace(status_code=302, headers={'location':'https://www.facebook.com/reel/123/?tracking=discard'})
        media = {'engine':'gallery-dl','author':'Creator','items':[{'url':'https://scontent.fbcdn.net/v.mp4','type':'video','extension':'mp4','preview':None}]}
        with patch.object(main.httpx, 'get', return_value=response), patch.object(main, 'resolve_public', return_value=media) as extractor:
            result = self.client.post('/api/resolve', json={'url':'https://facebook.com/share/v/abc/'})
        self.assertEqual(result.status_code, 200)
        self.assertEqual(extractor.call_args.args[0], 'https://www.facebook.com/reel/123/')
        self.assertEqual(main.verify_media(result.json()['items'][0]['token'])['url'], 'https://scontent.fbcdn.net/v.mp4')

    def test_facebook_photo_uses_gallery_first(self):
        expected = {'items': [1]}
        with patch.object(providers, 'extract_gallery', return_value=expected), patch.object(providers, 'extract_ytdlp') as video:
            self.assertEqual(providers.resolve_public('https://www.facebook.com/photo/?fbid=123', main.safe_media_url), expected)
            video.assert_not_called()

    def test_unavailable_facebook_returns_clear_error(self):
        with patch.object(main, 'resolve_public', return_value=None):
            result = self.client.post('/api/resolve', json={'url':'https://facebook.com/reel/123/'})
        self.assertEqual(result.status_code, 502)
        self.assertIn('Facebook', result.json()['detail'])


if __name__ == '__main__':
    unittest.main()
