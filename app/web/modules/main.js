'use strict';
const byId = id => document.getElementById(id);
const preview = byId('preview');
const feedback = byId('feedback');
let token = '';
let sources = [];
let modules = [];
let localPacks = [];
let setup = [];
let busy = false;

function element(tag, text, className) {
  const node = document.createElement(tag);
  if (text) node.textContent = text;
  if (className) node.className = className;
  return node;
}

function message(text, error = false) {
  feedback.hidden = !text;
  feedback.textContent = text;
  feedback.className = error ? 'error' : '';
}

function signOut() {
  token = '';
  modules = [];
  localPacks = [];
  setup = [];
  byId('local').replaceChildren();
  sources = [];
  byId('login').reset();
  byId('review').reset();
  byId('list').replaceChildren();
  preview.replaceChildren();
  byId('login').hidden = false;
  byId('console').hidden = byId('logout').hidden = true;
  message('');
}

async function api(path = '', method = 'GET', body) {
  const response = await fetch('/modules' + path, {
    method, headers: {Authorization: 'Bearer ' + token, 'Content-Type': 'application/json'},
    body: JSON.stringify(body), cache: 'no-store', redirect: 'error'
  });
  const data = await response.json();
  if (!response.ok) {
    if ([401,403].includes(response.status)) signOut();
    const detail = data.detail;
    throw Error(typeof detail === 'string' ? detail :
      detail?.message || detail?.[0]?.msg || 'Module request failed. Check the server and try again.');
  }
  return data;
}

async function run(task, progress = 'Loading…') {
  if (busy) return;
  busy = true;
  message(progress);
  const controls = [...document.querySelectorAll('button:enabled,input:enabled')];
  controls.forEach(control => control.disabled = true);
  try {
    message(await task() || '');
  } catch (error) {
    message(error.message, true);
  } finally {
    controls.forEach(control => control.disabled = false);
    busy = false;
  }
}

function button(text, action, primary = false) {
  const node = element('button', text, primary ? 'primary' : '');
  node.type = 'button';
  node.onclick = () => run(action, 'Applying changes…');
  return node;
}

function versionButton(repo, title) {
  const node = element('button', title, 'version');
  node.type = 'button';
  node.onclick = () => {
    preview.replaceChildren();
    byId('repo').value = 'https://github.com/' + repo;
    byId('ref').value = '';
    byId('ref').focus();
    byId('review').scrollIntoView({block: 'center'});
    message('');
  };
  return node;
}

