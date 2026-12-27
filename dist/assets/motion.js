/* ==========================================================================
   TripGrid — motion.js  (progressive enhancement, ~5 KB, no dependencies)
   Loaded with `defer` from every page. With JavaScript off (or with
   prefers-reduced-motion: reduce) nothing here runs and the page is fully
   readable: no element is ever hidden by CSS.

   1. Scroll reveal  — Web Animations API fade/rise when a block enters the
                       viewport (IntersectionObserver, one-shot, staggered).
   2. Number tween   — ola-style smooth interpolation for [data-tween] text
                       (price radar, D-day badges, weekend prices, matrix).
   3. Header state   — adds .is-scrolled to .site-header after scrolling.
   ========================================================================== */
(function () {
  "use strict";

  var doc = document;
  var root = doc.documentElement;
  root.classList.add("js-motion");

  var reduce = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  var hasIO = typeof window.IntersectionObserver === "function";
  var hasWAAPI = typeof Element.prototype.animate === "function";

  /* ---------------------------------------------------------------- header */
  var header = doc.querySelector(".site-header");
  if (header) {
    var ticking = false;
    var updateHeader = function () {
      ticking = false;
      header.classList.toggle("is-scrolled", (window.scrollY || window.pageYOffset || 0) > 6);
    };
    window.addEventListener(
      "scroll",
      function () {
        if (ticking) return;
        ticking = true;
        (window.requestAnimationFrame || setTimeout)(updateHeader);
      },
      { passive: true }
    );
    updateHeader();
  }

  if (reduce) return;

  /* ---------------------------------------------------------- 2. number tween
     Ola-style interpolation: time-based, eased, cancellable. Each [data-tween]
     element keeps its exact final text; only digit tokens are interpolated. */

  var tokenRe = /\d[\d,]*/g;

  function easeOutCubic(t) {
    return 1 - Math.pow(1 - t, 3);
  }

  function interpolate(from, to, duration, easing, onUpdate, onDone) {
    var start = null;
    var raf = window.requestAnimationFrame || function (cb) { return setTimeout(function () { cb(Date.now()); }, 16); };
    var stopped = false;
    function step(now) {
      if (stopped) return;
      if (start === null) start = now;
      var p = duration <= 0 ? 1 : Math.min(1, (now - start) / duration);
      onUpdate(from + (to - from) * easing(p), p);
      if (p < 1) raf(step);
      else if (onDone) onDone();
    }
    raf(step);
    return function stop() { stopped = true; };
  }

  function parseTokens(text) {
    var out = [];
    var m;
    tokenRe.lastIndex = 0;
    while ((m = tokenRe.exec(text))) {
      out.push({
        start: m.index,
        end: m.index + m[0].length,
        value: Number(m[0].replace(/,/g, "")),
        comma: m[0].indexOf(",") !== -1,
      });
    }
    return out;
  }

  function formatToken(value, comma) {
    var n = Math.round(value);
    return comma ? n.toLocaleString("en-US") : String(n);
  }

  function renderText(template, tokens, values) {
    var out = "";
    var last = 0;
    for (var i = 0; i < tokens.length; i++) {
      out += template.slice(last, tokens[i].start) + formatToken(values[i], tokens[i].comma);
      last = tokens[i].end;
    }
    return out + template.slice(last);
  }

  function setupTween(el) {
    var finalHtml = el.innerHTML;
    var finalText = el.textContent;
    var tokens = parseTokens(finalText);
    if (!tokens.length) return null;

    // If the string carries a price-sized number (>= 1,000), only those large
    // tokens count — small numbers such as dates (12/25) or (30%) stay put.
    var maxValue = 0;
    for (var i = 0; i < tokens.length; i++) if (tokens[i].value > maxValue) maxValue = tokens[i].value;
    var animate = [];
    for (var j = 0; j < tokens.length; j++) {
      if (maxValue < 1000 || tokens[j].value >= 1000) animate.push(j);
    }
    if (!animate.length) return null;

    var running = false;
    return function run() {
      if (running) return;
      running = true;
      var values = tokens.map(function (t) { return t.value; });
      var duration = maxValue >= 1000 ? 820 : 560;
      // One interpolate call per animated token, all ticking on the same frames.
      var remaining = animate.length;
      animate.forEach(function (k) {
        interpolate(
          0,
          tokens[k].value,
          duration,
          easeOutCubic,
          function (v) {
            values[k] = v;
            el.textContent = renderText(finalText, tokens, values);
          },
          function () {
            remaining -= 1;
            if (remaining === 0) el.innerHTML = finalHtml;
          }
        );
      });
    };
  }

  function tweenAllInView() {
    var nodes = doc.querySelectorAll("[data-tween]");
    if (!nodes.length) return;
    var queue = [];
    for (var i = 0; i < nodes.length; i++) {
      var run = setupTween(nodes[i]);
      if (run) queue.push({ el: nodes[i], run: run, done: false });
    }
    if (!queue.length) return;

    var trigger = function (item, delay) {
      if (item.done) return;
      item.done = true;
      if (delay) setTimeout(item.run, delay);
      else item.run();
    };

    if (!hasIO) {
      queue.forEach(function (item) { trigger(item, 0); });
      return;
    }

    var io = new IntersectionObserver(
      function (entries) {
        entries.forEach(function (en) {
          if (!en.isIntersecting) return;
          io.unobserve(en.target);
          for (var k = 0; k < queue.length; k++) {
            if (queue[k].el === en.target) { trigger(queue[k], 0); break; }
          }
        });
      },
      { threshold: 0.35, rootMargin: "0px 0px -6% 0px" }
    );

    queue.forEach(function (item) {
      var rect = item.el.getBoundingClientRect();
      var inViewNow = rect.top < window.innerHeight * 0.96 && rect.bottom > 0;
      if (inViewNow) trigger(item, 220);
      else io.observe(item.el);
    });
  }

  /* ------------------------------------------------------------ 1. scroll reveal
     Only blocks, never text-only parents: nothing is hidden up front. */

  var REVEAL = [
    ".home-hero-in > div:first-child",
    ".home-panel",
    ".home-section .section-head",
    ".matrix-wrap",
    ".stay-card",
    ".radar-card",
    ".dday-item",
    ".weekend-card",
    ".hub-card",
    ".method-item",
    ".home-area-col",
    ".xbox-item",
    ".hero",
    ".article > h2",
    ".article .card",
    ".article .area-tile",
    ".article .affbox",
    ".article .callout",
    ".article .table-wrap",
    ".article .factgrid > .fact",
    ".article .steps > li",
    ".article .sources",
    ".article .pending",
    ".faq details",
  ].join(",");

  function revealAll() {
    if (!hasWAAPI) return;
    var nodes = Array.prototype.slice.call(doc.querySelectorAll(REVEAL));
    if (!nodes.length) return;
    nodes.forEach(function (el) { el.__tgReveal = true; });

    // stagger among siblings that are also reveal targets (cap at 5 steps)
    nodes.forEach(function (el) {
      var parent = el.parentNode;
      var idx = 0;
      if (parent && parent.children) {
        for (var i = 0; i < parent.children.length; i++) {
          var sib = parent.children[i];
          if (sib === el) break;
          if (sib.__tgReveal) idx++;
        }
      }
      el.__tgDelay = Math.min(idx, 5) * 55;
    });

    function play(el) {
      if (el.__tgPlayed) return;
      el.__tgPlayed = true;
      el.animate(
        [
          { opacity: 0, transform: "translate3d(0, 16px, 0)" },
          { opacity: 1, transform: "translate3d(0, 0, 0)" },
        ],
        {
          duration: 620,
          delay: el.__tgDelay || 0,
          easing: "cubic-bezier(.2,.7,.2,1)",
          fill: "backwards",
        }
      );
    }

    if (!hasIO) { nodes.forEach(play); return; }

    var io = new IntersectionObserver(
      function (entries) {
        entries.forEach(function (en) {
          if (!en.isIntersecting) return;
          io.unobserve(en.target);
          play(en.target);
        });
      },
      { threshold: 0.08, rootMargin: "0px 0px -5% 0px" }
    );

    nodes.forEach(function (el) {
      var rect = el.getBoundingClientRect();
      if (rect.top < window.innerHeight * 0.94 && rect.bottom > 0) play(el);
      else io.observe(el);
    });
  }

  function start() {
    tweenAllInView();
    revealAll();
  }

  if (doc.readyState === "loading") doc.addEventListener("DOMContentLoaded", start, { once: true });
  else start();
})();
