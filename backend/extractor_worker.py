"""CLI entrypoint that uses the OS certificate store before loading extractors."""
import runpy
import sys
from backend.tls import configure_tls

configure_tls()
module = sys.argv[1]
if module not in ('yt_dlp', 'gallery_dl'):
    raise SystemExit('Unsupported extractor')
sys.argv = [module, *sys.argv[2:]]
runpy.run_module(module, run_name='__main__')
