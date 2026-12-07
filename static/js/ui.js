/* VolunteerConnect UI helpers: count-up numbers, capacity bars, toasts, mobile menu. No dependencies. */
(function () {
  "use strict";
  var reduceMotion = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  // Numbers that count up once when they scroll into view. The value is rendered by the server.
  function countUp(el) {
    var target = parseInt(el.getAttribute("data-count"), 10);
    if (isNaN(target) || reduceMotion) { el.textContent = isNaN(target) ? el.textContent : target; return; }
    var start = null, duration = 900, done = false;
    // Safety net: animation frames pause in background tabs, so always land on the real value.
    setTimeout(function () { done = true; el.textContent = target; }, duration + 150);
    function step(ts) {
      if (done) return;
      if (start === null) start = ts;
      var p = Math.min((ts - start) / duration, 1);
      el.textContent = Math.round(target * (1 - Math.pow(1 - p, 3)));
      if (p < 1) requestAnimationFrame(step);
    }
    requestAnimationFrame(step);
  }

  // Capacity bars: data-filled / data-capacity come from the database; width animates from 0.
  function fillBar(bar) {
    var filled = parseFloat(bar.getAttribute("data-filled")) || 0;
    var capacity = parseFloat(bar.getAttribute("data-capacity")) || 0;
    var pct = capacity > 0 ? Math.min(100, Math.round((filled / capacity) * 100)) : 0;
    bar.classList.toggle("is-over", filled > capacity);
    bar.classList.toggle("is-near", filled <= capacity && pct >= 80);
    var inner = bar.firstElementChild;
    if (inner) requestAnimationFrame(function () { inner.style.width = pct + "%"; });
  }
  window.VC = window.VC || {};
  window.VC.fillBar = fillBar;

  function whenVisible(nodes, fn) {
    if (!("IntersectionObserver" in window)) { nodes.forEach(fn); return; }
    var io = new IntersectionObserver(function (entries) {
      entries.forEach(function (e) { if (e.isIntersecting) { fn(e.target); io.unobserve(e.target); } });
    }, { threshold: 0.4 });
    nodes.forEach(function (n) { io.observe(n); });
  }

  // Toasts: window.VC.toast("Registered", "success"). Server messages are converted on load.
  var icons = { success: "i-check-circle", error: "i-alert", warning: "i-alert", info: "i-bell" };
  function toast(message, level) {
    level = level || "info";
    var host = document.getElementById("toasts");
    if (!host) return;
    var t = document.createElement("div");
    t.className = "toast toast-" + level;
    t.setAttribute("role", level === "error" ? "alert" : "status");
    t.innerHTML = '<svg class="icon" aria-hidden="true"><use href="#' + (icons[level] || icons.info) + '"/></svg><span></span><button type="button" aria-label="Dismiss"><svg class="icon" aria-hidden="true"><use href="#i-x"/></svg></button>';
    t.querySelector("span").textContent = message;
    function close() { t.classList.add("is-leaving"); setTimeout(function () { t.remove(); }, 300); }
    t.querySelector("button").addEventListener("click", close);
    host.appendChild(t);
    setTimeout(close, 6000);
  }
  window.VC.toast = toast;

  document.addEventListener("DOMContentLoaded", function () {
    whenVisible([].slice.call(document.querySelectorAll("[data-count]")), countUp);
    whenVisible([].slice.call(document.querySelectorAll(".capacity[data-capacity]")), fillBar);

    [].slice.call(document.querySelectorAll("[data-toast]")).forEach(function (n) {
      toast(n.getAttribute("data-toast"), n.getAttribute("data-level"));
      n.remove();
    });

    var toggle = document.querySelector(".nav-toggle"), links = document.getElementById("nav-links");
    if (toggle && links) {
      toggle.addEventListener("click", function () {
        var open = links.classList.toggle("open");
        toggle.setAttribute("aria-expanded", open ? "true" : "false");
      });
    }
  });
})();

// Discovery filter: apply the choice as soon as the city or the All Events switch changes (the button still works without JS).
(function () {
  var form = document.getElementById("discovery-form");
  if (!form) return;
  ["city-select", "all-toggle"].forEach(function (id) {
    var el = document.getElementById(id);
    if (el) el.addEventListener("change", function () { form.submit(); });
  });
})();

