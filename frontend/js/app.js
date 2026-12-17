/* ============================================================
   app.js —— 应用入口
   负责：视图切换、启动时恢复登录状态
   ============================================================ */

const App = {
  els: {},
  inChat: false, // 当前是不是在聊天界面（登录/注册页的 hash 监听要用到）

  init() {
    this.els = {
      viewChat: document.getElementById('view-chat'),
    };

    Auth.init();
    Chat.init();
    Account.init();

    // token 过期时，api.js 会抛出这个事件，我们切回登录页
    window.addEventListener('auth:expired', () => {
      if (this.inChat) {
        this.showAuthView('登录已过期，请重新登录');
      }
    });

    this.bootstrap();
  },

  /** 页面加载时：本地有 token 就先验证一下还能不能用 */
  async bootstrap() {
    if (!API.isLoggedIn()) {
      // 没登录就直接看登录页。这里刻意不调用 showAuthView()，
      // 因为它会把页面重置回登录页 —— 那用户直接访问 /#register 就被弹回去了。
      // Auth.init() 已经按地址栏决定好显示哪一页了，这里什么都不用做。
      this.inChat = false;
      this.els.viewChat.classList.remove('view--active');
      return;
    }

    try {
      const user = await API.me();
      // 顺便刷新一下本地缓存的用户信息（比如改了昵称）
      localStorage.setItem('chatboat_user', JSON.stringify(user));
      await this.enterChat(user);
    } catch {
      // token 失效，老老实实回登录页
      API.clearAuth();
      this.showAuthView();
    }
  },

  /** 登录成功后进入聊天界面 */
  async enterChat(user) {
    // 先重置登录页，再切到聊天界面。
    // 顺序不能反：这两个视图都是 position:fixed 铺满全屏的，
    // 如果先切聊天再重置登录页，两个视图会同时带上 .view--active 叠在一起。
    Auth.reset();
    Chat.fillUserInfo();
    this.showChatView();
    await Chat.loadConversations();
  },

  /** 回到登录页。message 不为空时，顺便在登录页上提示一句 */
  showAuthView(message) {
    this.inChat = false;
    this.els.viewChat.classList.remove('view--active');
    // 清理上一个账号的会话/消息，并中止尚未结束的流式请求
    if (window.Account) Account.close();
    Chat.reset();
    Auth.reset();
    if (message) Auth.showError(message);
  },

  showChatView() {
    Auth.els.viewLogin.classList.remove('view--active');
    Auth.els.viewRegister.classList.remove('view--active');
    this.els.viewChat.classList.add('view--active');
    this.inChat = true;
  },
};

document.addEventListener('DOMContentLoaded', () => App.init());
