/* Cafe Manager – shared front-end helpers */
(function () {
  "use strict";

  var csrfMeta = document.querySelector('meta[name="csrf-token"]');
  var CSRF = csrfMeta ? csrfMeta.content : "";
  var numberFmt = new Intl.NumberFormat("vi-VN");

  function vnd(value) {
    return numberFmt.format(Math.round(Number(value) || 0)) + " ₫";
  }

  function esc(value) {
    return String(value == null ? "" : value)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function api(url, options) {
    options = options || {};
    var headers = { Accept: "application/json", "X-CSRFToken": CSRF };
    var init = { method: options.method || "GET", headers: headers, credentials: "same-origin" };
    if (options.body !== undefined) {
      headers["Content-Type"] = "application/json";
      init.body = JSON.stringify(options.body);
    }
    return fetch(url, init).then(function (res) {
      return res
        .json()
        .catch(function () { return {}; })
        .then(function (data) {
          if (!res.ok) {
            var err = new Error(data.error || "Có lỗi xảy ra, vui lòng thử lại.");
            err.status = res.status;
            throw err;
          }
          return data;
        });
    });
  }

  /* ---------------- toasts ---------------- */
  function toastStack() {
    var stack = document.querySelector(".toast-stack");
    if (!stack) {
      stack = document.createElement("div");
      stack.className = "toast-stack";
      stack.setAttribute("role", "status");
      stack.setAttribute("aria-live", "polite");
      document.body.appendChild(stack);
    }
    return stack;
  }

  function dismiss(el) {
    if (!el || el.classList.contains("leaving")) return;
    el.classList.add("leaving");
    setTimeout(function () { el.remove(); }, 260);
  }

  function armToast(el) {
    var btn = el.querySelector("button");
    if (btn) btn.addEventListener("click", function () { dismiss(el); });
    setTimeout(function () { dismiss(el); }, el.classList.contains("toast-error") ? 8000 : 5000);
  }

  /** action (optional): { href, label } – renders a link button inside the toast. */
  function toast(message, type, action) {
    var el = document.createElement("div");
    el.className = "toast toast-" + (type || "info");
    var link = action && action.href
      ? ' <a class="btn btn-primary btn-sm" href="' + esc(action.href) + '">' + esc(action.label || "Mở") + "</a>"
      : "";
    el.innerHTML = "<p>" + esc(message) + link + '</p><button type="button" aria-label="Đóng">✕</button>';
    toastStack().appendChild(el);
    armToast(el);
  }

  /* ---------------- misc ---------------- */
  var CATEGORY_EMOJI = {
    "cà phê": "☕", "trà": "🍵", "trà sữa": "🧋", "đá xay": "🥤",
    "nước ép": "🍊", "bánh": "🍰", "khác": "🍽️"
  };
  function categoryEmoji(category) {
    return CATEGORY_EMOJI[String(category || "").toLowerCase()] || "🍽️";
  }

  function beep() {
    try {
      var Ctx = window.AudioContext || window.webkitAudioContext;
      if (!Ctx) return;
      var ctx = new Ctx();
      var osc = ctx.createOscillator();
      var gain = ctx.createGain();
      osc.type = "sine";
      osc.frequency.value = 880;
      gain.gain.setValueAtTime(0.0001, ctx.currentTime);
      gain.gain.exponentialRampToValueAtTime(0.2, ctx.currentTime + 0.02);
      gain.gain.exponentialRampToValueAtTime(0.0001, ctx.currentTime + 0.35);
      osc.connect(gain).connect(ctx.destination);
      osc.start();
      osc.stop(ctx.currentTime + 0.4);
    } catch (e) { /* audio is optional */ }
  }

  function storageGet(key, fallback) {
    try {
      var raw = window.localStorage.getItem(key);
      return raw ? JSON.parse(raw) : fallback;
    } catch (e) { return fallback; }
  }
  function storageSet(key, value) {
    try { window.localStorage.setItem(key, JSON.stringify(value)); } catch (e) { /* ignore */ }
  }

  /* ---------------- cart ---------------- */
  /*
   * A cart line is "product + note": the same drink "ít đá" and plain are two lines for the bar.
   * Lines are stored as { "<productId>|<note>": qty } (old carts saved as { "<productId>": qty } still load).
   */
  var NOTE_CHIPS = ["Ít đá", "Không đá", "Ít ngọt", "Không đường", "Nóng", "Mang đi"];
  var MAX_ITEM_NOTE = 120;

  function cleanNote(note) {
    return String(note || "").replace(/\s+/g, " ").trim().slice(0, MAX_ITEM_NOTE);
  }
  function lineKey(id, note) { return String(id) + "|" + cleanNote(note); }
  function splitKey(key) {
    var i = String(key).indexOf("|");
    return i < 0 ? { id: String(key), note: "" } : { id: key.slice(0, i), note: key.slice(i + 1) };
  }

  function Cart(options) {
    this.products = {};
    (options.products || []).forEach(function (p) { this.products[p.id] = p; }, this);
    this.storageKey = options.storageKey || null;
    this.items = {};
    this.listeners = [];
    var saved = this.storageKey ? storageGet(this.storageKey, {}) : {};
    Object.keys(saved || {}).forEach(function (key) {
      var parts = splitKey(key);
      var p = this.products[parts.id];
      if (p && p.is_available && saved[key] > 0) this.items[lineKey(parts.id, parts.note)] = Math.min(99, saved[key]);
    }, this);
  }
  Cart.prototype.onChange = function (fn) { this.listeners.push(fn); fn(this); };
  Cart.prototype._emit = function () {
    if (this.storageKey) storageSet(this.storageKey, this.items);
    this.listeners.forEach(function (fn) { fn(this); }, this);
  };
  /** Add a product (plain line, no note). */
  Cart.prototype.add = function (id, qty) {
    var p = this.products[id];
    if (!p || !p.is_available) return;
    var key = lineKey(id, "");
    this.items[key] = Math.min(99, (this.items[key] || 0) + (qty || 1));
    this._emit();
  };
  /** Set the quantity of a line (key = "<id>|<note>", or a bare product id for a plain line). */
  Cart.prototype.set = function (key, qty) {
    if (String(key).indexOf("|") < 0) key = lineKey(key, "");
    if (qty <= 0) delete this.items[key];
    else this.items[key] = Math.min(99, qty);
    this._emit();
  };
  /** Change a line's note; merges with an existing identical line. */
  Cart.prototype.setNote = function (key, note) {
    var qty = this.items[key];
    if (!qty) return;
    var newKey = lineKey(splitKey(key).id, note);
    if (newKey === key) return;
    delete this.items[key];
    this.items[newKey] = Math.min(99, (this.items[newKey] || 0) + qty);
    this._emit();
  };
  Cart.prototype.qtyOf = function (productId) {
    var items = this.items;
    return Object.keys(items).reduce(function (s, key) {
      return splitKey(key).id === String(productId) ? s + items[key] : s;
    }, 0);
  };
  Cart.prototype.clear = function () { this.items = {}; this._emit(); };
  Cart.prototype.entries = function () {
    return Object.keys(this.items).map(function (key) {
      var parts = splitKey(key);
      var p = this.products[parts.id];
      return { key: key, id: Number(parts.id), note: parts.note, product: p, qty: this.items[key], line: p.price * this.items[key] };
    }, this).filter(function (e) { return e.product; });
  };
  Cart.prototype.count = function () {
    var items = this.items;
    return Object.keys(items).reduce(function (s, key) { return s + items[key]; }, 0);
  };
  Cart.prototype.total = function () {
    return this.entries().reduce(function (s, e) { return s + e.line; }, 0);
  };

  /** Render cart lines into `listEl`. Each line has qty buttons, delete and a note editor. */
  function renderCartList(cart, listEl, emptyHtml) {
    var entries = cart.entries();
    if (!entries.length) {
      listEl.innerHTML = emptyHtml;
      return;
    }
    listEl.innerHTML = entries.map(function (e) {
      var k = esc(e.key);
      var chips = NOTE_CHIPS.map(function (c) {
        var on = e.note.toLowerCase().split(/\s*,\s*/).indexOf(c.toLowerCase()) !== -1;
        return '<button type="button" class="chip chip-sm' + (on ? " active" : "") + '" data-chip="' + esc(c) + '" data-key="' + k + '">' + esc(c) + "</button>";
      }).join("");
      return (
        '<div class="cart-item">' +
          '<div><div class="name">' + esc(e.product.name) + "</div>" +
          '<div class="unit">' + vnd(e.product.price) + "</div>" +
          (e.note ? '<div class="item-note">📝 ' + esc(e.note) + "</div>" : "") + "</div>" +
          '<div class="line">' + vnd(e.line) + "</div>" +
          '<div class="qty" role="group" aria-label="Số lượng ' + esc(e.product.name) + '">' +
            '<button type="button" data-cart-dec="' + k + '" aria-label="Bớt">−</button>' +
            "<span>" + e.qty + "</span>" +
            '<button type="button" data-cart-inc="' + k + '" aria-label="Thêm">+</button>' +
          "</div>" +
          '<div class="text-right">' +
            '<button type="button" class="btn btn-ghost btn-sm" data-cart-note="' + k + '">' + (e.note ? "Sửa ghi chú" : "Ghi chú") + "</button>" +
            '<button type="button" class="btn btn-ghost btn-sm" data-cart-del="' + k + '">Xoá</button>' +
          "</div>" +
          '<div class="note-editor hidden" data-editor="' + k + '">' +
            '<input type="text" maxlength="' + MAX_ITEM_NOTE + '" value="' + esc(e.note) + '" data-note-input="' + k + '" placeholder="VD: ít đá, 50% đường…" aria-label="Ghi chú cho ' + esc(e.product.name) + '">' +
            '<div class="note-chips">' + chips + "</div>" +
          "</div>" +
        "</div>"
      );
    }).join("");
  }

  function bindCartList(cart, listEl) {
    listEl.addEventListener("click", function (ev) {
      var btn = ev.target.closest("button");
      if (!btn) return;
      if (btn.dataset.cartNote !== undefined) {
        var editor = listEl.querySelector('[data-editor="' + CSS.escape(btn.dataset.cartNote) + '"]');
        if (editor) {
          editor.classList.toggle("hidden");
          var inp = editor.querySelector("input");
          if (!editor.classList.contains("hidden") && inp) inp.focus();
        }
        return;
      }
      if (btn.dataset.chip) {
        // Toggle a quick note ("Ít đá") in the line's note.
        var key = btn.dataset.key;
        var parts = splitKey(key).note.split(/\s*,\s*/).filter(Boolean);
        var idx = parts.map(function (x) { return x.toLowerCase(); }).indexOf(btn.dataset.chip.toLowerCase());
        if (idx === -1) parts.push(btn.dataset.chip); else parts.splice(idx, 1);
        cart.setNote(key, parts.join(", "));
        var reopened = listEl.querySelector('[data-editor="' + CSS.escape(lineKey(splitKey(key).id, parts.join(", "))) + '"]');
        if (reopened) reopened.classList.remove("hidden");
        return;
      }
      var id = btn.dataset.cartInc || btn.dataset.cartDec || btn.dataset.cartDel;
      if (!id) return;
      var current = cart.items[id] || 0;
      if (btn.dataset.cartInc) cart.set(id, current + 1);
      else if (btn.dataset.cartDec) cart.set(id, current - 1);
      else cart.set(id, 0);
    });
    // Typed notes are applied when the field is left or Enter is pressed (not on every keystroke).
    listEl.addEventListener("change", function (ev) {
      var key = ev.target.dataset && ev.target.dataset.noteInput;
      if (key !== undefined) cart.setNote(key, ev.target.value);
    });
    listEl.addEventListener("keydown", function (ev) {
      if (ev.key === "Enter" && ev.target.dataset && ev.target.dataset.noteInput !== undefined) {
        ev.preventDefault();
        cart.setNote(ev.target.dataset.noteInput, ev.target.value);
      }
    });
  }

  /* ---------------- connection status ---------------- */
  /*
   * The banner reflects whether the SERVER answers plain HTTP requests (a tiny /healthz check every
   * few seconds) – not whether the realtime socket is up. Chat and orders work over HTTP, so a blocked
   * WebSocket alone is not an error worth showing. When the server comes back, "net:reconnected" is
   * dispatched so pages can reload what they missed.
   */
  var netDown = false;
  var netFailures = 0;

  function banner() {
    var el = document.getElementById("connBanner");
    if (!el) {
      el = document.createElement("div");
      el.id = "connBanner";
      el.className = "conn-banner hidden";
      el.setAttribute("role", "status");
      document.body.appendChild(el);
    }
    return el;
  }

  function checkServer() {
    fetch("/healthz", { cache: "no-store", credentials: "same-origin" })
      .then(function (r) { if (!r.ok) throw new Error(); onServerUp(); })
      .catch(onServerDown);
  }

  function onServerDown() {
    netFailures += 1;
    if (netFailures < 2 || netDown) return;  // ignore a single blip
    netDown = true;
    var el = banner();
    el.textContent = "Mất kết nối tới máy chủ – đang thử lại… (kiểm tra cửa sổ server còn mở và cùng mạng Wi-Fi)";
    el.className = "conn-banner down";
  }

  function onServerUp() {
    netFailures = 0;
    if (!netDown) return;
    netDown = false;
    var el = banner();
    el.textContent = "Đã kết nối lại";
    el.className = "conn-banner ok";
    setTimeout(function () { el.className = "conn-banner hidden"; }, 2000);
    document.dispatchEvent(new CustomEvent("net:reconnected"));
  }

  setInterval(checkServer, 5000);
  document.addEventListener("visibilitychange", function () {
    if (document.visibilityState === "visible") checkServer();
  });

  /** Socket helper: reconnect when the tab becomes visible and call onReconnect after a reconnect. */
  function watchConnection(socket, onReconnect) {
    var wasConnected = false;
    if (socket) {
      socket.on("connect", function () {
        if (wasConnected && onReconnect) onReconnect();
        wasConnected = true;
      });
      document.addEventListener("visibilitychange", function () {
        if (document.visibilityState === "visible" && !socket.connected) socket.connect();
      });
    }
    if (onReconnect) document.addEventListener("net:reconnected", onReconnect);
  }

  /* ---------------- customer ↔ staff chat ---------------- */
  /**
   * Customer-side chat for one table.
   * Sending uses HTTP POST and receiving polls the server every few seconds, so chat works even when
   * the realtime (Socket.IO) connection is blocked. If a socket is given, messages also arrive instantly.
   * opts: box, form, input, getTable() -> table number, socket (optional), onStaffMessage(m) (optional)
   */
  function mountTableChat(opts) {
    var socket = opts.socket || null;
    var box = opts.box;
    var table = null;
    var conversation = null;  // this customer's own conversation (never another customer's)
    var lastId = 0;
    var shown = {};
    var loading = false;
    var POLL_MS = 2500;

    function system(text) {
      box.innerHTML = '<div class="bubble bubble-system">' + esc(text) + "</div>";
    }

    function add(m, notify) {
      if (!m || shown[m.id]) return;
      shown[m.id] = true;
      if (m.id > lastId) lastId = m.id;
      var sys = box.querySelector(".bubble-system");
      if (sys) sys.remove();
      var el = document.createElement("div");
      el.className = "bubble " + (m.from_staff ? "bubble-other" : "bubble-me");
      el.innerHTML = '<span class="meta">' + esc(m.from_staff ? m.sender + " (quán)" : "Bạn") + " · " +
        esc(m.time) + "</span>" + esc(m.message);
      box.appendChild(el);
      box.scrollTop = box.scrollHeight;
      if (notify && m.from_staff && opts.onStaffMessage) opts.onStaffMessage(m);
    }

    function joinConversation() {
      if (socket && socket.connected && conversation) socket.emit("join_conversation", { conversation: conversation });
    }

    function setConversation(conv) {
      if (conv && conv !== conversation) {
        conversation = conv;
        joinConversation();
      }
    }

    /** Make sure we are following the current table; returns its number or 0. */
    function sync() {
      var t = Number(opts.getTable());
      if (!t) return 0;
      if (t !== table) {
        table = t;
        conversation = null;
        lastId = 0;
        shown = {};
        system("Đang tải…");
        fetchNew(false);
      }
      return t;
    }

    function fetchNew(notify) {
      if (!table || loading) return;
      loading = true;
      var t = table;
      api("/api/chat/" + t + (lastId ? "?after=" + lastId : "")).then(function (d) {
        if (t !== table) return;
        setConversation(d.conversation);
        if (!lastId && !d.items.length) system("Hãy gửi tin nhắn, nhân viên sẽ trả lời ngay.");
        d.items.forEach(function (m) { add(m, notify); });
      }).catch(function () { /* keep polling */ }).then(function () { loading = false; });
    }

    if (socket) {
      socket.on("connect", function () {
        joinConversation();
        fetchNew(true);  // catch up on anything missed while disconnected
      });
      socket.on("chat_message", function (m) {
        if (conversation && m.conversation === conversation) add(m, true);
      });
    }

    setInterval(function () { if (sync()) fetchNew(true); }, POLL_MS);
    document.addEventListener("visibilitychange", function () {
      if (document.visibilityState === "visible") fetchNew(true);
    });
    sync();

    opts.form.addEventListener("submit", function (ev) {
      ev.preventDefault();
      var text = opts.input.value.trim();
      if (!text) return;
      var t = sync();
      if (!t) {
        toast("Vui lòng nhập số bàn trước khi nhắn tin.", "error");
        return;
      }
      var btn = opts.form.querySelector('[type="submit"]');
      if (btn) btn.disabled = true;
      opts.input.value = "";
      api("/api/chat/" + t, { method: "POST", body: { message: text } }).then(function (d) {
        setConversation(d.conversation);
        add(d.message, false);
      }).catch(function (e) {
        opts.input.value = text;
        toast(e.message || "Không gửi được tin nhắn, vui lòng thử lại.", "error");
      }).then(function () {
        if (btn) btn.disabled = false;
        opts.input.focus();
      });
    });

    return { join: sync };
  }

  /* ---------------- global wiring ---------------- */
  // Re-enable submit buttons when the page is restored from the back/forward cache.
  window.addEventListener("pageshow", function (ev) {
    if (ev.persisted) {
      document.querySelectorAll('form [type="submit"]').forEach(function (b) { b.disabled = false; });
    }
  });

  document.addEventListener("DOMContentLoaded", function () {
    document.querySelectorAll(".toast").forEach(armToast);

    document.querySelectorAll("[data-nav-toggle]").forEach(function (btn) {
      btn.addEventListener("click", function () { document.body.classList.toggle("nav-open"); });
    });
    var backdrop = document.querySelector(".sidebar-backdrop");
    if (backdrop) {
      backdrop.addEventListener("click", function () {
        document.body.classList.remove("nav-open", "cart-open");
      });
    }

    document.addEventListener("submit", function (ev) {
      var form = ev.target;
      if (form.dataset.confirm && !window.confirm(form.dataset.confirm)) {
        ev.preventDefault();
        return;
      }
      var submit = form.querySelector('[type="submit"]');
      if (submit && !form.dataset.noLock) {
        setTimeout(function () { submit.disabled = true; }, 0);
      }
    });

    document.querySelectorAll("[data-dialog-open]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        var dlg = document.getElementById(btn.dataset.dialogOpen);
        if (dlg && dlg.showModal) dlg.showModal();
      });
    });
    document.querySelectorAll("[data-dialog-close]").forEach(function (btn) {
      btn.addEventListener("click", function () { btn.closest("dialog").close(); });
    });
  });

  window.Cafe = {
    CSRF: CSRF,
    vnd: vnd,
    esc: esc,
    api: api,
    toast: toast,
    beep: beep,
    categoryEmoji: categoryEmoji,
    storageGet: storageGet,
    storageSet: storageSet,
    Cart: Cart,
    renderCartList: renderCartList,
    bindCartList: bindCartList,
    NOTE_CHIPS: NOTE_CHIPS,
    mountTableChat: mountTableChat,
    watchConnection: watchConnection
  };
})();
