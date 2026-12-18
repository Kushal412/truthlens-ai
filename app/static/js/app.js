const state = { region: 'india', category: 'all', language: 'en', busy: false };
const $ = (selector) => document.querySelector(selector);
const $$ = (selector) => [...document.querySelectorAll(selector)];

function make(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function formatDate(value) {
  if (!value) return 'RECENT';
  let candidate = value;
  if (/^\d{8}T\d{6}Z$/.test(value)) {
    candidate = `${value.slice(0,4)}-${value.slice(4,6)}-${value.slice(6,8)}T${value.slice(9,11)}:${value.slice(11,13)}:${value.slice(13,15)}Z`;
  }
  const date = new Date(candidate);
  if (Number.isNaN(date.getTime())) return String(value).slice(0, 22).toUpperCase();
  return date.toLocaleString([], { day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit' }).toUpperCase();
}

function addMessage(role, content, isError = false, links = []) {
  const container = $('#chat-messages');
  const bubble = make('div', `message ${role}${isError ? ' message-error' : ''}`);
  if (role === 'assistant') bubble.append(make('span', 'message-label', 'TRUTHLENS AI'));
  bubble.append(document.createTextNode(content));
  if (links.length) {
    const actions = make('div', 'message-actions');
    links.forEach((item) => {
      const link = make('a', 'message-action', item.label || 'Open results');
      link.href = item.url;
      link.target = '_blank';
      link.rel = 'noopener noreferrer';
      actions.append(link);
    });
    bubble.append(actions);
  }
  container.append(bubble);
  container.scrollTop = container.scrollHeight;
}

function setBusy(busy) {
  state.busy = busy;
  $('#send-button').disabled = busy;
  $('#send-button span').textContent = busy ? 'Checking…' : 'Analyse';
  $('#send-button b').textContent = busy ? '◌' : '↑';
  $('#upload-image-button').disabled = busy;
}

function renderNews(data) {
  const list = $('#headline-list');
  list.replaceChildren();
  const articles = data.articles || [];
  $('#news-meta-text').textContent = data.providers?.length ? `UPDATED ${formatDate(data.updated_at)} · ${data.providers.join(' + ')}` : 'LIVE NEWS SEARCH';
  $('#news-count').textContent = `${articles.length} STORIES`;
  if (data.translation_message) {
    list.append(make('div', 'translation-warning', data.translation_message));
  }
  if (!articles.length) {
    const empty = make('div', 'loading-state', data.warning || 'No headlines were returned. Try refreshing in a moment.');
    list.append(empty);
  } else {
    articles.forEach((article) => {
      const link = make('a', 'news-item');
      link.href = article.url;
      link.target = '_blank';
      link.rel = 'noopener noreferrer';
      const top = make('span', 'news-topline');
      top.append(make('span', 'news-source', article.source || 'News source'));
      top.append(make('span', '', formatDate(article.published_at)));
      link.append(top);
      link.append(make('strong', 'news-title', article.display_title || article.title));
      const summary = article.display_summary || article.summary;
      if (summary) link.append(make('span', 'news-summary', summary));
      list.append(link);
    });
  }
  if (data.provider_errors?.length) {
    const hint = make('div', 'result-note', 'Some providers could not be reached. Headlines may be incomplete.');
    list.append(hint);
  }
}

async function loadNews(force = false) {
  $('#headline-list').replaceChildren(make('div', 'loading-state', 'Gathering headlines…'));
  const query = new URLSearchParams({ region: state.region, category: state.category, language: state.language, limit: '18' });
  if (force) query.set('refresh', '1');
  try {
    const response = await fetch(`/api/news?${query.toString()}`);
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || 'Could not load headlines.');
    renderNews(data);
  } catch (error) {
    $('#headline-list').replaceChildren(make('div', 'loading-state', error.message));
    $('#news-meta-text').textContent = 'NEWS FEED UNAVAILABLE';
    $('#news-count').textContent = '—';
  }
}

function verdictLabel(verdict) {
  return ({ credible: 'SUPPORTED BY EVIDENCE', contradicted: 'CONTRADICTED', mixed: 'MIXED EVIDENCE', unverified: 'UNVERIFIED' })[verdict] || 'UNVERIFIED';
}

function renderVerification(result) {
  const panel = $('#result-panel');
  panel.classList.remove('hidden');
  $('#report-time').textContent = `REPORT · ${new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}`;
  const root = $('#verification-result');
  root.replaceChildren();

  const verdict = make('div', 'verdict-row');
  verdict.append(make('span', `verdict-pill verdict-${result.verdict || 'unverified'}`, verdictLabel(result.verdict)));
  verdict.append(make('span', 'confidence', result.confidence > 0 ? `Heuristic evidence strength: ${Math.round(result.confidence * 100)}% · not a probability` : 'No confidence score — insufficient evidence'));
  root.append(verdict);
  root.append(make('div', 'result-summary', result.summary || 'The claim could not be assessed.'));

  const columns = make('div', 'result-columns');
  const evidenceBlock = make('section', 'result-block');
  evidenceBlock.append(make('h3', '', `RETRIEVED REPORTING · ${(result.evidence || []).length}`));
  if (result.evidence?.length) {
    result.evidence.forEach((item) => {
      const entry = make('div', 'evidence-item');
      const link = make('a', '', item.title || item.domain);
      link.href = item.url;
      link.target = '_blank';
      link.rel = 'noopener noreferrer';
      entry.append(link);
      entry.append(make('p', '', item.excerpt || item.domain));
      entry.append(make('span', `evidence-tag ${item.relationship || ''}`, `${item.domain} · ${(item.relationship || 'not assessed').replace('_', ' ').toUpperCase()}`));
      evidenceBlock.append(entry);
    });
  } else {
    evidenceBlock.append(make('p', 'result-note', 'No readable article text was retrieved for independent NLI comparison.'));
  }

  const checksBlock = make('section', 'result-block');
  checksBlock.append(make('h3', '', `FACT-CHECK REVIEWS · ${(result.fact_checks || []).length}`));
  if (result.fact_checks?.length) {
    result.fact_checks.forEach((review) => {
      const entry = make('div', 'evidence-item');
      const link = make('a', '', review.review_title || 'Open fact-check review');
      link.href = review.review_url;
      link.target = '_blank';
      link.rel = 'noopener noreferrer';
      entry.append(link);
      entry.append(make('p', '', `${review.publisher} · Rating: ${review.rating} · Claim match: ${Math.round((review.match_score || 0) * 100)}%`));
      checksBlock.append(entry);
    });
  } else {
    checksBlock.append(make('p', 'result-note', 'No closely matching fact-check review was found, or the Google Fact Check API key is not configured.'));
  }
  const signal = result.pattern_signal || {};
  checksBlock.append(make('h3', '', 'ML TEXT-PATTERN SIGNAL'));
  if (signal.available) {
    checksBlock.append(make('div', 'signal-row', `Dataset label: ${signal.label} · classifier score: ${Math.round((signal.confidence || 0) * 100)}%`));
    checksBlock.append(make('p', 'result-note', signal.note));
  } else {
    checksBlock.append(make('div', 'signal-row', 'Classifier not trained yet.'));
    checksBlock.append(make('p', 'result-note', signal.note || 'Train the optional model with a labelled CSV dataset.'));
  }
  columns.append(evidenceBlock, checksBlock);
  root.append(columns);
  if (result.extracted_text) {
    const extractedBlock = make('section', 'result-block extracted-text-block');
    extractedBlock.append(make('h3', '', 'TEXT READ FROM SCREENSHOT'));
    extractedBlock.append(make('p', 'extracted-text', result.extracted_text));
    if (result.translated_claim) {
      extractedBlock.append(make('h3', '', 'ENGLISH TEXT USED FOR EVIDENCE SEARCH'));
      extractedBlock.append(make('p', 'extracted-text', result.translated_claim));
    }
    root.append(extractedBlock);
  }
  if (result.translation_message) root.append(make('p', 'translation-warning', result.translation_message));
  root.append(make('p', 'result-note', result.disclaimer || 'Automated analysis can be wrong. Check primary sources and context.'));
  panel.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
}

async function sendMessage(message) {
  const value = (message || '').trim();
  if (!value || state.busy) return;
  $('#chat-intro').classList.add('hidden');
  $('#suggestions').classList.add('hidden');
  addMessage('user', value);
  $('#chat-input').value = '';
  setBusy(true);
  try {
    const response = await fetch('/api/chat', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ message: value, region: state.region, category: state.category, language: state.language }),
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || 'Request failed.');
    if (data.translation_available === false && data.translation_message) {
      addMessage('assistant', data.translation_message, true);
    }
    if (data.type === 'news' || data.type === 'topic_news') {
      addMessage('assistant', data.message || 'Here are the latest news results.');
      if (data.news) {
        state.region = data.news.region || state.region;
        $$('.region-tab').forEach((tab) => tab.classList.toggle('active', tab.dataset.region === state.region));
        renderNews(data.news);
      }
    } else if (data.type === 'jobs') {
      addMessage('assistant', data.message || 'Here are job search links.', false, data.links || []);
    } else if (data.type === 'text') {
      addMessage('assistant', data.message || 'How can I help?');
    } else if (data.result) {
      addMessage('assistant', data.message || data.result.summary || 'Analysis complete.');
      renderVerification(data.result);
    } else {
      addMessage('assistant', data.message || 'I could not interpret that request.');
    }
  } catch (error) {
    addMessage('assistant', error.message, true);
  } finally {
    setBusy(false);
  }
}

