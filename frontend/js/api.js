/* ============================================================
   api.js —— 后端接口封装
   1. 统一管理 token（存在 localStorage）
   2. 统一处理错误提示
   3. 每个接口对应一个方法，业务代码里不直接写 fetch
   ============================================================ */

const TOKEN_KEY = 'chatboat_token';
const USER_KEY = 'chatboat_user';

const API = {
  /* ---------- 登录状态 ---------- */

  getToken() {
    return localStorage.getItem(TOKEN_KEY);
  },

  getUser() {
    try {
      return JSON.parse(localStorage.getItem(USER_KEY) || 'null');
    } catch {
      return null;
    }
  },

  saveAuth(token, user) {
    localStorage.setItem(TOKEN_KEY, token);
    localStorage.setItem(USER_KEY, JSON.stringify(user));
  },

  clearAuth() {
    localStorage.removeItem(TOKEN_KEY);
    localStorage.removeItem(USER_KEY);
  },

  isLoggedIn() {
    return !!this.getToken();
  },

  /* ---------- 内部工具 ---------- */

  /**
   * 从后端的错误响应里提取一句人能看懂的话。
   * FastAPI 有两种错误格式：
   *   业务错误    {"detail": "用户名或密码错误"}
   *   参数校验错  {"detail": [{"loc": ["body","username"], "msg": "..."}]}
   */
  _extractError(data, status) {
    if (!data) return `请求失败（HTTP ${status}）`;
    const detail = data.detail;

    if (typeof detail === 'string') return detail;

    if (Array.isArray(detail) && detail.length) {
      return detail
        .map((e) => {
          const field = Array.isArray(e.loc) ? e.loc[e.loc.length - 1] : '';
          return field ? `${field}: ${e.msg}` : e.msg;
        })
        .join('；');
    }

    return `请求失败（HTTP ${status}）`;
  },

  /**
   * 发请求。
   * 401 统一处理：清掉本地登录状态，回到登录页。
   */
  async request(path, { method = 'GET', body = null, auth = true } = {}) {
    const headers = {};
    if (body !== null) headers['Content-Type'] = 'application/json';
    if (auth && this.getToken()) {
      headers['Authorization'] = `Bearer ${this.getToken()}`;
    }

    let resp;
    try {
      resp = await fetch(path, {
        method,
        headers,
        body: body !== null ? JSON.stringify(body) : undefined,
      });
    } catch {
      // fetch 本身抛异常，通常是服务没起来
      throw new Error('连不上服务器，请确认后端已经启动');
    }

    // 204 之类的空响应
    const text = await resp.text();
    let data = null;
    if (text) {
      try {
        data = JSON.parse(text);
      } catch {
        data = null;
      }
    }

    if (resp.status === 401 && auth) {
      this.clearAuth();
      // 通知 app.js 切回登录页（第一次加载时还没登录，忽略即可）
      window.dispatchEvent(new CustomEvent('auth:expired'));
    }

    if (!resp.ok) {
      throw new Error(this._extractError(data, resp.status));
    }

    return data;
  },

  /* ---------- 认证 ---------- */

  register(payload) {
    return this.request('/api/auth/register', {
      method: 'POST',
      body: payload,
      auth: false,
    });
  },

  async login(payload) {
    const data = await this.request('/api/auth/login', {
      method: 'POST',
      body: payload,
      auth: false,
    });
    this.saveAuth(data.access_token, data.user);
    return data.user;
  },

  me() {
    return this.request('/api/auth/me');
  },

  changePassword(payload) {
    return this.request('/api/auth/change-password', {
      method: 'POST',
      body: payload,
    });
  },

  /**
   * 上传单个图片/文件。multipart/form-data 不能用 request() 的 JSON 请求，
   * 所以单独写一个 fetch，错误处理和 401 逻辑保持一致。
   */
  async uploadFile(file) {
    const form = new FormData();
    form.append('file', file);
    const headers = {};
    if (this.getToken()) headers.Authorization = `Bearer ${this.getToken()}`;

    let resp;
    try {
      resp = await fetch('/api/uploads', { method: 'POST', headers, body: form });
    } catch {
      throw new Error('连不上服务器，请确认后端已经启动');
    }

    const text = await resp.text();
    let data = null;
    if (text) {
      try {
        data = JSON.parse(text);
      } catch {
        data = null;
      }
    }

    if (resp.status === 401) {
      this.clearAuth();
      window.dispatchEvent(new CustomEvent('auth:expired'));
    }
    if (!resp.ok) {
      throw new Error(this._extractError(data, resp.status));
    }
    return data;
  },

  /* ---------- 会话 ---------- */

  listConversations() {
    return this.request('/api/conversations');
  },

  createConversation(title = null) {
    return this.request('/api/conversations', {
      method: 'POST',
      body: { title },
    });
  },

  renameConversation(id, title) {
    return this.request(`/api/conversations/${id}`, {
      method: 'PATCH',
      body: { title },
    });
  },

  deleteConversation(id) {
    return this.request(`/api/conversations/${id}`, { method: 'DELETE' });
  },

  listMessages(id) {
    return this.request(`/api/conversations/${id}/messages`);
  },
};
