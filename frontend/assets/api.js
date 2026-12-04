/** 泥炭压砖台 API 封装 */
const API = {
  token() {
    return localStorage.getItem("peatbriq_token") || "";
  },
  headers(write) {
    const h = { "Content-Type": "application/json" };
    const t = this.token();
    if (t) h.Authorization = `Bearer ${t}`;
    return h;
  },
  async raw(path, opts = {}) {
    const r = await fetch(path, opts);
    const text = await r.text();
    let body = null;
    try {
      body = text ? JSON.parse(text) : null;
    } catch {
      body = { detail: text };
    }
    if (!r.ok) {
      const msg = (body && body.detail) || r.statusText;
      throw new Error(typeof msg === "string" ? msg : JSON.stringify(msg));
    }
    return body;
  },
  get(path) {
    return this.raw(path, { headers: this.headers() });
  },
  post(path, data) {
    return this.raw(path, {
      method: "POST",
      headers: this.headers(true),
      body: JSON.stringify(data || {}),
    });
  },
  patch(path, data) {
    return this.raw(path, {
      method: "PATCH",
      headers: this.headers(true),
      body: JSON.stringify(data || {}),
    });
  },
  login(name, password) {
    return this.post("/api/login", { login_name: name, password });
  },
  logout() {
    localStorage.removeItem("peatbriq_token");
    localStorage.removeItem("peatbriq_user");
    window.location.href = "/login.html";
  },
  requireAuth() {
    if (!this.token()) window.location.href = "/login.html";
  },
};