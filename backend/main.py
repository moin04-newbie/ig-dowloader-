"""Public Instagram media resolver. No paid API or visitor credentials required."""
from backend.tls import configure_tls
configure_tls()

import base64
import hashlib
import hmac
import json
import logging
import os
import re
import secrets
import threading
import time
from itertools import islice
from pathlib import Path
from urllib.parse import urlparse, parse_qs, urlencode, urljoin
from dotenv import load_dotenv
from backend.providers import resolve_public, ProviderCertificateError

import httpx
import instaloader
from fastapi import FastAPI, HTTPException, Request, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / '.env')
configured_key = os.getenv('DOWNLOAD_SIGNING_KEY')
if os.getenv('VERCEL') and (not configured_key or len(configured_key) < 32):
    raise RuntimeError('Set DOWNLOAD_SIGNING_KEY to a random value of at least 32 characters in Vercel.')
SECRET = (configured_key or secrets.token_hex(32)).encode()
log = logging.getLogger(__name__)
SLOTS = threading.BoundedSemaphore(2)
RATE_LOCK = threading.Lock()
REQUESTS = {}
MEDIA_CACHE = {}
CACHE_LOCK = threading.Lock()
CACHE_TTL = 60
app = FastAPI(title='InstaKeep')
origins = [x.strip() for x in os.getenv('ALLOWED_ORIGINS', '').split(',') if x.strip()]
if origins:
    app.add_middleware(CORSMiddleware, allow_origins=origins, allow_methods=['GET', 'POST'], allow_headers=['Content-Type'])


class ResolveRequest(BaseModel):
    url: str = Field(min_length=1, max_length=2048)


def parse_link(value):
    value = value.strip()
    if not value.startswith(('https://', 'http://')):
        value = 'https://' + value
    parsed = urlparse(value)
    try:
        port = parsed.port
    except ValueError:
        raise HTTPException(400, 'Invalid Instagram link.')
    if parsed.scheme not in ('https', 'http') or parsed.username or parsed.password or port:
        raise HTTPException(400, 'Paste a valid Instagram or Facebook link.')
    if parsed.hostname in ('facebook.com', 'www.facebook.com', 'm.facebook.com', 'web.facebook.com', 'fb.watch', 'www.fb.watch'):
        return 'facebook', normalize_facebook(value)
    if parsed.hostname not in ('instagram.com', 'www.instagram.com', 'm.instagram.com'):
        raise HTTPException(400, 'Paste a valid Instagram or Facebook link.')
    match = re.fullmatch(r'/(p|reel|reels|tv)/([A-Za-z0-9_-]+)/?', parsed.path)
    if match:
        return 'post', match[2]
    match = re.fullmatch(r'/stories/highlights/([0-9]+)/?', parsed.path)
    if match:
        return 'highlight', int(match[1])
    match = re.fullmatch(r'/stories/([A-Za-z0-9._]+)/([0-9]+)/?', parsed.path)
    if match:
        return 'story', (match[1], int(match[2]))
    raise HTTPException(400, 'Use a direct post, Reel, Story or Highlight link. Profile and share-shortcut links are not supported.')


def normalize_facebook(value, allow_share=True):
    parsed = urlparse(value)
    try:
        valid = parsed.scheme in ('https', 'http') and parsed.hostname in ('facebook.com', 'www.facebook.com', 'm.facebook.com', 'web.facebook.com', 'fb.watch', 'www.fb.watch') and not parsed.username and not parsed.password and not parsed.port
    except ValueError:
        valid = False
    if not valid:
        raise HTTPException(400, 'Invalid Facebook link.')
    path = parsed.path
    short = parsed.hostname in ('fb.watch', 'www.fb.watch')
    is_share = short or bool(re.fullmatch(r'/share/(?:p|r|v)/[A-Za-z0-9_-]+/?', path))
    if is_share:
        if not allow_share or (short and not re.fullmatch(r'/[A-Za-z0-9_-]+/?', path)):
            raise HTTPException(400, 'Unsupported Facebook share link.')
        return 'https://' + parsed.hostname + path
    query = parse_qs(parsed.query)
    clean = {}
    for key in ('v', 'fbid', 'id', 'set', 'story_fbid'):
        if key in query:
            candidate = query[key][0]
            if not re.fullmatch(r'[A-Za-z0-9_.:-]{1,120}', candidate):
                raise HTTPException(400, 'Invalid Facebook link.')
            clean[key] = candidate
    direct = (
        re.fullmatch(r'/reel/\d+/?', path)
        or re.fullmatch(r'/(?:[A-Za-z0-9._-]+/)?videos/(?:[A-Za-z0-9._-]+/)?\d+/?', path)
        or re.fullmatch(r'/[A-Za-z0-9._-]+/posts/[A-Za-z0-9._-]+/?', path)
        or (re.fullmatch(r'/watch/?', path) and 'v' in clean)
        or (re.fullmatch(r'/photo(?:\.php)?/?', path) and 'fbid' in clean)
        or (path == '/permalink.php' and 'story_fbid' in clean and 'id' in clean)
        or (re.fullmatch(r'/media/set/?', path) and 'set' in clean)
    )
    if not direct:
        raise HTTPException(400, 'Use a direct Facebook post, photo, video, Reel, album or share link.')
    return 'https://www.facebook.com' + path + ('?' + urlencode(clean) if clean else '')


