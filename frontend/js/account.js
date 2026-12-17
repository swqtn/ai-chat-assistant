/* ============================================================
   account.js —— 修改密码弹窗
   ============================================================ */

const Account = {
  els: {},

  init() {
    this.els = {
      modal: document.getElementById('password-modal'),
      form: document.getElementById('form-change-password'),
      error: document.getElementById('password-error'),
      openBtn: document.getElementById('btn-change-password'),
      closeBtn: document.getElementById('btn-close-password'),
    };

    if (!this.els.modal || !this.els.form) return;

    this.els.openBtn.addEventListener('click', () => this.open());
    this.els.closeBtn.addEventListener('click', () => this.close());
    this.els.modal.querySelectorAll('[data-close-password]').forEach((el) => {
      el.addEventListener('click', () => this.close());
    });
    this.els.form.addEventListener('submit', (e) => this.submit(e));
    document.addEventListener('keydown', (e) => {
      if (e.key === 'Escape' && !this.els.modal.hidden) this.close();
    });
  },

  open() {
    this.els.form.reset();
    this.hideError();
    this.els.modal.hidden = false;
    const first = this.els.form.querySelector('input');
    if (first) setTimeout(() => first.focus(), 0);
  },

  close() {
    if (!this.els.modal) return;
    this.els.modal.hidden = true;
    this.els.form.reset();
    this.hideError();
  },

  showError(message) {
    this.els.error.textContent = message;
    this.els.error.hidden = false;
  },

  hideError() {
    if (!this.els.error) return;
    this.els.error.hidden = true;
    this.els.error.textContent = '';
  },

  async submit(e) {
    e.preventDefault();
    const form = e.target;
    const oldPassword = form.old_password.value;
    const newPassword = form.new_password.value;
    const confirmPassword = form.confirm_password.value;

    if (!oldPassword || !newPassword) {
      this.showError('当前密码和新密码都要填写');
      return;
    }
    if (newPassword.length < 6) {
      this.showError('新密码至少 6 位');
      return;
    }
    if (newPassword !== confirmPassword) {
      this.showError('两次输入的新密码不一致');
      return;
    }
    if (newPassword === oldPassword) {
      this.showError('新密码不能与当前密码相同');
      return;
    }

    const btn = form.querySelector('button[type="submit"]');
    btn.disabled = true;
    btn.textContent = '修改中…';
    this.hideError();

    try {
      await API.changePassword({
        old_password: oldPassword,
        new_password: newPassword,
      });
      this.close();
      API.clearAuth();
      App.showAuthView('密码修改成功，请用新密码重新登录');
    } catch (err) {
      this.showError(err.message || '修改失败，请稍后重试');
    } finally {
      btn.disabled = false;
      btn.textContent = '确认修改';
    }
  },
};
