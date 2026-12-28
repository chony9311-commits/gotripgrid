/* ==========================================================================
   TripGrid — tools.js (optional, deferred, no dependencies)
   Progressive enhancement for the v3 travel tools:
     1. Destination filter chips  (home, /ko/tools/)      [data-filter-scope="dest"]
     2. 16-country atlas search + question filters        [data-filter-scope="atlas"]
     3. Calculators: power bank Wh, liquids 100ml,
        passport expiry, trip budget + copy result        [data-calc]
     4. Packing checklist with localStorage persistence,
        "hide completed" toggle and progress bar          [data-packing]
   With JavaScript off the pages stay fully readable: all tables, cards,
   guide text and formulas are already in the HTML.
   ========================================================================== */
(function () {
  "use strict";

  var doc = document;

  function $(sel, root) { return (root || doc).querySelector(sel); }
  function $$(sel, root) { return Array.prototype.slice.call((root || doc).querySelectorAll(sel)); }
  function num(v) { var n = parseFloat(String(v == null ? "" : v).replace(/,/g, "")); return isFinite(n) ? n : NaN; }
  function fmt(n, digits) {
    var d = digits == null ? 0 : digits;
    return Number(n).toLocaleString("ko-KR", { minimumFractionDigits: d, maximumFractionDigits: d });
  }

  /* ------------------------------------------------------------------
     1 + 2. Filter widgets (destinations & atlas)
     ------------------------------------------------------------------ */

  function matchOne(el, key, val, q) {
    var ds = el.dataset;
    if (key === "region") return ds.region === val;
    if (key === "flight") {
      var f = parseFloat(ds.flight);
      if (val === "4h") return f <= 4;
      if (val === "8h") return f <= 8;
      if (val === "far") return f > 8;
      return true;
    }
    if (key === "visa") return val === "free" ? ds.visaFree === "1" : true;
    if (key === "preauth") return val === "yes" ? ds.preauth === "1" : (val === "no" ? ds.preauth === "0" : true);
    if (key === "krfit") return ds.krfit === val;
    if (key === "water") return val === "yes" ? ds.water === "1" : (val === "no" ? ds.water === "0" : true);
    if (key === "budget") return ds.budget === val;
    if (key === "season") {
      if (val === "전체") return true;
      return (ds.seasons || "").split(",").indexOf(val) !== -1;
    }
    if (key === "q") {
      if (!q) return true;
      var tokens = q.toLowerCase().split(/\s+/).filter(Boolean);
      var hay = (ds.keywords || "") + " " + (ds.nameKo || "");
      return tokens.every(function (t) { return hay.indexOf(t) !== -1; });
    }
    return true;
  }

  function initFilterScope(root) {
    var scope = root.getAttribute("data-filter-scope");
    var widget = $('[data-filter-widget="' + scope + '"]', root);
    if (!widget) return;
    var chips = $$(".chip", widget);
    var state = {};
    var countEl = $("[data-filter-count]", widget);
    var emptyEl = $("[data-filter-empty]", root);
    var resetBtn = $("[data-filter-reset]", widget);
    var searchInput = $("[data-atlas-search]", root);
    var items, counters;

    if (scope === "atlas") {
      items = $$("[data-atlas-row], [data-atlas-card]", root);
      counters = $$("[data-atlas-card]", root);
    } else {
      items = $$("[data-dest-card]", root);
      counters = items;
    }

    function render() {
      var visible = 0;
      var countMap = {};
      for (var i = 0; i < items.length; i++) {
        var el = items[i];
        var ok = true;
        for (var key in state) {
          if (!matchOne(el, key, state[key], key === "q" ? state[key] : "")) { ok = false; break; }
        }
        el.hidden = !ok;
        if (scope === "atlas" && el.hasAttribute("data-atlas-card") && ok) visible++;
        if (scope !== "atlas" && ok) visible++;
      }
      if (scope === "atlas") visible = counterEl(counters);
      if (countEl) countEl.textContent = String(visible);
      if (emptyEl) emptyEl.hidden = visible !== 0;
    }

    function counterEl(list) {
      if (!list) return 0;
      var c = 0;
      for (var i = 0; i < list.length; i++) if (!list[i].hidden) c++;
      return c;
    }

    chips.forEach(function (chip) {
      chip.addEventListener("click", function () {
        var key = chip.getAttribute("data-filter-key");
        var val = chip.getAttribute("data-filter-val");
        state[key] = val;
        $$('.chip[data-filter-key="' + key + '"]', widget).forEach(function (c) {
          var on = c === chip;
          c.classList.toggle("is-active", on);
          c.setAttribute("aria-pressed", on ? "true" : "false");
        });
        render();
      });
    });

    if (searchInput) {
      searchInput.addEventListener("input", function () {
        state.q = searchInput.value.trim();
        render();
      });
    }

    if (resetBtn) {
      resetBtn.addEventListener("click", function () {
        state = {};
        if (searchInput) searchInput.value = "";
        chips.forEach(function (c) {
          var on = c.getAttribute("data-filter-val") === "전체";
          c.classList.toggle("is-active", on);
          c.setAttribute("aria-pressed", on ? "true" : "false");
        });
        render();
      });
    }
    render();
  }

  $$("[data-filter-scope]").forEach(initFilterScope);

  /* ------------------------------------------------------------------
     3. Calculators
     ------------------------------------------------------------------ */

  function setOut(card, tone, verdict, detail, action) {
    var out = $("[data-out]", card);
    if (!out) return;
    out.classList.remove("is-ok", "is-warn", "is-no");
    if (tone) out.classList.add("is-" + tone);
    var v = $(".calc-verdict", out);
    var d = $(".calc-detail", out);
    var a = $(".calc-action", out);
    if (v) { v.textContent = verdict; v.className = "calc-verdict" + (tone ? "" : " calc-verdict--idle"); }
    if (d) d.textContent = detail;
    if (a) a.textContent = action;
    out.dataset.state = tone || "idle";
  }

  function initCalc(card) {
    var id = card.getAttribute("data-calc");
    var copyBtn = $(".calc-copy", card);

    if (id === "calc-power") {
      var mah = $('[data-in="mah"]', card);
      var voltSel = $('[data-in="volt"]', card);
      var voltCustom = $('[data-in="volt-custom"]', card);
      var customWrap = $('[data-custom="volt"]', card);
      var runPower = function () {
        var isCustom = voltSel && voltSel.value === "custom";
        if (customWrap) customWrap.hidden = !isCustom;
        var m = mah ? num(mah.value) : NaN;
        var v = isCustom ? (voltCustom ? num(voltCustom.value) : NaN) : num(voltSel ? voltSel.value : "");
        if (!(m > 0) || !(v > 0)) {
          setOut(card, "", "값을 입력하면 바로 판정해요", "Wh = mAh × V ÷ 1,000 · 위탁수하물에는 넣을 수 없어요",
            "100Wh 이하: 기내 반입 가능 · 100~160Wh: 항공사 승인 필요(최대 2개) · 160Wh 초과: 반입 금지");
          return;
        }
        var wh = (m * v) / 1000;
        var detail = "Wh = " + fmt(m) + " mAh × " + (Math.round(v * 100) / 100) + " V ÷ 1,000 = " + wh.toFixed(1) + "Wh";
        if (wh <= 100) {
          setOut(card, "ok", "기내 반입 가능 — 100Wh 이하", detail,
            "해야 할 일: 기내 가방에 넣고(위탁 불가) 단자에 절연 테이프를 붙여 좌석 앞 포켓이나 몸에 지참하세요.");
        } else if (wh <= 160) {
          setOut(card, "warn", "항공사 승인 필요 — 100~160Wh", detail,
            "해야 할 일: 탑승 전 항공사에 사전 승인을 받고, 최대 2개까지 기내 반입하세요. 위탁은 불가합니다.");
        } else {
          setOut(card, "no", "기내 반입 불가 — 160Wh 초과", detail,
            "해야 할 일: 160Wh를 넘으면 반입 금지예요. 100Wh 이하 보조배터리로 바꾸세요.");
        }
      };
      [mah, voltSel, voltCustom].forEach(function (el) { if (el) { el.addEventListener("input", runPower); el.addEventListener("change", runPower); } });
      runPower();
    }

    if (id === "calc-liquid") {
      var mlIn = $('[data-in="ml"]', card);
      var cntIn = $('[data-in="count"]', card);
      var runLiquid = function () {
        var ml = num(mlIn ? mlIn.value : "");
        var c = cntIn ? Math.floor(num(cntIn.value)) : 1;
        if (!(c >= 1)) c = 1;
        if (!(ml > 0)) {
          setOut(card, "", "용기 용량을 입력하면 바로 판정해요",
            "기내 반입 액체는 용기당 100ml 이하, 1인당 투명 1L 지퍼백 1개예요",
            "용기 자체 용량 기준 — 반만 채워도 150ml 용기는 반입 불가");
          return;
        }
        var total = ml * c;
        var detail = "용기당 " + fmt(ml) + "ml × " + c + "개 = 총 " + fmt(total) + "ml (지퍼백 한도 1,000ml)";
        if (ml <= 100 && total <= 1000) {
          setOut(card, "ok", "기내 반입 가능 — 100ml 이하 · 1L 이내", detail,
            "해야 할 일: 투명 1L 지퍼백 1개에 담아 보안검색대에서 꺼내 보여 주세요. 위탁수하물에는 용량 제한이 없어요.");
        } else if (ml <= 100 && total > 1000) {
          setOut(card, "warn", "1L 지퍼백 초과 — 일부는 위탁하세요", detail,
            "해야 할 일: 1인 1개 1L 지퍼백을 넘었어요. 초과분은 위탁수하물로 보내거나 덜어 가세요.");
        } else {
          setOut(card, "no", "기내 반입 불가 — 100ml 초과 용기", detail,
            "해야 할 일: 100ml 이하 용기로 덜어 담거나 위탁수하물에 넣으세요. 용기 자체 용량 기준이에요.");
        }
      };
      [mlIn, cntIn].forEach(function (el) { if (el) { el.addEventListener("input", runLiquid); el.addEventListener("change", runLiquid); } });
      runLiquid();
    }

    if (id === "calc-passport") {
      var depIn = $('[data-in="depart"]', card);
      var expIn = $('[data-in="expiry"]', card);
      var runPass = function () {
        var d1 = depIn && depIn.value ? new Date(depIn.value + "T00:00:00") : null;
        var d2 = expIn && expIn.value ? new Date(expIn.value + "T00:00:00") : null;
        if (!d1 || !d2 || isNaN(d1) || isNaN(d2)) {
          setOut(card, "", "출국일과 만료일을 입력하면 바로 판정해요",
            "출국일 기준 잔여 일수로 계산 — 항공사·목적지 규정을 꼭 확인하세요",
            "대부분 6개월 이상을 권장하고, 솅겐 등 일부 국가는 3개월 기준이에요");
          return;
        }
        var days = Math.floor((d2 - d1) / 86400000);
        var months = (days / 30.4375);
        var detail = "출국일 기준 잔여 " + fmt(days) + "일 (약 " + months.toFixed(1) + "개월)";
        if (days < 0) {
          setOut(card, "no", "여권이 이미 만료됐어요", detail,
            "해야 할 일: 출국 전 여권을 재발급하세요. 예약을 바꿔야 할 수 있어요.");
        } else if (days < 90) {
          setOut(card, "no", "3개월 미만 — 재발급 권장", detail,
            "해야 할 일: 출국 전 여권을 재발급 예약하세요. 긴급여권 요건도 확인하세요.");
        } else if (days < 183) {
          setOut(card, "warn", "3~6개월 — 국가별 기준 확인", detail,
            "해야 할 일: 솅겐 등 3개월 기준 국가만 가능해요. 6개월을 요구하는 국가는 재발급을 권장합니다.");
        } else {
          setOut(card, "ok", "6개월 이상 — 대부분 국가 OK", detail,
            "해야 할 일: 문제없어요. 항공사·목적지 권장 기준(일부 3개월)만 한 번 더 확인하세요.");
        }
      };
      [depIn, expIn].forEach(function (el) { if (el) { el.addEventListener("input", runPass); el.addEventListener("change", runPass); } });
      runPass();
    }

    if (id === "calc-budget") {
      var rateIn = $('[data-in="rate"]', card);
      var amtIn = $('[data-in="amount"]', card);
      var daysIn = $('[data-in="days"]', card);
      var pplIn = $('[data-in="people"]', card);
      var runBudget = function () {
        var rate = num(rateIn ? rateIn.value : "");
        var amt = num(amtIn ? amtIn.value : "");
        var days = Math.max(1, Math.floor(num(daysIn ? daysIn.value : 1)) || 1);
        var ppl = Math.max(1, Math.floor(num(pplIn ? pplIn.value : 1)) || 1);
        if (!(rate > 0) || !(amt >= 0) || (amtIn && amtIn.value === "")) {
          setOut(card, "", "환율을 직접 입력하면 바로 계산해요",
            "원화 = 외화 × 환율 · 1인 1일 = 원화 ÷ 인원 ÷ 일수",
            "환율은 사용자가 직접 입력한 값 기준이며 실시간 환율이 아닙니다");
          return;
        }
        var krw = amt * rate;
        var per = krw / (days * ppl);
        setOut(card, "ok", "₩" + fmt(krw) + " · 1인 1일 ₩" + fmt(per),
          fmt(amt, 2) + " 외화 × " + fmt(rate, 2) + "원 = ₩" + fmt(krw) + " · " + days + "일 · " + ppl + "명",
          "해야 할 일: 직접 입력한 환율 기준이에요. 실제 카드 환율·수수료와 다를 수 있으니 결제 전 카드사 환율을 확인하세요.");
      };
      [rateIn, amtIn, daysIn, pplIn].forEach(function (el) { if (el) { el.addEventListener("input", runBudget); el.addEventListener("change", runBudget); } });
      runBudget();
    }

    if (copyBtn) {
      copyBtn.addEventListener("click", function () {
        var out = $("[data-out]", card);
        var text = out ? out.innerText.replace(/\s+\n/g, "\n").trim() : "";
        var state = $("[data-copy-state]", card);
        var done = function (ok) {
          if (state) state.textContent = ok ? "복사했어요 ✓" : "복사가 안 됐어요 — 길게 눌러 직접 복사하세요";
          copyBtn.classList.add("is-copied");
          copyBtn.textContent = ok ? "복사됨 ✓" : "결과 복사";
          window.setTimeout(function () {
            copyBtn.classList.remove("is-copied");
            copyBtn.textContent = "결과 복사";
            if (state) state.textContent = "";
          }, 2200);
        };
        var fallback = function () {
          try {
            var ta = doc.createElement("textarea");
            ta.value = text;
            ta.setAttribute("readonly", "");
            ta.style.position = "fixed";
            ta.style.left = "-9999px";
            doc.body.appendChild(ta);
            ta.select();
            var ok = doc.execCommand("copy");
            doc.body.removeChild(ta);
            done(!!ok);
          } catch (e) { done(false); }
        };
        if (navigator.clipboard && navigator.clipboard.writeText) {
          navigator.clipboard.writeText(text).then(function () { done(true); }, fallback);
        } else {
          fallback();
        }
      });
    }
  }

  $$("[data-calc]").forEach(initCalc);

  /* ------------------------------------------------------------------
     4. Packing checklist (localStorage)
     ------------------------------------------------------------------ */

  (function initPacking() {
    var root = $("[data-packing]");
    if (!root) return;
    var KEY = "tripgrid_packing_v1";
    var state = {};
    try {
      var raw = window.localStorage.getItem(KEY);
      state = raw ? JSON.parse(raw) : {};
      if (!state || typeof state !== "object") state = {};
    } catch (e) { state = {}; }

    function save() {
      try { window.localStorage.setItem(KEY, JSON.stringify(state)); } catch (e) { /* storage blocked */ }
    }

    $$("[data-packing-theme]", root).forEach(function (section) {
      var theme = section.getAttribute("data-packing-theme");
      var inputs = $$("[data-pack-id]", section);
      var bar = $("[data-pack-bar]", section);
      var fill = $("[data-pack-fill]", section);
      var countEl = $("[data-pack-count]", section);
      var hideDone = $("[data-pack-hide-done]", section);
      var resetBtn = $("[data-pack-reset]", section);
      var items = $$("[data-pack-item]", section);

      if (!state[theme] || typeof state[theme] !== "object") state[theme] = {};

      function update() {
        var total = inputs.length;
        var done = 0;
        for (var i = 0; i < inputs.length; i++) if (inputs[i].checked) done++;
        var pct = total ? Math.round((done / total) * 100) : 0;
        if (bar) bar.setAttribute("aria-valuenow", String(pct));
        if (fill) fill.style.width = pct + "%";
        if (countEl) countEl.textContent = done + " / " + total + " 완료 · " + pct + "%";
        var onlyUndone = !!(hideDone && hideDone.checked);
        for (var j = 0; j < items.length; j++) {
          var cb = $("[data-pack-id]", items[j]);
          items[j].hidden = onlyUndone && !!(cb && cb.checked);
        }
      }

      inputs.forEach(function (cb) {
        var pid = cb.getAttribute("data-pack-id");
        var shortId = pid.indexOf(":") !== -1 ? pid.split(":").slice(1).join(":") : pid;
        cb.checked = !!state[theme][shortId];
        cb.addEventListener("change", function () {
          if (cb.checked) state[theme][shortId] = true; else delete state[theme][shortId];
          save();
          update();
        });
      });

      if (hideDone) hideDone.addEventListener("change", update);

      if (resetBtn) {
        resetBtn.addEventListener("click", function () {
          inputs.forEach(function (cb) { cb.checked = false; });
          state[theme] = {};
          save();
          if (hideDone) hideDone.checked = false;
          update();
        });
      }
      update();
    });
  })();
})();
