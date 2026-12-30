/* All Players on a phone: the 26 letter tables read as one list, 50 players at a time,
   with a name search, a letter menu and the column headers sorting all the players
   (each letter's header used to sort that letter only). Every row stays in the page;
   Back returns to the same list at the same place. Wider screens keep the letters. */
(function () {
  "use strict";
  var STEP = 50, phone = matchMedia("(max-width:680px)");
  var heads = [].slice.call(document.querySelectorAll(".dir-letter"));
  if (!heads.length) return;
  var groups = heads.map(function (h) {
    var wrap = h.nextElementSibling, body = wrap.querySelector("tbody");
    return { h: h, wrap: wrap, body: body, letter: h.textContent.trim(), rows: [].slice.call(body.rows) };
  });
  function plain(s) { return s.normalize("NFD").replace(/[\u0300-\u036f]/g, "").replace(/[.'\u2019]/g, "").toLowerCase(); }
  groups.forEach(function (g) {
    g.rows.forEach(function (r) { r.apName = plain(r.cells[0].textContent); r.apLetter = g.letter; });
  });
  var main = groups[0].body, table = main.parentNode, all = [];
  groups.forEach(function (g) { all = all.concat(g.rows); });

  var tools = document.createElement("div"), find = document.createElement("input"), pick = document.createElement("select");
  var none = document.createElement("p"), more = document.createElement("button");
  tools.className = "ap-tools";
  find.type = "text"; find.placeholder = "Find a player"; find.setAttribute("aria-label", "Find a player"); find.autocomplete = "off";
  pick.setAttribute("aria-label", "First letter");
  pick.add(new Option("All (" + all.length.toLocaleString("en-US") + ")", ""));
  groups.forEach(function (g) { pick.add(new Option(g.letter + " (" + g.rows.length + ")", g.letter)); });
  tools.append(find, pick);
  none.className = "ap-none"; none.textContent = "No player with that name."; none.setAttribute("aria-live", "polite");
  more.type = "button"; more.className = "ap-more";

  var shown = STEP;
  function draw() {
    if (!phone.matches) return;
    var q = plain(find.value.trim()), n = 0;
    [].forEach.call(main.rows, function (r) {
      var hit = (!pick.value || r.apLetter === pick.value) && (!q || r.apName.indexOf(q) > -1);
      if (hit) n++;
      r.hidden = !hit || n > shown;
    });
    none.hidden = n > 0;
    more.hidden = n <= shown;
    more.textContent = "Show " + Math.min(STEP, n - shown) + " more of " + n.toLocaleString("en-US");
  }
  function again() { shown = STEP; draw(); }
  function lay() {
    var on = phone.matches;
    if (on) {
      groups[0].wrap.before(tools);
      groups[0].wrap.after(none, more);
      all.forEach(function (r) { main.appendChild(r); });
    } else {
      tools.remove(); none.remove(); more.remove();
      groups.forEach(function (g) { g.rows.forEach(function (r) { r.hidden = false; g.body.appendChild(r); }); });
    }
    [].forEach.call(table.tHead.rows[0].cells, function (h) { h.classList.remove("sort-asc", "sort-desc"); });
    groups.forEach(function (g, i) { g.h.hidden = on; if (i) g.wrap.hidden = on; });
    again();
  }
  find.addEventListener("input", again);
  pick.addEventListener("change", again);
  more.addEventListener("click", function () {
    var next = [].filter.call(main.rows, function (r) { return !r.hidden; }).length;
    shown += STEP;
    draw();
    var r = [].filter.call(main.rows, function (x) { return !x.hidden; })[next];
    if (r) r.querySelector("a").focus({ preventScroll: true });
  });
  // the page's own script sorts first (it listens on the header itself)
  table.tHead.addEventListener("click", again);
  phone.addEventListener("change", lay);
  lay();

  function sorted() {
    var i = [].findIndex.call(table.tHead.rows[0].cells, function (h) { return /sort-(asc|desc)/.test(h.className); });
    return i < 0 ? null : [i, table.tHead.rows[0].cells[i].classList.contains("sort-desc") ? "sort-desc" : "sort-asc"];
  }
  addEventListener("pagehide", function () {
    if (!phone.matches) return;
    history.replaceState(Object.assign({}, history.state, { allPlayers: { q: find.value, l: pick.value, n: shown, s: sorted(), y: scrollY } }), "");
  });
  var was = history.state && history.state.allPlayers;
  if (was && phone.matches) {
    if (was.s) {
      var th = table.tHead.rows[0].cells[was.s[0]];
      th.click();
      if (!th.classList.contains(was.s[1])) th.click();
    }
    find.value = was.q; pick.value = was.l; shown = was.n;
    draw();
    scrollTo(0, was.y);
  }
})();