// Live updates over one WebSocket (/ws/live/). The server authorizes each subscription and sends a snapshot on every
// (re)connect, so after a drop the page catches up from the database. Messages carry an id; repeats are ignored.
(function () {
  var topicEls = [].slice.call(document.querySelectorAll("[data-live-topic]"));
  var status = document.getElementById("live-status");
  if (!status || !("WebSocket" in window)) return;
  var topics = topicEls.map(function (el) { var p = el.getAttribute("data-live-topic").split(":"); return { topic: p[0], id: parseInt(p[1], 10) }; });
  var seen = [], socket, delay = 1000, banner = document.getElementById("live-banner");

  function setStatus(on) {
    status.classList.toggle("is-offline", !on);
    status.textContent = on ? "Live" : "Reconnecting";
  }
  function showBanner() { if (banner) banner.hidden = false; }

  function applySeats(s) {
    var row = document.querySelector('[data-shift-id="' + s.shift_id + '"]');
    if (!row) return;
    var prevReg = null, prevCap = null;
    [].slice.call(row.querySelectorAll('[data-live="registered"]')).forEach(function (n) { if (prevReg === null) prevReg = parseInt(n.textContent, 10); n.textContent = s.registered; });
    [].slice.call(row.querySelectorAll('[data-live="capacity"]')).forEach(function (n) { if (prevCap === null) prevCap = parseInt(n.textContent, 10); n.textContent = s.capacity; });
    var prevStatus = row.getAttribute("data-status");
    var wasFull = prevReg !== null && prevCap !== null && prevReg >= prevCap, isFull = s.registered >= s.capacity;
    var stale = (prevStatus && prevStatus !== s.status) || wasFull !== isFull;      // the Register button or its state may now be wrong
    row.setAttribute("data-status", s.status);
    var bar = row.querySelector(".capacity");
    if (bar) { bar.setAttribute("data-filled", s.registered); bar.setAttribute("data-capacity", s.capacity); window.VC.fillBar(bar); }
    if (stale) showBanner();
    row.classList.add("flash"); setTimeout(function () { row.classList.remove("flash"); }, 1200);
  }

  function handle(m) {
    if (m.id) { if (seen.indexOf(m.id) !== -1) return; seen.push(m.id); if (seen.length > 200) seen.shift(); }
    switch (m.type) {
      case "snapshot":
        if (m.topic === "user") setBell(m.unread);
        (m.shifts || []).forEach(applySeats);
        break;
      case "seats": applySeats(m); break;
      case "registration":
        window.VC.toast(m.volunteer + " " + (m.action === "registered" ? "registered" : m.action), "info"); showBanner(); break;
      case "attendance": window.VC.toast(m.volunteer + " marked " + m.status.toLowerCase(), "info"); showBanner(); break;
      case "announcement": window.VC.toast("Announcement sent: " + m.title, "info"); break;
      case "event_status": window.VC.toast("Event is now " + m.status.toLowerCase(), "info"); showBanner(); break;
      case "notification": setBell(m.unread); window.VC.toast(m.title, "info"); break;
    }
  }
  function setBell(n) {
    var bell = document.querySelector(".nav-bell"); if (!bell) return;
    var badge = bell.querySelector(".bell-count");
    if (!n) { if (badge) badge.remove(); return; }
    if (!badge) { badge = document.createElement("span"); badge.className = "bell-count"; bell.appendChild(badge); }
    badge.textContent = n;
  }

  function connect() {
    var proto = location.protocol === "https:" ? "wss://" : "ws://";
    socket = new WebSocket(proto + location.host + "/ws/live/");
    socket.onopen = function () {
      delay = 1000; setStatus(true);
      topics.forEach(function (t) { socket.send(JSON.stringify({ type: "subscribe", topic: t.topic, id: t.id })); });
    };
    socket.onmessage = function (e) { try { handle(JSON.parse(e.data)); } catch (err) { /* ignore malformed */ } };
    socket.onclose = function (e) {
      setStatus(false);
      if (e.code === 4401) { status.textContent = "Signed out"; return; }      // refused: do not retry
      setTimeout(connect, delay); delay = Math.min(delay * 2, 30000);
    };
  }
  connect();
})();
