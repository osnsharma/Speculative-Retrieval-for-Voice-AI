const get = (id) => document.getElementById(id);
const controls = get("controls");
const caseSelect = get("case");
const delay = get("delay");
const run = get("run");
const status = get("status");
const lanes = get("lanes");
const caller = get("caller");
let cases;
let animation;

function element(tag, classes, text) {
  const node = document.createElement(tag);
  if (classes) node.className = classes;
  if (text !== undefined) node.textContent = text;
  return node;
}

async function fetchJSON(path) {
  const response = await fetch(path);
  if (!response.ok) throw new Error(`Replay server returned ${response.status}.`);
  return response.json();
}

function showCase() {
  const current = cases.get(caseSelect.value);
  get("partial").textContent = current.partial;
  get("final").textContent = current.final;
  caller.pause();
  if (current.audio) caller.src = current.audio;
  else caller.removeAttribute("src");
  caller.load();
  get("audio-block").hidden = !current.audio;
  get("transcript").hidden = false;
  get("timelines").hidden = true;
  status.textContent = "Ready to replay.";
}

function buildLane(title, result, caseID, end) {
  const lane = element("section", "lane");
  const turn = result.turns[caseID];
  const summary = element("p", "summary", "Awaiting accepted result");
  const rail = element("div", "rail");
  rail.setAttribute("aria-hidden", "true");
  const axis = element("div", "axis");
  axis.append(element("span", "", "0 ms"), element("span", "", `${end} ms`));
  const log = element("ol", "log");
  lane.append(element("h2", "", title), summary, rail, axis, log);
  lanes.append(lane);
  const percent = (ms) => `${100 * ms / end}%`;
  const playhead = element("div", "marker playhead");
  rail.append(playhead);
  const markers = [];
  let cursor = 0;

  return (elapsed) => {
    playhead.style.left = percent(elapsed);
    while (cursor < result.trace.length && result.trace[cursor].at_ms <= elapsed) {
      const event = result.trace[cursor++];
      const entry = element("li");
      const transcript = event.kind.endsWith("received");
      entry.append(element("time", "", `${event.at_ms.toFixed(1)} ms`),
        element("span", "", transcript ? event.kind : `${event.kind} · ${event.detail}`));
      log.append(entry);

      if (event.kind === "search started") {
        const finished = result.trace.find((row) => row.kind === "search ended" && row.source === event.source);
        const bar = element("div", `marker search-bar ${event.source}`);
        bar.style.left = percent(event.at_ms);
        rail.append(bar);
        markers.push({bar, start: event.at_ms, end: finished.at_ms});
      }
      if (event.kind === "final received" || event.kind === "selected") {
        const marker = element("div", event.kind === "selected" ?
          "marker accepted-marker" : "marker final-marker");
        marker.style.left = percent(event.at_ms);
        rail.append(marker);
      }
      if (event.kind === "selected") {
        summary.textContent = `${event.detail} · ${turn.latency_ms.toFixed(2)} ms after final`;
      }
    }
    for (const marker of markers) {
      marker.bar.style.width = percent(Math.min(elapsed, marker.end) - marker.start);
    }
  };
}

function playTimelines(result, caseID, delayMs) {
  lanes.replaceChildren();
  const end = Math.ceil(Math.max(...Object.values(result).map(
    (mode) => mode.trace[mode.trace.length - 1].at_ms
  )) / 50) * 50;
  const drawBaseline = buildLane("Baseline", result.baseline, caseID, end);
  const drawSpeculative = buildLane("Speculative", result.speculative, caseID, end);
  get("timelines").hidden = false;
  const start = performance.now();
  const reducedMotion = matchMedia("(prefers-reduced-motion: reduce)").matches;
  function draw(now) {
    const elapsed = reducedMotion ? end : Math.min(end, (now - start) / 3);
    drawBaseline(elapsed);
    drawSpeculative(elapsed);
    if (elapsed < end) {
      animation = requestAnimationFrame(draw);
    } else {
      status.textContent = `Replay complete · ${delayMs} ms injected per search. Timings measure retrieval.`;
      caseSelect.disabled = delay.disabled = run.disabled = false;
    }
  }
  animation = requestAnimationFrame(draw);
}

caseSelect.addEventListener("change", showCase);
delay.addEventListener("change", () => {
  get("timelines").hidden = true;
  status.textContent = "Ready to replay.";
});

controls.addEventListener("submit", async (event) => {
  event.preventDefault();
  cancelAnimationFrame(animation);
  caseSelect.disabled = delay.disabled = run.disabled = true;
  status.textContent = "Running both retrieval modes…";
  const params = new URLSearchParams({case: caseSelect.value, delay_ms: delay.value});
  try {
    const result = await fetchJSON(`/api/replay?${params}`);
    status.textContent = "Playing traces at one-third speed. Labels show measured time.";
    playTimelines(result, params.get("case"), params.get("delay_ms"));
  } catch (error) {
    status.textContent = error.message;
    caseSelect.disabled = delay.disabled = run.disabled = false;
  }
});

fetchJSON("/api/cases").then((options) => {
  cases = new Map(options.map((item) => [item.id, item]));
  for (const item of options) {
    const option = element("option", "", item.title);
    option.value = item.id;
    caseSelect.append(option);
  }
  showCase();
  caseSelect.disabled = run.disabled = false;
}).catch((error) => { status.textContent = error.message; });
