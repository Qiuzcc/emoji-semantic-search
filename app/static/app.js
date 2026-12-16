const form = document.getElementById("search-form");
const input = document.getElementById("query");
const results = document.getElementById("results");
const status = document.getElementById("status");
const toast = document.getElementById("toast");
const submit = form.querySelector("button");

const REQUEST_TIMEOUT = 15000;

let controller = null;
let debounceTimer = null;
let timeoutTimer = null;
let toastTimer = null;

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function trackEvent(category, action, label, value, maxLabel = 32) {
  if (!window._hmt || typeof window._hmt.push !== "function") return;
  const args = ["_trackEvent", category, action, shortLabel(label, maxLabel)];
  if (value !== undefined) args.push(value);
  window._hmt.push(args);
}

function shortLabel(text, max = 32) {
  const value = String(text);
  return value.length > max ? `${value.slice(0, max)}…` : value;
}

// 兜底方案：明文 HTTP 下浏览器不暴露 navigator.clipboard，
// 用临时 textarea 选中文本再执行 execCommand("copy")。
function fallbackCopy(text) {
  const area = document.createElement("textarea");
  area.value = text;
  area.setAttribute("readonly", "");
  area.setAttribute("aria-hidden", "true");
  area.tabIndex = -1;
  // 不能用 display: none，否则部分浏览器无法选中
  area.style.cssText =
    "position:fixed;top:0;left:0;width:1px;height:1px;padding:0;border:0;opacity:0;pointer-events:none;";
  document.body.append(area);

  // 记住原有选区，复制完还原，避免打断用户手动选择文本
  const selection = document.getSelection();
  const saved =
    selection && selection.rangeCount ? selection.getRangeAt(0) : null;

  area.select();
  area.setSelectionRange(0, text.length);

  let ok = false;
  try {
    ok = document.execCommand("copy");
  } catch {
    ok = false;
  }

  area.remove();
  if (saved && selection) {
    selection.removeAllRanges();
    selection.addRange(saved);
  }
  return ok;
}

async function copyText(text, source, label) {
  // 剪贴板 API 只在安全上下文（HTTPS 或 localhost）可用
  if (window.isSecureContext && navigator.clipboard) {
    try {
      await navigator.clipboard.writeText(text);
      showToast(`已复制 ${text}`);
      trackEvent("copy", source, label);
      return;
    } catch {
      // 权限被拒或浏览器限制，继续走兜底
    }
  }

  if (fallbackCopy(text)) {
    showToast(`已复制 ${text}`);
    trackEvent("copy", source, label);
  } else {
    showToast("复制失败，请手动选择");
  }
}

function showToast(message) {
  toast.textContent = message;
  toast.classList.add("show");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => toast.classList.remove("show"), 1600);
}

function showMessage(text, kind) {
  results.replaceChildren(el("p", `message ${kind}`, text));
}

function renderCard(item) {
  const card = el("article", "card");
  card.tabIndex = 0;
  card.setAttribute("role", "button");
  card.setAttribute("aria-label", `复制 ${item.label}`);

  card.append(
    el("div", "glyph", item.emoji),
    el("div", "label", item.label),
    el("p", "desc", item.description || "暂无描述"),
  );

  const tags = item.tags || [];
  if (tags.length) {
    const tagList = el("div", "tags");
    tags.slice(0, 6).forEach((tag) => tagList.append(el("span", "tag", tag)));
    card.append(tagList);
  }

  if (item.variants && item.variants.length) {
    const variants = el("div", "variants");
    item.variants.slice(0, 6).forEach((variant) => {
      const node = el("span", "variant", variant.emoji);
      node.title = variant.label;
      node.addEventListener("click", (event) => {
        event.stopPropagation();
        copyText(variant.emoji, "variant", `${variant.emoji} ${variant.label}`);
      });
      variants.append(node);
    });
    card.append(variants);
  }

  const copyCard = () =>
    copyText(item.emoji, "card", `${item.emoji} ${item.label}`);
  card.addEventListener("click", copyCard);
  card.addEventListener("keydown", (event) => {
    if (event.key === "Enter" || event.key === " ") {
      event.preventDefault();
      copyCard();
    }
  });

  return card;
}

async function runSearch(query) {
  if (controller) controller.abort();
  const current = new AbortController();
  controller = current;

  clearTimeout(timeoutTimer);
  let timedOut = false;
  timeoutTimer = setTimeout(() => {
    timedOut = true;
    current.abort();
  }, REQUEST_TIMEOUT);

  submit.disabled = true;
  status.textContent = "搜索中…";
  status.classList.add("loading");
  results.setAttribute("aria-busy", "true");

  try {
    const response = await fetch(
      `/api/search?q=${encodeURIComponent(query)}&limit=24`,
      { signal: current.signal, cache: "no-store" },
    );
    if (!response.ok) {
      throw new Error(
        response.status === 422
          ? "搜索词格式不正确"
          : `HTTP ${response.status}`,
      );
    }

    const data = await response.json();
    const items = Array.isArray(data.results) ? data.results : [];

    if (items.length) {
      results.replaceChildren(...items.map(renderCard));
      status.textContent = `找到 ${items.length} 个相关 emoji`;
      trackEvent("search", "hit", query, items.length);
    } else {
      status.textContent = "没有找到相关 emoji，换个说法试试";
      showMessage("没有找到匹配的 emoji，试试更常见的说法。", "empty");
      trackEvent("search", "empty", query, 0);
    }
  } catch (error) {
    if (current.signal.aborted && !timedOut) return;

    if (timedOut) {
      status.textContent = "搜索超时，请重试";
      showMessage("搜索超时了，请检查网络后重试。", "error");
      trackEvent("search", "timeout", query);
    } else {
      console.error("search failed", error);
      status.textContent = "服务暂时不可用，请稍后再试";
      showMessage("服务暂时不可用，请稍后再试。", "error");
      trackEvent("search", "error", query);
    }
  } finally {
    if (controller === current) {
      clearTimeout(timeoutTimer);
      submit.disabled = false;
      status.classList.remove("loading");
      results.removeAttribute("aria-busy");
    }
  }
}

form.addEventListener("submit", (event) => {
  event.preventDefault();
  const query = input.value.trim();
  if (query) runSearch(query);
});

input.addEventListener("input", () => {
  clearTimeout(debounceTimer);
  const query = input.value.trim();
  if (!query) {
    if (controller) controller.abort();
    results.replaceChildren();
    status.textContent = "输入关键词或一句话开始搜索";
    status.classList.remove("loading");
    return;
  }
  debounceTimer = setTimeout(() => runSearch(query), 350);
});

document.addEventListener("click", (event) => {
  const link =
    event.target instanceof Element
      ? event.target.closest('a[target="_blank"]')
      : null;
  if (link) trackEvent("outbound", "click", link.href, undefined, 64);
});
