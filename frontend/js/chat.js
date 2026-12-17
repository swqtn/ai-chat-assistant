/* ============================================================
   chat.js —— 聊天核心：会话列表、消息渲染、SSE 流式接收
   ============================================================ */

const ATTACH_MAX_FILES = 3;
const ATTACH_MAX_BYTES = 10 * 1024 * 1024;
const ATTACH_ALLOWED_EXTS = new Set([
  '.jpg', '.jpeg', '.png', '.gif', '.webp',
  '.pdf', '.txt', '.md', '.csv', '.json',
  '.doc', '.docx', '.xls', '.xlsx', '.ppt', '.pptx', '.zip',
]);
const ATTACH_IMAGE_EXTS = new Set(['.jpg', '.jpeg', '.png', '.gif', '.webp']);

const Chat = {
  conversations: [],
  currentId: null,
  streaming: false,
  controller: null, // 用来中途取消流式请求
  pendingFiles: [], // [{ file, previewUrl }]

  els: {},

  /* ============================================================
     初始化
     ============================================================ */
  init() {
    this.els = {
      list: document.getElementById('conversation-list'),
      messages: document.getElementById('message-area'),
      emptyState: document.getElementById('empty-state'),
      title: document.getElementById('chat-title'),
      status: document.getElementById('chat-status'),
      input: document.getElementById('input'),
      send: document.getElementById('btn-send'),
      newChat: document.getElementById('btn-new-chat'),
      rename: document.getElementById('btn-rename'),
      del: document.getElementById('btn-delete'),
      logout: document.getElementById('btn-logout'),
      sidebar: document.getElementById('sidebar'),
      mask: document.getElementById('sidebar-mask'),
      menu: document.getElementById('btn-menu'),
      nickname: document.getElementById('user-nickname'),
      username: document.getElementById('user-username'),
      avatar: document.getElementById('user-avatar'),
      fileInput: document.getElementById('file-input'),
      attachBtn: document.getElementById('btn-attach'),
      pendingFiles: document.getElementById('pending-files'),
    };

    this.bindEvents();
    this.autoResizeInput();
  },

  bindEvents() {
    const { input, send, newChat, rename, del, logout, menu, mask } = this.els;

    send.addEventListener('click', () => {
      // 正在输出时，按钮变成「停止」
      if (this.streaming) {
        this.stopStreaming();
      } else {
        this.send();
      }
    });

    input.addEventListener('keydown', (e) => {
      // Enter 发送，Shift+Enter 换行
      if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) {
        e.preventDefault();
        if (!this.streaming) this.send();
      }
    });

    input.addEventListener('input', () => this.autoResizeInput());

    // 附件选择
    if (this.els.attachBtn && this.els.fileInput) {
      this.els.attachBtn.addEventListener('click', () => {
        if (!this.streaming) this.els.fileInput.click();
      });
      this.els.fileInput.addEventListener('change', (e) => {
        this.addPendingFiles(Array.from(e.target.files || []));
        e.target.value = ''; // 允许再次选择同一个文件
      });
    }

    newChat.addEventListener('click', () => this.createConversation());
    rename.addEventListener('click', () => this.renameCurrent());
    del.addEventListener('click', () => this.deleteCurrent());
    logout.addEventListener('click', () => this.logout());

    // 手机端抽屉
    menu.addEventListener('click', () => this.toggleSidebar(true));
    mask.addEventListener('click', () => this.toggleSidebar(false));
  },

  /* ============================================================
     会话列表
     ============================================================ */
  async loadConversations() {
    try {
      this.conversations = (await API.listConversations()) || [];
    } catch (err) {
      this.toast(err.message, true);
      this.conversations = [];
    }
    this.renderConversations();
  },

  renderConversations() {
    const { list } = this.els;
    list.innerHTML = '';

    if (!this.conversations.length) {
      const tip = document.createElement('li');
      tip.className = 'conv-empty';
      tip.textContent = '还没有对话，点上面「新建对话」开始吧';
      list.appendChild(tip);
      return;
    }

    for (const conv of this.conversations) {
      const li = document.createElement('li');
      li.className = 'conv-item' + (conv.id === this.currentId ? ' conv-item--active' : '');
      li.dataset.id = conv.id;

      const body = document.createElement('div');
      body.className = 'conv-item__body';

      const title = document.createElement('div');
      title.className = 'conv-item__title';
      title.textContent = conv.title;

      const preview = document.createElement('div');
      preview.className = 'conv-item__preview';
      preview.textContent = conv.last_message || '暂无消息';

      body.append(title, preview);

      const delBtn = document.createElement('button');
      delBtn.className = 'conv-item__del';
      delBtn.type = 'button';
      delBtn.title = '删除这个对话';
      delBtn.textContent = '✕';
      delBtn.addEventListener('click', (e) => {
        e.stopPropagation(); // 别触发外层的「打开会话」
        this.deleteConversation(conv.id);
      });

      li.append(body, delBtn);
      li.addEventListener('click', () => this.openConversation(conv.id));
      list.appendChild(li);
    }
  },

  async createConversation() {
    try {
      const conv = await API.createConversation();
      this.conversations.unshift(conv);
      this.renderConversations();
      await this.openConversation(conv.id);
      this.els.input.focus();
      this.toggleSidebar(false);
    } catch (err) {
      this.toast(err.message, true);
    }
  },

  async openConversation(id) {
    if (this.streaming) return; // 正在输出时不允许切换，避免状态错乱

    this.currentId = id;
    this.renderConversations();

    const conv = this.conversations.find((c) => c.id === id);
    this.els.title.textContent = conv ? conv.title : '对话';

    this.els.messages.innerHTML = '';
    this.setComposerEnabled(true);

    try {
      const messages = (await API.listMessages(id)) || [];
      if (!messages.length) {
        this.showEmptyState('开始聊天吧', '说点什么，AI 会记住这个对话里的内容');
      } else {
        for (const m of messages) {
          this.appendMessage(m.role, m.content, m.attachments || []);
        }
        this.scrollToBottom(true);
      }
    } catch (err) {
      this.toast(err.message, true);
    }

    this.toggleSidebar(false);
  },

  async renameCurrent() {
    if (this.currentId === null) {
      this.toast('先选一个对话');
      return;
    }
    const conv = this.conversations.find((c) => c.id === this.currentId);
    const next = window.prompt('给这个对话起个名字：', conv ? conv.title : '');
    if (next === null) return;

    const title = next.trim();
    if (!title) {
      this.toast('名字不能为空');
      return;
    }

    try {
      const updated = await API.renameConversation(this.currentId, title);
      if (conv) conv.title = updated.title;
      this.els.title.textContent = updated.title;
      this.renderConversations();
    } catch (err) {
      this.toast(err.message, true);
    }
  },

  async deleteCurrent() {
    if (this.currentId === null) {
      this.toast('先选一个对话');
      return;
    }
    await this.deleteConversation(this.currentId);
  },

  async deleteConversation(id) {
    const conv = this.conversations.find((c) => c.id === id);
    const name = conv ? conv.title : '这个对话';
    if (!window.confirm(`确定删除「${name}」吗？聊天记录会被一起删掉。`)) return;

    try {
      await API.deleteConversation(id);
      this.conversations = this.conversations.filter((c) => c.id !== id);
      this.renderConversations();

      if (this.currentId === id) {
        this.currentId = null;
        this.els.title.textContent = '新对话';
        this.els.messages.innerHTML = '';
        this.showEmptyState(
          '开始一段新的对话',
          '点左侧「新建对话」，就可以和大模型聊天了。'
        );
      }
      this.toast('已删除');
    } catch (err) {
      this.toast(err.message, true);
    }
  },

  /* ============================================================
     发消息 + 流式接收
     ============================================================ */
  async send() {
    if (this.streaming) return;

    const text = this.els.input.value.trim();
    const files = this.pendingFiles.map((item) => item.file);
    if (!text && !files.length) return;

    if (this.currentId === null) {
      this.toast('先新建或选择一个对话');
      return;
    }

    // 只有附件没文字时，给消息一个可读的默认文本
    const messageText = text || '请查看我上传的附件';

    // 先上传附件（上传期间禁用输入和发送按钮）
    let uploaded = [];
    if (files.length) {
      this.setStreaming(true);
      this.els.status.textContent = '正在上传附件…';
      this.els.status.classList.add('chat__status--on');
      try {
        for (const file of files) {
          uploaded.push(await API.uploadFile(file));
        }
      } catch (err) {
        this.setStreaming(false);
        this.els.status.textContent = '';
        this.els.status.classList.remove('chat__status--on');
        this.toast(err.message || '附件上传失败', true);
        return;
      }
      this.clearPendingFiles();
    }

    // 清掉空状态提示
    const empty = this.els.messages.querySelector('.empty');
    if (empty) empty.remove();

    // 把用户消息和附件显示出来
    this.appendMessage('user', messageText, uploaded);
    this.els.input.value = '';
    this.autoResizeInput();
    this.scrollToBottom();

    await this.streamReply(this.currentId, messageText, uploaded.map((a) => a.id));
  },

  async streamReply(conversationId, text, attachmentIds = []) {
    this.setStreaming(true);
    this.els.status.textContent = '';
    this.els.status.classList.remove('chat__status--on');

    // AI 气泡先占位，显示三个跳点
    const { bubble, textSpan, cursor } = this.appendStreamingMessage();
    const typing = document.createElement('span');
    typing.className = 'typing';
    typing.innerHTML = '<span></span><span></span><span></span>';
    bubble.insertBefore(typing, textSpan);

    let received = false;
    let failed = false;
    let aborted = false;
    let sessionExpired = false;

    this.startTypewriter(textSpan);
    this.controller = new AbortController();

    try {
      const resp = await fetch('/api/chat/stream', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          Authorization: `Bearer ${API.getToken()}`,
        },
        body: JSON.stringify({
          conversation_id: conversationId,
          message: text,
          attachments: attachmentIds,
        }),
        signal: this.controller.signal,
      });

      if (!resp.ok) {
        const raw = await resp.text();
        let detail = `请求失败（HTTP ${resp.status}）`;
        try {
          const parsed = JSON.parse(raw);
          if (typeof parsed.detail === 'string') detail = parsed.detail;
        } catch {
          /* 忽略解析失败 */
        }
        if (resp.status === 401) {
          sessionExpired = true;
          API.clearAuth();
          window.dispatchEvent(new CustomEvent('auth:expired'));
        }
        throw new Error(detail);
      }
      if (!resp.body) throw new Error('浏览器不支持流式读取响应');

      /* ---------- 手动解析 SSE ----------
         为什么要自己解析而不用 EventSource？
         因为 EventSource 不能带 Authorization 请求头，而且只支持 GET。
         这里用 fetch + ReadableStream，既能带 token 又能 POST。

         注意 buffer 的作用：一条 SSE 消息可能被 TCP 切成两半，
         直接对每个 chunk 做 split 会丢掉半条数据。
         所以要拼接起来再切，最后一段不完整的留到下一轮。
      ------------------------------------ */
      const reader = resp.body.getReader();
      const decoder = new TextDecoder('utf-8');
      let buffer = '';

      while (true) {
        const { done, value } = await reader.read();
        if (done) break;

        buffer += decoder.decode(value, { stream: true });

        const blocks = buffer.split('\n\n');
        buffer = blocks.pop(); // 最后一段可能不完整，留着

        for (const block of blocks) {
          const line = block.split('\n').find((l) => l.startsWith('data: '));
          if (!line) continue;

          const payload = line.slice(6); // 去掉 "data: "
          if (payload === '[DONE]') continue;

          let evt;
          try {
            evt = JSON.parse(payload);
          } catch {
            continue;
          }

          if (evt.type === 'start') {
            typing.remove();
          } else if (evt.type === 'token') {
            if (!received) {
              received = true;
              this.els.status.textContent = '正在输入…';
              this.els.status.classList.add('chat__status--on');
            }
            this.pushText(evt.content);
          } else if (evt.type === 'title') {
            this.applyTitle(conversationId, evt.title);
          } else if (evt.type === 'error') {
            failed = true;
            typing.remove();
            this.setTextNow(evt.message);
            bubble.parentElement.classList.add('msg--error');
          } else if (evt.type === 'done') {
            // 正常结束
          }
        }
      }
    } catch (err) {
      if (err.name === 'AbortError') {
        aborted = true; // 用户自己点了停止，不算错误
      } else {
        failed = true;
        typing.remove();
        this.setTextNow(err.message || '出错了');
        bubble.parentElement.classList.add('msg--error');
      }
    } finally {
      typing.remove();

      // 等缓冲里的字吐完再收尾，否则「停止」时最后半句话会被丢掉
      if (!failed) {
        await this.flushTypewriter();
        if (aborted && textSpan.textContent) textSpan.textContent += '（已停止）';
      }

      cursor.remove();
      this.controller = null;
      this.setStreaming(false);
      this.els.status.classList.remove('chat__status--on');

      // 一条内容都没收到，把空气泡去掉，别留个空气泡在那
      if (!received && failed) {
        // 保留错误气泡（上面已经填了错误文字）
      } else if (!received && !textSpan.textContent) {
        bubble.parentElement.remove();
      }

      this.scrollToBottom();
      if (!sessionExpired && API.getToken()) {
        await this.loadConversations();
        this.renderConversations();
      }
    }
  },

  stopStreaming() {
    if (this.controller) {
      this.controller.abort();
      this.toast('已停止输出');
    }
  },

  applyTitle(conversationId, title) {
    const conv = this.conversations.find((c) => c.id === conversationId);
    if (conv) conv.title = title;
    if (this.currentId === conversationId) {
      this.els.title.textContent = title;
    }
  },

  /* ============================================================
     打字机平滑输出
     ============================================================
     实测 qwen3.8-max 是按「一小段」返回的，短回答（比如「好的」）
     会整段一次性到齐。如果收到什么就立刻贴到页面上，
     短回答会「啪」地整段蹦出来，完全看不到逐字效果。

     所以这里加一个缓冲队列：收到的文字先入队，
     再由定时器匀速取出。每次取多少按积压量自适应 ——
     积压多就多吐一点（长回答不会被拖慢），积压少就逐字吐
     （短回答也有打字机感）。无论多长的回答，
     最后一段的收尾时间都稳定在 1 秒以内。

     用 setTimeout 而不是 requestAnimationFrame：标签页切到后台时
     rAF 会完全停止，缓冲永远吐不完，流式状态就卡住了；
     setTimeout 虽然也会被降频，但一定会触发，不会卡死。
  ============================================================ */
  typeBuffer: '',
  typeTimer: null,
  typeSpan: null,
  typeDone: false,
  typeResolve: null,

  startTypewriter(span) {
    this.typeBuffer = '';
    this.typeSpan = span;
    this.typeDone = false;
    this.typeResolve = null;
  },

  pushText(chunk) {
    this.typeBuffer += chunk;
    this._typeStep();
  },

  _typeStep() {
    if (this.typeTimer !== null) return; // 已经在跑了

    const run = () => {
      this.typeTimer = null;
      if (!this.typeSpan) return;

      if (this.typeBuffer) {
        const n = Math.max(1, Math.ceil(this.typeBuffer.length / 8));
        this.typeSpan.textContent += this.typeBuffer.slice(0, n);
        this.typeBuffer = this.typeBuffer.slice(n);
        this.scrollToBottom();
      }

      if (this.typeBuffer || !this.typeDone) {
        this.typeTimer = setTimeout(run, 16);
      } else {
        const done = this.typeResolve;
        this.typeResolve = null;
        if (done) done();
      }
    };

    this.typeTimer = setTimeout(run, 16);
  },

  /** 流结束了，等缓冲里的字吐完再收尾 */
  flushTypewriter() {
    this.typeDone = true;
    if (this.typeTimer === null) return Promise.resolve();
    return new Promise((resolve) => {
      this.typeResolve = resolve;
    });
  },

  /** 出错/中断时用：丢掉还没吐完的缓冲，直接显示最终文字 */
  setTextNow(text) {
    this.typeBuffer = '';
    this.typeDone = true;
    if (this.typeTimer !== null) {
      clearTimeout(this.typeTimer);
      this.typeTimer = null;
    }
    if (this.typeResolve) {
      const done = this.typeResolve;
      this.typeResolve = null;
      done();
    }
    if (this.typeSpan) this.typeSpan.textContent = text;
  },

  /* ============================================================
     附件选择与渲染
     ============================================================ */
  fileExt(name) {
    const i = String(name || '').lastIndexOf('.');
    return i >= 0 ? String(name).slice(i).toLowerCase() : '';
  },

  isImageAttachment(att) {
    if (String(att.mime_type || '').startsWith('image/')) return true;
    return ATTACH_IMAGE_EXTS.has(this.fileExt(att.original_name || att.url || ''));
  },

  formatSize(bytes) {
    const n = Number(bytes) || 0;
    if (n < 1024) return `${n} B`;
    if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
    return `${(n / 1024 / 1024).toFixed(1)} MB`;
  },

  addPendingFiles(files) {
    let changed = false;
    for (const file of files) {
      if (this.pendingFiles.length >= ATTACH_MAX_FILES) {
        this.toast(`最多上传 ${ATTACH_MAX_FILES} 个附件`, true);
        break;
      }
      const ext = this.fileExt(file.name);
      if (!ATTACH_ALLOWED_EXTS.has(ext)) {
        this.toast(`不支持的文件类型：${file.name}`, true);
        continue;
      }
      if (file.size === 0) {
        this.toast(`不能上传空文件：${file.name}`, true);
        continue;
      }
      if (file.size > ATTACH_MAX_BYTES) {
        this.toast(`文件不能超过 10MB：${file.name}`, true);
        continue;
      }
      const previewUrl = ATTACH_IMAGE_EXTS.has(ext) ? URL.createObjectURL(file) : null;
      this.pendingFiles.push({ file, previewUrl });
      changed = true;
    }
    if (changed) this.renderPendingFiles();
  },

  renderPendingFiles() {
    const box = this.els.pendingFiles;
    if (!box) return;
    box.innerHTML = '';
    box.hidden = this.pendingFiles.length === 0;

    this.pendingFiles.forEach((item, index) => {
      const chip = document.createElement('div');
      chip.className = 'pending-file';

      if (item.previewUrl) {
        const img = document.createElement('img');
        img.className = 'pending-file__thumb';
        img.src = item.previewUrl;
        img.alt = item.file.name;
        chip.appendChild(img);
      } else {
        const icon = document.createElement('div');
        icon.className = 'pending-file__icon';
        icon.textContent = '📄';
        chip.appendChild(icon);
      }

      const info = document.createElement('div');
      info.className = 'pending-file__info';
      const name = document.createElement('span');
      name.className = 'pending-file__name';
      name.textContent = item.file.name;
      const size = document.createElement('span');
      size.className = 'pending-file__size';
      size.textContent = this.formatSize(item.file.size);
      info.append(name, size);

      const remove = document.createElement('button');
      remove.type = 'button';
      remove.className = 'pending-file__remove';
      remove.title = '移除附件';
      remove.textContent = '✕';
      remove.addEventListener('click', () => this.removePendingFile(index));

      chip.append(info, remove);
      box.appendChild(chip);
    });
  },

  removePendingFile(index) {
    const item = this.pendingFiles[index];
    if (!item) return;
    if (item.previewUrl) URL.revokeObjectURL(item.previewUrl);
    this.pendingFiles.splice(index, 1);
    this.renderPendingFiles();
  },

  clearPendingFiles() {
    for (const item of this.pendingFiles) {
      if (item.previewUrl) URL.revokeObjectURL(item.previewUrl);
    }
    this.pendingFiles = [];
    this.renderPendingFiles();
  },

  createAttachmentList(attachments) {
    const list = document.createElement('div');
    list.className = 'msg__attachments';

    for (const att of attachments) {
      const link = document.createElement('a');
      link.href = att.url;
      link.target = '_blank';
      link.rel = 'noopener noreferrer';
      const name = att.original_name || '附件';

      if (this.isImageAttachment(att)) {
        link.className = 'msg-attachment msg-attachment--image';
        const img = document.createElement('img');
        img.className = 'msg-attachment__img';
        img.src = att.url;
        img.alt = name;
        img.loading = 'lazy';
        const caption = document.createElement('span');
        caption.className = 'msg-attachment__caption';
        caption.textContent = name;
        link.append(img, caption);
      } else {
        link.className = 'msg-attachment msg-attachment--file';
        link.setAttribute('download', name);
        const icon = document.createElement('span');
        icon.className = 'msg-attachment__icon';
        icon.textContent = '📄';
        const info = document.createElement('span');
        info.className = 'msg-attachment__info';
        const title = document.createElement('span');
        title.className = 'msg-attachment__name';
        title.textContent = name;
        const meta = document.createElement('span');
        meta.className = 'msg-attachment__meta';
        meta.textContent = this.formatSize(att.size);
        info.append(title, meta);
        link.append(icon, info);
      }
      list.appendChild(link);
    }
    return list;
  },

  /* ============================================================
     消息渲染
     ============================================================ */
  appendMessage(role, content, attachments = []) {
    const wrap = document.createElement('div');
    wrap.className = `msg msg--${role}`;

    const avatar = document.createElement('div');
    avatar.className = 'msg__avatar';
    avatar.textContent = role === 'user' ? this.userInitial() : 'AI';

    const contentBox = document.createElement('div');
    contentBox.className = 'msg__content';

    const bubble = document.createElement('div');
    bubble.className = 'msg__bubble';
    if (content) {
      bubble.textContent = content; // 用 textContent 而不是 innerHTML，天然防 XSS
    } else {
      bubble.hidden = true;
    }
    contentBox.appendChild(bubble);
    if (attachments && attachments.length) {
      contentBox.appendChild(this.createAttachmentList(attachments));
    }

    wrap.append(avatar, contentBox);
    this.els.messages.appendChild(wrap);
    return wrap;
  },

  /** 创建一个正在流式输出的 AI 气泡，返回内部元素方便后续追加文字 */
  appendStreamingMessage() {
    const wrap = document.createElement('div');
    wrap.className = 'msg msg--assistant';

    const avatar = document.createElement('div');
    avatar.className = 'msg__avatar';
    avatar.textContent = 'AI';

    const bubble = document.createElement('div');
    bubble.className = 'msg__bubble';

    const textSpan = document.createElement('span');
    const cursor = document.createElement('span');
    cursor.className = 'cursor';

    bubble.append(textSpan, cursor);
    wrap.append(avatar, bubble);
    this.els.messages.appendChild(wrap);
    this.scrollToBottom();

    return { wrap, bubble, textSpan, cursor };
  },

  showEmptyState(title, text) {
    const box = document.createElement('div');
    box.className = 'empty';

    const icon = document.createElement('div');
    icon.className = 'empty__icon';
    icon.textContent = '💬';

    const h = document.createElement('h3');
    h.className = 'empty__title';
    h.textContent = title;

    const p = document.createElement('p');
    p.className = 'empty__text';
    p.textContent = text;

    box.append(icon, h, p);
    this.els.messages.appendChild(box);
  },

  /* ============================================================
     界面状态
     ============================================================ */
  setStreaming(on) {
    this.streaming = on;
    this.els.send.disabled = false;
    this.els.send.querySelector('.composer__send-icon').textContent = on ? '■' : '➤';
    this.els.send.title = on ? '停止输出' : '发送';
    this.els.input.disabled = on;
    if (this.els.attachBtn) this.els.attachBtn.disabled = on;
  },

  setComposerEnabled(on) {
    this.els.input.disabled = !on;
    this.els.send.disabled = !on;
    if (this.els.attachBtn) this.els.attachBtn.disabled = !on;
  },

  autoResizeInput() {
    const el = this.els.input;
    if (!el) return;
    el.style.height = 'auto';
    el.style.height = Math.min(el.scrollHeight, 160) + 'px';
  },

  scrollToBottom(instant = false) {
    const box = this.els.messages;
    if (!box) return;
    if (instant) {
      box.scrollTop = box.scrollHeight;
    } else {
      // 用 rAF 等浏览器完成布局后再滚，否则会差一截
      requestAnimationFrame(() => {
        box.scrollTop = box.scrollHeight;
      });
    }
  },

  toggleSidebar(open) {
    this.els.sidebar.classList.toggle('sidebar--open', open);
    this.els.mask.classList.toggle('sidebar-mask--on', open);
  },

  userInitial() {
    const user = API.getUser();
    const name = (user && (user.nickname || user.username)) || 'U';
    return name.trim().charAt(0).toUpperCase();
  },

  fillUserInfo() {
    const user = API.getUser();
    if (!user) return;
    this.els.nickname.textContent = user.nickname || user.username;
    this.els.username.textContent = '@' + user.username;
    this.els.avatar.textContent = this.userInitial();
  },

  /* ============================================================
     杂项
     ============================================================ */
  async logout() {
    if (!window.confirm('确定退出登录吗？')) return;
    API.clearAuth();
    this.reset();
    App.showAuthView();
  },

  reset() {
    if (this.controller) {
      this.controller.abort();
      this.controller = null;
    }
    if (this.typeTimer !== null) {
      clearTimeout(this.typeTimer);
      this.typeTimer = null;
    }
    if (this.typeResolve) {
      const done = this.typeResolve;
      this.typeResolve = null;
      done();
    }
    this.typeBuffer = '';
    this.typeDone = true;
    this.typeSpan = null;

    this.clearPendingFiles();
    if (this.els.fileInput) this.els.fileInput.value = '';

    this.conversations = [];
    this.currentId = null;
    this.streaming = false;
    if (this.els.list) this.els.list.innerHTML = '';
    if (this.els.messages) this.els.messages.innerHTML = '';
    if (this.els.title) this.els.title.textContent = '新对话';
    if (this.els.status) {
      this.els.status.textContent = '';
      this.els.status.classList.remove('chat__status--on');
    }
    if (this.els.input) this.els.input.disabled = false;
    if (this.els.send) {
      this.els.send.disabled = false;
      const icon = this.els.send.querySelector('.composer__send-icon');
      if (icon) icon.textContent = '➤';
      this.els.send.title = '发送';
    }
  },

  toast(message, isError = false) {
    const el = document.getElementById('toast');
    if (!el) return;

    el.textContent = message;
    el.hidden = false;
    el.classList.toggle('toast--error', isError);
    // 强制回流，保证连续两次 toast 也能重新播放动画
    void el.offsetWidth;
    el.classList.add('toast--show');

    clearTimeout(this._toastTimer);
    this._toastTimer = setTimeout(() => {
      el.classList.remove('toast--show');
      setTimeout(() => {
        el.hidden = true;
      }, 300);
    }, isError ? 3200 : 1800);
  },
};