def resolve_facebook_redirect(url):
    # Follow only redirects to explicitly trusted Facebook hosts; never forward credentials.
    for _ in range(4):
        parsed = urlparse(url)
        if parsed.hostname not in ('fb.watch', 'www.fb.watch') and not parsed.path.startswith('/share/'):
            return normalize_facebook(url, allow_share=False)
        try:
            response = httpx.get(url, follow_redirects=False, timeout=12, headers={'User-Agent': 'Mozilla/5.0'})
        except httpx.HTTPError:
            raise HTTPException(502, 'Could not open this Facebook share link. Try copying the direct post link.')
        location = response.headers.get('location')
        if response.status_code not in (301, 302, 303, 307, 308) or not location:
            raise HTTPException(502, 'Facebook did not provide a direct link. Try copying the post link again.')
        url = normalize_facebook(urljoin(url, location))
    raise HTTPException(400, 'Too many Facebook redirects.')


def safe_media_url(value):
    try:
        parsed = urlparse(value)
        host = parsed.hostname or ''
        return parsed.scheme == 'https' and not parsed.username and not parsed.password and parsed.port in (None, 443) and any(host == suffix or host.endswith('.' + suffix) for suffix in ('cdninstagram.com', 'fbcdn.net'))
    except (ValueError, TypeError):
        return False


def sign_media(url, filename):
    if not safe_media_url(url):
        raise HTTPException(502, 'Instagram returned an unsupported media address.')
    raw = json.dumps({'url': url, 'filename': filename, 'exp': int(time.time()) + 600}, separators=(',', ':')).encode()
    data = base64.urlsafe_b64encode(raw).decode().rstrip('=')
    sig = hmac.new(SECRET, data.encode(), hashlib.sha256).hexdigest()
    return data + '.' + sig


