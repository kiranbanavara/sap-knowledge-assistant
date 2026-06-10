document.addEventListener('DOMContentLoaded', () => {
  const chatForm = document.getElementById('chat-form');
  const queryInput = document.getElementById('query-input');
  const chatMessages = document.getElementById('chat-messages');
  const sendBtn = document.getElementById('send-btn');
  const tokensBadge = document.getElementById('tokens-badge');
  const tokensCount = document.getElementById('tokens-count');

  // Configure marked to sanitize HTML or use breaks
  marked.setOptions({
    breaks: true,
    gfm: true
  });

  // Auto-resize textarea
  queryInput.addEventListener('input', function() {
    this.style.height = 'auto';
    this.style.height = (this.scrollHeight) + 'px';
    
    // Enable/disable send btn
    if (this.value.trim().length > 0) {
      sendBtn.disabled = false;
    } else {
      sendBtn.disabled = true;
    }
  });

  // Handle enter key to send (Shift+Enter for newline)
  queryInput.addEventListener('keydown', function(e) {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      if (this.value.trim().length > 0) {
        chatForm.dispatchEvent(new Event('submit'));
      }
    }
  });

  chatForm.addEventListener('submit', async (e) => {
    e.preventDefault();
    const question = queryInput.value.trim();
    if (!question) return;

    // Add user message
    appendMessage('user', question);
    
    // Reset input
    queryInput.value = '';
    queryInput.style.height = 'auto';
    sendBtn.disabled = true;
    tokensBadge.style.display = 'none';

    // Add bot placeholder
    const botMessageId = 'msg-' + Date.now();
    appendMessage('assistant', '<div class="typing-indicator"><div class="typing-dot"></div><div class="typing-dot"></div><div class="typing-dot"></div></div>', botMessageId, true);

    try {
      // Setup fetch for streaming SSE
      let response = await sendChat(question);

      // Deployment may require an API key — ask once, remember it
      if (response.status === 401) {
        const key = window.prompt('This deployment requires an API key:');
        if (key && key.trim()) {
          localStorage.setItem('sap_kb_api_key', key.trim());
          response = await sendChat(question);
        }
      }

      if (!response.ok) {
        if (response.status === 401) {
          localStorage.removeItem('sap_kb_api_key');
          throw new Error('Invalid API key');
        }
        throw new Error(`Server returned ${response.status}`);
      }

      const reader = response.body.getReader();
      const decoder = new TextDecoder("utf-8");
      let done = false;

      const messageElement = document.getElementById(botMessageId).querySelector('.message-content');
      let textBuffer = "";
      messageElement.innerHTML = ""; // Clear typing indicator

      while (!done) {
        const { value, done: readerDone } = await reader.read();
        done = readerDone;
        if (value) {
          const chunk = decoder.decode(value, { stream: true });
          const lines = chunk.split('\n');
          
          for (const line of lines) {
            if (line.startsWith('data: ')) {
              const dataStr = line.replace('data: ', '').trim();
              if (!dataStr) continue;
              
              try {
                const data = JSON.parse(dataStr);
                
                if (data.type === 'text') {
                  textBuffer += data.content;
                  messageElement.innerHTML = marked.parse(textBuffer);
                  scrollToBottom();
                } else if (data.type === 'done') {
                  // Finalizing the chunk
                  let sourcesHtml = '';
                  if (data.sources && data.sources.length > 0) {
                    const seen = new Set();
                    sourcesHtml = '<div class="sources-container">';
                    data.sources.forEach(s => {
                      // Page numbers only exist for paginated formats (PDF);
                      // one pill per document, not per retrieved chunk.
                      const label = s.page != null ? `${s.source} (p. ${s.page})` : s.source;
                      if (seen.has(label)) return;
                      seen.add(label);
                      sourcesHtml += `
                        <div class="source-pill tooltip">
                          <i class="ri-file-text-line"></i>
                          <span>${label}</span>
                        </div>
                      `;
                    });
                    sourcesHtml += '</div>';
                  }
                  
                  // Append sources to the end
                  messageElement.innerHTML = marked.parse(textBuffer) + sourcesHtml;
                  
                  // Update tokens count
                  if (data.tokens_used) {
                    tokensBadge.style.display = 'inline-flex';
                    tokensCount.innerText = data.tokens_used;
                  }
                  scrollToBottom();
                }
              } catch (err) {
                console.error("Error parsing SSE data block:", err, dataStr);
              }
            }
          }
        }
      }
    } catch (error) {
      console.error('Error fetching chat response:', error);
      const messageElement = document.getElementById(botMessageId).querySelector('.message-content');
      messageElement.innerHTML = `<p style="color: #ff6b6b;"><i class="ri-error-warning-line"></i> Unable to reach the server.</p>`;
      scrollToBottom();
    }
  });

  function apiHeaders(extra = {}) {
    const headers = { ...extra };
    const apiKey = localStorage.getItem('sap_kb_api_key');
    if (apiKey) headers['X-API-Key'] = apiKey;
    return headers;
  }

  function sendChat(question) {
    return fetch('/chat', {
      method: 'POST',
      headers: apiHeaders({ 'Content-Type': 'application/json' }),
      body: JSON.stringify({ question: question, stream: true })
    });
  }

  // ── Knowledge Base panel ──────────────────────────────────────────────
  const settingsBtn = document.getElementById('settings-btn');
  const settingsOverlay = document.getElementById('settings-overlay');
  const settingsClose = document.getElementById('settings-close');
  const apiKeyInput = document.getElementById('api-key-input');
  const apiKeySave = document.getElementById('api-key-save');
  const docList = document.getElementById('doc-list');
  const docCount = document.getElementById('doc-count');
  const docFile = document.getElementById('doc-file');
  const docArea = document.getElementById('doc-area');
  const docUpload = document.getElementById('doc-upload');
  const uploadStatus = document.getElementById('upload-status');

  settingsBtn.addEventListener('click', () => {
    settingsOverlay.hidden = false;
    apiKeyInput.value = localStorage.getItem('sap_kb_api_key') || '';
    loadDocuments();
  });
  settingsClose.addEventListener('click', () => { settingsOverlay.hidden = true; });
  settingsOverlay.addEventListener('click', (e) => {
    if (e.target === settingsOverlay) settingsOverlay.hidden = true;
  });

  apiKeySave.addEventListener('click', () => {
    const key = apiKeyInput.value.trim();
    if (key) localStorage.setItem('sap_kb_api_key', key);
    else localStorage.removeItem('sap_kb_api_key');
    loadDocuments();
  });

  async function loadDocuments() {
    docList.innerHTML = '<li class="doc-empty">Loading…</li>';
    docCount.innerText = '';
    try {
      const response = await fetch('/documents', { headers: apiHeaders() });
      if (response.status === 401) {
        docList.innerHTML = '<li class="doc-empty">Enter the API key above to manage documents.</li>';
        return;
      }
      if (!response.ok) throw new Error(`Server returned ${response.status}`);
      const data = await response.json();
      renderDocuments(data);
    } catch (err) {
      console.error('Error loading documents:', err);
      docList.innerHTML = '<li class="doc-empty">Could not load documents.</li>';
    }
  }

  function renderDocuments(data) {
    docCount.innerText = `${data.documents.length} docs · ${data.total_chunks} chunks`;
    if (data.documents.length === 0) {
      docList.innerHTML = '<li class="doc-empty">No documents yet — upload one below.</li>';
      return;
    }
    docList.innerHTML = '';
    data.documents.forEach(doc => {
      const li = document.createElement('li');
      li.className = 'doc-item';
      li.innerHTML = `
        <i class="ri-file-text-line doc-icon"></i>
        <div class="doc-meta">
          <span class="doc-name"></span>
          <span class="doc-detail">${doc.process_area} · ${doc.language} · ${doc.chunks} chunks</span>
        </div>
        <button class="icon-btn doc-delete" aria-label="Delete document"><i class="ri-delete-bin-6-line"></i></button>
      `;
      li.querySelector('.doc-name').innerText = doc.source;
      li.querySelector('.doc-delete').addEventListener('click', () => deleteDocument(doc.source));
      docList.appendChild(li);
    });
  }

  async function deleteDocument(source) {
    if (!window.confirm(`Remove "${source}" from the knowledge base?`)) return;
    try {
      const response = await fetch(`/documents/${encodeURIComponent(source)}`, {
        method: 'DELETE',
        headers: apiHeaders()
      });
      if (!response.ok) throw new Error(`Server returned ${response.status}`);
      loadDocuments();
    } catch (err) {
      console.error('Error deleting document:', err);
      uploadStatus.innerText = 'Delete failed.';
    }
  }

  docUpload.addEventListener('click', async () => {
    const file = docFile.files[0];
    if (!file) {
      uploadStatus.innerText = 'Choose a file first.';
      return;
    }
    const formData = new FormData();
    formData.append('file', file);
    if (docArea.value) formData.append('process_area', docArea.value);

    docUpload.disabled = true;
    uploadStatus.innerText = `Indexing ${file.name}… (embedding can take a moment)`;
    try {
      const response = await fetch('/ingest', {
        method: 'POST',
        headers: apiHeaders(),
        body: formData
      });
      if (!response.ok) {
        const detail = await response.json().catch(() => ({}));
        throw new Error(detail.detail || `Server returned ${response.status}`);
      }
      const result = await response.json();
      uploadStatus.innerText = result.replaced_chunks > 0
        ? `Re-indexed ${result.source}: ${result.chunks_stored} chunks (replaced ${result.replaced_chunks}).`
        : `Indexed ${result.source}: ${result.chunks_stored} chunks.`;
      docFile.value = '';
      loadDocuments();
    } catch (err) {
      console.error('Upload failed:', err);
      uploadStatus.innerText = `Upload failed: ${err.message}`;
    } finally {
      docUpload.disabled = false;
    }
  });

  function appendMessage(role, content, id = null, isRawHTML = false) {
    const msgDiv = document.createElement('div');
    msgDiv.className = `message ${role}-message slide-in`;
    if (id) msgDiv.id = id;

    const iconClass = role === 'user' ? 'ri-user-3-line' : 'ri-robot-2-line';

    // Parse Markdown if user, Assistant will stream it piecewise
    let formattedContent = content;
    if (role === 'user' && !isRawHTML) {
      formattedContent = marked.parse(content);
    }

    msgDiv.innerHTML = `
      <div class="avatar"><i class="${iconClass}"></i></div>
      <div class="message-body">
        <div class="message-content">
          ${formattedContent}
        </div>
      </div>
    `;

    chatMessages.appendChild(msgDiv);
    scrollToBottom();
  }

  function scrollToBottom() {
    chatMessages.parentElement.scrollTop = chatMessages.parentElement.scrollHeight;
  }
});
