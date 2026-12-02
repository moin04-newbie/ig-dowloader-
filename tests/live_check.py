"""Manual live smoke check. Run only against media the user supplies."""
import json
import sys
from pathlib import Path
import httpx

base = 'http://127.0.0.1:8000'
with httpx.Client(timeout=120) as client:
    response = client.post(base + '/api/resolve', json={'url':sys.argv[1]})
    if response.status_code != 200:
        print(json.dumps({'resolve_status':response.status_code, 'error':response.json().get('detail')}))
        sys.exit(1)
    data = response.json()
    item = data['items'][0]
    folder = Path('downloads')
    folder.mkdir(exist_ok=True)
    path = folder / item['filename']
    size = 0
    with client.stream('GET', base + '/api/download', params={'token':item['token']}) as media:
        if media.status_code != 200:
            media.read()
            print(json.dumps({'resolve_status':200, 'download_status':media.status_code, 'error':media.json().get('detail')}))
            sys.exit(1)
        with path.open('wb') as output:
            for chunk in media.iter_bytes():
                size += len(chunk)
                if size > 100_000_000:
                    raise RuntimeError('Live test exceeded 100 MB; download stopped')
                output.write(chunk)
    print(json.dumps({'resolve_status':200, 'download_status':200, 'engine':data.get('engine'), 'media_count':len(data['items']), 'bytes_saved':size, 'file':str(path)}))
