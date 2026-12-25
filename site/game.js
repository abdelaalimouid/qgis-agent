/* The five scenes. The figures come from spot.js, which tools/build_site.py writes from tellgis's own reports. */
const V = VALUES, f = x => x.toFixed(3), pct = (a, b) => Math.round(Math.abs(b / a - 1) * 100);
const ndvi = v => `mean NDVI ${f(v)}`, ha = v => `${v} ha built-up`;
const SCENES = [
  { title: "One of these maps shows towns that don't exist.", classes: true,
    ask: "The shore of the Al Massira reservoir, Morocco. Same land cover data, put in the same coordinate system twice. Red is built-up land. Which map is right?",
    maps: [["landcover_wrong", ha(V.landcover.ha_wrong)], ["landcover_right", ha(V.landcover.ha_right)]], right: 1, rule: "GIS401",
    why: `The red on map A was never built. The classes are numbers: crops are 40, bare ground is 60. Reprojecting with averaging gives values around 50 between the two, and 50 means built-up. So ${V.landcover.ha_right} ha of buildings become ${V.landcover.ha_wrong} ha, with no error message. Classes need the nearest pixel, never an average.` },
  { ask: "Vegetation around Midelt, Morocco, 30 August 2024. Same satellite image, same day. Which one would you put in your report?",
    maps: [["midelt_wrong", ndvi(V.midelt.wrong)], ["midelt_right", ndvi(V.midelt.right)]], right: 1, rule: "SAT101",
    why: `The greener map is wrong: its mean NDVI is ${pct(V.midelt.right, V.midelt.wrong)} % too high. The archive had already subtracted a correction that its own metadata still asks for, so following the metadata subtracts it twice.` },
  { ask: "Draa valley, Morocco, 16 August 2024, from Landsat 8. Both use the usual NDVI formula. Which one is right?",
    maps: [["draa_right", ndvi(V.draa.right)], ["draa_wrong", ndvi(V.draa.wrong)]], right: 0, rule: "SAT201",
    why: `The map without the oasis is wrong. It uses bands 3 and 4, which are red and near infrared on Landsat 7. On Landsat 8 those are bands 4 and 5. The mean looks healthier, ${f(V.draa.wrong)} instead of ${f(V.draa.right)}, while the palm groves have vanished.` },
  { title: "This map is computed correctly.",
    ask: "A forest in the Middle Atlas, Morocco, 22 May 2024. What are the brown patches on the right?",
    maps: [["forest", null]], options: ["Cleared or bare ground", "Clouds"], right: 1, rule: "SAT301",
    why: `They are clouds. The folder has no cloud mask, so nothing warns you. Average the scene as it is and the forest's NDVI comes out at ${f(V.forest.wrong)}. Masking the clouds that can be detected already brings it to ${f(V.forest.right)}.` },
  { title: "Did this oasis turn greener?",
    ask: `Draa valley, Landsat 7, 3 September 2010. Its mean NDVI comes out at ${f(V.stripes.wrong)}. In 2024 it is ${f(V.stripes.later)}. Is that ${pct(V.stripes.wrong, V.stripes.later)} % more vegetation?`,
    maps: [["draa_2010", null]], options: ["Yes, a clear greening", "No, something is off"], right: 1, rule: "SAT204",
    why: `Something is off. The white stripes are missing data: Landsat 7's scan line corrector failed in 2003. Here they cover ${V.stripes.missing} % of the scene, and the first mean counted them as zeros. Leave them out and 2010 gives ${f(V.stripes.right)}, almost the same as 2024.` },
];
const $ = id => document.getElementById(id), el = (t, p = {}, ...k) => { const e = Object.assign(document.createElement(t), p); e.append(...k); return e; };
let at = 0, score = 0;

function show(i) {
  const s = SCENES[i], two = s.maps.length === 2;
  at = i;
  $("count").textContent = `Scene ${i + 1} of ${SCENES.length}`;
  $("title").textContent = s.title || "One of these maps is wrong.";
  $("ask").textContent = s.ask;
  $("reveal").hidden = true;
  $("scale").replaceChildren(...(s.classes ? V.classes.map(([name, colour]) => el("span", {}, el("b", { style: `background:${colour}` }), name))
    : [el("span", { textContent: "Bare ground" }), el("i"), el("span", { textContent: "Dense vegetation (NDVI 0.6)" })]));
  const box = $("maps");
  box.className = two ? "maps" : "maps one";
  box.replaceChildren(...s.maps.map(([img], k) => {
    const m = el("div", { className: "map" }, el("img", { src: `img/spot/${img}.webp`, width: 640, height: 640, alt: two ? `Map ${"AB"[k]}` : "Vegetation map of the scene" }));
    if (two) m.append(el("div", { className: "cap", textContent: `Map ${"AB"[k]}` }), el("button", { textContent: `${"AB"[k]} is right`, onclick: () => answer(k) }));
    return m;
  }));
  if (!two) box.append(el("div", { className: "choices" }, ...s.options.map((o, k) => el("button", { textContent: o, onclick: () => answer(k) }))));
}

function answer(k) {
  const s = SCENES[at], ok = k === s.right, last = at === SCENES.length - 1, two = s.maps.length === 2;
  score += ok;
  document.querySelectorAll("#maps button").forEach(b => b.remove());
  if (two) document.querySelectorAll("#maps .map").forEach((m, j) => {
    m.classList.add(j === s.right ? "is-right" : "is-wrong");
    m.querySelector(".cap").textContent = `${j === s.right ? "Right" : "Wrong"}: ${s.maps[j][1]}`;
  });
  const r = $("reveal");
  r.className = "reveal " + (ok ? "good" : "bad");
  const next = el("button", { textContent: last ? "See your score" : "Next scene", onclick: () => last ? finish() : (show(at + 1), $("wrong").scrollIntoView({ block: "nearest" })) });
  r.replaceChildren(el("h2", { textContent: ok ? "You caught it." : "It got past you." }), el("p", { textContent: s.why }),
    el("p", {}, "tellgis stops or warns here: rule ", el("a", { href: `rules.html#${s.rule}`, textContent: s.rule }), "."), el("div", { className: "row" }, next));
  r.hidden = false;
  next.focus({ preventScroll: true });
  r.scrollIntoView({ block: "nearest" });
}

function finish() {
  const n = SCENES.length, r = $("reveal"), url = "https://abdelaalimouid.github.io/tellgis/";
  const text = `I caught ${score} of ${n} wrong maps. None of them showed an error. ${url}`;
  const copy = el("button", { textContent: "Copy my score", onclick: async () => { try { await navigator.clipboard.writeText(text); copy.textContent = "Copied"; } catch { copy.textContent = text; } } });
  r.className = "reveal";
  r.replaceChildren(el("h2", { textContent: `You caught ${score} of ${n}.` }),
    el("p", { textContent: "In real work nobody tells you that one of the maps is wrong. That is the job tellgis does." }),
    el("div", { className: "row" }, copy, el("button", { className: "quiet", textContent: "Play again", onclick: () => { score = 0; show(0); } })));
}

document.querySelectorAll("[data-v]").forEach(e => { const [a, b] = e.dataset.v.split("."); e.textContent = f(V[a][b]); });
show(0);
