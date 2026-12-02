import subprocess
import unittest
from unittest.mock import patch
from backend import main, providers
from fastapi.testclient import TestClient

CDN = 'https://scontent.cdninstagram.com/'


class ProviderTests(unittest.TestCase):
    def test_ytdlp_uses_direct_progressive_mp4(self):
        fixture = {'uploader_id':'creator', 'url':CDN + 'reel.mp4', 'ext':'mp4', 'protocol':'https', 'thumbnail':CDN + 'thumb.jpg'}
        with patch.object(providers, 'run_json', return_value=fixture):
            media = providers.extract_ytdlp('https://instagram.com/reel/ABC/', main.safe_media_url)
        self.assertEqual(media['items'][0]['url'], CDN + 'reel.mp4')
        self.assertEqual(media['engine'], 'yt-dlp')

    def test_segmented_streams_are_not_returned_as_files(self):
        fixture = {'url':CDN + 'manifest.mpd', 'protocol':'http_dash_segments', 'ext':'mp4'}
        with patch.object(providers, 'run_json', return_value=fixture):
            with self.assertRaises(RuntimeError):
                providers.extract_ytdlp('https://instagram.com/reel/ABC/', main.safe_media_url)

    def test_gallery_preserves_mixed_carousel_and_rejects_external_urls(self):
        fixture = [[2, {}], [3, CDN + 'photo.jpg', {'extension':'jpg', 'user':{'username':'creator'}}], [3, CDN + 'video.mp4', {'extension':'mp4'}], [3, 'https://evil.test/file.jpg', {'extension':'jpg'}]]
        with patch.object(providers, 'run_json', return_value=fixture):
            media = providers.extract_gallery('https://instagram.com/p/ABC/', main.safe_media_url)
        self.assertEqual([i['type'] for i in media['items']], ['image', 'video'])
        self.assertEqual(media['author'], 'creator')

    def test_timeout_moves_to_the_next_provider(self):
        result = {'items':[{'url':CDN + 'video.mp4'}]}
        with patch.object(providers, 'extract_ytdlp', side_effect=subprocess.TimeoutExpired('yt-dlp', 25)), patch.object(providers, 'extract_gallery', return_value=result):
            self.assertEqual(providers.resolve_public('https://instagram.com/reel/ABC/', main.safe_media_url), result)

    def test_all_extractors_fail_returns_control_to_instaloader(self):
        with patch.object(providers, 'extract_ytdlp', side_effect=RuntimeError()), patch.object(providers, 'extract_gallery', side_effect=RuntimeError()):
            self.assertIsNone(providers.resolve_public('https://instagram.com/reel/ABC/', main.safe_media_url))

    def test_certificate_failure_is_reported_separately(self):
        with patch.object(providers, 'extract_ytdlp', side_effect=providers.ProviderCertificateError()), patch.object(providers, 'extract_gallery', side_effect=RuntimeError()):
            with self.assertRaises(providers.ProviderCertificateError):
                providers.resolve_public('https://instagram.com/reel/ABC/', main.safe_media_url)
        main.REQUESTS.clear()
        with patch.object(main, 'resolve_public', side_effect=providers.ProviderCertificateError()):
            response = TestClient(main.app).post('/api/resolve', json={'url':'https://instagram.com/reel/ABC/'})
        self.assertEqual(response.status_code, 503)
        self.assertIn('CUSTOM_CA_BUNDLE', response.json()['detail'])

    def test_resolve_endpoint_signs_provider_results(self):
        main.REQUESTS.clear()
        main.MEDIA_CACHE.clear()
        fixture = {'author':'creator', 'engine':'yt-dlp', 'items':[{'type':'video', 'extension':'mp4', 'url':CDN + 'video.mp4', 'preview':None}]}
        with patch.object(main, 'resolve_public', return_value=fixture):
            response = TestClient(main.app).post('/api/resolve', json={'url':'https://instagram.com/reel/ABC/?tracking=discard'})
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data['engine'], 'yt-dlp')
        self.assertEqual(main.verify_media(data['items'][0]['token'])['url'], CDN + 'video.mp4')

    def test_repeated_lookup_uses_short_lived_cache(self):
        main.REQUESTS.clear()
        main.MEDIA_CACHE.clear()
        fixture = {'author':'creator', 'engine':'yt-dlp', 'items':[{'type':'video', 'extension':'mp4', 'url':CDN + 'video.mp4', 'preview':None}]}
        client = TestClient(main.app)
        with patch.object(main, 'resolve_public', return_value=fixture) as extract:
            for _ in range(2):
                response = client.post('/api/resolve', json={'url':'https://instagram.com/reel/CACHE/'})
                self.assertEqual(response.status_code, 200)
            self.assertEqual(extract.call_count, 1)
            with patch.object(main.time, 'monotonic', return_value=main.time.monotonic() + 61):
                client.post('/api/resolve', json={'url':'https://instagram.com/reel/CACHE/'})
            self.assertEqual(extract.call_count, 2)


if __name__ == '__main__':
    unittest.main()