async function verifyScreenshot(file) {
  if (state.busy) return;
  const allowed = ['image/png', 'image/jpeg', 'image/webp'];
  if (!allowed.includes(file.type)) {
    addMessage('assistant', 'Please choose a PNG, JPG or WEBP screenshot.', true);
    $('#news-image').value = '';
    return;
  }
  if (file.size > 8 * 1024 * 1024) {
    addMessage('assistant', 'This screenshot is larger than 8 MB. Choose a smaller image.', true);
    $('#news-image').value = '';
    return;
  }
  $('#chat-intro').classList.add('hidden');
  $('#suggestions').classList.add('hidden');
  addMessage('user', `Uploaded news screenshot: ${file.name}`);
  setBusy(true);
  const form = new FormData();
  form.append('image', file);
  form.append('language', state.language);
  try {
    const response = await fetch('/api/verify-image', { method: 'POST', body: form });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || 'Screenshot verification failed.');
    if (data.translation_available === false && data.translation_message) {
      addMessage('assistant', data.translation_message, true);
    }
    addMessage('assistant', data.message || data.result?.summary || 'Screenshot analysis complete.');
    if (data.result) renderVerification(data.result);
  } catch (error) {
    addMessage('assistant', error.message, true);
  } finally {
    setBusy(false);
    $('#news-image').value = '';
  }
}

