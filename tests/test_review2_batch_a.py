"""Batch A (review v1.3.4): data-loss confirmations, draft fidelity, import eviction and drawer sync.

Runs real DOM event handlers inside Node's vm against the shipped browser scripts (no mocks of
workshop internals); zip downloads are unpacked with the repo's own readStoredZipBytes.
"""

import json
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "web" / "assets"


HARNESS = r"""
const fs = require('fs');
const vm = require('vm');
const crypto = require('crypto').webcrypto;
const base = 'WEBDIR';
const files = [
  'studio-core.js', 'wb-skill.js', 'wb-ui.js', 'wb-plugin.js', 'wb-workflow.js',
  'ai-client.js', 'browser-research.js', 'workshop-showcases.js'
];
const wsCode = fs.readFileSync(base + '/workshop.js', 'utf8');

function makeStudio(sharedMem, opts) {
  opts = opts || {};
  const els = {};
  function getEl(id) {
    if (!els[id]) {
      const ls = {};
      els[id] = {
        id, value: '', textContent: '', innerHTML: '', disabled: false, checked: true, hidden: id === 'ws-config-drawer' || id === 'ws-drawer-backdrop' ? true : false,
        style: {}, className: '', attrs: {},
        classList: { _s: new Set(), toggle(c, on) { if (on === undefined ? !this._s.has(c) : on) this._s.add(c); else this._s.delete(c); }, add(c) { this._s.add(c); }, remove(c) { this._s.delete(c); }, contains(c) { return this._s.has(c); } },
        setAttribute(k, v) { this.attrs[k] = String(v); },
        getAttribute(k) { return this.attrs[k] || ''; },
        removeAttribute(k) { delete this.attrs[k]; },
        focus() { this.focused = true; },
        addEventListener(ev, fn) { (ls[ev] = ls[ev] || []).push(fn); },
        trigger(ev, extra) { return Promise.all((ls[ev] || []).map(fn => fn(Object.assign({ target: els[id] }, extra || {})))); },
        click() { return Promise.all((ls.click || []).map(fn => fn({ target: els[id] }))); }
      };
    }
    return els[id];
  }
  const docListeners = {};
  const winListeners = {};
  const storage = {
    getItem: k => Object.prototype.hasOwnProperty.call(sharedMem, k) ? sharedMem[k] : null,
    setItem: (k, v) => {
      if (opts.failProjectWrites && k === 'rbb_studio_projects_v1') throw new Error('QuotaExceededError');
      sharedMem[k] = String(v);
    },
    removeItem: k => { delete sharedMem[k]; }
  };
  const leftListeners = {};
  const leftPane = {
    classList: { add() {}, remove() {}, toggle() {} },
    addEventListener: (ev, fn) => { (leftListeners[ev] = leftListeners[ev] || []).push(fn); }
  };
  function FileReaderMock() { this.onload = null; this.result = ''; }
  FileReaderMock.prototype.readAsText = function (file) {
    const self = this;
    setTimeout(() => { self.result = file._content || ''; if (self.onload) self.onload(); }, 0);
  };
  FileReaderMock.prototype.readAsArrayBuffer = function (file) {
    const self = this;
    setTimeout(() => { self.result = new Uint8Array(Buffer.from(file._content || '')).buffer; if (self.onload) self.onload(); }, 0);
  };
  const ctx = {
    URL, URLSearchParams, encodeURIComponent, decodeURIComponent, TextEncoder, TextDecoder,
    Uint8Array, Uint32Array, DataView, Blob, setTimeout, clearTimeout, Promise, JSON, Math, Date,
    crypto, FileReader: FileReaderMock, console,
    localStorage: storage, sessionStorage: storage,
    HOSTS: [{ slug: 'deepseek-harness', name: 'DSH', class: 'A', variant: 'skill_dir', target: '~/.dsh/skills/<slug>/', budget: { unit: 'chars', field: 'description', limit: 500 } }],
    confirm: (msg) => { ctx.__confirmCalls.push(String(msg)); return ctx.__confirmAnswer; },
    __confirmCalls: [], __confirmAnswer: true,
    document: {
      documentElement: { setAttribute: () => {} },
      body: { appendChild: () => {}, removeChild: () => {}, setAttribute: () => {}, classList: { toggle: () => {} } },
      getElementById: getEl,
      createElement: () => getEl('__tmp_' + Math.random()),
      querySelector: (sel) => sel === '.studio-pane.left' ? leftPane : null,
      querySelectorAll: () => [],
      addEventListener: (ev, fn) => { (docListeners[ev] = docListeners[ev] || []).push(fn); }
    },
    location: { protocol: 'file:', hostname: '', search: '' },
    addEventListener: (ev, fn) => { (winListeners[ev] = winListeners[ev] || []).push(fn); },
    fetch: async (url) => ({ ok: false, status: 404, json: async () => ({}) })
  };
  ctx.window = ctx; ctx.globalThis = ctx;
  for (const f of files) vm.runInNewContext(fs.readFileSync(base + '/' + f, 'utf8'), ctx);
  vm.runInNewContext(wsCode, ctx);
  const downloads = [];
  ctx.RBBStudioCore.downloadBlob = (name, blob) => { downloads.push({ name, blob }); };
  async function downloadLastZipFiles() {
    const last = downloads[downloads.length - 1];
    if (!last) return { name: '', files: {} };
    const bytes = new Uint8Array(await last.blob.arrayBuffer());
    const un = ctx.RBBStudioCore.readStoredZipBytes(bytes);
    return { name: last.name, files: un.files };
  }
  return {
    ctx, getEl, downloads, downloadLastZipFiles, leftListeners, winListeners,
    clickDoc: (sel, attrs) => {
      (docListeners.click || []).forEach(fn => fn({
        stopPropagation() {}, preventDefault() {},
        target: { closest: (s) => s === sel ? { getAttribute: (k) => (attrs && attrs[k] !== undefined ? attrs[k] : '') } : null }
      }));
    }
  };
}

const sleep = (ms) => new Promise(r => setTimeout(r, ms));
async function setInput(s, id, value) {
  s.getEl(id).value = value;
  await s.getEl(id).trigger('input');
}
"""


