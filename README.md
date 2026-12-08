# Instander / InstaKeep

A local Instagram downloader website with a Python backend. Run the whole app from this folder; no separate frontend server or paid API is needed.

## Start on Windows

Open a PowerShell terminal in this folder:

```powershell
.\run.ps1
```

If your terminal blocks PowerShell scripts, run these commands instead:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000 --no-access-log
```

Open **http://127.0.0.1:8000**. Paste a direct public Instagram link and choose Find media, then Download.

The same box accepts supported public Facebook photo, album, video, Reel, post, and share links. The backend resolves Facebook share redirects only through allowed Facebook hosts, tries gallery-dl for photos and yt-dlp for videos, and streams accessible media. Facebook may require authentication or block individual items even when publicly visible; no visitor credentials are used. A text-only post has no downloadable media in this version. ZIP downloads, MP3 conversion and caption export are not implemented.

The My library section stores a copy of each new download in the current browser using IndexedDB. Items expire 10 days after saving. The site removes expired items on load, when the tab becomes visible, and once per minute while it is visible. A browser cannot run this cleanup while the site is closed, so expired items are removed on the next visit. Deleting from the library cannot delete files already saved in the device's Downloads folder. The library is separate for each browser and device; clearing browser data can erase it. Storage may be unavailable or full, and large downloads require enough browser memory and storage. Files downloaded before this feature are not automatically imported.

## Download engines

- Reels and video links: yt-dlp, then gallery-dl, then Instaloader.
- Post links: gallery-dl, then Instaloader. yt-dlp is omitted here because it can leave still images out of mixed carousels.
- Stories and Highlights: Instaloader with an owner-configured Instagram session.

The yt-dlp and gallery-dl subprocesses ignore user configuration and do not load cookies or credentials. They are anonymous. The optional authenticated Instaloader path verifies that the account is public before returning files. No visitor is asked for Instagram credentials.

Direct `/p/`, `/reel/`, `/reels/`, `/tv/`, `/stories/username/id/` and `/stories/highlights/id/` links are accepted. Profile pages and shortened `/share/` links are unsupported.

Instagram can require login even for public posts, block a server IP, rate-limit extraction, or change its endpoints. Multiple libraries improve compatibility but do not guarantee that every public URL will resolve. Deleted posts and expired Stories are unavailable.

## Optional Instagram session

Copy `.env.example` to `.env`. Create a session locally, keeping it outside this repository:

```powershell
.\.venv\Scripts\python.exe -m instaloader --login YOUR_USERNAME --sessionfile C:\secure\instagram.session
```

Set `INSTAGRAM_USERNAME` and `INSTAGRAM_SESSION_FILE` in `.env` and restart the app. Never commit the session file or paste its contents into chat. A session may expire or need interactive verification. Use the exact session path created by Instaloader.

Set `DOWNLOAD_SIGNING_KEY` to a long random value for deployed or multi-worker use. A random process-local key is generated if it is blank.

Keep local secrets in the ignored `.env` file, and configure deployed secrets separately in Vercel project environment variables. The browser-side `web/config.js` is public and must never contain passwords, API keys, session cookies, or signing keys. If a real credential is committed or otherwise disclosed, revoke or rotate it with its provider; a subsequent commit or history rewrite cannot invalidate an exposed credential.

## Dependencies

`requirements.txt` contains the libraries used by this app. `requirements-optional.txt` contains the remaining requested scraping, browser and media processing tools, which are not needed or installed by default. No FFmpeg installation is needed for direct MP4 and image downloads. Audio conversion, browser extraction and editing are not part of this version.

The direct dependencies and their roles are:

| Library | Use in this project |
| --- | --- |
| yt-dlp | Extracts downloadable Reel and video links. |
| gallery-dl | Extracts photos, videos and carousel items. |
| Instaloader | Fallback for posts and the session-based Story/Highlight extractor. |
| FastAPI | Serves the website's API and static files. |
| Uvicorn | Runs the web server. |
| Pydantic | Validates incoming API requests. |
| HTTPX | Streams media from Instagram's CDN to the browser. |
| python-dotenv | Loads local configuration from `.env`. |
| Truststore | Verifies HTTPS using system certificates. |
| requests | HTTP dependency used by Instaloader and gallery-dl. |

Pydantic and requests are installed as dependencies of the listed packages. Other installed packages are transitive dependencies and are recorded in `requirements-lock.txt`. The optional libraries in `requirements-optional.txt` are not used by the current application.

Successful public post lookups are cached in server memory for 60 seconds to speed up repeated requests for the same link. File transfer speed still depends on Instagram, the host and the visitor's connection.

HTTPS verification uses the operating system certificate store through Truststore, including Windows-managed root certificates. Certificate verification is never disabled.

If the application reports an untrusted HTTPS certificate chain, ask IT for the trusted PEM CA bundle used by your network. Set `CUSTOM_CA_BUNDLE=C:/secure/company-ca.pem` in `.env`, then restart. Do not use an unverified certificate from an unknown source. This setting applies to all three extractors and file downloads.

Update core extractors when Instagram changes:

```powershell
.\.venv\Scripts\python.exe -m pip install -U yt-dlp gallery-dl instaloader
```

## Tests

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
node --check web/app.js
```

Tests use fixtures and mocks. A live test is required to establish availability for a particular Instagram link.

## Deploy to Vercel

The project has a Vercel FastAPI entry point in `app.py`, a `vercel.json` framework declaration, and a Python version file. Connect a Git repository containing this folder to Vercel and select the project root. Create a production environment variable named `DOWNLOAD_SIGNING_KEY` with a unique random value of at least 32 characters before deploying. Generate one locally with `python -c "import secrets; print(secrets.token_urlsafe(48))"`. Add the same value to Preview if using preview deployments. Never commit the key.

Vercel's Python functions support streaming, which this app uses for media, and the short in-memory cache makes repeat requests to the same warm instance faster. Instagram lookup times and CDN bandwidth still determine speed. Cache and throttling are per instance, not shared across the deployment. Configure shared rate limiting or Vercel WAF before sharing widely.

The optional Instaloader session file requires persistent secure storage accessible to the server; it is not provided by this setup on Vercel. Thus Stories and Highlights are not configured on a fresh Vercel deployment. Instagram may block or rate-limit Vercel's IP addresses. Test a live Reel, image, carousel and a file larger than 4.5 MB after deployment; a local test cannot verify Vercel's runtime, extraction subprocesses, or CDN access.

See [LIBRARIES.md](LIBRARIES.md) for what each installed dependency does.

## Other hosting

The Dockerfile deploys the complete Python app on port 8000. Run it behind HTTPS on a Python-capable host. Signed download links expire after 10 minutes; files are streamed from allowlisted Instagram CDNs without retaining them on the server. Resolution concurrency and requests are limited per process. Add shared rate limiting and bandwidth limits at the reverse proxy before offering an unrestricted public service.

For a separately hosted frontend, set `INSTAKEEP_API_BASE` in `web/config.js` to the backend HTTPS origin and set `ALLOWED_ORIGINS` on the backend to the frontend origin. The earlier Sites preview only hosts static frontend assets; it cannot execute this Python backend.

Only save media you own or have permission to download. Independent of Instagram and Meta.

## Flutter mobile app

The mobile migration is in [flutter_app](flutter_app/README.md). It uses this project's Python backend; see its README for Flutter setup, backend configuration, and Android build instructions.
