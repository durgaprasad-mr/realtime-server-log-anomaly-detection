const $ = (id) => document.getElementById(id),
  esc = (s) => s.replaceAll("&", "&amp;").replaceAll("<", "&lt;"),
  clock = (r) => new Date(r.time * 1000).toTimeString().slice(0, 8),
  post = (url) =>
    fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: "{}",
    });
let pending,
  rows = [],
  paused = false,
  all = false;
function connect() {
  const ws = new WebSocket(new URL("live", location.href));
  ws.onmessage = (e) => {
    pending = JSON.parse(e.data);
    $("status").textContent = "● Connected";
    if (!paused) update();
  };
  ws.onclose = () => {
    $("status").textContent = "Reconnecting";
    setTimeout(connect, 1600);
  };
}
function update() {
  if (!pending) return;
  rows = pending.rows;
  $("actions").hidden = !pending.demo;
  $("mode").textContent = pending.demo ? "SIMULATED TRAFFIC" : "LOCAL INGEST";
  draw();
}
$("pause").onclick = () => {
  paused = !paused;
  $("pause").textContent = paused ? "▶ Resume" : "Ⅱ  Pause";
  if (!paused) update();
};
$("inject").onclick = async () => {
  if (paused) $("pause").click();
  $("service").value = "";
  await post("simulate/" + $("kind").value);
};
$("service").onchange = draw;
for (const id of ["all", "alerts"])
  $(id).onclick = () => {
    all = id === "all";
    draw();
  };
function draw() {
  const data = rows.filter(
      (r) => !$("service").value || r.service === $("service").value,
    ),
    last = data[0],
    inc = [];
  for (const r of data.filter((x) => x.score >= (x.threshold ?? 65))) {
    let group = inc.find(
      (g) =>
        g.service === r.service &&
        g.template === r.template &&
        g.time - r.time < 60,
    );
    if (group) group.ids.push(r.id);
    else inc.push({ ...r, ids: [r.id] });
  }
  $("stats").innerHTML = [
    "Lines analyzed",
    "Latest score / 100",
    "Open incidents",
    "Scoring time",
  ]
    .map(
      (t, i) =>
        `<article><small>${t}</small><div class="${i === 2 ? "hot" : ""}">${[data.length * 10, last?.score ?? "–", inc.filter((r) => r.review === "Open").length, (last?.ms ?? "–") + " ms"][i]}</div></article>`,
    )
    .join("");
  const points = data.map((r, i) => [
    1000 - (i * 1000) / Math.max(data.length - 1, 1),
    100 - r.score,
  ]);
  $("chart").innerHTML =
    `<svg viewBox="0 0 1000 100" preserveAspectRatio="none"><defs><linearGradient id="shade" x2="0" y2="1"><stop stop-color="var(--ink)" stop-opacity=".32"/><stop offset="1" stop-color="var(--ink)" stop-opacity="0"/></linearGradient></defs>${[0, 25, 50, 75, 100].map((y) => `<path stroke="var(--line)" stroke-width=".5" d="M0 ${y}H1000"/>`).join("")}<path d="M0 35H1000" stroke="var(--hot)" stroke-width=".6" stroke-dasharray="6 6"/><polygon fill="url(#shade)" points="1000,100 ${points.join(" ")} 0,100"/><polyline fill="none" stroke="currentColor" stroke-width="2.3" vector-effect="non-scaling-stroke" points="${points.join(" ")}"/>${points.map(([x, y], i) => `<ellipse data-i="${i}" cx="${x}" cy="${y}" rx="5" ry="2.7" fill="${y <= 35 ? "var(--hot)" : "transparent"}" style="cursor:pointer"><title>${clock(data[i])} · ${data[i].score}</title></ellipse>`).join("")}</svg>`;
  $("chart")
    .querySelectorAll("ellipse")
    .forEach((el) => (el.onclick = () => openRow(data[el.dataset.i])));
  $("times").innerHTML = data.length
    ? `<small>${clock(data.at(-1))}</small><small>${clock(last)}</small>`
    : "";
  $("all").classList.toggle("active", all);
  $("alerts").classList.toggle("active", !all);
  let display = all ? data : inc;
  $("list").innerHTML =
    display
      .map(
        (r) =>
          `<button class="entry"><small>${clock(r)}</small><span class="${r.score >= (r.threshold ?? 65) ? "hot" : ""}">${r.score >= (r.threshold ?? 65) + 20 ? "High" : r.score >= (r.threshold ?? 65) ? "Alert" : "Normal"} · ${r.score}</span><span>${r.service}</span><code>${esc(r.template)} ${r.ids?.length > 1 ? " ×" + r.ids.length : ""}</code><small>${r.score >= (r.threshold ?? 65) ? r.review : ""}</small><span>›</span></button>`,
      )
      .join("") || "<p>No matching windows.</p>";
  Array.from($("list").children).forEach((el, i) => {
    if (display[i]) el.onclick = () => openRow(display[i]);
  });
}
function openRow(r) {
  $("detail").innerHTML =
    `<small>${clock(r)} / ${r.service}</small><h2>Window #${r.id} · Score ${r.score}</h2><p>${r.reason}</p><small>Statistical ${r.stat} · Isolation Forest ${r.forest} · Sequence ${r.sequence}</small><pre>${esc(r.lines.join("\n"))}</pre>${r.score >= (r.threshold ?? 65) ? ["Confirmed", "Dismissed", "Open"].map((s) => `<button ${s === r.review ? "disabled" : ""}>${s}</button>`).join(" ") : ""}`;
  $("detail")
    .querySelectorAll("button")
    .forEach(
      (el) =>
        (el.onclick = async () => {
          await Promise.all(
            (r.ids || [r.id]).map((i) =>
              post(`review/${i}/${el.textContent}`),
            ),
          );
          $("drawer").close();
        }),
    );
  $("drawer").showModal();
}
connect();
