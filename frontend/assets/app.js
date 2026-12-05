/** 泥炭压砖燃料台 · 页内逻辑 */
(function () {
  const PAGE = document.body.dataset.page || "home";
  const main = document.getElementById("main");
  const flashEl = document.getElementById("flash");

  function flash(msg, kind) {
    if (!flashEl) return;
    flashEl.className = "flash " + (kind || "");
    flashEl.textContent = msg;
    flashEl.hidden = !msg;
  }

  function el(tag, cls, html) {
    const n = document.createElement(tag);
    if (cls) n.className = cls;
    if (html != null) n.innerHTML = html;
    return n;
  }

  function tableFrom(rows, cols) {
    if (!rows || !rows.length) return "<p class='muted'>暂无记录</p>";
    let h = "<table class='data'><thead><tr>";
    cols.forEach((c) => {
      h += `<th>${c.label}</th>`;
    });
    h += "</tr></thead><tbody>";
    rows.forEach((row) => {
      h += "<tr>";
      cols.forEach((c) => {
        const v = c.fmt ? c.fmt(row) : row[c.key];
        h += `<td>${v ?? ""}</td>`;
      });
      h += "</tr>";
    });
    h += "</tbody></table>";
    return h;
  }

  async function renderHome() {
    const [dash, meta, recon] = await Promise.all([
      API.get("/api/dashboard"),
      API.get("/api/meta"),
      API.get("/api/reconcile/moist-press"),
    ]);
    const chain = (meta.trace_chain || [])
      .map((s) => `<span>${s}</span>`)
      .join("");
    const reconTable = tableFrom(recon.violations || [], [
      { key: "shift_code", label: "正式机次" },
      { key: "rack_code", label: "晾晒垛" },
      {
        key: "gate_status",
        label: "含水闸",
        fmt: (v) => `<span class="badge danger">${v.gate_status} ${v.avg_moisture ?? "—"}%/${v.target_moisture}%</span>`,
      },
      { key: "reason", label: "对账判定" },
    ]);
    main.innerHTML = `
      <div class="card"><h2>主链路追溯</h2><div class="chain">${chain}</div>
      <p class="muted">${meta.blurb || ""}</p></div>
      <div class="grid">
        <div class="card"><h2>湿基采掘</h2><div class="stat">${dash.cut.wet_tons_total}</div>
          <span class="muted">累计湿吨 · 已清塘 ${dash.cut.cleared_count}/${dash.cut.pit_count}</span></div>
        <div class="card"><h2>晾晒架次</h2><div class="stat">${dash.dry.open_racks}</div>
          <span class="muted">进行中 / 共 ${dash.dry.rack_total} 架</span></div>
        <div class="card"><h2>压砖机次</h2><div class="stat">${dash.press.batched_count}</div>
          <span class="muted">已结批</span></div>
        <div class="card"><h2>垛场余吨</h2><div class="stat">${dash.stack.remain_tons_total}</div>
          <span class="muted">垛位 ${dash.stack.stack_count}</span></div>
        <div class="card"><h2>累计发运</h2><div class="stat">${dash.ship.shipped_tons}</div>
          <span class="muted">扣垛吨</span></div>
        <div class="card"><h2>外置仪器</h2>
          <p>热量计：<span class="badge ${dash.calorimeter.linked ? "ok" : "warn"}">${dash.calorimeter.linked ? "已联" : "空桩"}</span></p>
          <p>含水仪：<span class="badge ${dash.moisture_meter.linked ? "ok" : "warn"}">${dash.moisture_meter.linked ? "已联" : "空桩"}</span></p>
        </div>
      </div>
      <div class="card ${recon.balanced ? "" : "recon-bad"}">
        <h2>本切口对账 · 晾晒含水 → 压砖机次（peatbriq-01）</h2>
        <p>对账结论：
          <span class="badge ${recon.balanced ? "ok" : "danger"}">${recon.balanced ? "账实相符" : `发现 ${recon.violation_count} 条超标挂次`}</span>
          <span class="muted">　核对挂接 ${recon.checked_links} 条 · 机次主行 ${recon.shift_total} 条 · 孤儿主行 ${recon.orphan_shift_count}</span>
        </p>
        ${recon.violations && recon.violations.length ? reconTable : "<p class='muted'>无超标/无回执垛挂正式机次，无孤儿机次主行。</p>"}
      </div>
      <div class="card handbook"><h2>作业手册</h2><ul>
        ${(meta.handbook || []).map((b) => `<li><strong>${b.title}</strong> — ${b.body}</li>`).join("")}
      </ul></div>`;
  }

  async function renderCut() {
    const pits = await API.get("/api/pits");
    const ledgers = await API.get("/api/ledgers");
    const zones = await API.get("/api/ref/zones");
    const zoneOpts = zones.map((z) => `<option value="${z.zone}">${z.zone}</option>`).join("");
    main.innerHTML = `
      <div class="grid">
        <div class="card">
          <h2>新建采掘塘</h2>
          <form class="inline" id="form-pit">
            <label>塘号<input name="pit_code" required /></label>
            <label>采区<select name="zone_name">${zoneOpts}</select></label>
            <label>预报湿吨<input name="wet_reserve_t" type="number" step="0.1" required /></label>
            <label>备注<input name="note" /></label>
            <button type="submit">登记塘</button>
          </form>
        </div>
        <div class="card">
          <h2>湿基采掘单</h2>
          <form class="inline" id="form-ledger">
            <label>单号<input name="ledger_code" required /></label>
            <label>塘<select name="pit_id">${pits.map((p) => `<option value="${p.id}">${p.pit_code}</option>`).join("")}</select></label>
            <label>湿吨<input name="wet_tons" type="number" step="0.1" required /></label>
            <label>品级<input name="fibre_grade" value="混合" /></label>
            <button type="submit">登记湿吨</button>
          </form>
        </div>
      </div>
      <div class="card">
        <h2>采掘塘一览</h2>
        ${tableFrom(pits, [
          { key: "pit_code", label: "塘号" },
          { key: "zone_name", label: "采区" },
          { key: "wet_reserve_t", label: "余量预报" },
          {
            key: "cleared",
            label: "核清",
            fmt: (r) =>
              r.cleared
                ? "<span class='badge ok'>已清</span>"
                : "<span class='badge warn'>未清</span>",
          },
          { key: "operator", label: "工长" },
        ])}
        <p class="muted">未核清塘禁止挂晾晒架次。</p>
        <div id="pit-actions"></div>
      </div>
      <div class="card">
        <h2>采掘单</h2>
        ${tableFrom(ledgers, [
          { key: "ledger_code", label: "单号" },
          { key: "pit_code", label: "塘" },
          { key: "wet_tons", label: "湿吨" },
          { key: "fibre_grade", label: "纤维品级" },
          { key: "status", label: "状态" },
        ])}
      </div>`;
    const act = document.getElementById("pit-actions");
    pits
      .filter((p) => !p.cleared)
      .forEach((p) => {
        const b = el("button", "secondary", `核清 ${p.pit_code}`);
        b.type = "button";
        b.onclick = async () => {
          try {
            await API.post(`/api/pits/${p.id}/clear`, {});
            flash("已核清湿吨", "ok");
            renderCut();
          } catch (e) {
            flash(e.message, "err");
          }
        };
        act.appendChild(b);
      });
    document.getElementById("form-pit").onsubmit = async (ev) => {
      ev.preventDefault();
      const fd = new FormData(ev.target);
      try {
        await API.post("/api/pits", Object.fromEntries(fd));
        flash("采掘塘已登记", "ok");
        renderCut();
      } catch (e) {
        flash(e.message, "err");
      }
    };
    document.getElementById("form-ledger").onsubmit = async (ev) => {
      ev.preventDefault();
      const fd = new FormData(ev.target);
      const body = Object.fromEntries(fd);
      body.pit_id = parseInt(body.pit_id, 10);
      body.wet_tons = parseFloat(body.wet_tons);
      try {
        await API.post("/api/ledgers", body);
        flash("采掘单已入账", "ok");
        renderCut();
      } catch (e) {
        flash(e.message, "err");
      }
    };
  }

  async function renderDry() {
    const racks = await API.get("/api/racks");
    const ledgers = await API.get("/api/ledgers");
    const elig = ledgers.filter((l) => l.cleared && l.status !== "晾晒中");
    main.innerHTML = `
      <div class="card">
        <h2>开晾晒架次</h2>
        <form class="inline" id="form-rack">
          <label>架号<input name="rack_code" required /></label>
          <label>模式<select name="drying_mode">
            <option>露天条架</option><option>棚内翻晒</option><option>热风辅助</option>
          </select></label>
          <label>挂接采掘单<select name="ledger_id">${elig.map((l) => `<option value="${l.id}">${l.ledger_code}</option>`).join("")}</select></label>
          <label>备注<input name="note" /></label>
          <button type="submit">开架</button>
        </form>
      </div>
      <div class="card">
        <h2>含水采集</h2>
        <form class="inline" id="form-moist">
          <label>架次<select name="rack_id">${racks.filter((r) => !r.closed).map((r) => `<option value="${r.id}">${r.rack_code}</option>`).join("")}</select></label>
          <label>手工含水%<input name="moisture_pct" type="number" step="0.1" /></label>
          <label><input name="use_stub" type="checkbox" /> 用快测仪空桩</label>
          <button type="submit">记含水</button>
        </form>
      </div>
      <div class="card">
        <h2>晾晒架一览</h2>
        ${tableFrom(racks, [
          { key: "rack_code", label: "架号" },
          { key: "drying_mode", label: "模式" },
          { key: "target_moisture", label: "目标%" },
          {
            key: "closed",
            label: "收杆",
            fmt: (r) => (r.closed ? `已收 ${r.avg_moisture?.toFixed?.(1) ?? r.avg_moisture}%` : "进行中"),
          },
          {
            key: "gate_status",
            label: "含水闸",
            fmt: (r) => {
              if (!r.closed) return "<span class='badge warn'>进行中</span>";
              const pct = r.moisture_pct != null ? Number(r.moisture_pct).toFixed(1) : (r.avg_moisture ?? "—");
              const target = r.target_pct ?? r.target_moisture;
              if (r.press_openable) {
                return `<span class="badge ok">达标 ${pct}% ≤ ${target}%</span>`;
              }
              return `<span class="badge danger">${r.gate_status} ${pct}% / 目标${target}%</span>`;
            },
          },
        ])}
        <div id="rack-close"></div>
        <p class="muted">收杆后含水均值须不高于目标值；超标垛在压砖页将禁用开机次。</p>
      </div>`;
    const rc = document.getElementById("rack-close");
    racks
      .filter((r) => !r.closed)
      .forEach((r) => {
        const b = el("button", "", `收杆 ${r.rack_code}`);
        b.onclick = async () => {
          try {
            const res = await API.post(`/api/racks/${r.id}/close`, {});
            if (res.press_openable) {
              flash(
                `架次 ${r.rack_code} 已收杆，含水达标（${Number(res.moisture_pct).toFixed(1)}% ≤ 目标 ${res.target_pct}%），可接压砖机次`,
                "ok",
              );
            } else {
              flash(`架次 ${r.rack_code} 已收杆，但含水${res.gate_status}：${res.gate_reason}`, "err");
            }
            renderDry();
          } catch (e) {
            flash(e.message, "err");
          }
        };
        rc.appendChild(b);
      });
    document.getElementById("form-rack").onsubmit = async (ev) => {
      ev.preventDefault();
      const fd = new FormData(ev.target);
      const lid = parseInt(fd.get("ledger_id"), 10);
      try {
        await API.post("/api/racks", {
          rack_code: fd.get("rack_code"),
          drying_mode: fd.get("drying_mode"),
          ledger_ids: [lid],
          note: fd.get("note") || "",
        });
        flash("晾晒架已开启", "ok");
        renderDry();
      } catch (e) {
        flash(e.message, "err");
      }
    };
    document.getElementById("form-moist").onsubmit = async (ev) => {
      ev.preventDefault();
      const fd = new FormData(ev.target);
      try {
        await API.post("/api/dry-readings", {
          rack_id: parseInt(fd.get("rack_id"), 10),
          moisture_pct: fd.get("moisture_pct") ? parseFloat(fd.get("moisture_pct")) : null,
          use_stub: fd.get("use_stub") === "on",
        });
        flash("含水已采集", "ok");
        renderDry();
      } catch (e) {
        flash(e.message, "err");
      }
    };
  }

  async function renderPress() {
    const machines = await API.get("/api/machines");
    const allRacks = await API.get("/api/racks");
    const racks = allRacks.filter((r) => r.closed);
    const shifts = await API.get("/api/shifts");
    // pb_f01：页侧可开状态只认晾晒含水服务的闸真值；超标架保留可见但禁用并红标
    const rackOptions =
      `<option value="" selected disabled>选择含水达标晾晒架</option>` +
      racks
        .map((r) => {
          const blocked = r.press_openable !== true;
          const pct = r.moisture_pct != null ? Number(r.moisture_pct).toFixed(1) + "%" : "无回执";
          const target = r.target_pct ?? r.target_moisture;
          return `<option value="${r.id}" data-openable="${blocked ? "0" : "1"}"${blocked ? " disabled" : ""}>${r.rack_code} · 含水 ${pct} / 目标 ${target}% · ${r.gate_status}</option>`;
        })
        .join("");
    const blockedRacks = racks.filter((r) => r.press_openable !== true);
    const blockedCard = blockedRacks.length
      ? `<div class="card gate-blocked">
           <h2>含水未达标垛 · 禁止开机次压砖</h2>
           ${blockedRacks
             .map(
               (r) => `<div class="gate-row"><span class="badge danger">${r.gate_status}</span>
                 <strong>${r.rack_code}</strong>
                 <span class="muted">${r.gate_reason || ""}</span></div>`,
             )
             .join("")}
           <p class="muted">以上垛次在下拉中已禁用；须退回翻晒、重新采集含水并收杆达标后，方可挂压砖机次。</p>
         </div>`
      : "";
    main.innerHTML = `
      <div class="card">
        <h2>开压砖机次</h2>
        <form class="inline" id="form-shift">
          <label>机次号<input name="shift_code" required /></label>
          <label>机台<select name="machine_id">${machines.map((m) => `<option value="${m.id}">${m.machine_code}</option>`).join("")}</select></label>
          <label>晾晒架<select name="rack_id">${rackOptions}</select></label>
          <label>计划砖数<input name="brick_plan" type="number" value="300" /></label>
          <button type="submit">开机次</button>
        </form>
        <p class="muted">仅「含水达标」的已收杆垛可选；超标垛由晾晒含水闸与「含水开机次锁」双重拦截，争用落败真实报 409。</p>
      </div>
      ${blockedCard}
      <div class="card">
        <h2>结批</h2>
        <p class="muted">须先录入实际砖数，再点结批。未结批禁止正式热值证。</p>
        <div id="shift-ops"></div>
      </div>
      <div class="card">
        <h2>机次列表</h2>
        ${tableFrom(shifts, [
          { key: "shift_code", label: "机次" },
          { key: "machine_code", label: "机台" },
          { key: "brick_count", label: "砖数" },
          { key: "feed_tons", label: "投料干吨" },
          {
            key: "batched",
            label: "结批",
            fmt: (r) => (r.batched ? `<span class="badge ok">${r.batch_token}</span>` : "进行中"),
          },
        ])}
      </div>`;
    const ops = document.getElementById("shift-ops");
    shifts
      .filter((s) => !s.batched)
      .forEach((s) => {
        const wrap = el("div", "inline");
        const inp = el("input");
        inp.type = "number";
        inp.value = s.brick_count || s.brick_plan || 100;
        const b1 = el("button", "", "记砖数");
        b1.onclick = async () => {
          try {
            await API.patch(`/api/shifts/${s.id}/bricks`, { brick_count: parseInt(inp.value, 10) });
            flash("砖数已更新", "ok");
            renderPress();
          } catch (e) {
            flash(e.message, "err");
          }
        };
        const b2 = el("button", "secondary", "结批");
        b2.onclick = async () => {
          try {
            await API.post(`/api/shifts/${s.id}/batch`, {});
            flash("机次已结批", "ok");
            renderPress();
          } catch (e) {
            flash(e.message, "err");
          }
        };
        wrap.append(`机次 ${s.shift_code} `, inp, b1, b2);
        ops.appendChild(wrap);
      });
    document.getElementById("form-shift").onsubmit = async (ev) => {
      ev.preventDefault();
      const fd = new FormData(ev.target);
      const rackId = parseInt(fd.get("rack_id"), 10);
      const rack = racks.find((r) => r.id === rackId);
      // 页侧闸守卫：未达标/未选择架次在提交前即拦下；服务端策略闸是最终红线
      if (!rack || rack.press_openable !== true) {
        flash(
          `该晾晒垛含水闸未过（${rack ? rack.gate_reason : "未选择含水达标架次"}），禁止开机次压砖`,
          "err",
        );
        return;
      }
      try {
        await API.post("/api/shifts", {
          shift_code: fd.get("shift_code"),
          machine_id: parseInt(fd.get("machine_id"), 10),
          rack_ids: [rackId],
          brick_plan: parseInt(fd.get("brick_plan"), 10) || 0,
          note: "",
        });
        flash(`机次已开启：${fd.get("shift_code")}（含水闸通过）`, "ok");
        renderPress();
      } catch (e) {
        // 400 含水超标 / 409 开机次锁争用均在此真实见红，不靠改样式顶替
        flash(e.message, "err");
      }
    };
  }

  async function renderCalorific() {
    const shifts = await API.get("/api/shifts");
    const certs = await API.get("/api/certs");
    const open = shifts.filter((s) => s.batched || true);
    main.innerHTML = `
      <div class="card">
        <h2>热值采样</h2>
        <form class="inline" id="form-sample">
          <label>机次<select name="shift_id">${open.map((s) => `<option value="${s.id}">${s.shift_code}</option>`).join("")}</select></label>
          <label>绑水%<input name="moisture_pct" type="number" step="0.1" value="22" required /></label>
          <label>手工 MJ/kg<input name="mj_per_kg" type="number" step="0.01" /></label>
          <label><input name="use_stub" type="checkbox" checked /> 热量计空桩</label>
          <button type="submit">记样</button>
        </form>
      </div>
      <div class="card">
        <h2>出热值证</h2>
        <form class="inline" id="form-cert">
          <label>证号<input name="cert_code" required /></label>
          <label>机次<select name="shift_id">${shifts.map((s) => `<option value="${s.id}">${s.shift_code}</option>`).join("")}</select></label>
          <label><input name="as_shadow" type="checkbox" /> 影子证</label>
          <button type="submit">出证</button>
        </form>
        <p class="muted">正式证须机次已结批。影子证不能垛入库或发运。</p>
      </div>
      <div class="card">
        <h2>热值证列表</h2>
        ${tableFrom(certs, [
          { key: "cert_code", label: "证号" },
          { key: "shift_code", label: "机次" },
          { key: "grade", label: "档位" },
          { key: "mj_per_kg", label: "MJ/kg" },
          { key: "status", label: "状态" },
        ])}
      </div>`;
    document.getElementById("form-sample").onsubmit = async (ev) => {
      ev.preventDefault();
      const fd = new FormData(ev.target);
      try {
        await API.post("/api/cal-samples", {
          shift_id: parseInt(fd.get("shift_id"), 10),
          moisture_pct: parseFloat(fd.get("moisture_pct")),
          mj_per_kg: fd.get("mj_per_kg") ? parseFloat(fd.get("mj_per_kg")) : null,
          use_stub: fd.get("use_stub") === "on",
        });
        flash("热值样已记", "ok");
        renderCalorific();
      } catch (e) {
        flash(e.message, "err");
      }
    };
    document.getElementById("form-cert").onsubmit = async (ev) => {
      ev.preventDefault();
      const fd = new FormData(ev.target);
      try {
        await API.post("/api/certs", {
          cert_code: fd.get("cert_code"),
          shift_id: parseInt(fd.get("shift_id"), 10),
          as_shadow: fd.get("as_shadow") === "on",
        });
        flash("热值证已出", "ok");
        renderCalorific();
      } catch (e) {
        flash(e.message, "err");
      }
    };
  }

  async function renderStack() {
    const stacks = await API.get("/api/stacks");
    const certs = (await API.get("/api/certs")).filter((c) => !c.is_shadow && c.status === "正式");
    const intakes = await API.get("/api/intakes");
    main.innerHTML = `
      <div class="card">
        <h2>垛码入库</h2>
        <form class="inline" id="form-intake">
          <label>入库单<input name="intake_code" required /></label>
          <label>垛<select name="stack_id">${stacks.map((s) => `<option value="${s.id}">${s.stack_code}</option>`).join("")}</select></label>
          <label>热值证<select name="cert_id">${certs.map((c) => `<option value="${c.id}">${c.cert_code}</option>`).join("")}</select></label>
          <label>吨<input name="tons_in" type="number" step="0.1" required /></label>
          <button type="submit">入库</button>
        </form>
      </div>
      <div class="card">
        <h2>垛位</h2>
        ${tableFrom(stacks, [
          { key: "stack_code", label: "垛码" },
          { key: "yard_slot", label: "场位" },
          { key: "remain_tons", label: "余吨" },
          { key: "cap_tons", label: "容量" },
          { key: "status", label: "状态" },
        ])}
      </div>
      <div class="card">
        <h2>入库记录</h2>
        ${tableFrom(intakes, [
          { key: "intake_code", label: "单号" },
          { key: "stack_code", label: "垛" },
          { key: "cert_code", label: "热值证" },
          { key: "tons_in", label: "吨" },
          { key: "status", label: "状态" },
        ])}
      </div>`;
    document.getElementById("form-intake").onsubmit = async (ev) => {
      ev.preventDefault();
      const fd = new FormData(ev.target);
      try {
        await API.post("/api/intakes", {
          intake_code: fd.get("intake_code"),
          stack_id: parseInt(fd.get("stack_id"), 10),
          cert_id: parseInt(fd.get("cert_id"), 10),
          tons_in: parseFloat(fd.get("tons_in")),
          as_shadow: false,
        });
        flash("已垛入库", "ok");
        renderStack();
      } catch (e) {
        flash(e.message, "err");
      }
    };
  }

  async function renderShip() {
    const stacks = (await API.get("/api/stacks")).filter((s) => s.remain_tons > 0);
    const certs = (await API.get("/api/certs")).filter(
      (c) => !c.is_shadow && c.status === "正式" && (c.grade === "优燃" || c.grade === "合格")
    );
    const rows = await API.get("/api/dispatches");
    const berths = await API.get("/api/ref/berths");
    main.innerHTML = `
      <div class="card">
        <h2>发运扣垛</h2>
        <form class="inline" id="form-ship">
          <label>发运单<input name="dispatch_code" required /></label>
          <label>垛<select name="stack_id">${stacks.map((s) => `<option value="${s.id}">${s.stack_code} (${s.remain_tons}t)</option>`).join("")}</select></label>
          <label>热值证<select name="cert_id">${certs.map((c) => `<option value="${c.id}">${c.cert_code}</option>`).join("")}</select></label>
          <label>吨<input name="tons_out" type="number" step="0.1" required /></label>
          <label>泊位<select name="berth">${berths.map((b) => `<option>${b.berth}</option>`).join("")}</select></label>
          <button type="submit">扣垛发运</button>
        </form>
        <p class="muted">无合格正式热值证禁止扣吨。</p>
      </div>
      <div class="card">
        <h2>发运记录</h2>
        ${tableFrom(rows, [
          { key: "dispatch_code", label: "单号" },
          { key: "stack_code", label: "垛" },
          { key: "tons_out", label: "吨" },
          { key: "berth", label: "泊位" },
          { key: "grade", label: "证档" },
        ])}
      </div>`;
    document.getElementById("form-ship").onsubmit = async (ev) => {
      ev.preventDefault();
      const fd = new FormData(ev.target);
      try {
        await API.post("/api/dispatches", {
          dispatch_code: fd.get("dispatch_code"),
          stack_id: parseInt(fd.get("stack_id"), 10),
          cert_id: parseInt(fd.get("cert_id"), 10),
          tons_out: parseFloat(fd.get("tons_out")),
          berth: fd.get("berth"),
        });
        flash("发运已记账", "ok");
        renderShip();
      } catch (e) {
        flash(e.message, "err");
      }
    };
  }

  async function renderStubs() {
    const cal = await API.get("/api/stubs/calorimeter");
    const moist = await API.get("/api/stubs/moisture");
    const mutex = await API.get("/api/mutex");
    main.innerHTML = `
      <div class="grid">
        <div class="card">
          <h2>氧弹热量计空桩</h2>
          <p>联机：${cal.linked ? "是" : "否"} · 最近 ${cal.last_mj_kg ?? "—"} MJ/kg</p>
          <form class="inline" id="form-cal">
            <label><input name="linked" type="checkbox" ${cal.linked ? "checked" : ""}/> 联机</label>
            <label>MJ/kg<input name="last_mj_kg" type="number" step="0.01" value="${cal.last_mj_kg ?? 19}" /></label>
            <button type="submit">保存</button>
          </form>
        </div>
        <div class="card">
          <h2>含水快测仪空桩</h2>
          <p>联机：${moist.linked ? "是" : "否"} · 最近 ${moist.last_pct ?? "—"} %</p>
          <form class="inline" id="form-mst">
            <label><input name="linked" type="checkbox" ${moist.linked ? "checked" : ""}/> 联机</label>
            <label>含水%<input name="last_pct" type="number" step="0.1" value="${moist.last_pct ?? 25}" /></label>
            <button type="submit">保存</button>
          </form>
        </div>
      </div>
      <div class="card">
        <h2>互斥痕迹</h2>
        ${tableFrom(mutex.traces || [], [
          { key: "lock_name", label: "锁" },
          { key: "actor", label: "工号" },
          {
            key: "outcome",
            label: "结果",
            fmt: (t) =>
              t.outcome === "lost"
                ? "<span class='badge danger'>lost · 争用落败</span>"
                : "<span class='badge ok'>won · 持锁</span>",
          },
          { key: "created_at", label: "时间" },
        ])}
      </div>`;
    document.getElementById("form-cal").onsubmit = async (ev) => {
      ev.preventDefault();
      const fd = new FormData(ev.target);
      await API.patch("/api/stubs/calorimeter", {
        linked: fd.get("linked") === "on",
        last_mj_kg: parseFloat(fd.get("last_mj_kg")),
      });
      flash("热量计桩已更新", "ok");
      renderStubs();
    };
    document.getElementById("form-mst").onsubmit = async (ev) => {
      ev.preventDefault();
      const fd = new FormData(ev.target);
      await API.patch("/api/stubs/moisture", {
        linked: fd.get("linked") === "on",
        last_pct: parseFloat(fd.get("last_pct")),
      });
      flash("含水仪桩已更新", "ok");
      renderStubs();
    };
  }

  function bindNav() {
    /* 顶栏由 vue-shell.js 托管 */
  }

  const routes = {
    home: renderHome,
    cut: renderCut,
    dry: renderDry,
    press: renderPress,
    calorific: renderCalorific,
    stack: renderStack,
    ship: renderShip,
    stubs: renderStubs,
  };

  async function boot() {
    if (PAGE !== "login") API.requireAuth();
    bindNav();
    const fn = routes[PAGE];
    if (fn && main) {
      try {
        await fn();
      } catch (e) {
        flash(e.message, "err");
      }
    }
  }

  if (PAGE === "login") {
    const form = document.getElementById("login-form");
    if (form) {
      form.onsubmit = async (ev) => {
        ev.preventDefault();
        const fd = new FormData(form);
        try {
          const res = await API.login(fd.get("login_name"), fd.get("password"));
          localStorage.setItem("peatbriq_token", res.token);
          localStorage.setItem("peatbriq_user", JSON.stringify(res.user));
          window.location.href = "/index.html";
        } catch (e) {
          flash(e.message, "err");
        }
      };
    }
  } else {
    boot();
  }
})();