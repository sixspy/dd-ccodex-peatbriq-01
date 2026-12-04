/** Vue3 CDN：顶栏用户态与导航高亮 */
const { createApp } = Vue;

createApp({
  data() {
    return {
      userLabel: "",
      path: window.location.pathname,
    };
  },
  methods: {
    isActive(href) {
      return this.path.endsWith(href) || (href === "/index.html" && this.path === "/");
    },
    logout() {
      API.logout();
    },
  },
  mounted() {
    try {
      const u = JSON.parse(localStorage.getItem("peatbriq_user") || "null");
      if (u) this.userLabel = u.display || u.login_name;
    } catch {
      this.userLabel = "";
    }
  },
  template: `
    <header class="hero-bar">
      <h1>泥炭压砖燃料台</h1>
      <slot name="tag"></slot>
      <nav v-if="$el.dataset.nav !== 'off'">
        <a v-for="item in [
          {h:'/index.html', t:'总览'},
          {h:'/cut.html', t:'湿基采掘'},
          {h:'/dry.html', t:'晾晒含水'},
          {h:'/press.html', t:'机次结批'},
          {h:'/calorific.html', t:'热值检定'},
          {h:'/stack.html', t:'垛码入库'},
          {h:'/ship.html', t:'发运扣垛'},
          {h:'/stubs.html', t:'外置空桩'}
        ]" :key="item.h" :href="item.h" :class="{active: isActive(item.h)}">{{ item.t }}</a>
      </nav>
      <span class="tag" v-if="userLabel">{{ userLabel }}</span>
      <button v-if="userLabel" type="button" class="secondary" @click="logout">退出</button>
    </header>
  `,
}).mount("#vue-hero");