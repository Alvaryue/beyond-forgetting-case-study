const $ = (selector) => document.querySelector(selector);

const categoryLabels = {
  fact: "事实候选",
  inference: "推断",
  recommendation: "建议",
};

function escapeHtml(value) {
  return String(value)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#039;");
}

async function api(path, options = {}) {
  const response = await fetch(path, {
    ...options,
    headers: { "Content-Type": "application/json", ...(options.headers || {}) },
  });
  const payload = await response.json();
  if (!response.ok) throw new Error(payload.error || "本地请求失败");
  return payload;
}

let toastTimer;
function toast(message, isError = false) {
  const element = $("#toast");
  element.textContent = message;
  element.className = `toast show${isError ? " error" : ""}`;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => (element.className = "toast"), 3200);
}

function setList(selector, items, emptyText) {
  const element = $(selector);
  element.innerHTML = items.length
    ? items.map((item) => `<li>${escapeHtml(item)}</li>`).join("")
    : `<li>${escapeHtml(emptyText)}</li>`;
}

async function refreshSources() {
  const { sources } = await api("/api/sources");
  $("#sources-empty").hidden = sources.length > 0;
  $("#source-list").innerHTML = sources
    .map(
      (source) => `
      <article class="source-item">
        <span class="source-type">${escapeHtml(source.source_type)}</span>
        <div>
          <div class="source-title">${escapeHtml(source.title)}</div>
          <div class="source-meta">${escapeHtml(source.captured_at)} · ${source.char_count} 字符 · 原始内容仅本地保存</div>
        </div>
        <span class="hash" title="SHA-256">${escapeHtml(source.text_hash.slice(0, 10))}…</span>
      </article>`,
    )
    .join("");
}

function claimCard(claim, conflictId) {
  return `
    <div class="claim-card">
      <header>
        <span class="tag ${escapeHtml(claim.category)}">${categoryLabels[claim.category]}</span>
        <span class="claim-time">${escapeHtml(claim.event_time)}</span>
      </header>
      <p>${escapeHtml(claim.statement)}</p>
      <div class="claim-source">来源：${escapeHtml(claim.source_title)}</div>
      <div class="claim-actions">
        <button class="small-action" data-action="confirm_claim" data-conflict="${conflictId}" data-claim="${claim.id}">确认这条</button>
        <button class="small-action" data-action="mark_outdated" data-conflict="${conflictId}" data-claim="${claim.id}">标记过期</button>
      </div>
    </div>`;
}

async function refreshConflicts() {
  const { conflicts } = await api("/api/conflicts");
  $("#conflicts-empty").hidden = conflicts.length > 0;
  $("#conflict-list").innerHTML = conflicts
    .map(
      (conflict) => `
      <article class="conflict-card ${conflict.resolution ? "resolved" : ""}">
        <div class="conflict-top">
          <p class="reason">${escapeHtml(conflict.reason)}</p>
          <span class="status-label">${conflict.resolution ? "已由用户处理" : "等待用户确认"}</span>
        </div>
        <p class="question">${escapeHtml(conflict.calibration_question)}</p>
        <div class="claim-pair">
          ${conflict.claims.map((claim) => claimCard(claim, conflict.id)).join("")}
        </div>
        <div class="claim-actions">
          <button class="small-action" data-action="uncertain" data-conflict="${conflict.id}">证据不足，保留疑问</button>
        </div>
        <form class="calibration-form" data-conflict="${conflict.id}">
          <input name="corrected_fact" placeholder="写下当前确认的事实" minlength="6" />
          <input name="evidence_note" placeholder="证据或核验方式（可选）" />
          <button class="small-action" type="submit">保存修正</button>
        </form>
      </article>`,
    )
    .join("");
}

async function refreshBrief() {
  const brief = await api("/api/brief");
  const progress = brief.progress;
  $("#brief-progress").textContent = progress.total_conflicts
    ? `已完成 ${progress.resolved_conflicts} / ${progress.total_conflicts} 处校准`
    : "尚未发现需要校准的冲突";
  setList("#confirmed-list", brief.confirmed_facts, "等待用户确认");
  setList("#open-list", brief.open_questions, "目前没有开放问题");
  setList("#outdated-list", brief.outdated_items, "尚无过期项");
  setList("#actions-list", brief.next_verification_actions, "继续补充证据");
}

