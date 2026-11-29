/* RenFlow · interaction layer */
(() => {
  "use strict";

  const $ = (selector, root = document) => root.querySelector(selector);
  const $$ = (selector, root = document) => Array.from(root.querySelectorAll(selector));
  const csrf = $('meta[name="csrf-token"]')?.content || "";

  function escapeHTML(value) {
    return String(value ?? "")
      .replaceAll("&", "&amp;")
      .replaceAll("<", "&lt;")
      .replaceAll(">", "&gt;")
      .replaceAll('"', "&quot;")
      .replaceAll("'", "&#039;");
  }

  function relativeTime(value) {
    if (!value) return "刚刚";
    const date = new Date(value);
    if (Number.isNaN(date.getTime())) return "刚刚";
    const seconds = Math.max(0, Math.floor((Date.now() - date.getTime()) / 1000));
    if (seconds < 60) return "刚刚";
    const minutes = Math.floor(seconds / 60);
    if (minutes < 60) return `${minutes} 分钟前`;
    const hours = Math.floor(minutes / 60);
    if (hours < 24) return `${hours} 小时前`;
    const days = Math.floor(hours / 24);
    if (days === 1) return "昨天";
    if (days < 30) return `${days} 天前`;
    return date.toLocaleDateString("zh-CN", { year: "numeric", month: "2-digit", day: "2-digit" });
  }

  function toast(message, type = "success") {
    const container = $("#toastContainer");
    if (!container) return;
    const item = document.createElement("div");
    item.className = `toast ${type}`;
    item.innerHTML = `<b>${type === "error" ? "!" : type === "info" ? "i" : "✓"}</b><span>${escapeHTML(message)}</span>`;
    container.appendChild(item);
    window.setTimeout(() => {
      item.classList.add("leaving");
      window.setTimeout(() => item.remove(), 260);
    }, 4200);
  }
  window.RenFlowToast = toast;

  window.addEventListener("renflow:toast", (event) => {
    const detail = event.detail || {};
    toast(detail.message || "操作完成。", detail.type || "success");
  });

  // Server redirects append ?toast=...; show it once and clean the URL.
  try {
    const url = new URL(window.location.href);
    const serverToast = url.searchParams.get("toast");
    if (serverToast) {
      toast(serverToast, url.searchParams.get("toast_type") || "success");
      url.searchParams.delete("toast");
      url.searchParams.delete("toast_type");
      window.history.replaceState({}, "", url.toString());
    }
  } catch (_) {}

  async function requestJSON(url, formData, options = {}) {
    const response = await fetch(url, {
      method: options.method || "POST",
      body: formData,
      headers: {
        "X-CSRF-Token": csrf,
        ...(options.headers || {}),
      },
      credentials: "same-origin",
    });
    let payload = null;
    const contentType = response.headers.get("content-type") || "";
    if (contentType.includes("application/json")) {
      payload = await response.json().catch(() => null);
    }
    if (!response.ok) {
      const message = payload?.error || payload?.detail || `请求失败（${response.status}）`;
      throw new Error(message);
    }
    return payload || {};
  }

  /* ---------- modals ---------- */
  let activeModal = null;
  function openModal(id) {
    const modal = typeof id === "string" ? document.getElementById(id.replace(/^#/, "")) : id;
    if (!modal) return;
    if (activeModal) closeModal(activeModal);
    activeModal = modal;
    modal.hidden = false;
    document.body.classList.add("modal-open");
    window.setTimeout(() => {
      const focusable = modal.querySelector("input:not([type=hidden]), select, textarea, button");
      focusable?.focus({ preventScroll: true });
    }, 40);
  }
  function closeModal(modal = activeModal) {
    if (!modal) return;
    modal.hidden = true;
    if (activeModal === modal) activeModal = null;
    if (!document.querySelector(".modal:not([hidden])")) document.body.classList.remove("modal-open");
  }
  $$("[data-open-modal]").forEach((trigger) => {
    trigger.addEventListener("click", () => openModal(trigger.dataset.openModal));
  });
  $$("[data-close-modal]").forEach((trigger) => {
    trigger.addEventListener("click", () => closeModal(trigger.closest(".modal")));
  });
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape") {
      if (activeModal) closeModal();
      if (!$("#nodeDrawer")?.hidden) closeDrawer();
      closeNotifications();
    }
  });
  const onboardingModal = $("#onboardingModal");
  if (onboardingModal) openModal(onboardingModal);
  const buildGuideModal = $("#buildGuideModal");
  if (buildGuideModal) openModal(buildGuideModal);

  /* ---------- sidebar ---------- */
  function closeSidebar() { document.body.classList.remove("sidebar-open"); }
  $$("[data-sidebar-open]").forEach((el) => el.addEventListener("click", () => document.body.classList.add("sidebar-open")));
  $$("[data-sidebar-close]").forEach((el) => el.addEventListener("click", closeSidebar));

  /* ---------- project switch ---------- */
  $$("[data-project-switch]").forEach((form) => {
    const select = form.querySelector("[data-project-select]");
    select?.addEventListener("change", () => {
      const selected = select.options[select.selectedIndex];
      if (selected?.dataset.url) form.action = selected.dataset.url;
      form.submit();
    });
  });

  /* ---------- repo floating link ---------- */
  const repoFab = $("[data-repo-fab]");
  if (repoFab) {
    try {
      if (window.sessionStorage.getItem("renflow-repo-fab") === "closed") repoFab.hidden = true;
    } catch (_) {}
    $("[data-repo-fab-close]")?.addEventListener("click", (event) => {
      event.preventDefault();
      event.stopPropagation();
      repoFab.hidden = true;
      try { window.sessionStorage.setItem("renflow-repo-fab", "closed"); } catch (_) {}
    });
  }

  /* ---------- login helpers ---------- */
  $$("[data-password-toggle]").forEach((button) => {
    button.addEventListener("click", () => {
      const input = button.closest(".input-wrap")?.querySelector("input");
      if (!input) return;
      const show = input.type === "password";
      input.type = show ? "text" : "password";
      button.setAttribute("aria-label", show ? "隐藏密码" : "显示密码");
      button.style.color = show ? "var(--ink)" : "";
    });
  });

  /* ---------- notifications ---------- */
  const notificationButton = $("[data-notification-toggle]");
  const notificationPopover = $("#notificationPopover");
  const notificationList = $("[data-notification-list]");
  let notificationsLoaded = false;
  function closeNotifications() {
    if (notificationPopover && !notificationPopover.hidden) notificationPopover.hidden = true;
  }
  async function loadNotifications() {
    if (!notificationList) return;
    if (notificationsLoaded) return;
    try {
      const response = await fetch("/api/notifications", { credentials: "same-origin" });
      if (!response.ok) throw new Error();
      const data = await response.json();
      const activities = data.activities || [];
      if (!activities.length) {
        notificationList.innerHTML = '<div class="empty-simple">还没有动态。</div>';
        return;
      }
      notificationList.innerHTML = activities.map((item) => `
        <a class="notification-item" href="${escapeHTML(item.href || "/dashboard")}">
          <span class="avatar" style="--avatar-color:${escapeHTML(item.actor_color)};--avatar-size:26px;font-size:8px">${escapeHTML((item.actor_name || "系").slice(-1))}</span>
          <div class="notification-copy">
            <p><b>${escapeHTML(item.actor_name)}</b> ${escapeHTML(item.message)}</p>
            <time>${escapeHTML(relativeTime(item.created_at))}</time>
          </div>
        </a>`).join("");
      notificationsLoaded = true;
    } catch (_) {
      notificationList.innerHTML = '<div class="empty-simple">暂时无法加载动态。</div>';
    }
  }
  notificationButton?.addEventListener("click", (event) => {
    event.stopPropagation();
    if (!notificationPopover) return;
    const willOpen = notificationPopover.hidden;
    notificationPopover.hidden = !willOpen;
    if (willOpen) loadNotifications();
  });
  notificationPopover?.addEventListener("click", (event) => event.stopPropagation());
  document.addEventListener("click", () => closeNotifications());

  /* ---------- global search ---------- */
  const globalSearch = $("[data-global-search]");
  globalSearch?.closest("form")?.addEventListener("click", (event) => {
    if (window.innerWidth <= 640 && document.activeElement !== globalSearch) {
      event.preventDefault();
      globalSearch.focus();
    }
  });
  document.addEventListener("keydown", (event) => {
    const tag = document.activeElement?.tagName;
    const typing = tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT";
    if (event.key === "/" && !typing && !event.metaKey && !event.ctrlKey) {
      event.preventDefault();
      globalSearch?.focus();
    }
    if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") {
      event.preventDefault();
      globalSearch?.focus();
    }
  });

  /* ---------- dropzones ---------- */
  $$("[data-dropzone]").forEach((zone) => {
    const input = zone.querySelector("[data-file-input]");
    const label = zone.querySelector("[data-file-label]");
    if (!input) return;
    const update = () => {
      const file = input.files?.[0];
      if (!file) {
        zone.classList.remove("has-file");
        return;
      }
      zone.classList.add("has-file");
      if (label) label.textContent = `${file.name} · ${formatBytes(file.size)}`;
    };
    input.addEventListener("change", update);
    ["dragenter", "dragover"].forEach((name) => {
      zone.addEventListener(name, (event) => { event.preventDefault(); zone.classList.add("dragover"); });
    });
    ["dragleave", "drop"].forEach((name) => {
      zone.addEventListener(name, (event) => { event.preventDefault(); zone.classList.remove("dragover"); });
    });
    zone.addEventListener("drop", (event) => {
      const files = event.dataTransfer?.files;
      if (!files?.length) return;
      const transfer = new DataTransfer();
      transfer.items.add(files[0]);
      input.files = transfer.files;
      update();
    });
  });
  function formatBytes(bytes) {
    if (!bytes) return "0 B";
    const units = ["B", "KB", "MB", "GB"];
    let value = bytes;
    let index = 0;
    while (value >= 1024 && index < units.length - 1) { value /= 1024; index += 1; }
    return `${value.toFixed(index === 0 ? 0 : 1)} ${units[index]}`;
  }

  /* ---------- ajax forms ---------- */
  $$("form[data-ajax-form]").forEach((form) => {
    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      if (form.dataset.submitting === "1") return;
      const submit = form.querySelector('button[type="submit"]');
      const original = submit?.innerHTML;
      form.dataset.submitting = "1";
      if (submit) { submit.disabled = true; submit.innerHTML = "处理中…"; }
      try {
        const data = await requestJSON(form.action, new FormData(form));
        toast(data.message || "操作成功。", "success");
        if (data.redirect_url) {
          window.setTimeout(() => { window.location.href = data.redirect_url; }, 350);
        } else {
          window.setTimeout(() => window.location.reload(), 450);
        }
      } catch (error) {
        toast(error.message, "error");
      } finally {
        form.dataset.submitting = "0";
        if (submit) { submit.disabled = false; submit.innerHTML = original; }
      }
    });
  });

  /* ---------- status selects ---------- */
  $$("[data-status-select]").forEach((select) => {
    let previous = select.value;
    select.addEventListener("change", async () => {
      const form = new FormData();
      form.append("status", select.value);
      select.disabled = true;
      try {
        const data = await requestJSON(select.dataset.endpoint, form);
        toast(data.message || "状态已更新。");
        previous = select.value;
        const badge = select.closest(".manage-panel")?.querySelector(".status-badge");
        if (badge) { badge.dataset.status = select.value; badge.lastChild.textContent = select.value; }
      } catch (error) {
        toast(error.message, "error");
        select.value = previous;
      } finally {
        select.disabled = false;
      }
    });
  });

  /* ---------- ratings ---------- */
  $$("[data-rating-widget]").forEach((widget) => {
    const buttons = $$(".rating-star", widget);
    const endpoint = widget.dataset.endpoint;
    let busy = false;
    const paint = (score) => {
      buttons.forEach((button) => {
        const active = Number(button.dataset.score) <= score;
        button.classList.toggle("active", active);
        button.setAttribute("aria-checked", Number(button.dataset.score) === score ? "true" : "false");
      });
    };
    buttons.forEach((button) => {
      button.addEventListener("mouseenter", () => {
        const value = Number(button.dataset.score);
        buttons.forEach((item) => item.classList.toggle("hover", Number(item.dataset.score) <= value));
      });
      button.addEventListener("mouseleave", () => buttons.forEach((item) => item.classList.remove("hover")));
      button.addEventListener("click", async () => {
        if (busy) return;
        const score = Number(button.dataset.score);
        const form = new FormData();
        form.append("score", String(score));
        busy = true;
        buttons.forEach((item) => { item.disabled = true; });
        try {
          const data = await requestJSON(endpoint, form);
          paint(score);
          widget.dataset.score = String(score);
          const prompt = widget.querySelector(".rating-prompt");
          if (prompt) prompt.textContent = "你的评分";
          toast(data.message || `已提交 ${score} 星评价。`);
          const numericAverage = Number(data.average || 0);
          $$("[data-rating-average]").forEach((el) => { el.textContent = numericAverage.toFixed(1); });
          $$("[data-rating-count]").forEach((el) => {
            el.textContent = el.textContent.includes("已评价")
              ? `${data.count} 人已评价`
              : `${data.count} 人评价`;
          });
          const rounded = Math.round(numericAverage);
          $$(".rating-score-row .stars, .detail-score .stars, .build-detail-score .stars").forEach((group) => {
            Array.from(group.querySelectorAll(".star")).forEach((item, index) => {
              item.classList.toggle("filled", index < rounded);
            });
          });
        } catch (error) {
          toast(error.message, "error");
        } finally {
          busy = false;
          buttons.forEach((item) => { item.disabled = false; });
        }
      });
    });
  });

  /* ---------- comments ---------- */
  function avatarMarkup(name, color, size = 36) {
    const chars = String(name || "?").trim();
    const short = chars.length > 2 && /[\u4e00-\u9fff]/.test(chars) ? chars.slice(-2) : chars.slice(0, 2);
    return `<span class="avatar" style="--avatar-color:${escapeHTML(color || "#7A7F78")};--avatar-size:${size}px">${escapeHTML(short)}</span>`;
  }
  $$("[data-comment-form]").forEach((form) => {
    const input = form.querySelector("[data-comment-input]");
    const submit = form.querySelector('button[type="submit"]');
    const endpoint = form.dataset.endpoint;
    const list = $("[data-comment-list]");
    const countEl = $("[data-comment-count]");
    async function submitComment() {
      const body = (input?.value || "").trim();
      if (body.length < 2) { toast("评论至少需要 2 个字符。", "error"); return; }
      const data = new FormData();
      data.append("body", body);
      if (submit) { submit.disabled = true; submit.textContent = "发送中…"; }
      try {
        const result = await requestJSON(endpoint, data);
        const c = result.comment;
        list?.querySelector(".comment-empty")?.remove();
        const article = document.createElement("article");
        article.className = "comment-item";
        article.innerHTML = `
          ${avatarMarkup(c.author_name, c.author_color, 36)}
          <div class="comment-body">
            <div class="comment-head"><b>${escapeHTML(c.author_name)}</b><time>刚刚</time></div>
            <p>${escapeHTML(c.body)}</p>
          </div>`;
        list?.prepend(article);
        if (input) input.value = "";
        if (countEl) countEl.textContent = String((Number(countEl.textContent) || 0) + 1);
        toast("评论已发表。");
      } catch (error) {
        toast(error.message, "error");
      } finally {
        if (submit) { submit.disabled = false; submit.innerHTML = '<svg class="icon" width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M21 15a4 4 0 0 1-4 4H8l-5 3V6a4 4 0 0 1 4-4h10a4 4 0 0 1 4 4Z"/></svg> 发表评论'; }
      }
    }
    form.addEventListener("submit", (event) => { event.preventDefault(); submitComment(); });
    input?.addEventListener("keydown", (event) => {
      if ((event.ctrlKey || event.metaKey) && event.key === "Enter") {
        event.preventDefault();
        submitComment();
      }
    });
  });

  /* ---------- generic confirm actions ---------- */
  $$("[data-confirm]").forEach((button) => {
    button.addEventListener("click", async () => {
      const message = button.dataset.confirm || "确定执行此操作吗？";
      if (!window.confirm(message)) return;
      const endpoint = button.dataset.endpoint;
      const data = new FormData();
      button.disabled = true;
      try {
        const result = await requestJSON(endpoint, data, { method: button.dataset.method || "POST" });
        toast(result.message || "操作完成。");
        if (result.redirect_url) window.location.href = result.redirect_url;
      } catch (error) {
        toast(error.message, "error");
        button.disabled = false;
      }
    });
  });

  /* ---------- version compare ---------- */
  $$("[data-compare]").forEach((root) => {
    const left = root.querySelector("[data-compare-left]");
    const right = root.querySelector("[data-compare-right]");
    const leftImg = root.querySelector("[data-compare-left-img]");
    const rightImg = root.querySelector("[data-compare-right-img]");
    const range = root.querySelector("[data-compare-range]");
    const clip = root.querySelector("[data-compare-clip]");
    const divider = root.querySelector("[data-compare-divider]");
    const updateSrc = (select, image) => {
      const option = select?.selectedOptions?.[0];
      if (option && image) image.src = option.dataset.src;
    };
    const updateClip = () => {
      const value = Number(range?.value || 50);
      if (clip) clip.style.clipPath = `inset(0 ${100 - value}% 0 0)`;
      if (divider) divider.style.left = `${value}%`;
    };
    left?.addEventListener("change", () => updateSrc(left, leftImg));
    right?.addEventListener("change", () => updateSrc(right, rightImg));
    range?.addEventListener("input", updateClip);
    updateClip();
  });

  /* ---------- auto submit filters ---------- */
  $$("[data-auto-submit]").forEach((select) => {
    select.addEventListener("change", () => select.closest("form")?.submit());
  });

  /* ---------- task filters ---------- */
  const taskStatusFilter = $('[data-task-filter="status"]');
  const taskOwnerFilter = $('[data-task-filter="owner"]');
  function filterTasks() {
    const status = taskStatusFilter?.value || "";
    const owner = taskOwnerFilter?.value || "";
    let visible = 0;
    $$("[data-task-row]").forEach((row) => {
      const show = (!status || row.dataset.status === status) && (!owner || row.dataset.owner === owner);
      row.hidden = !show;
      if (show) visible += 1;
    });
    const count = $("[data-task-count]");
    if (count) count.textContent = `${visible} 个任务`;
  }
  taskStatusFilter?.addEventListener("change", filterTasks);
  taskOwnerFilter?.addEventListener("change", filterTasks);

  /* ---------- workflow drawer ---------- */
  let workflowNodes = [];
  let workflowParents = [];
  let workflowMode = "create";
  try {
    const raw = $("#workflowData")?.textContent;
    workflowNodes = raw ? JSON.parse(raw) : [];
    const rawParents = $("#workflowParents")?.textContent;
    workflowParents = rawParents ? JSON.parse(rawParents) : [];
  } catch (_) { workflowNodes = []; workflowParents = []; }
  const nodeById = new Map(workflowNodes.map((node) => [String(node.id), node]));
  const drawer = $("#nodeDrawer");
  const nodeForm = $("[data-node-form]");
  const workflowCanManage = drawer?.dataset.canManage === "true";
  const workflowCanManageBranches = drawer?.dataset.canManageBranches === "true";
  const workflowRootId = workflowParents[0]?.id;
  const workflowFirstBranchId = workflowParents.find((choice) => Number(choice.depth) === 1)?.id || "";
  if (!workflowCanManageBranches && nodeForm) {
    nodeForm.querySelectorAll("[data-parent-select] option").forEach((option) => {
      if (!option.value || option.value === String(workflowRootId)) option.remove();
    });
  }
  const nodeReadonly = $("[data-node-readonly]");
  let activeNodeId = null;

  function openDrawer() {
    if (!drawer) return;
    drawer.hidden = false;
    document.body.classList.add("modal-open");
  }
  function closeDrawer() {
    if (!drawer) return;
    drawer.hidden = true;
    document.body.classList.remove("modal-open");
  }
  function setDrawerFields(node) {
    if (!nodeForm) return;
    const fields = {
      title: node.title || "",
      status: node.status || "planned",
      weight: node.weight ?? 1,
      owner_role: node.owner_role || "制作人",
      due_date: node.due_date || "",
      color: node.color || "#2557E0",
      description: node.description || "",
    };
    Object.entries(fields).forEach(([name, value]) => {
      const input = nodeForm.elements.namedItem(name);
      if (input) input.value = value;
    });
    const parentSelect = nodeForm.querySelector("[data-parent-select]");
    if (parentSelect) parentSelect.value = node.parent_id ? String(node.parent_id) : "";
  }
  function openNode(id) {
    const node = nodeById.get(String(id));
    if (!node || !drawer) return;
    workflowMode = "edit";
    activeNodeId = node.id;
    $("[data-drawer-kicker]").textContent = `NODE #${node.id} / ${node.is_leaf ? "CHILD TASK" : "BRANCH"}`;
    $("[data-drawer-title]").textContent = node.title;
    const summary = $("[data-drawer-summary]");
    if (summary) {
      summary.innerHTML = `
        <span class="status-badge" data-status="${escapeHTML(node.status === "done" ? "已完成" : node.status === "active" ? "进行中" : node.status === "blocked" ? "受阻" : "待开始")}"><i></i>${escapeHTML(node.status === "done" ? "已完成" : node.status === "active" ? "进行中" : node.status === "blocked" ? "受阻" : "待开始")}</span>
        <span class="version-chip">${node.asset_count ?? 0} 项资产</span>
        <span class="owner-chip">${escapeHTML(node.owner_role)}</span>
        ${node.due_date ? `<span class="muted" style="font-size:9px">截止 ${escapeHTML(node.due_date)}</span>` : ""}`;
    }
    const desc = $("[data-drawer-description]");
    if (desc) desc.textContent = node.description || "这个节点还没有补充描述。";
    const editable = Boolean(node.editable);
    if (nodeReadonly) nodeReadonly.hidden = editable;
    if (nodeForm) {
      nodeForm.hidden = !editable;
      if (editable) {
        $("[data-parent-field]")?.setAttribute("hidden", "");
        if (workflowCanManage) {
          $("[data-node-delete]")?.removeAttribute("hidden");
        } else {
          $("[data-node-delete]")?.setAttribute("hidden", "");
        }
        const submit = $("[data-node-submit]");
        if (submit) submit.textContent = workflowCanManage ? "保存节点" : "保存子任务";
        setDrawerFields(node);
      }
    }
    openDrawer();
  }
  function openNewNode(parentId = "") {
    if (!drawer || !nodeForm) return;
    workflowMode = "create";
    activeNodeId = null;
    $("[data-drawer-kicker]").textContent = "NEW NODE / CREATE";
    $("[data-drawer-title]").textContent = "新增流程节点";
    const summary = $("[data-drawer-summary]");
    if (summary) summary.innerHTML = '<span class="owner-chip">将立即出现在进度树中</span>';
    const desc = $("[data-drawer-description]");
    if (desc) desc.textContent = "选择父节点，把新任务挂到合适的分支上。";
    if (nodeReadonly) nodeReadonly.hidden = true;
    nodeForm.hidden = false;
    $("[data-parent-field]")?.removeAttribute("hidden");
    $("[data-node-delete]")?.setAttribute("hidden", "");
    $("[data-node-submit]").textContent = "创建节点";
    nodeForm.reset();
    const statusSelect = nodeForm.elements.namedItem("status");
    if (statusSelect) statusSelect.value = "planned";
    const ownerSelect = nodeForm.elements.namedItem("owner_role");
    if (ownerSelect) ownerSelect.value = "制作人";
    const weightInput = nodeForm.elements.namedItem("weight");
    if (weightInput) weightInput.value = "1";
    const colorInput = nodeForm.elements.namedItem("color");
    if (colorInput) colorInput.value = "#2557E0";
    const parentSelect = nodeForm.querySelector("[data-parent-select]");
    if (parentSelect) parentSelect.value = String(parentId || "");
    openDrawer();
  }
  function openNewSubtask(parentId = workflowFirstBranchId) {
    if (!parentId) {
      toast("请先创建主分支，再新增子任务。", "error");
      return;
    }
    openNewNode(parentId);
    if (!nodeForm) return;
    $("[data-drawer-kicker]").textContent = "NEW CHILD TASK / CREATE";
    $("[data-drawer-title]").textContent = "新增子任务";
    const summary = $("[data-drawer-summary]");
    if (summary) summary.innerHTML = '<span class="owner-chip">挂到选定的主分支下</span>';
    const desc = $("[data-drawer-description]");
    if (desc) desc.textContent = "填写任务名称、负责人与截止日期，保存后会出现在进度树和子任务台账中。";
    $("[data-parent-field]")?.removeAttribute("hidden");
    const submit = $("[data-node-submit]");
    if (submit) submit.textContent = "创建子任务";
  }
  function openNewBranch(rootId) {
    openNewNode(rootId || "");
    if (!nodeForm) return;
    const parentSelect = nodeForm.querySelector("[data-parent-select]");
    if (parentSelect) parentSelect.value = String(rootId || "");
    $("[data-parent-field]")?.setAttribute("hidden", "");
    $("[data-node-delete]")?.setAttribute("hidden", "");
    $("[data-drawer-kicker]").textContent = "NEW BRANCH / CREATE";
    $("[data-drawer-title]").textContent = "新增主分支";
    const summary = $("[data-drawer-summary]");
    if (summary) summary.innerHTML = '<span class="owner-chip">新主分支将出现在进度树中</span>';
    const desc = $("[data-drawer-description]");
    if (desc) desc.textContent = "填写分支名称、负责人、颜色与说明；只有制作人可以创建主分支。";
    const submit = $("[data-node-submit]");
    if (submit) submit.textContent = "创建主分支";
    const ownerSelect = nodeForm.elements.namedItem("owner_role");
    if (ownerSelect) ownerSelect.value = "制作人";
  }
  $$(".tree-node[data-mode='workflow']").forEach((node) => {
    node.addEventListener("click", () => openNode(node.dataset.nodeId));
    node.addEventListener("keydown", (event) => {
      if (event.key === "Enter" || event.key === " ") { event.preventDefault(); openNode(node.dataset.nodeId); }
    });
  });
  $$(".tree-node[data-mode='dashboard']").forEach((node) => {
    node.addEventListener("click", () => { window.location.href = `/workflow?node=${node.dataset.nodeId}`; });
  });
  $$("[data-node-open]").forEach((button) => {
    button.addEventListener("click", (event) => {
      event.stopPropagation();
      openNode(button.dataset.nodeOpen);
    });
  });
  $$("[data-task-row]").forEach((row) => {
    row.addEventListener("click", () => openNode(row.dataset.nodeId));
  });
  $$("[data-new-node]").forEach((button) => button.addEventListener("click", () => openNewSubtask()));
  $$("[data-new-subtask]").forEach((button) => {
    button.addEventListener("click", (event) => {
      event.stopPropagation();
      openNewSubtask(button.dataset.newSubtask);
    });
  });
  $$("[data-new-branch]").forEach((button) => button.addEventListener("click", () => openNewBranch(button.dataset.rootId)));
  $$("[data-branch-delete]").forEach((button) => {
    button.addEventListener("click", async (event) => {
      event.stopPropagation();
      if (!window.confirm("删除该主分支会同时删除其下所有子任务，确定继续吗？")) return;
      button.disabled = true;
      try {
        const data = await requestJSON(`/api/workflow/nodes/${button.dataset.branchDelete}/delete`, new FormData());
        toast(data.message || "主分支已删除。");
        window.setTimeout(() => window.location.reload(), 500);
      } catch (error) {
        toast(error.message, "error");
        button.disabled = false;
      }
    });
  });
  $$("[data-drawer-close]").forEach((button) => button.addEventListener("click", closeDrawer));
  nodeForm?.addEventListener("submit", async (event) => {
    event.preventDefault();
    const formData = new FormData(nodeForm);
    const endpoint = workflowMode === "create" ? "/api/workflow/nodes" : `/api/workflow/nodes/${activeNodeId}`;
    const submit = nodeForm.querySelector("[data-node-submit]");
    if (submit) { submit.disabled = true; submit.textContent = "保存中…"; }
    try {
      const data = await requestJSON(endpoint, formData);
      toast(data.message || "节点已保存。");
      closeDrawer();
      window.setTimeout(() => window.location.reload(), 500);
    } catch (error) {
      toast(error.message, "error");
    } finally {
      if (submit) { submit.disabled = false; submit.textContent = workflowMode === "create" ? "创建节点" : "保存节点"; }
    }
  });
  $("[data-node-delete]")?.addEventListener("click", async () => {
    if (!activeNodeId || !window.confirm("确定删除这个节点吗？此操作不可撤销。")) return;
    try {
      const data = await requestJSON(`/api/workflow/nodes/${activeNodeId}/delete`, new FormData());
      toast(data.message || "节点已删除。");
      closeDrawer();
      window.setTimeout(() => window.location.reload(), 450);
    } catch (error) {
      toast(error.message, "error");
    }
  });
  try {
    const node = new URL(window.location.href).searchParams.get("node");
    if (node) openNode(node);
  } catch (_) {}

  /* ---------- team controls ---------- */
  $$("[data-role-select]").forEach((select) => {
    const previous = select.value;
    select.addEventListener("change", async () => {
      const form = new FormData();
      form.append("role", select.value);
      select.disabled = true;
      try {
        const data = await requestJSON(select.dataset.endpoint, form);
        toast(data.message || "账户配置已更新。");
        window.setTimeout(() => window.location.reload(), 550);
      } catch (error) {
        toast(error.message, "error");
        select.value = previous;
      } finally {
        select.disabled = false;
      }
    });
  });
  $$("[data-toggle-user]").forEach((button) => {
    button.addEventListener("click", async () => {
      const name = button.dataset.userName;
      if (!window.confirm(`确定要切换 ${name} 的账户状态吗？`)) return;
      try {
        const data = await requestJSON(`/api/users/${button.dataset.toggleUser}/toggle`, new FormData());
        toast(data.message || "账户状态已更新。");
        window.setTimeout(() => window.location.reload(), 550);
      } catch (error) {
        toast(error.message, "error");
      }
    });
  });
  const resetForm = $("[data-reset-password-form]");
  $$("[data-reset-password]").forEach((button) => {
    button.addEventListener("click", () => {
      if (!resetForm) return;
      resetForm.action = `/api/users/${button.dataset.resetPassword}/reset-password`;
      resetForm.dataset.endpoint = resetForm.action;
      const target = $("[data-reset-target]");
      if (target) target.textContent = button.dataset.resetName || "该成员";
      resetForm.reset();
      openModal("resetPasswordModal");
    });
  });
  resetForm?.addEventListener("submit", async (event) => {
    event.preventDefault();
    const submit = resetForm.querySelector('button[type="submit"]');
    if (submit) { submit.disabled = true; submit.textContent = "重置中…"; }
    try {
      const data = await requestJSON(resetForm.action, new FormData(resetForm));
      toast(data.message || "密码已重置。");
      closeModal($("#resetPasswordModal"));
    } catch (error) {
      toast(error.message, "error");
    } finally {
      if (submit) { submit.disabled = false; submit.textContent = "确认重置"; }
    }
  });

  /* ---------- player ---------- */
  $("[data-player-fullscreen]")?.addEventListener("keydown", (event) => event.preventDefault());
})();
