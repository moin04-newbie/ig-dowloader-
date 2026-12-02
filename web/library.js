(() => {
  const grid = document.querySelector('#library-grid');
  const status = document.querySelector('#library-status');
  const retentionMs = 10 * 24 * 60 * 60 * 1000;
  let objectUrls = [];
  const openDb = () => new Promise((resolve, reject) => {
    const request = indexedDB.open('instakeep-library', 1);
    request.onupgradeneeded = () => request.result.createObjectStore('media', {keyPath:'id'});
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(request.error);
    request.onblocked = () => reject(new Error('Storage is blocked by another tab.'));
  });
  async function operation(mode, action) {
    const db = await openDb();
    return new Promise((resolve, reject) => {
      const tx = db.transaction('media', mode);
      const req = action(tx.objectStore('media'));
      tx.oncomplete = () => { db.close(); resolve(req.result); };
      tx.onabort = tx.onerror = () => { db.close(); reject(tx.error || req.error); };
    });
  }
  function saveFile(blob, filename) {
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement('a');
    anchor.href = url; anchor.download = filename; document.body.append(anchor);
    anchor.click(); anchor.remove(); setTimeout(() => URL.revokeObjectURL(url), 60000);
  }
  async function deleteExpired() {
    const cutoff = Date.now() - retentionMs;
    const db = await openDb();
    return new Promise((resolve, reject) => {
      const tx = db.transaction('media', 'readwrite');
      const cursor = tx.objectStore('media').openCursor();
      cursor.onsuccess = () => {
        const entry = cursor.result;
        if (!entry) return;
        if (!Number.isFinite(entry.value.created) || entry.value.created <= cutoff) entry.delete();
        entry.continue();
      };
      tx.oncomplete = () => { db.close(); resolve(); };
      tx.onabort = tx.onerror = () => { db.close(); reject(tx.error); };
    });
  }
  async function render() {
    try {
      await deleteExpired();
      const items = await operation('readonly', store => store.getAll());
      objectUrls.forEach(url => URL.revokeObjectURL(url)); objectUrls = [];
      grid.replaceChildren();
      status.textContent = items.length ? `${items.length} saved ${items.length === 1 ? 'file' : 'files'}` : 'Your library is empty. Download a photo or video to save it here.';
      items.sort((a,b) => b.created - a.created);
      for (const item of items) {
        const card = document.createElement('article'); card.className = 'media-card library-card';
        const url = URL.createObjectURL(item.blob); objectUrls.push(url);
        const preview = document.createElement(item.type === 'video' ? 'video' : 'img');
        preview.src = url;
        if (item.type === 'video') { preview.controls = true; preview.preload = 'metadata'; }
        else preview.alt = `Saved photo from ${item.author}`;
        const name = document.createElement('p'); name.textContent = item.filename;
        const info = document.createElement('p'); info.className = 'library-meta'; info.textContent = `@${item.author} · ${new Date(item.created).toLocaleDateString()}`;
        const actions = document.createElement('div'); actions.className = 'library-actions';
        const download = document.createElement('button'); download.className = 'primary'; download.type = 'button'; download.textContent = 'Download again';
        download.addEventListener('click', () => {
          if (Date.now() - item.created >= retentionMs) { render(); return; }
          saveFile(item.blob, item.filename);
        });
        const remove = document.createElement('button'); remove.type = 'button'; remove.className = 'library-delete'; remove.textContent = 'Delete'; remove.setAttribute('aria-label', `Delete ${item.filename} from library`);
        remove.addEventListener('click', async () => { remove.disabled = true; try { await operation('readwrite', store => store.delete(item.id)); await render(); } catch { status.textContent = 'Could not delete the file. Please try again.'; remove.disabled = false; } });
        actions.append(download, remove); card.append(preview, name, info, actions); grid.append(card);
      }
    } catch { status.textContent = 'Browser storage is unavailable. Downloads can still be saved to your device.'; }
  }
  async function download(link, item, author) {
    if (link.getAttribute('aria-disabled') === 'true') return;
    const original = link.textContent;
    link.setAttribute('aria-disabled', 'true'); link.textContent = 'Downloading…';
    try {
      const response = await fetch(link.href);
      if (!response.ok) {
        let detail = 'Could not download the file. Please try again.';
        try { const body = await response.json(); if (typeof body.detail === 'string') detail = body.detail; } catch {}
        throw new Error(detail);
      }
      const blob = await response.blob();
      saveFile(blob, item.filename);
      try {
        await operation('readwrite', store => store.put({id: crypto.randomUUID(), filename:item.filename, type:item.type, author, blob, created:Date.now()}));
        await render();
      } catch { status.textContent = 'The file was downloaded, but could not be added to your library. Browser storage may be full or unavailable.'; }
    } catch (error) { status.textContent = error.message || 'Could not download the file. Please try again.'; document.querySelector('#library').scrollIntoView({behavior:'smooth'}); }
    finally { link.removeAttribute('aria-disabled'); link.textContent = original; }
  }
  window.mediaLibrary = { download };
  document.addEventListener('visibilitychange', () => { if (!document.hidden) render(); });
  window.setInterval(() => { if (!document.hidden) render(); }, 60 * 1000);
  render();
})();
