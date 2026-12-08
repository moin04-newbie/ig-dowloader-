"""Isolated, anonymous extractors. Never load browser cookies or user config."""
import json
import logging
import os
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlparse

log = logging.getLogger(__name__)
PROVIDER_TIMEOUT = 25


class ProviderCertificateError(RuntimeError):
    pass


def has_certificate_error(text):
    text = text.lower()
    return any(message in text for message in ('certificate_verify_failed', 'certificate verify failed', 'certificate chain', 'root certificate', 'sslcertverificationerror'))


def run_json(module, arguments):
    completed = subprocess.run(
        [sys.executable, '-m', 'backend.extractor_worker', module, *arguments],
        capture_output=True, text=True, encoding='utf-8', errors='replace',
        timeout=PROVIDER_TIMEOUT, check=False,
        cwd=Path(__file__).resolve().parent.parent,
        creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0,
    )
    if has_certificate_error(completed.stderr) or (len(completed.stdout) < 10000 and has_certificate_error(completed.stdout)):
        raise ProviderCertificateError('The HTTPS certificate chain is not trusted')
    if completed.returncode:
        # Avoid logging extractor stderr: it can contain signed media addresses.
        raise RuntimeError(f'{module} could not extract this link')
    if len(completed.stdout) > 4_000_000:
        raise RuntimeError('Extractor response exceeded its size limit')
    return json.loads(completed.stdout)


def extract_ytdlp(url, allow_url):
    data = run_json('yt_dlp', [
        '--ignore-config', '--dump-single-json', '--skip-download',
        '--compat-options', 'no-certifi',
        '--no-warnings', '--quiet', '--socket-timeout', '12',
        '--retries', '0', '--extractor-retries', '0',
        '--playlist-end', '100', '--format', 'best[ext=mp4]/best',
        *(['--use-extractors', 'Facebook,FacebookReel'] if 'facebook.com' in (urlparse(url).hostname or '') else []),
        '--', url,
    ])
    entries = data.get('entries') or [data]
    items = []
    for entry in entries[:100]:
        if not entry or not allow_url(entry.get('url', '')):
            continue
        # Only directly downloadable files; segmented streams need a separate muxing job.
        if entry.get('protocol', 'https') not in ('http', 'https'):
            continue
        if entry.get('ext', 'mp4') != 'mp4':
            continue
        items.append({
            'url': entry['url'], 'type': 'video', 'extension': 'mp4',
            'preview': entry.get('thumbnail') if allow_url(entry.get('thumbnail') or '') else None,
        })
    if not items:
        raise RuntimeError('No directly downloadable video was returned')
    return {'author': data.get('uploader_id') or data.get('channel') or data.get('uploader') or 'Unknown', 'items': items, 'engine': 'yt-dlp'}


def extract_gallery(url, allow_url):
    messages = run_json('gallery_dl', [
        '--config-ignore', '--dump-json', '--range', '1-100',
        '-o', 'extractor.retries=0', '-o', 'extractor.timeout=12',
        '--', url,
    ])
    items, author = [], 'Unknown'
    for message in messages:
        if not isinstance(message, list) or len(message) != 3 or message[0] != 3:
            continue
        media_url, metadata = message[1], message[2]
        if not allow_url(media_url):
            continue
        extension = str(metadata.get('extension', '')).lower()
        if extension not in ('jpg', 'jpeg', 'png', 'webp', 'mp4'):
            continue
        user = metadata.get('user') or metadata.get('owner') or {}
        if isinstance(user, dict):
            if user.get('is_private') is True:
                raise RuntimeError('Private accounts are not supported')
            author = user.get('username') or author
        preview = metadata.get('thumbnail') or metadata.get('display_url')
        if not preview or not allow_url(preview):
            preview = media_url if extension != 'mp4' else None
        items.append({'url': media_url, 'type': 'video' if extension == 'mp4' else 'image', 'extension': extension, 'preview': preview})
    if not items:
        raise RuntimeError('No downloadable photos or videos were returned')
    return {'author': author, 'items': items, 'engine': 'gallery-dl'}


def resolve_public(url, allow_url):
    # Gallery first for /p/: yt-dlp can omit still images from mixed carousels.
    path = urlparse(url).path
    facebook = (urlparse(url).hostname or '').endswith('facebook.com')
    gallery_first = path.startswith('/p/') or (facebook and (path.startswith('/photo') or path.startswith('/media/set') or '/posts/' in path))
    providers = (('gallery-dl', extract_gallery), ('yt-dlp', extract_ytdlp)) if facebook and gallery_first else (('gallery-dl', extract_gallery),) if gallery_first else (('yt-dlp', extract_ytdlp), ('gallery-dl', extract_gallery))
    certificate_error = False
    for name, provider in providers:
        try:
            return provider(url, allow_url)
        except ProviderCertificateError:
            certificate_error = True
        except (RuntimeError, ValueError, OSError, subprocess.TimeoutExpired) as exc:
            log.info('%s unavailable (%s); trying next extractor', name, type(exc).__name__)
    if certificate_error:
        raise ProviderCertificateError('No extractor could resolve media; HTTPS certificate validation failed')
    return None
