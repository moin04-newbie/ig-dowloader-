const form = document.querySelector('#download-form');
const input = document.querySelector('#instagram-url');
const status = document.querySelector('#status');
const submit = document.querySelector('#submit');
const results = document.querySelector('#results');
const grid = document.querySelector('#media-grid');
const base = (window.INSTAKEEP_API_BASE || '').replace(/\/$/, '');
let busy = false;
function message(text, loading = false) {
  status.textContent = text;
  status.hidden = false;
  status.classList.toggle('loading', loading);
}
document.querySelector('#paste').addEventListener('click', async () => {
  try {
    input.value = await navigator.clipboard.readText();
    input.focus();
  } catch { message('Clipboard access is unavailable. Tap the input and paste your link manually.'); input.focus(); }
});
const tabs = [...document.querySelectorAll('[role="tab"]')];
function selectTab(tab) {
  tabs.forEach(button => {button.setAttribute('aria-selected', String(button === tab)); button.tabIndex = button === tab ? 0 : -1;});
  input.placeholder = tab.dataset.type === 'All' ? 'Paste Instagram or Facebook link…' : `Paste ${tab.dataset.type.toLowerCase()} link…`;
  document.querySelector('#type-hint').textContent = tab.dataset.type === 'Stories' ? 'Instagram Stories need a live link and a configured server session.' : 'Paste a link to public Instagram or Facebook media.';
}
tabs.forEach((button, index) => {
  button.tabIndex = index === 0 ? 0 : -1;
  button.addEventListener('click', () => selectTab(button));
  button.addEventListener('keydown', event => {
    const offset = event.key === 'ArrowRight' ? 1 : event.key === 'ArrowLeft' ? -1 : 0;
    if (offset) {event.preventDefault(); const target = tabs[(index + offset + tabs.length) % tabs.length]; selectTab(target); target.focus();}
  });
});
document.querySelector('#reset').addEventListener('click', () => {results.hidden = true; grid.replaceChildren(); input.value = ''; status.hidden = true; input.focus();});
form.addEventListener('submit', async event => {
  event.preventDefault();
  if (busy) return;
  let url;
  try {
    const value = input.value.trim();
    url = new URL(/^https?:\/\//i.test(value) ? value : `https://${value}`);
    const instagram = ['instagram.com', 'www.instagram.com', 'm.instagram.com'].includes(url.hostname) && /^\/(p|reel|reels|tv|stories)\//.test(url.pathname);
    const facebook = ['facebook.com', 'www.facebook.com', 'm.facebook.com', 'web.facebook.com', 'fb.watch', 'www.fb.watch'].includes(url.hostname);
    if (!['https:', 'http:'].includes(url.protocol) || url.username || url.password || url.port || !(instagram || facebook)) throw new Error();
  } catch { message('Paste a public Instagram or Facebook media link.'); input.focus(); return; }
  busy = true; submit.disabled = true; results.hidden = true; grid.replaceChildren();
  message('Finding your media. This can take a few moments…', true);
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 120000);
  try {
    const response = await fetch(`${base}/api/resolve`, {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({url:url.href}), signal:controller.signal});
    if (!(response.headers.get('content-type') || '').includes('application/json')) throw new Error('The Python download server is not connected to this preview yet. Run the local Python app or connect a hosted backend.');
    const data = await response.json();
    if (!response.ok) throw new Error(typeof data.detail === 'string' ? data.detail : 'The downloader could not process this link. Please try again.');
    if (!Array.isArray(data.items) || !data.items.length) throw new Error('No available media was found for this link.');
    document.querySelector('#author').textContent = `@${data.author} · ${data.items.length} ${data.items.length === 1 ? 'file' : 'files'} found · Download links expire in 10 minutes`;
    for (const [index, item] of data.items.entries()) {
      const card = document.createElement('article'); card.className = 'media-card';
      if (item.preview) {const preview = document.createElement('img'); preview.src = item.preview; preview.alt = `Preview of ${item.type} ${index + 1}`; preview.referrerPolicy = 'no-referrer'; preview.loading = 'lazy'; preview.addEventListener('error', () => {preview.hidden = true;}); card.append(preview);}
      const label = document.createElement('p'); label.textContent = `${item.type === 'video' ? 'Video' : 'Photo'} · ${item.filename.split('.').pop().toUpperCase()} · ${index + 1}`;
      const link = document.createElement('a'); link.className = 'primary'; link.href = `${base}/api/download?token=${encodeURIComponent(item.token)}`; link.textContent = `Download ${item.type === 'video' ? 'video' : 'photo'}`; link.setAttribute('download', item.filename);
      link.addEventListener('click', event => { event.preventDefault(); window.mediaLibrary.download(link, item, data.author); });
      card.append(label, link); grid.append(card);
    }
    status.hidden = true; results.hidden = false; results.scrollIntoView({behavior:'smooth', block:'nearest'});
  } catch (error) {message(error.name === 'AbortError' ? 'The media lookup took too long. Please try again shortly.' : error instanceof TypeError ? 'The download server could not be reached. Try again later.' : error.message);}
  finally {clearTimeout(timer); busy = false; submit.disabled = false;}
});
