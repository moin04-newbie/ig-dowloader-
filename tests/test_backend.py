import unittest
from types import SimpleNamespace
from unittest.mock import patch
from fastapi import HTTPException
from fastapi.testclient import TestClient
from backend import main


class DownloaderTests(unittest.TestCase):
    def setUp(self):
        main.REQUESTS.clear()
        main.MEDIA_CACHE.clear()
        self.client = TestClient(main.app)
        self.fallback = patch.object(main, 'resolve_public', return_value=None)
        self.fallback.start()
        self.addCleanup(self.fallback.stop)

    def test_supported_links(self):
        self.assertEqual(main.parse_link('https://www.instagram.com/reel/ABC_123/?igsh=x'), ('post', 'ABC_123'))
        self.assertEqual(main.parse_link('instagram.com/stories/person/123/'), ('story', ('person', 123)))
        self.assertEqual(main.parse_link('https://instagram.com/stories/highlights/123/'), ('highlight', 123))

    def test_reject_untrusted_hosts_and_profiles(self):
        for url in ['https://instagram.com.evil.test/p/a/', 'https://instagram.com@evil.test/p/a/', 'https://127.0.0.1/p/a/', 'https://instagram.com/person/', 'https://instagram.com:8000/p/a/']:
            with self.assertRaises(HTTPException):
                main.parse_link(url)

    def test_signed_download_integrity_and_expiry(self):
        token = main.sign_media('https://scontent.cdninstagram.com/photo.jpg', 'photo.jpg')
        self.assertEqual(main.verify_media(token)['filename'], 'photo.jpg')
        with self.assertRaises(HTTPException):
            main.verify_media(token + 'x')
        with patch.object(main.time, 'time', return_value=main.time.time() + 700):
            with self.assertRaises(HTTPException):
                main.verify_media(token)
        with self.assertRaises(HTTPException):
            main.sign_media('https://127.0.0.1/private', 'photo.jpg')

    def test_public_post_resolution_and_download_token(self):
        post = SimpleNamespace(owner_profile=SimpleNamespace(is_private=False), owner_username='creator', typename='GraphImage', is_video=False, url='https://scontent.cdninstagram.com/photo.jpg')
        with patch.object(main, 'loader', return_value=SimpleNamespace(context=None)), patch.object(main.instaloader.Post, 'from_shortcode', return_value=post):
            response = self.client.post('/api/resolve', json={'url':'https://instagram.com/p/ABC/'})
        self.assertEqual(response.status_code, 200)
        item = response.json()['items'][0]
        self.assertEqual(main.verify_media(item['token'])['filename'], 'instakeep-ABC-1.jpg')

    def test_private_posts_are_denied(self):
        post = SimpleNamespace(owner_profile=SimpleNamespace(is_private=True))
        with patch.object(main, 'loader', return_value=SimpleNamespace(context=None)), patch.object(main.instaloader.Post, 'from_shortcode', return_value=post):
            response = self.client.post('/api/resolve', json={'url':'https://instagram.com/p/ABC/'})
        self.assertEqual(response.status_code, 403)

    def test_stories_explain_missing_session(self):
        with patch.object(main, 'loader', return_value=SimpleNamespace(context=SimpleNamespace(is_logged_in=False))):
            response = self.client.post('/api/resolve', json={'url':'https://instagram.com/stories/person/123/'})
        self.assertEqual(response.status_code, 503)
        self.assertIn('session', response.json()['detail'])

    def test_file_is_streamed_with_attachment_header(self):
        class FakeResponse:
            status_code = 200
            headers = {'content-type':'image/jpeg'}
            async def aiter_bytes(self):
                yield b'image-content'
            async def aclose(self):
                pass
        class FakeClient:
            def __init__(self, **kwargs):
                pass
            def build_request(self, *args):
                return None
            async def send(self, *args, **kwargs):
                return FakeResponse()
            async def aclose(self):
                pass
        token = main.sign_media('https://scontent.cdninstagram.com/photo.jpg', 'photo.jpg')
        with patch.object(main.httpx, 'AsyncClient', FakeClient):
            response = self.client.get('/api/download', params={'token':token})
        self.assertEqual(response.content, b'image-content')
        self.assertEqual(response.headers['content-disposition'], 'attachment; filename="photo.jpg"')

    def test_invalid_download_and_static_page(self):
        self.assertEqual(self.client.get('/api/download?token=invalid').status_code, 400)
        self.assertEqual(self.client.get('/').status_code, 200)

    def test_rate_limit(self):
        with patch.object(main, 'loader', return_value=SimpleNamespace(context=SimpleNamespace(is_logged_in=False))):
            for _ in range(6):
                self.client.post('/api/resolve', json={'url':'https://instagram.com/stories/person/123/'})
            response = self.client.post('/api/resolve', json={'url':'https://instagram.com/stories/person/123/'})
        self.assertEqual(response.status_code, 429)


if __name__ == '__main__':
    unittest.main()