function render(item, reviewing, open) {
  const {manifest, repository, commit, revision, enabled} = item;
  const local = manifest.local_pack;
  const url = 'https://github.com/' + repository;
  const card = element('details');
  card.open = open;
  const summary = element('summary');
  const cube = byId('cube').cloneNode(true);
  cube.removeAttribute('id');
  const title = element('div');
  title.append(element('strong', manifest.name), element('small', local ? 'Local pack · ' + manifest.id : repository));
  const outdated = local && !localPacks.some(p => p.digest === item.digest);
  summary.append(cube, title, element('span', 'v' + manifest.version),
    element('div', reviewing ? 'Review' : outdated ? 'Unavailable' : enabled ? 'Enabled' : 'Disabled',
      enabled && !outdated ? 'state enabled' : 'state'));
  const body = element('div', '', 'body');
  if (reviewing) {
    const previous = modules.find(m => m.manifest.id === manifest.id);
    if (previous) body.append(element('p', 'Replaces v' + previous.manifest.version + ' and resets grants. Select the tools to enable.'));
    body.append(element('p', 'Only install trusted modules. Selected tools can send results to your chat and model.'));
  }
  body.append(element('h3', 'Tools (permissions)'));
  const checks = [];
  for (const tool of manifest.tools) {
    const label = element('label', '', 'permission');
    const check = element('input');
    check.type = 'checkbox';
    check.value = tool.name;
    check.checked = !!item.grants?.includes(tool.name);
    checks.push(check);
    const name = element('div', tool.description);
    const missing = tool.source && !sources.includes(tool.source);
    name.append(element('small', tool.name + (tool.source ? ' · Reads ' + tool.source : '') +
      (missing ? ' · Source unavailable' : ''), missing ? 'error' : ''));
    if (missing && !check.checked) check.disabled = true;
    label.append(check, name);
    body.append(label);
  }
  const deps = element('section');
  deps.append(element('h3', 'Dependencies'));
  if (!Object.keys(manifest.requires).length) deps.append(element('p', 'No required modules'));
  for (const [repo, range] of Object.entries(manifest.requires)) {
    const dependency = modules.find(m => m.repository === repo);
    const line = element('p', repo + ' ' + range + ' · ' + (dependency ?
      'v' + dependency.manifest.version + (dependency.enabled ? ' enabled' : ' disabled') : 'Not installed'));
    if (!dependency || item.missing?.includes(repo + ' ' + range)) {
      line.append(versionButton(repo, 'Select repository'));
    }
    deps.append(line);
  }
  if (item.missing?.length) deps.append(element('p', 'Install or enable first — ' + item.missing.join(', '), 'error'));
  if (local) {
    deps.append(element('small', 'Hosted by this backend. Only checked tools are shared with your JARVIS conversations.'));
  } else {
    const source = element('a', commit.slice(0, 10));
    source.href = url + '/tree/' + commit;
    source.target = '_blank';
    source.rel = 'noopener noreferrer';
    const origin = element('small', (manifest.wasm_sha256 ? 'WebAssembly' : 'JSON feed') + ' · ');
    origin.append(source);
    if (!reviewing) origin.append(versionButton(repository, 'Choose another version'));
    deps.append(origin);
  }
  if (reviewing) deps.append(element('small', 'Manifest SHA-256 · ' + item.digest));
  body.append(deps);
  const actions = element('div', '', 'actions');
  const grants = () => checks.filter(check => check.checked).map(check => check.value);
  const path = '/' + manifest.id;
  async function save(active) {
    await api(path, 'PATCH', {revision, grants: grants(), enabled: active});
    await refresh(manifest.id);
    if (active === enabled) return 'Permissions saved.';
    return active ? 'Module enabled.' : 'Module disabled.';
  }
  if (reviewing) {
    const install = button(revision ? 'Update and enable' : 'Install module', async () => {
      const body = {digest: item.digest, revision, grants: grants()};
      if (local) await api('/local/' + manifest.id, 'POST', body);
      else await api('', 'POST', {url, commit, ...body});
      byId('review').reset();
      await refresh(manifest.id);
      return manifest.name + (revision ? ' updated.' : ' installed.');
    }, true);
    install.disabled = !!item.missing?.length;
    actions.append(install, button('Cancel', () => local ? showLocal() : preview.replaceChildren()));
  } else {
    actions.append(button('Save permissions', () => save(enabled), true),
      button(enabled ? 'Disable' : 'Enable', () => save(!enabled)),
      button('Remove', async () => {
        if (!confirm('Remove ' + manifest.name + ' and its permissions?')) return;
        await api(path + '?revision=' + revision, 'DELETE');
        await refresh();
        return 'Module removed.';
      }));
  }
  body.append(actions);
  card.append(summary, body);
  return card;
}

function showLocal() {
  const section = byId('local');
  section.replaceChildren();
  for (const pack of localPacks) {
    const previous = modules.find(m => m.manifest.id === pack.manifest.id);
    if (previous?.digest === pack.digest) continue;
    if (!section.childElementCount) section.append(element('h2', 'Available locally'));
    const row = element('div', '', 'panel heading');
    row.append(element('strong', pack.manifest.name + ' · v' + pack.manifest.version),
      button('Review pack', () => {
        row.replaceWith(render({...pack, revision: previous?.revision ?? null}, true, true));
      }));
    section.append(row);
  }
  for (const item of setup) {
    if (!section.childElementCount) section.append(element('h2', 'Available locally'));
    const details = element('details');
    const summary = element('summary');
    const cube = byId('cube').cloneNode(true);
    cube.removeAttribute('id');
    summary.append(cube, element('strong', item.name), element('span', 'Setup required'));
    details.append(summary, element('p', item.hint, 'body'));
    section.append(details);
  }
  section.hidden = !section.childElementCount;
}

async function refresh(openId) {
  const result = await api();
  modules = result.modules;
  sources = result.sources;
  localPacks = result.local || [];
  setup = result.setup || [];
  showLocal();
  preview.replaceChildren();
  const list = byId('list');
  list.replaceChildren(...modules.map(m => render(m, false, m.manifest.id === openId)));
  if (!modules.length) list.append(element('p', 'No modules installed yet.'));
}

byId('login').onsubmit = event => {
  event.preventDefault();
  const value = byId('token').value.trim();
  run(async () => {
    token = value;
    byId('login').reset();
    await refresh();
    byId('login').hidden = true;
    byId('console').hidden = byId('logout').hidden = false;
  });
};
byId('logout').onclick = signOut;
byId('refresh').onclick = () => run(() => refresh());
byId('review').oninput = () => preview.replaceChildren();
byId('review').onsubmit = event => {
  event.preventDefault();
  run(async () => {
    preview.replaceChildren();
    const item = await api('/preview', 'POST', {url: byId('repo').value.trim(), ref: byId('ref').value.trim()});
    preview.append(render(item, true, true));
  }, 'Reviewing GitHub manifest…');
};
