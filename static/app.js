let VIDEOS = [];
let selected = new Set();

function $(id) { return document.getElementById(id); }

function showToast(msg, type) {
  const t = $('toast');
  t.textContent = msg;
  t.className = 'toast show ' + (type || '');
  clearTimeout(t._tm);
  t._tm = setTimeout(() => { t.className = 'toast ' + (type || ''); }, 2600);
}

function showError(msg) {
  const b = $('errBox');
  b.innerHTML = msg ? '<div class="err">' + msg + '</div>' : '';
}

function fmtNum(n) {
  if (n == null) return '—';
  if (n >= 1e6) return (n / 1e6).toFixed(1) + 'M';
  if (n >= 1e3) return (n / 1e3).toFixed(1) + 'K';
  return String(n);
}

function fmtTime(s) {
  if (s == null) return '';
  s = Math.round(s);
  const m = Math.floor(s / 60), r = s % 60;
  return m + ':' + String(r).padStart(2, '0');
}

function escapeHtml(s) {
  return String(s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
}

async function fetchVideos() {
  const url = $('url').value.trim();
  if (!url) { showToast('请输入用户链接', 'err'); return; }
  showError('');
  $('fetchBtn').disabled = true;
  $('toolbar').style.display = 'none';
  $('list').innerHTML = '<div class="loading-overlay"><span class="spinner"></span> 正在获取视频列表，请稍候…</div>';
  try {
    const res = await fetch('/api/videos', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ url })
    });
    const data = await res.json();
    if (!data.ok) { $('list').innerHTML = ''; showError(data.error || '获取失败'); return; }
    VIDEOS = data.videos || [];
    selected = new Set(VIDEOS.map(v => v.id));
    render();
    showToast('共找到 ' + VIDEOS.length + ' 个视频', 'ok');
  } catch (e) {
    $('list').innerHTML = '';
    showError('请求失败: ' + e.message);
  } finally {
    $('fetchBtn').disabled = false;
  }
}

function render() {
  if (!VIDEOS.length) {
    $('list').innerHTML = '<div class="empty">没有找到视频</div>';
    $('toolbar').style.display = 'none';
    return;
  }
  $('toolbar').style.display = 'flex';
  updateAllBox();
  const html = VIDEOS.map(v => {
    const on = selected.has(v.id);
    const thumb = v.thumbnail ? '<img src="' + v.thumbnail + '" loading="lazy" onerror="this.style.display=\'none\'">' : '';
    return '<div class="video ' + (on ? 'selected' : '') + '" data-id="' + v.id + '" onclick="toggle(\'' + v.id + '\')">' +
      '<div class="thumb">' + thumb +
      '<div class="check-wrap"><span class="checkbox ' + (on ? 'checked' : '') + '"></span></div>' +
      '<div class="badge">' + fmtTime(v.duration) + '</div></div>' +
      '<div class="meta"><div class="title">' + escapeHtml(v.title || v.id) + '</div>' +
      '<div class="stats"><span>\u25B6 ' + fmtNum(v.view_count) + '</span><span>\u2665 ' + fmtNum(v.like_count) + '</span></div></div></div>';
  }).join('');
  $('list').innerHTML = '<div class="grid">' + html + '</div>';
  $('countText').textContent = '已选 ' + selected.size + ' / ' + VIDEOS.length;
}

function toggle(id) {
  if (selected.has(id)) selected.delete(id); else selected.add(id);
  render();
}

function toggleAll() {
  if (selected.size === VIDEOS.length) selected.clear();
  else selected = new Set(VIDEOS.map(v => v.id));
  render();
}

function invertSelection() {
  const all = new Set(VIDEOS.map(v => v.id));
  const inv = new Set();
  for (const id of all) if (!selected.has(id)) inv.add(id);
  selected = inv;
  render();
}

function updateAllBox() {
  const box = $('allBox');
  box.className = 'checkbox';
  if (selected.size === VIDEOS.length) box.classList.add('checked');
  else if (selected.size > 0) box.classList.add('indeterminate');
}

async function downloadSelected() {
  if (!selected.size) { showToast('请至少选择一个视频', 'err'); return; }
  const url = $('url').value.trim();
  const videos = VIDEOS.filter(v => selected.has(v.id)).map(v => ({ id: v.id, url: v.url, title: v.title }));
  $('dlBtn').disabled = true;
  $('progress').style.display = 'block';
  $('barFill').style.width = '0%';
  $('errList').innerHTML = '';
  $('progressCurrent').textContent = '提交任务…';
  $('progressCount').textContent = '0 / ' + videos.length;
  $('progressPct').textContent = '0%';
  try {
    const res = await fetch('/api/download', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ url, videos })
    });
    const data = await res.json();
    if (!data.ok) { showToast(data.error || '提交失败', 'err'); return; }
    streamProgress(data.job_id, videos.length);
  } catch (e) {
    showToast('请求失败: ' + e.message, 'err');
  }
}

function updateProgress(done, total, current, status) {
  const pct = total ? Math.round((done / total) * 100) : 0;
  $('barFill').style.width = pct + '%';
  $('progressPct').textContent = pct + '%';
  $('progressCount').textContent = done + ' / ' + total;
  if (status === 'done') {
    $('progressCurrent').textContent = '完成';
    $('dlBtn').disabled = false;
  } else if (current) {
    $('progressCurrent').textContent = '正在下载: ' + current;
  }
}

function renderErrors(errors) {
  $('errList').innerHTML = errors.map(e => '<div>' + escapeHtml(e.title) + ': ' + escapeHtml(e.error) + '</div>').join('');
}

function streamProgress(jobId, total) {
  const es = new EventSource('/api/jobs/' + jobId + '/stream');
  es.onmessage = (ev) => {
    try {
      const d = JSON.parse(ev.data);
      updateProgress(d.done, d.total || total, d.current, d.status);
      if (d.errors && d.errors.length) renderErrors(d.errors);
    } catch (e) { /* ignore */ }
  };
  es.addEventListener('finished', (ev) => {
    try {
      const d = JSON.parse(ev.data);
      updateProgress(d.done, d.total || total, '', 'done');
      if (d.errors && d.errors.length) renderErrors(d.errors);
      const msg = '下载完成: ' + d.done + ' 个' + (d.errors && d.errors.length ? '，失败 ' + d.errors.length + ' 个' : '');
      showToast(msg, d.errors && d.errors.length ? 'err' : 'ok');
    } catch (e) { /* ignore */ }
    es.close();
  });
  es.onerror = () => { es.close(); $('dlBtn').disabled = false; };
}
