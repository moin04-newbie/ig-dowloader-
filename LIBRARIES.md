# Libraries used by this application

The application installs the packages in requirements.txt. Transitive dependencies are installed automatically.

| Library | Purpose |
| --- | --- |
| FastAPI | HTTP routes and serving the website. |
| Uvicorn | Runs the app locally and in a container; Vercel supplies its own ASGI runtime. |
| Pydantic | Validates incoming Instagram link requests; installed by FastAPI. |
| yt-dlp | Resolves public Reels and video links to a direct MP4 when available. |
| gallery-dl | Resolves available images, videos, and carousel entries. |
| Instaloader | Fallback for posts and session-based Stories and Highlights. |
| HTTPX | Streams the media from the CDN to the visitor. |
| Requests | Used by Instaloader and gallery-dl for HTTP requests. |
| python-dotenv | Loads local configuration from .env. |
| Truststore | Validates TLS certificates using the system trust store. |

Python's standard library also supplies subprocess execution, JSON handling, signing, concurrency, URL parsing, and caching. No FFmpeg or browser automation is needed for the currently implemented direct file downloads. The optional packages in requirements-optional.txt are not imported or needed by the application.
