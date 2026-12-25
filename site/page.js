/* Pick a request, and the copy buttons. The requests come from ask.js, which tools/make_ask_maps.py writes. */
(() => {
  const $ = id => document.getElementById(id);
  const el = (t, p = {}, ...k) => { const e = Object.assign(document.createElement(t), p); e.append(...k); return e; };

  function pick(i) {
    const a = ASKS[i], img = $("map");
    document.querySelectorAll("#asks button").forEach((b, k) => b.setAttribute("aria-pressed", k === i));
    img.src = `img/ask/${a.id}.webp`;
    img.alt = `The map for: ${a.ask}`;
    $("result").textContent = a.result;
    $("legend").replaceChildren(...a.legend.map(([colour, name]) => el("li", {}, el("b", { style: `background:${colour}` }), name)));
    $("said").replaceChildren(...a.said.map(line => {
      const [, ok, rest] = line.match(/^(ok\s+)?(.*)$/);
      return el("li", { className: ok ? "ok" : "" }, rest);
    }));
    $("where").textContent = a.where;
  }

  // on a phone the answer is below the list
  function show() {
    const box = document.querySelector(".answer");
    if (box.getBoundingClientRect().top > innerHeight * .4) box.scrollIntoView({ block: "start" });
  }

  $("asks").replaceChildren(...ASKS.map((a, i) => el("li", {}, el("button", { textContent: a.ask, onclick: () => { pick(i); show(); } }))));
  ASKS.slice(1).forEach(a => { new Image().src = `img/ask/${a.id}.webp`; });
  pick(0);

  document.querySelectorAll("pre[data-copy]").forEach(pre => {
    const text = pre.textContent.trim();
    const b = el("button", { className: "copy", textContent: "Copy", onclick: async () => {
      try { await navigator.clipboard.writeText(text); b.textContent = "Copied"; }
      catch { getSelection().selectAllChildren(pre.querySelector("code")); b.textContent = "Selected"; }
      setTimeout(() => { b.textContent = "Copy"; }, 1600);
    } });
    pre.append(b);
  });
})();