class TestReview2BatchA(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.node = shutil.which("node")
        if not cls.node:
            raise unittest.SkipTest("node not available")

    def run_js(self, body):
        script = (HARNESS.replace("WEBDIR", str(WEB).replace("\\", "/")) + "\n(async () => {\n" + body + "\n})().catch(err => { console.error(err); process.exit(1); });")
        proc = subprocess.run([self.node, "-e", script], capture_output=True, text=True, encoding="utf-8", timeout=90)
        self.assertEqual(proc.returncode, 0, proc.stderr + proc.stdout)
        return json.loads(proc.stdout)

    def test_s1_local_generate_button_click_respects_confirm(self):
        res = self.run_js(r"""
  const shared = {};
  const s = makeStudio(shared);
  await setInput(s, 'ws-editor', 'HAND_EDITED_MARKER_S1');
  s.ctx.__confirmCalls = [];
  s.ctx.__confirmAnswer = false;
  await s.getEl('ws-generate').click();
  await sleep(10);
  const cancelledKeepsEdit = s.getEl('ws-editor').value === 'HAND_EDITED_MARKER_S1' && s.ctx.__confirmCalls.length >= 1;

  s.ctx.__confirmAnswer = true;
  await s.getEl('ws-generate').click();
  await sleep(10);
  const confirmedReplaces = !s.getEl('ws-editor').value.includes('HAND_EDITED_MARKER_S1');
  process.stdout.write(JSON.stringify({ cancelledKeepsEdit, confirmedReplaces }));
""")
        self.assertTrue(res["cancelledKeepsEdit"])
        self.assertTrue(res["confirmedReplaces"])

    def test_s2_and_m5_export_keeps_project_and_preset_syncs_name_only_on_name_dirty(self):
        res = self.run_js(r"""
  const shared = {};
  const s = makeStudio(shared);
  // Save custom project with unique body and custom frontmatter name.
  await setInput(s, 'ws-name', 'Custom Saved Project');
  await setInput(s, 'ws-goal', 'original saved goal');
  await setInput(s, 'ws-editor', '---\nname: hand-written-name\ndescription: test\n---\nPROJECT_UNIQUE_BODY_KEEP_777\n');
  s.ctx.__confirmAnswer = true;
  await s.getEl('ws-project-save').click();
  const savedId = s.getEl('ws-project-select').value;

  // Change ONLY goal on loaded saved project, then download.
  await setInput(s, 'ws-goal', 'GOAL_CHANGED_NO_SCAFFOLD_REPLACEMENT');
  await s.getEl('ws-download-zip').click();
  const projZip = await s.downloadLastZipFiles();
  const projSkillKeys = Object.keys(projZip.files).filter(k => /SKILL\.md$/.test(k));
  const projSkill = projSkillKeys.length ? projZip.files[projSkillKeys[0]] : '';
  const projectBodyKept = projSkill.includes('PROJECT_UNIQUE_BODY_KEEP_777') && !projSkill.includes('GOAL_CHANGED_NO_SCAFFOLD_REPLACEMENT');
  const projectHandNameKept = projSkill.includes('name: hand-written-name');

  // Clicking save with changed goal and cancelling must NOT overwrite the original project in library.
  s.ctx.__confirmCalls = [];
  s.ctx.__confirmAnswer = false;
  const countBeforeSave = s.ctx.RBBStudioCore.ProjectStore.list().length;
  await s.getEl('ws-project-save').click();
  const origProj = s.ctx.RBBStudioCore.ProjectStore.get(savedId);
  const cancelSaveAsNewKeepsOriginal = Boolean(origProj) &&
    origProj.goal === 'original saved goal' &&
    Object.values(origProj.files).join('').includes('PROJECT_UNIQUE_BODY_KEEP_777') &&
    s.ctx.RBBStudioCore.ProjectStore.list().length === countBeforeSave + 1;

  // Preset loaded -> goal-only change download must not scaffold-replace preset files.
  s.ctx.__confirmAnswer = true;
  const preset = s.ctx.RBBWorkshopShowcases.skill.find(p => p && p.files && Object.keys(p.files).length) || s.ctx.RBBWorkshopShowcases.skill[0];
  const presetIdx = s.ctx.RBBWorkshopShowcases.skill.indexOf(preset);
  s.clickDoc('[data-showcase]', { 'data-showcase': String(presetIdx) });
  await sleep(30);
  const presetBefore = {};
  if (preset.files) Object.assign(presetBefore, preset.files);
  await setInput(s, 'ws-goal', 'PRESET_NEW_GOAL_TOKEN_ZZ123');
  await s.getEl('ws-download-zip').click();
  const presetZip = await s.downloadLastZipFiles();
  const presetZipText = Object.values(presetZip.files).join('\n');
  const presetKept = presetZipText.includes('PRESET_NEW_GOAL_TOKEN_ZZ123') === false &&
    s.getEl('ws-status').textContent.includes('未自动重生成骨架') &&
    (presetIdx >= 0 && presetBefore['SKILL.md'] ? presetZipText.includes(presetBefore['SKILL.md'].slice(0, 40)) : true);

  // Chinese name change -> nameDirty syncs SKILL.md name with hashed slug matching zip prefix.
  await setInput(s, 'ws-name', '喝水提醒工具');
  await s.getEl('ws-download-zip').click();
  const cnZip = await s.downloadLastZipFiles();
  const m = cnZip.name.match(/^(.*)-skill\.zip$/);
  const prefix = m ? m[1] : '';
  const cnSkillKey = Object.keys(cnZip.files).find(k => /(^|\/)SKILL\.md$/.test(k)) || '';
  const cnSkill = cnSkillKey ? cnZip.files[cnSkillKey] : '';
  const cnSlugHashed = prefix.startsWith('my-ai-skill-') && prefix.length > 'my-ai-skill-'.length;
  const cnFrontmatterSynced = cnSkill.includes('name: ' + prefix);

  process.stdout.write(JSON.stringify({
    projectBodyKept, projectHandNameKept, cancelSaveAsNewKeepsOriginal,
    presetKept, cnSlugHashed, cnFrontmatterSynced, prefix, cnZipName: cnZip.name
  }));
""")
        for k in ("projectBodyKept", "projectHandNameKept", "cancelSaveAsNewKeepsOriginal", "presetKept", "cnSlugHashed", "cnFrontmatterSynced"):
            self.assertTrue(res[k], f"{k} failed: {res}")

    def test_m2_draft_restores_dirty_flag_source_and_project_id(self):
        res = self.run_js(r"""
  // A) Dirty edit on linked project -> restore keeps projectId & dirty, save updates same id.
  const shared = {};
  const C = makeStudio(shared).ctx.RBBStudioCore;
  const saved = C.ProjectStore.save({ name: 'draft-link-proj', workbench: 'skill', archetype: 'skill', goal: 'g', license: 'MIT', files: { 'SKILL.md': 'ORIGINAL_DRAFT_LINK_BODY' } });
  const s1 = makeStudio(shared);
  s1.getEl('ws-project-select').value = saved.id;
  await s1.getEl('ws-project-select').trigger('change');
  await sleep(30);
  await setInput(s1, 'ws-editor', 'DIRTY_DRAFT_LINK_EDIT');
  (s1.winListeners.beforeunload || []).forEach(fn => fn());
  const s2 = makeStudio(shared);
  await sleep(20);
  const draftDirty = s2.getEl('ws-editor').value === 'DIRTY_DRAFT_LINK_EDIT';
  const draftProjectLinked = s2.getEl('ws-project-select').value === saved.id;
  s2.ctx.__confirmAnswer = true;
  await s2.getEl('ws-project-save').click();
  const noDuplicateOnSave = C.ProjectStore.list().length === 1 &&
    Object.values(C.ProjectStore.get(saved.id).files).join('').includes('DIRTY_DRAFT_LINK_EDIT');

  // B) Clean local workspace draft restores dirty=false -> goal-only download regenerates fresh goal.
  const sharedClean = {};
  const c1 = makeStudio(sharedClean);
  (c1.winListeners.beforeunload || []).forEach(fn => fn());
  const c2 = makeStudio(sharedClean);
  await sleep(20);
  await setInput(c2, 'ws-goal', 'FRESH_GOAL_AFTER_CLEAN_RESTORE_QQ9');
  await c2.getEl('ws-download-zip').click();
  const cZip = await c2.downloadLastZipFiles();
  const cText = Object.values(cZip.files).join('\n');
  const cleanRestoreRegenerates = cText.includes('FRESH_GOAL_AFTER_CLEAN_RESTORE_QQ9') &&
    c2.getEl('ws-status').textContent.includes('刷新骨架') &&
    !c2.getEl('ws-status').textContent.includes('未自动重生成');

  process.stdout.write(JSON.stringify({ draftDirty, draftProjectLinked, noDuplicateOnSave, cleanRestoreRegenerates }));
""")
        for k, v in res.items():
            self.assertTrue(v, f"{k} failed: {res}")

    def test_m1_import_eviction_confirm_and_full_library_save_confirm(self):
        res = self.run_js(r"""
  const shared = {};
  const s = makeStudio(shared);
  const C = s.ctx.RBBStudioCore;
  const origIds = [];
  for (let i = 0; i < 20; i++) {
    const p = C.ProjectStore.save({ name: 'existing-' + i, workbench: 'skill', files: { 'SKILL.md': 'body-' + i } });
    origIds.push(p.id);
  }
  const backupBundle = { version: 1, projects: [] };
  for (let i = 0; i < 20; i++) {
    backupBundle.projects.push({ id: 'incoming-id-' + i, name: 'incoming-' + i, workbench: 'skill', files: { 'SKILL.md': 'incoming-body-' + i } });
  }
  const fileMock = { name: 'lib.json', _content: JSON.stringify(backupBundle) };
  s.ctx.__confirmCalls = [];
  s.ctx.__confirmAnswer = false;
  s.getEl('ws-project-import-input').value = 'lib.json';
  await s.getEl('ws-project-import-input').trigger('change', { target: Object.assign(s.getEl('ws-project-import-input'), { files: [fileMock] }) });
  await sleep(40);
  const cancelKeepsAll20 = C.ProjectStore.list().length === 20 &&
    origIds.every(id => Boolean(C.ProjectStore.get(id))) &&
    s.getEl('ws-status').textContent.includes('已取消项目库导入');

  s.ctx.__confirmAnswer = true;
  s.getEl('ws-project-import-input').files = [fileMock];
  await s.getEl('ws-project-import-input').trigger('change');
  await sleep(40);
  const confirmedImportEvictsAndReports = C.ProjectStore.list().length === 30 &&
    s.getEl('ws-status').textContent.includes('淘汰') &&
    s.getEl('ws-status').className.includes('err');

  // Full library (30) new save with confirm=false must not evict.
  s.getEl('ws-project-select').value = '';
  s.ctx.__confirmAnswer = false;
  s.ctx.__confirmCalls = [];
  await setInput(s, 'ws-name', 'brand-new-31st');
  await s.getEl('ws-project-save').click();
  const fullSaveCancelled = C.ProjectStore.list().length === 30 &&
    s.getEl('ws-status').textContent.includes('已取消保存');

  process.stdout.write(JSON.stringify({ cancelKeepsAll20, confirmedImportEvictsAndReports, fullSaveCancelled, status: s.getEl('ws-status').textContent }));
""")
        for k in ("cancelKeepsAll20", "confirmedImportEvictsAndReports", "fullSaveCancelled"):
            self.assertTrue(res[k], f"{k} failed: {res}")

    def test_drawer_refresh_delete_and_aux_overwrite_confirm(self):
        res = self.run_js(r"""
  const shared = {};
  const C = makeStudio(shared).ctx.RBBStudioCore;
  C.ConfigStore.save({ provider: 'openai', protocol: 'openai', baseUrl: 'https://api.openai.com/v1', model: 'gpt-test', apiKey: 'sk-cleared-in-other-tab', theme: 'dark', activeWorkbench: 'skill' });
  const s = makeStudio(shared);
  await s.getEl('ws-config-btn').click();
  await s.getEl('ws-config-close').click();
  const formHadOldKeyBefore = s.getEl('cfg-api-key').value === 'sk-cleared-in-other-tab';
  C.ConfigStore.clearSecrets();
  (s.winListeners.storage || []).forEach(fn => fn({ key: C.ConfigStore.STORAGE_KEY }));
  const formStaleWhileClosed = s.getEl('cfg-api-key').value === 'sk-cleared-in-other-tab';
  await s.getEl('ws-ai-generate').click();
  await sleep(10);
  const drawerOpen = s.getEl('ws-config-drawer').hidden === false;
  const formRefreshedEmpty = s.getEl('cfg-api-key').value === '';
  await s.getEl('ws-config-close').click();

  // Delete file confirm (cancel keeps, confirm deletes).
  s.ctx.__confirmAnswer = false;
  s.clickDoc('[data-del-file]', { 'data-del-file': 'SKILL.md' });
  const deleteCancelledKept = s.getEl('ws-file-tabs').innerHTML.includes('SKILL.md');
  s.ctx.__confirmAnswer = true;
  s.clickDoc('[data-del-file]', { 'data-del-file': 'SKILL.md' });
  const deleteConfirmedRemoves = !s.getEl('ws-file-tabs').innerHTML.includes('>SKILL.md<');

  // Auxiliary same-name overwrite confirm.
  s.leftListeners.drop.forEach(fn => fn({
    preventDefault() {},
    dataTransfer: { files: [{ name: 'same-note.md', _content: 'AUX_V1_ORIGINAL' }] }
  }));
  await sleep(40);
  s.ctx.__confirmAnswer = false;
  s.leftListeners.drop.forEach(fn => fn({
    preventDefault() {},
    dataTransfer: { files: [{ name: 'same-note.md', _content: 'AUX_V2_REPLACEMENT' }] }
  }));
  await sleep(40);
  s.clickDoc('.file-tab-btn', { 'data-file': 'same-note.md' });
  const auxCancelKeptOriginal = s.getEl('ws-editor').value === 'AUX_V1_ORIGINAL';

  s.ctx.__confirmAnswer = true;
  s.leftListeners.drop.forEach(fn => fn({
    preventDefault() {},
    dataTransfer: { files: [{ name: 'same-note.md', _content: 'AUX_V2_REPLACEMENT' }] }
  }));
  await sleep(40);
  s.clickDoc('.file-tab-btn', { 'data-file': 'same-note.md' });
  const auxConfirmReplaced = s.getEl('ws-editor').value === 'AUX_V2_REPLACEMENT';

  process.stdout.write(JSON.stringify({
    formHadOldKeyBefore, formStaleWhileClosed, drawerOpen, formRefreshedEmpty,
    deleteCancelledKept, deleteConfirmedRemoves, auxCancelKeptOriginal, auxConfirmReplaced
  }));
""")
        for k, v in res.items():
            self.assertTrue(v, f"{k} failed: {res}")

    def test_legacy_draft_missing_dirty_treated_dirty_and_quota_eviction_confirmed(self):
        res = self.run_js(r"""
  // A) Legacy draft from v1.3.4 without `dirty` field: must default to dirty=true so
  // metaDirty regen does not silently overwrite hand-edited content on download.
  const shared = {};
  shared['rbb_studio_drafts_v1'] = JSON.stringify({
    skill: {
      name: 'renamed-meta-name', license: 'MIT', goal: 'changed goal',
      archetype: 'workflow-skill', activeFile: 'SKILL.md',
      files: { 'SKILL.md': '---\nname: legacy-draft\n---\nHAND_EDITED_LEGACY_BODY\n' },
      metaDirty: true,
      sourceKind: 'local'
    }
  });
  const s = makeStudio(shared);
  await sleep(30);
  await s.getEl('ws-download-zip').click();
  await sleep(50);
  const status = s.getEl('ws-status').textContent;
  const zip = await s.downloadLastZipFiles();
  const zipText = Object.values(zip.files).join('\n');
  const legacyDirtyProtected = status.includes('未自动重生成骨架') &&
    zipText.includes('HAND_EDITED_LEGACY_BODY') && !status.includes('已按最新元信息刷新骨架');

  // B) Quota-triggered eviction at UI level must ask before deleting and cancel cleanly.
  // Seed 2 existing projects into shared store via a clean studio.
  const sharedQ = {};
  const sq0 = makeStudio(sharedQ);
  const Cq = sq0.ctx.RBBStudioCore;
  Cq.ProjectStore.save({ id: 'orig-a', name: 'orig-a', workbench: 'skill', files: { 'a.txt': 'keep-a' } });
  Cq.ProjectStore.save({ id: 'orig-b', name: 'orig-b', workbench: 'skill', files: { 'b.txt': 'keep-b' } });
  const sq = makeStudio(sharedQ, { failProjectWrites: true });
  await sleep(20);
  await setInput(sq, 'ws-name', 'brand-new-quota-project');
  sq.ctx.__confirmAnswer = false;
  sq.ctx.__confirmCalls = [];
  await sq.getEl('ws-project-save').click();
  await sleep(30);
  const quotaCancelKeptOriginals = Cq.ProjectStore.list().length === 2 &&
    Boolean(Cq.ProjectStore.get('orig-a')) && Boolean(Cq.ProjectStore.get('orig-b')) &&
    sq.ctx.__confirmCalls.some(m => m.includes('淘汰')) &&
    sq.getEl('ws-status').textContent.includes('已取消保存');

  process.stdout.write(JSON.stringify({ legacyDirtyProtected, quotaCancelKeptOriginals, status }));
""")
        self.assertTrue(res["legacyDirtyProtected"], f"legacyDirtyProtected failed: {res}")
        self.assertTrue(res["quotaCancelKeptOriginals"], f"quotaCancelKeptOriginals failed: {res}")


if __name__ == "__main__":
    unittest.main()