async function loadHistory() {
  const list = $('#history-list');
  list.replaceChildren(make('div', 'loading-state', 'Loading history…'));
  try {
    const response = await fetch('/api/history');
    const data = await response.json();
    list.replaceChildren();
    if (!data.items?.length) {
      list.append(make('div', 'loading-state', 'No verification checks yet. Your completed checks will appear here.'));
      return;
    }
    data.items.forEach((item) => {
      const row = make('div', 'history-item');
      const left = make('div');
      left.append(make('div', 'history-claim', item.claim));
      left.append(make('div', 'history-date', formatDate(item.created_at)));
      row.append(left);
      row.append(make('span', `verdict-pill verdict-${item.verdict}`, verdictLabel(item.verdict)));
      list.append(row);
    });
  } catch {
    list.replaceChildren(make('div', 'loading-state', 'Could not load verification history.'));
  }
}

async function checkHealth() {
  try {
    const response = await fetch('/api/health');
    const health = await response.json();
    $('#system-status').textContent = 'Services online';
    const features = [health.nli_enabled ? 'NLI enabled' : 'NLI optional', health.factcheck_configured ? 'fact-check API ready' : 'fact-check key optional', health.translation_configured ? 'Kannada translation ready' : 'Kannada key optional'];
    $('#system-detail').textContent = features.join(' · ');
  } catch {
    $('#system-status').textContent = 'Connection issue';
    $('#system-detail').textContent = 'Refresh to retry';
  }
}