async function refreshAll() {
  await refreshSources();
  await refreshConflicts();
  await refreshBrief();
}

$("#load-demo").addEventListener("click", async () => {
  try {
    const { source } = await api("/api/demo/load", { method: "POST", body: "{}" });
    await refreshAll();
    toast(source.duplicate ? "案例已在项目中，原有进度已保留" : "已载入虚构案例。点击「开始分析」继续。");
    $("#sources-section").scrollIntoView({ behavior: "smooth" });
  } catch (error) {
    toast(error.message, true);
  }
});

$("#text-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = new FormData(event.currentTarget);
  try {
    await api("/api/import", {
      method: "POST",
      body: JSON.stringify({
        title: form.get("title"),
        captured_at: form.get("captured_at") || "时间未知",
        source_type: "text",
        text: form.get("text"),
      }),
    });
    await refreshSources();
    toast("文本已保存到本地");
  } catch (error) {
    toast(error.message, true);
  }
});

$("#file-input").addEventListener("change", async (event) => {
  const file = event.target.files[0];
  if (!file) return;
  $("#file-status").textContent = `正在读取：${file.name}`;
  try {
    const base64 = await new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => resolve(String(reader.result).split(",")[1]);
      reader.onerror = () => reject(new Error("浏览器无法读取该文件"));
      reader.readAsDataURL(file);
    });
    await api("/api/import", {
      method: "POST",
      body: JSON.stringify({
        filename: file.name,
        title: file.name,
        captured_at: new Date(file.lastModified).toISOString().slice(0, 7),
        content_base64: base64,
      }),
    });
    $("#file-status").textContent = `已导入：${file.name}`;
    await refreshSources();
    toast("文件已在本地完成解析");
  } catch (error) {
    $("#file-status").textContent = "导入失败";
    toast(error.message, true);
  } finally {
    event.target.value = "";
  }
});

$("#analyze").addEventListener("click", async () => {
  try {
    const { progress } = await api("/api/brief");
    const reset = progress.resolved_conflicts > 0;
    if (reset && !window.confirm("重新分析将清除已做的校准，保留原始资料。确定重做吗？")) return;
    const result = await api("/api/analyze", {
      method: "POST", body: JSON.stringify({ reset_resolutions: reset }),
    });
    await refreshConflicts();
    await refreshBrief();
    toast(`已整理 ${result.claims} 条陈述，发现 ${result.conflicts} 处待校准内容`);
    $("#conflicts-section").scrollIntoView({ behavior: "smooth" });
  } catch (error) {
    toast(error.message, true);
  }
});

$("#conflict-list").addEventListener("click", async (event) => {
  const button = event.target.closest("button[data-action]");
  if (!button) return;
  try {
    await api(`/api/conflicts/${button.dataset.conflict}/resolve`, {
      method: "POST",
      body: JSON.stringify({
        action: button.dataset.action,
        claim_id: button.dataset.claim ? Number(button.dataset.claim) : undefined,
      }),
    });
    await refreshConflicts();
    await refreshBrief();
    toast("校准结果已由用户确认并保存");
  } catch (error) {
    toast(error.message, true);
  }
});

$("#conflict-list").addEventListener("submit", async (event) => {
  const form = event.target.closest("form.calibration-form");
  if (!form) return;
  event.preventDefault();
  const data = new FormData(form);
  try {
    await api(`/api/conflicts/${form.dataset.conflict}/resolve`, {
      method: "POST",
      body: JSON.stringify({
        action: "correct",
        corrected_fact: data.get("corrected_fact"),
        evidence_note: data.get("evidence_note"),
      }),
    });
    await refreshConflicts();
    await refreshBrief();
    toast("修正事实已保存；系统未替用户自动确认");
  } catch (error) {
    toast(error.message, true);
  }
});

$("#refresh-brief").addEventListener("click", async () => {
  try {
    await refreshBrief();
    toast("当前决策档案已刷新");
  } catch (error) {
    toast(error.message, true);
  }
});

$("#clear-project").addEventListener("click", async () => {
  if (!window.confirm("确定删除全部本地数据吗？此操作不可撤销。")) return;
  try {
    await api("/api/project/default", { method: "DELETE" });
    await refreshAll();
    toast("本地项目已清空");
  } catch (error) {
    toast(error.message, true);
  }
});

refreshAll().catch((error) => toast(error.message, true));

