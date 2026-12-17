/* ============================================================
   auth.js —— 登录页 / 注册页
   ============================================================ */

const Auth = {
  els: {},
  current: 'login', // 当前显示的是哪一页

  init() {
    this.els = {
      viewLogin: document.getElementById('view-login'),
      viewRegister: document.getElementById('view-register'),
      formLogin: document.getElementById('form-login'),
      formRegister: document.getElementById('form-register'),
      loginError: document.getElementById('login-error'),
      registerError: document.getElementById('register-error'),
    };

    // 卡片底部的「立即注册 / 返回登录」两个按钮
    document.querySelectorAll('[data-goto]').forEach((btn) => {
      btn.addEventListener('click', () => this.go(btn.dataset.goto));
    });

    this.els.formLogin.addEventListener('submit', (e) => this.handleLogin(e));
    this.els.formRegister.addEventListener('submit', (e) => this.handleRegister(e));

    // 让浏览器的前进 / 后退键也能在登录页和注册页之间来回
    window.addEventListener('hashchange', () => {
      // 已经在聊天界面了，地址栏的变化不该把人拉回登录页
      if (App.inChat) return;
      const want = this.fromHash();
      if (want !== this.current) this.show(want);
    });

    // 直接访问 /#register 也能进注册页
    this.show(this.fromHash());
  },

  /** 地址栏里写的是哪一页 */
  fromHash() {
    return location.hash === '#register' ? 'register' : 'login';
  },

  /** 只改地址栏，不触发 hashchange（用 replaceState，不往历史里塞记录） */
  syncHash(name) {
    const hash = '#' + name;
    if (location.hash === hash) return;
    try {
      history.replaceState(null, '', hash);
    } catch {
      // 极少数环境下 replaceState 不可用，退化成直接改 hash
      location.hash = hash;
    }
  },

  /** 点链接切页。改 hash 会往历史里压一条，这样后退键就能用 */
  go(name) {
    const target = '#' + name;
    if (location.hash === target) {
      this.show(name); // hash 没变就不会触发 hashchange，得手动切
    } else {
      location.hash = target; // 触发 hashchange，由上面的监听器去 show
    }
  },

  /**
   * 真正切换页面。
   *
   * 关于滑入动画的重播：.auth-card 一直待在 DOM 里，只是被父级的
   * visibility 藏着，所以切页时 CSS 动画不会自己重跑一遍。
   * 这里手动「关掉动画 → 强制回流 → 恢复」，浏览器就会当成一个新元素，
   * 重新播放一次，卡片才有左右滑入的效果。
   */
  show(name) {
    if (name !== 'login' && name !== 'register') name = 'login';

    const isRegister = name === 'register';
    const target = isRegister ? this.els.viewRegister : this.els.viewLogin;
    const other = isRegister ? this.els.viewLogin : this.els.viewRegister;

    this.current = name;
    other.classList.remove('view--active');
    target.classList.add('view--active');

    const card = target.querySelector('.auth-card');
    if (card) {
      card.style.animation = 'none';
      void card.offsetWidth; // 强制回流，让浏览器「忘掉」上一次的动画状态
      card.style.animation = '';
    }

    this.hideError();
  },

  async handleLogin(e) {
    e.preventDefault();
    const form = e.target;
    const username = form.username.value.trim();
    const password = form.password.value;

    if (!username || !password) {
      this.showError('用户名和密码都要填哦');
      return;
    }

    const btn = form.querySelector('button[type="submit"]');
    this.setBusy(btn, true, '登 录', '登录中…');
    this.hideError();

    try {
      const user = await API.login({ username, password });
      form.reset();
      await App.enterChat(user);
    } catch (err) {
      this.showError(err.message);
    } finally {
      this.setBusy(btn, false, '登 录', '登录中…');
    }
  },

  async handleRegister(e) {
    e.preventDefault();
    const form = e.target;
    const username = form.username.value.trim();
    const nickname = form.nickname.value.trim();
    const password = form.password.value;
    const confirm = form.confirm.value;

    if (username.length < 3) {
      this.showError('用户名至少 3 位');
      return;
    }
    if (password.length < 6) {
      this.showError('密码至少 6 位');
      return;
    }
    if (password !== confirm) {
      this.showError('两次输入的密码不一致');
      return;
    }

    const btn = form.querySelector('button[type="submit"]');
    this.setBusy(btn, true, '注 册', '注册中…');
    this.hideError();

    try {
      await API.register({ username, password, nickname: nickname || null });
      // 注册成功直接帮他登录，少一步操作
      await API.login({ username, password });
      form.reset();
      await App.enterChat(API.getUser());
    } catch (err) {
      this.showError(err.message);
    } finally {
      this.setBusy(btn, false, '注 册', '注册中…');
    }
  },

  setBusy(btn, busy, textIdle, textBusy) {
    if (!btn) return;
    btn.disabled = busy;
    btn.textContent = busy ? textBusy : textIdle;
  },

  /** 错误提示显示在当前这一页上，两页各有各的提示框 */
  showError(message) {
    const el =
      this.current === 'register' ? this.els.registerError : this.els.loginError;
    if (!el) return;

    el.textContent = message;
    el.hidden = false;
    // 重新触发抖动动画
    el.style.animation = 'none';
    void el.offsetWidth;
    el.style.animation = '';
  },

  hideError() {
    for (const el of [this.els.loginError, this.els.registerError]) {
      if (!el) continue;
      el.hidden = true;
      el.textContent = '';
    }
  },

  /** 退出登录时调用：清空两个表单，回到登录页 */
  reset() {
    this.els.formLogin.reset();
    this.els.formRegister.reset();
    this.show('login');
    this.syncHash('login');
  },
};
