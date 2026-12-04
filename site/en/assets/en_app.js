(function () {
  "use strict";

  var DATA = window.__SLOPWOW_EN__ || { episodes: [], rootPrefix: "", currentEpisodeId: "" };
  var READ_KEY = "slopwow_en_read_v1";

  function loadReadSet() {
    try {
      var raw = window.localStorage.getItem(READ_KEY);
      var parsed = raw ? JSON.parse(raw) : [];
      return Array.isArray(parsed) ? parsed : [];
    } catch (e) {
      return [];
    }
  }

  function markEpisodeRead(epId) {
    if (!epId) return;
    try {
      var list = loadReadSet();
      if (list.indexOf(epId) === -1) {
        list.push(epId);
        if (list.length > 300) list = list.slice(list.length - 300);
        window.localStorage.setItem(READ_KEY, JSON.stringify(list));
      }
    } catch (e) {}
  }

  function applyReadMarks(rootEl) {
    var readSet = loadReadSet();
    if (!readSet.length) return;
    (rootEl || document).querySelectorAll(".ep-card[data-id], .recommend-card[data-id]").forEach(function (card) {
      var id = card.getAttribute("data-id");
      var mark = card.querySelector(".ep-read-mark");
      if (mark && id && readSet.indexOf(id) !== -1) {
        mark.hidden = false;
      }
    });
  }

  function showToast(msg) {
    var el = document.getElementById("toast");
    if (!el) return;
    el.textContent = msg;
    el.hidden = false;
    clearTimeout(el._timer);
    el._timer = setTimeout(function () {
      el.hidden = true;
    }, 2400);
  }

  function copyText(text) {
    if (navigator.clipboard && navigator.clipboard.writeText) {
      return navigator.clipboard.writeText(text);
    }
    return new Promise(function (resolve) {
      var ta = document.createElement("textarea");
      ta.value = text;
      ta.style.position = "fixed";
      ta.style.opacity = "0";
      document.body.appendChild(ta);
      ta.select();
      try { document.execCommand("copy"); } catch (e) {}
      document.body.removeChild(ta);
      resolve();
    });
  }

  function epHref(rootPrefix, epId) {
    return (rootPrefix || "") + "episodes/" + encodeURIComponent(epId) + ".html";
  }

  function initRandomButtons() {
    var episodes = DATA.episodes || [];
    if (!episodes.length) return;
    var rootPrefix = DATA.rootPrefix || "";
    var currentId = DATA.currentEpisodeId || "";
    document.querySelectorAll(".js-random-ep").forEach(function (btn) {
      btn.addEventListener("click", function () {
        var pool = episodes.filter(function (e) { return e.episode_id !== currentId; });
        if (!pool.length) pool = episodes;
        var pick = pool[Math.floor(Math.random() * pool.length)];
        if (pick) window.location.href = epHref(rootPrefix, pick.episode_id);
      });
    });
  }

  function initHomePage() {
    var grid = document.getElementById("episodeGrid");
    var searchInput = document.getElementById("searchInput");
    var castBar = document.getElementById("castFilterBar");
    var sortSelect = document.getElementById("sortSelect");
    var resultMeta = document.getElementById("resultCountMeta");
    var emptyState = document.getElementById("emptyState");
    var resetBtn = document.getElementById("resetFiltersBtn");
    if (!grid) return;

    var cards = Array.prototype.slice.call(grid.querySelectorAll(".ep-card"));
    var activeCast = "";
    var params = new URLSearchParams(window.location.search);
    if (params.get("cast")) activeCast = params.get("cast");

    function updateFilterChips() {
      if (!castBar) return;
      castBar.querySelectorAll(".filter-chip").forEach(function (btn) {
        var val = btn.getAttribute("data-cast") || "";
        var match = val === activeCast;
        btn.classList.toggle("is-active", match);
        btn.setAttribute("aria-pressed", match ? "true" : "false");
      });
    }

    function applyFilters() {
      var q = (searchInput ? searchInput.value : "").trim().toLowerCase();
      var sortMode = sortSelect ? sortSelect.value : "newest";
      var sorted = cards.slice().sort(function (a, b) {
        var na = parseInt(a.getAttribute("data-num") || "0", 10);
        var nb = parseInt(b.getAttribute("data-num") || "0", 10);
        return sortMode === "oldest" ? na - nb : nb - na;
      });
      var visible = 0;
      sorted.forEach(function (card) {
        var title = card.getAttribute("data-title") || "";
        var sub = card.getAttribute("data-sub") || "";
        var castList = (card.getAttribute("data-cast") || "").split("|");
        var okSearch = !q || title.indexOf(q) !== -1 || sub.indexOf(q) !== -1 || castList.join(" ").toLowerCase().indexOf(q) !== -1;
        var okCast = !activeCast || castList.indexOf(activeCast) !== -1;
        var show = okSearch && okCast;
        card.hidden = !show;
        if (show) visible += 1;
        grid.appendChild(card);
      });
      if (resultMeta) {
        resultMeta.textContent = "Showing " + visible + " of " + cards.length + " original strips";
      }
      if (emptyState) emptyState.hidden = visible > 0;
    }

    if (castBar) {
      castBar.addEventListener("click", function (ev) {
        var btn = ev.target.closest(".filter-chip");
        if (!btn) return;
        activeCast = btn.getAttribute("data-cast") || "";
        updateFilterChips();
        applyFilters();
      });
    }
    if (searchInput) searchInput.addEventListener("input", applyFilters);
    if (sortSelect) sortSelect.addEventListener("change", applyFilters);
    if (resetBtn) {
      resetBtn.addEventListener("click", function () {
        activeCast = "";
        if (searchInput) searchInput.value = "";
        if (sortSelect) sortSelect.value = "newest";
        updateFilterChips();
        applyFilters();
      });
    }

    updateFilterChips();
    applyFilters();
    applyReadMarks(grid);
  }

  function initEpisodePage() {
    var episodes = DATA.episodes || [];
    var rootPrefix = DATA.rootPrefix || "";
    var currentId = DATA.currentEpisodeId || "";
    var currentIdx = -1;
    for (var i = 0; i < episodes.length; i += 1) {
      if (episodes[i].episode_id === currentId) {
        currentIdx = i;
        break;
      }
    }
    if (currentIdx === -1 && episodes.length) currentIdx = episodes.length - 1;
    var ep = episodes[currentIdx];
    if (!ep) return;
    markEpisodeRead(ep.episode_id);

    var prevEp = currentIdx > 0 ? episodes[currentIdx - 1] : null;
    var nextEp = currentIdx < episodes.length - 1 ? episodes[currentIdx + 1] : null;

    var fullView = document.getElementById("readerFullView");
    var pagesView = document.getElementById("readerPagesView");
    document.querySelectorAll(".mode-btn[data-mode]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        var mode = btn.getAttribute("data-mode");
        document.querySelectorAll(".mode-btn[data-mode]").forEach(function (b) {
          var active = b === btn;
          b.classList.toggle("is-active", active);
          b.setAttribute("aria-pressed", active ? "true" : "false");
        });
        if (fullView) fullView.hidden = mode !== "full";
        if (pagesView) pagesView.hidden = mode !== "pages";
      });
    });

    document.querySelectorAll(".js-share-url").forEach(function (btn) {
      btn.addEventListener("click", function () {
        var url = btn.getAttribute("data-share-url") || window.location.href;
        var orig = btn.textContent;
        copyText(url).then(function () {
          showToast("Link copied! " + url);
          btn.textContent = "✓ Copied";
          clearTimeout(btn._t);
          btn._t = setTimeout(function () { btn.textContent = orig; }, 1800);
        });
      });
    });

    var jumpSelect = document.getElementById("epJumpSelect");
    if (jumpSelect) {
      jumpSelect.value = ep.episode_id;
      jumpSelect.addEventListener("change", function () {
        if (jumpSelect.value && jumpSelect.value !== ep.episode_id) {
          window.location.href = epHref(rootPrefix, jumpSelect.value);
        }
      });
    }

    var progressBar = document.getElementById("readProgressBar");
    if (progressBar) {
      var updateBar = function () {
        var maxScroll = Math.max(1, document.documentElement.scrollHeight - window.innerHeight);
        var pct = Math.min(100, Math.max(0, (window.scrollY / maxScroll) * 100));
        progressBar.style.width = pct.toFixed(1) + "%";
      };
      window.addEventListener("scroll", updateBar, { passive: true });
      updateBar();
    }

    document.addEventListener("keydown", function (ev) {
      if (ev.target && /INPUT|TEXTAREA|SELECT/.test(ev.target.tagName)) return;
      if (ev.key === "ArrowLeft" && prevEp) {
        window.location.href = epHref(rootPrefix, prevEp.episode_id);
      } else if (ev.key === "ArrowRight" && nextEp) {
        window.location.href = epHref(rootPrefix, nextEp.episode_id);
      }
    });

    applyReadMarks(document);
  }

  function initCastPage() {
    var factionFilter = document.getElementById("castFactionFilter");
    var castGrid = document.getElementById("castGrid");
    var castCountMeta = document.getElementById("castCountMeta");
    if (factionFilter && castGrid) {
      var cards = Array.prototype.slice.call(castGrid.querySelectorAll(".cast-card"));
      var defaultMeta = castCountMeta ? castCountMeta.textContent : "";
      factionFilter.addEventListener("click", function (ev) {
        var btn = ev.target.closest(".filter-chip");
        if (!btn) return;
        var faction = btn.getAttribute("data-faction") || "";
        factionFilter.querySelectorAll(".filter-chip").forEach(function (b) {
          var active = b === btn;
          b.classList.toggle("is-active", active);
          b.setAttribute("aria-pressed", active ? "true" : "false");
        });
        var visible = 0;
        cards.forEach(function (c) {
          var show = !faction || c.getAttribute("data-faction") === faction;
          c.hidden = !show;
          if (show) visible += 1;
        });
        if (castCountMeta) {
          castCountMeta.textContent = faction
            ? "Showing " + visible + " characters in this faction (" + cards.length + " total)"
            : defaultMeta;
        }
      });
    }

    var lightbox = document.getElementById("lightbox");
    var lightboxImg = document.getElementById("lightboxImg");
    var lightboxCaption = document.getElementById("lightboxCaption");
    var lightboxClose = document.getElementById("lightboxClose");
    if (lightbox && lightboxImg) {
      var closeLb = function () {
        lightbox.hidden = true;
        lightboxImg.removeAttribute("src");
        document.body.style.overflow = "";
      };
      document.querySelectorAll("[data-lightbox-src]").forEach(function (el) {
        el.addEventListener("click", function () {
          var src = el.getAttribute("data-lightbox-src");
          var img = el.querySelector("img");
          if (!src) return;
          lightboxImg.src = src;
          lightboxImg.alt = img ? img.alt : "Character turnaround";
          if (lightboxCaption) lightboxCaption.textContent = img ? img.alt : "";
          lightbox.hidden = false;
          document.body.style.overflow = "hidden";
        });
      });
      if (lightboxClose) lightboxClose.addEventListener("click", closeLb);
      lightbox.addEventListener("click", function (ev) {
        if (ev.target === lightbox) closeLb();
      });
      document.addEventListener("keydown", function (ev) {
        if (ev.key === "Escape" && !lightbox.hidden) closeLb();
      });
    }
  }

  function initBackToTop() {
    var btn = document.getElementById("backToTopBtn");
    if (!btn) return;
    var toggle = function () { btn.hidden = window.scrollY < 420; };
    window.addEventListener("scroll", toggle, { passive: true });
    btn.addEventListener("click", function () {
      window.scrollTo({ top: 0, behavior: "smooth" });
    });
    toggle();
  }

  document.addEventListener("DOMContentLoaded", function () {
    var page = document.body.getAttribute("data-page");
    if (page === "home") initHomePage();
    if (page === "episode") initEpisodePage();
    if (page === "cast") initCastPage();
    initRandomButtons();
    initBackToTop();
  });
})();
