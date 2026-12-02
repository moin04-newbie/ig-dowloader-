"""HTTPS trust configuration for this application and extractor subprocesses."""
import os
from pathlib import Path
from dotenv import load_dotenv
import truststore


def configure_tls():
    root = Path(__file__).resolve().parent.parent
    load_dotenv(root / '.env')
    truststore.inject_into_ssl()
    configured = os.getenv('CUSTOM_CA_BUNDLE')
    if configured:
        certificate = Path(configured).expanduser()
        if not certificate.is_absolute():
            certificate = root / certificate
        if not certificate.is_file():
            raise RuntimeError('CUSTOM_CA_BUNDLE must point to an existing trusted PEM certificate bundle.')
        os.environ['SSL_CERT_FILE'] = str(certificate)
        os.environ['REQUESTS_CA_BUNDLE'] = str(certificate)
