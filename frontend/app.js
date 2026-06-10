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
                    sourcesHtml = '<div class="sources-container">';
                    data.sources.forEach(s => {
                      sourcesHtml += `
                        <div class="source-pill tooltip">
                          <i class="ri-file-text-line"></i>
                          <span>${s.source} (p. ${s.page})</span>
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

  function sendChat(question) {
    const headers = { 'Content-Type': 'application/json' };
    const apiKey = localStorage.getItem('sap_kb_api_key');
    if (apiKey) headers['X-API-Key'] = apiKey;
    return fetch('/chat', {
      method: 'POST',
      headers,
      body: JSON.stringify({ question: question, stream: true })
    });
  }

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