def verify_media(token):
    try:
        data, sig = token.rsplit('.', 1)
        expected = hmac.new(SECRET, data.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(sig, expected):
            raise ValueError()
        payload = json.loads(base64.urlsafe_b64decode(data + '=' * (-len(data) % 4)))
        if payload['exp'] < time.time() or not safe_media_url(payload['url']):
            raise ValueError()
        return payload
    except (ValueError, KeyError, TypeError):
        raise HTTPException(400, 'This download link expired or is invalid. Paste the Instagram link again.')


def loader():
    client = instaloader.Instaloader(quiet=True, max_connection_attempts=1, request_timeout=20)
    username = os.getenv('INSTAGRAM_USERNAME')
    session = os.getenv('INSTAGRAM_SESSION_FILE')
    if username and session:
        client.load_session_from_file(username, session)
    return client


def media_item(item, index, prefix):
    video = item.is_video
    url = item.video_url if video else (item.display_url if hasattr(item, 'display_url') else item.url)
    filename = f'instakeep-{prefix}-{index}.{ "mp4" if video else "jpg" }'
    return {'type': 'video' if video else 'image', 'preview': item.display_url if hasattr(item, 'display_url') else item.url, 'token': sign_media(url, filename), 'filename': filename}


def resolve_cached(url):
    now = time.monotonic()
    with CACHE_LOCK:
        cached = MEDIA_CACHE.get(url)
        if cached and now - cached[0] < CACHE_TTL:
            return cached[1]
        for key, (created, _) in list(MEDIA_CACHE.items()):
            if now - created >= CACHE_TTL:
                del MEDIA_CACHE[key]
    result = resolve_public(url, safe_media_url)
    if result:
        with CACHE_LOCK:
            if len(MEDIA_CACHE) >= 100:
                del MEDIA_CACHE[next(iter(MEDIA_CACHE))]
            MEDIA_CACHE[url] = (time.monotonic(), result)
    return result


@app.get('/api/health')
def health():
    return {'status': 'ready', 'storiesConfigured': bool(os.getenv('INSTAGRAM_USERNAME') and os.getenv('INSTAGRAM_SESSION_FILE'))}


@app.post('/api/resolve')
def resolve(body: ResolveRequest, request: Request):
    kind, identifier = parse_link(body.url)
    ip = request.client.host if request.client else 'unknown'
    now = time.monotonic()
    with RATE_LOCK:
        # Bounded, process-local throttle. Put a shared rate limiter at the proxy for multiple workers.
        for key in list(REQUESTS):
            if now - REQUESTS[key][-1] > 60:
                del REQUESTS[key]
        hits = [t for t in REQUESTS.get(ip, []) if now - t < 60]
        if len(hits) >= 6 or (ip not in REQUESTS and len(REQUESTS) >= 10000):
            raise HTTPException(429, 'Too many requests. Wait one minute and try again.')
        REQUESTS[ip] = hits + [now]
    if not SLOTS.acquire(blocking=False):
        raise HTTPException(503, 'The downloader is busy. Please try again shortly.')
    try:
        if kind == 'facebook':
            facebook_url = resolve_facebook_redirect(identifier)
            public = resolve_cached(facebook_url)
            if not public:
                raise HTTPException(502, 'Facebook could not return this media. It may be private, require login, or be temporarily unavailable.')
            media = []
            for i, item in enumerate(public['items']):
                filename = f'facebook-{hashlib.sha256(facebook_url.encode()).hexdigest()[:12]}-{i + 1}.{item["extension"]}'
                media.append({'type': item['type'], 'preview': item['preview'], 'token': sign_media(item['url'], filename), 'filename': filename})
            return {'author': public['author'], 'items': media, 'engine': public['engine'], 'platform': 'facebook'}
        if kind == 'post':
            # Canonicalize before invoking external libraries; discard tracking queries.
            route = 'reel' if '/reel' in body.url else 'tv' if '/tv/' in body.url else 'p'
            public = resolve_cached(f'https://www.instagram.com/{route}/{identifier}/')
            if public:
                media = []
                for i, item in enumerate(public['items']):
                    filename = f'instakeep-{identifier}-{i + 1}.{item["extension"]}'
                    media.append({'type': item['type'], 'preview': item['preview'], 'token': sign_media(item['url'], filename), 'filename': filename})
                return {'author': public['author'], 'items': media, 'engine': public['engine']}
        client = loader()
        if kind == 'post':
            post = instaloader.Post.from_shortcode(client.context, identifier)
            if post.owner_profile.is_private:
                raise HTTPException(403, 'Only public accounts are supported.')
            items = list(post.get_sidecar_nodes()) if post.typename == 'GraphSidecar' else [post]
            return {'author': post.owner_username, 'items': [media_item(item, i + 1, identifier) for i, item in enumerate(items)], 'engine': 'instaloader'}
        if not client.context.is_logged_in:
            raise HTTPException(503, 'Stories and Highlights require a server Instagram session. The site owner has not configured it yet.')
        if kind == 'story':
            username, media_id = identifier
            profile = instaloader.Profile.from_username(client.context, username)
            if profile.is_private:
                raise HTTPException(403, 'Only public accounts are supported.')
            items = [item for story in client.get_stories(userids=[profile.userid]) for item in story.get_items() if item.mediaid == media_id]
        else:
            highlight = instaloader.Highlight(client.context, {'id': str(identifier)})
            profile = highlight.owner_profile
            if profile.is_private:
                raise HTTPException(403, 'Only public accounts are supported.')
            items = list(islice(highlight.get_items(), 100))
        if not items:
            raise HTTPException(404, 'This Story is unavailable or has expired.')
        return {'author': profile.username, 'items': [media_item(item, i + 1, str(identifier)) for i, item in enumerate(items)]}
    except HTTPException:
        raise
    except ProviderCertificateError:
        raise HTTPException(503, 'The server cannot verify Instagram’s HTTPS certificate. The site owner must configure a trusted CA bundle (CUSTOM_CA_BUNDLE) or fix the network certificate chain.')
    except instaloader.exceptions.LoginRequiredException:
        raise HTTPException(503, 'Instagram requires a server session for this content. Contact the site owner.')
    except instaloader.exceptions.InstaloaderException:
        raise HTTPException(502, 'Instagram could not return this media. Check that it is public and still available. Instagram may be limiting requests.')
    except Exception:
        log.error('Resolution failed; check server configuration or update the extractors.')
        raise HTTPException(502, 'The media could not be retrieved. Try again later or contact the site owner.')
    finally:
        SLOTS.release()


@app.get('/api/download')
async def download(token: str = Query(max_length=10000)):
    payload = verify_media(token)
    client = httpx.AsyncClient(timeout=30, follow_redirects=False)
    try:
        response = await client.send(client.build_request('GET', payload['url']), stream=True)
        if response.status_code != 200 or not response.headers.get('content-type', '').startswith(('image/', 'video/')):
            await response.aclose()
            await client.aclose()
            raise HTTPException(502, 'The media is no longer available. Resolve the Instagram link again.')
    except httpx.HTTPError:
        await client.aclose()
        raise HTTPException(502, 'Could not reach the media server. Please try again.')

    async def stream():
        try:
            async for chunk in response.aiter_bytes():
                yield chunk
        finally:
            await response.aclose()
            await client.aclose()
    return StreamingResponse(stream(), media_type=response.headers['content-type'], headers={'Content-Disposition': f'attachment; filename="{payload["filename"]}"', 'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff'})


app.mount('/', StaticFiles(directory=ROOT / 'web', html=True), name='website')