$('#chat-form').addEventListener('submit', (event) => {
  event.preventDefault();
  sendMessage($('#chat-input').value);
});
$('#chat-input').addEventListener('keydown', (event) => {
  if (event.key === 'Enter' && !event.shiftKey) {
    event.preventDefault();
    $('#chat-form').requestSubmit();
  }
});
$$('.suggestion').forEach((button) => button.addEventListener('click', () => {
  const prompt = button.dataset.prompt;
  if (prompt.includes('paste your news claim')) {
    $('#chat-input').value = '';
    $('#chat-input').placeholder = 'Paste the full news claim here…';
    $('#chat-input').focus();
  } else sendMessage(prompt);
}));
$$('.region-tab').forEach((button) => button.addEventListener('click', () => {
  state.region = button.dataset.region;
  $$('.region-tab').forEach((tab) => tab.classList.toggle('active', tab === button));
  loadNews();
}));
$$('.category-chip').forEach((button) => button.addEventListener('click', () => {
  state.category = button.dataset.category;
  $$('.category-chip').forEach((chip) => chip.classList.toggle('active', chip === button));
  loadNews();
}));
$('#refresh-news').addEventListener('click', () => loadNews(true));
$('#language-select').addEventListener('change', () => {
  state.language = $('#language-select').value;
  loadNews(true);
  if (state.language === 'kn') {
    addMessage('assistant', 'Kannada news selected. Headlines and verification explanations will be translated when Google Cloud Translation is configured.');
  } else {
    addMessage('assistant', 'English news selected.');
  }
});
$('#upload-image-button').addEventListener('click', () => $('#news-image').click());
$('#news-image').addEventListener('change', async () => {
  const file = $('#news-image').files?.[0];
  if (!file) return;
  $('#selected-image-name').textContent = file.name;
  await verifyScreenshot(file);
});
$('#view-all-news').addEventListener('click', (event) => { event.preventDefault(); loadNews(true); });
$('#refresh-history').addEventListener('click', loadHistory);
$$('.nav-link').forEach((link) => link.addEventListener('click', () => {
  $$('.nav-link').forEach((item) => item.classList.toggle('active', item === link));
  if (link.dataset.view === 'history') {
    $('#history').classList.remove('hidden');
    loadHistory();
    $('#history').scrollIntoView({ behavior: 'smooth', block: 'start' });
  } else if (link.dataset.view === 'verify') {
    $('#chat-input').focus();
    $('#verify').scrollIntoView({ behavior: 'smooth', block: 'start' });
  } else if (link.dataset.view === 'headlines') {
    $('#headlines').scrollIntoView({ behavior: 'smooth', block: 'start' });
  } else {
    $('#history').classList.add('hidden');
    window.scrollTo({ top: 0, behavior: 'smooth' });
  }
}));

$('#today-label').textContent = new Date().toLocaleDateString([], { weekday: 'short', day: '2-digit', month: 'short' }).toUpperCase();
$('#year').textContent = new Date().getFullYear();
checkHealth();
loadNews();
