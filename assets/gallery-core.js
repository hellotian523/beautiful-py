/*
 * Visual Art Gallery — 首页纯逻辑（筛选 / 排序 / 收藏 / 哈希）
 *
 * 不依赖 DOM，浏览器里挂在 window.GalleryCore 上（index.html 直接 <script src> 引入，
 * file:// 打开也能用）；Node 里通过 module.exports 导出，供 tests/test_gallery_core.py 调用验证。
 * 首页所有“哪些作品应该显示、按什么顺序、收藏怎么存取、#id 怎么解析”的判断都集中在这里。
 */
(function (root, factory) {
  if (typeof module === "object" && module.exports) module.exports = factory();
  else root.GalleryCore = factory();
})(typeof globalThis !== "undefined" ? globalThis : this, function () {
  "use strict";

  var TYPES = ["all", "web", "python"];
  var SORTS = [
    { key: "default", label: "默认顺序" },
    { key: "title", label: "按名称" },
    { key: "type", label: "按类型" }
  ];

  function normalizeQuery(q) {
    return String(q == null ? "" : q).trim().toLowerCase();
  }

  function itemHaystack(it) {
    return [
      it.title || "",
      it.desc || "",
      it.tag || "",
      (it.tags || []).join(" "),
      it.cmd || "",
      it.url || "",
      it.repoLabel || "",
      it.id || ""
    ].join(" ").toLowerCase();
  }

  function matchesQuery(it, q) {
    if (!q) return true;
    return itemHaystack(it).indexOf(q) !== -1;
  }

  /** state: { type, tags: string[], query, favOnly, favorites: string[], sort } */
  function filterItems(items, state) {
    var s = state || {};
    var type = TYPES.indexOf(s.type) === -1 ? "all" : s.type;
    var q = normalizeQuery(s.query);
    var wantTags = Array.isArray(s.tags) ? s.tags : [];
    var favs = Array.isArray(s.favorites) ? s.favorites : [];
    return (items || []).filter(function (it) {
      if (type !== "all" && it.type !== type) return false;
      if (s.favOnly && favs.indexOf(it.id) === -1) return false;
      if (wantTags.length) {
        var own = it.tags || [];
        for (var i = 0; i < wantTags.length; i++) {
          if (own.indexOf(wantTags[i]) === -1) return false;
        }
      }
      return matchesQuery(it, q);
    });
  }

  function sortItems(list, sort) {
    var arr = (list || []).slice();
    if (sort === "title") {
      arr.sort(function (a, b) {
        return String(a.title).localeCompare(String(b.title), "zh-Hans-CN", { numeric: true });
      });
    } else if (sort === "type") {
      var rank = { web: 0, python: 1 };
      arr.sort(function (a, b) {
        return (rank[a.type] == null ? 9 : rank[a.type]) - (rank[b.type] == null ? 9 : rank[b.type]);
      });
    }
    return arr;
  }

  function visibleItems(items, state) {
    return sortItems(filterItems(items, state), state && state.sort);
  }

  /**
   * 标签候选与计数：只受“类型 / 搜索 / 只看收藏”影响，不受已选标签影响，
   * 这样选中某个标签后仍能看到其它标签还有多少作品。
   */
  function tagCounts(items, state) {
    var s = state || {};
    var base = filterItems(items, { type: s.type, query: s.query, favOnly: s.favOnly, favorites: s.favorites });
    var counts = {};
    base.forEach(function (it) {
      (it.tags || []).forEach(function (t) { counts[t] = (counts[t] || 0) + 1; });
    });
    var rows = Object.keys(counts).map(function (t) { return { tag: t, count: counts[t] }; });
    rows.sort(function (a, b) {
      return b.count - a.count || String(a.tag).localeCompare(String(b.tag), "zh-Hans-CN");
    });
    return rows;
  }

  /** 不受任何筛选影响的标签全集（目录顺序），用于“已选但计数为 0”的标签仍然显示。 */
  function allTags(items) {
    var seen = {}, out = [];
    (items || []).forEach(function (it) {
      (it.tags || []).forEach(function (t) {
        if (!seen[t]) { seen[t] = true; out.push(t); }
      });
    });
    return out;
  }

  function toggleInList(list, value) {
    var arr = Array.isArray(list) ? list.slice() : [];
    var i = arr.indexOf(value);
    if (i === -1) arr.push(value); else arr.splice(i, 1);
    return arr;
  }

  /** 收藏列表的本地存储格式：JSON 字符串数组；损坏 / 非数组 / 非字符串一律安全降级。 */
  function parseFavStore(raw) {
    if (typeof raw !== "string" || !raw) return [];
    var data;
    try { data = JSON.parse(raw); } catch (e) { return []; }
    if (!Array.isArray(data)) return [];
    var seen = {}, out = [];
    data.forEach(function (x) {
      if (typeof x === "string" && x && !seen[x]) { seen[x] = true; out.push(x); }
    });
    return out;
  }

  function serializeFavStore(ids) {
    return JSON.stringify(parseFavStore(JSON.stringify(Array.isArray(ids) ? ids : [])));
  }

  /** 只保留目录里真实存在的收藏 id（作品被移除后，旧收藏不会永远占位）。 */
  function knownFavorites(ids, items) {
    var known = {};
    (items || []).forEach(function (it) { known[it.id] = true; });
    return parseFavStore(JSON.stringify(Array.isArray(ids) ? ids : [])).filter(function (id) { return known[id]; });
  }

  /** "#my_id" / "#my%20id" → "my_id"；空、裸 "#"、路由样式 "#/x" 返回 ""。 */
  function normalizeHash(hash) {
    var h = String(hash == null ? "" : hash);
    if (h.charAt(0) === "#") h = h.slice(1);
    try { h = decodeURIComponent(h); } catch (e) { /* 非法转义就按原样匹配 */ }
    h = h.trim();
    if (!h || h.charAt(0) === "/") return "";
    return h;
  }

  function hashForItem(id) {
    return "#" + encodeURIComponent(String(id));
  }

  function findIndexById(items, id) {
    for (var i = 0; i < (items || []).length; i++) if (items[i].id === id) return i;
    return -1;
  }

  /**
   * 让指定作品在“类型 / 标签 / 搜索 / 只看收藏”条件下可见所需的最小状态改动，sort 保持不变。
   * 返回 { state, changed }；调用方据此把新的筛选状态同步回控件。
   */
  function revealItem(items, state, item) {
    var s = state || {};
    var next = {
      type: s.type || "all",
      tags: Array.isArray(s.tags) ? s.tags.slice() : [],
      query: s.query || "",
      favOnly: !!s.favOnly,
      favorites: Array.isArray(s.favorites) ? s.favorites : [],
      sort: s.sort || "default"
    };
    var changed = false;
    if (next.type !== "all" && item.type !== next.type) { next.type = "all"; changed = true; }
    var own = item.tags || [];
    var keptTags = next.tags.filter(function (t) { return own.indexOf(t) !== -1; });
    if (keptTags.length !== next.tags.length) { next.tags = keptTags; changed = true; }
    if (!matchesQuery(item, normalizeQuery(next.query))) { next.query = ""; changed = true; }
    if (next.favOnly && next.favorites.indexOf(item.id) === -1) { next.favOnly = false; changed = true; }
    return { state: next, changed: changed };
  }

  function hasActiveFilters(state) {
    var s = state || {};
    return (s.type && s.type !== "all") || (s.tags && s.tags.length > 0) || !!normalizeQuery(s.query) || !!s.favOnly;
  }

  function emptyState(sort) {
    return { type: "all", tags: [], query: "", favOnly: false, sort: SORTS.some(function (x) { return x.key === sort; }) ? sort : "default" };
  }

  /** 上一件 / 下一件：在可见列表里循环，total 为 0 时返回 -1。 */
  function stepIndex(current, delta, total) {
    if (!total || total < 1) return -1;
    return ((current + delta) % total + total) % total;
  }

  // ---------- 分享链接（?work=id 与 #id 兼容） ----------
  function decodePart(s) {
    var v = String(s == null ? "" : s).replace(/\+/g, " ");
    try { v = decodeURIComponent(v); } catch (e) { /* 保留原样 */ }
    return v;
  }

  /** 从查询串读取 ?work=<id>；缺失或为空返回 ""。 */
  function workFromSearch(search) {
    var s = String(search == null ? "" : search);
    if (s.charAt(0) === "?") s = s.slice(1);
    if (!s) return "";
    var parts = s.split("&");
    for (var i = 0; i < parts.length; i++) {
      if (!parts[i]) continue;
      var eq = parts[i].indexOf("=");
      var key = decodePart(eq === -1 ? parts[i] : parts[i].slice(0, eq)).trim();
      if (key !== "work") continue;
      var val = eq === -1 ? "" : decodePart(parts[i].slice(eq + 1)).trim();
      return val;
    }
    return "";
  }

  /** 在查询串里写入（id 非空）或移除（id 为空）work 参数，其它参数原样保留，结果以 "?" 开头或为空串。 */
  function setWorkParam(search, id) {
    var s = String(search == null ? "" : search);
    if (s.charAt(0) === "?") s = s.slice(1);
    var kept = [];
    var parts = s ? s.split("&") : [];
    for (var i = 0; i < parts.length; i++) {
      if (!parts[i]) continue;
      var eq = parts[i].indexOf("=");
      var key = decodePart(eq === -1 ? parts[i] : parts[i].slice(0, eq)).trim();
      if (key !== "work") kept.push(parts[i]);
    }
    var wid = id == null ? "" : String(id).trim();
    if (wid) kept.push("work=" + encodeURIComponent(wid));
    return kept.length ? "?" + kept.join("&") : "";
  }

  /** 分享链接：pathname + ?work=<id> + #<id>；id 为空时清掉 work 参数与哈希。 */
  function shareUrl(pathname, search, id) {
    var base = String(pathname == null ? "" : pathname);
    var wid = id == null ? "" : String(id).trim();
    return base + setWorkParam(search, wid) + (wid ? hashForItem(wid) : "");
  }

  /** 打开页面时从地址里解析作品 id：哈希优先（兼容旧链接），其次 ?work= 参数。 */
  function itemIdFromLocation(hash, search) {
    return normalizeHash(hash) || workFromSearch(search);
  }

  // ---------- 每日一作 / 随机一作 ----------
  function hashString(str) {
    var h = 2166136261;
    var s = String(str == null ? "" : str);
    for (var i = 0; i < s.length; i++) {
      h ^= s.charCodeAt(i);
      h = Math.imul ? Math.imul(h, 16777619) : (h * 16777619);
    }
    return h >>> 0;
  }

  function pad2(n) { return (n < 10 ? "0" : "") + n; }

  /** 本地日期键 YYYY-MM-DD（按用户所在时区，不依赖 UTC）。 */
  function dateKey(date) {
    var d = date instanceof Date ? date : (date ? new Date(date) : new Date());
    if (isNaN(d.getTime())) return "";
    return d.getFullYear() + "-" + pad2(d.getMonth() + 1) + "-" + pad2(d.getDate());
  }

  /** 每日一作下标：同一个日期字符串（YYYY-MM-DD）永远得到同一个下标；日期非法或 total<=0 返回 -1。 */
  function dailyIndex(total, dateStr) {
    var n = Number(total);
    if (!n || n < 1) return -1;
    var key = String(dateStr == null ? "" : dateStr).trim();
    if (!/^\d{4}-\d{2}-\d{2}$/.test(key)) return -1;
    return hashString("daily-v1:" + key) % n;
  }

  /** 每日一作：按日期确定性选取；未传日期时用今天。 */
  function dailyItem(items, dateStr) {
    var list = Array.isArray(items) ? items : [];
    var key = dateStr == null ? dateKey(new Date()) : String(dateStr);
    var idx = dailyIndex(list.length, key);
    return idx === -1 ? null : list[idx];
  }

  /** 随机一作：rnd 为 [0,1) 随机数（可注入以便测试）；空列表返回 null。 */
  function randomItem(items, rnd) {
    var list = Array.isArray(items) ? items : [];
    if (!list.length) return null;
    var r = typeof rnd === "function" ? Number(rnd()) : Math.random();
    if (!isFinite(r)) r = 0;
    if (r < 0) r = 0;
    if (r >= 1) r = 0.999999999;
    return list[Math.floor(r * list.length)];
  }

  return {
    TYPES: TYPES,
    SORTS: SORTS,
    normalizeQuery: normalizeQuery,
    filterItems: filterItems,
    sortItems: sortItems,
    visibleItems: visibleItems,
    tagCounts: tagCounts,
    allTags: allTags,
    toggleInList: toggleInList,
    parseFavStore: parseFavStore,
    serializeFavStore: serializeFavStore,
    knownFavorites: knownFavorites,
    normalizeHash: normalizeHash,
    hashForItem: hashForItem,
    findIndexById: findIndexById,
    revealItem: revealItem,
    hasActiveFilters: hasActiveFilters,
    emptyState: emptyState,
    stepIndex: stepIndex,
    workFromSearch: workFromSearch,
    setWorkParam: setWorkParam,
    shareUrl: shareUrl,
    itemIdFromLocation: itemIdFromLocation,
    dateKey: dateKey,
    dailyIndex: dailyIndex,
    dailyItem: dailyItem,
    randomItem: randomItem
  };
});
