(() => {
  const panel = document.querySelector("#wnv-roc");
  const svg = panel.querySelector("svg");
  const curves = window.wnvRocCurves;
  const buttons = [...panel.querySelectorAll("button[data-year]")];
  const legend = panel.querySelector(".roc-legend");
  const training = panel.querySelector(".roc-training");
  const readout = panel.querySelector(".roc-point");
  const colors = { 2024: "#a84312", 2025: "#176557", 2026: "#6b4592" };
  const dash = { 2024: "", 2025: "13 7", 2026: "4 6" };
  const left = 128, bottom = 557, size = 520;
  const x = (rate) => left + rate * size;
  const y = (rate) => bottom - rate * size;
  let visible = [];

  function add(tag, attrs, content) {
    const element = document.createElementNS(svg.namespaceURI, tag);
    for (const [key, value] of Object.entries(attrs)) element.setAttribute(key, value);
    if (content !== undefined) element.textContent = content;
    svg.append(element);
    return element;
  }

  function line(x1, y1, x2, y2, stroke, extra = {}) {
    return add("line", { x1, y1, x2, y2, stroke, ...extra });
  }

  function render(selection) {
    visible = selection === "all" ? Object.keys(curves) : [selection];
    buttons.forEach(button => button.setAttribute("aria-pressed", String(button.dataset.year === selection)));
    svg.replaceChildren();
    legend.replaceChildren();
    for (let tick = 0; tick <= 5; tick++) {
      const rate = tick / 5;
      line(x(rate), y(0), x(rate), y(1), "#d9ded8");
      line(x(0), y(rate), x(1), y(rate), "#d9ded8");
      add("text", { x: x(rate), y: bottom + 31, "text-anchor": "middle" }, rate.toFixed(1));
      add("text", { x: left - 14, y: y(rate) + 7, "text-anchor": "end" }, rate.toFixed(1));
    }
    line(x(0), y(0), x(1), y(0), "#172b27", { "stroke-width": 2 });
    line(x(0), y(0), x(0), y(1), "#172b27", { "stroke-width": 2 });
    line(x(0), y(0), x(1), y(1), "#737a75", { "stroke-width": 2, "stroke-dasharray": "9 7" });
    add("text", { x: x(0.5), y: bottom + 68, "text-anchor": "middle" }, "False-positive rate");
    add("text", { transform: "translate(39 297) rotate(-90)", "text-anchor": "middle" }, "True-positive rate");
    for (const year of visible) {
      const { auc, points } = curves[year];
      add("polyline", {
        points: points.map(([fpr, tpr]) => x(fpr) + "," + y(tpr)).join(" "),
        fill: "none", stroke: colors[year], "stroke-width": 4, "stroke-dasharray": dash[year],
      });
      const item = document.createElement("li");
      item.style.color = colors[year];
      item.textContent = year + " · ROC AUC " + auc.toFixed(3);
      legend.append(item);
    }
    add("circle", { class: "roc-marker", r: 7, fill: "#fff", "stroke-width": 3, visibility: "hidden" });
    training.textContent = selection === "all"
      ? "Each model trained only on years before its test year."
      : "Training data came from years before " + selection + ".";
    readout.textContent = "Hover over the chart to inspect a probability cutoff.";
  }

  svg.addEventListener("pointermove", event => {
    const marker = svg.querySelector(".roc-marker");
    const cursor = new DOMPoint(event.clientX, event.clientY)
      .matrixTransform(svg.getScreenCTM().inverse());
    if (cursor.x < left || cursor.x > x(1) || cursor.y < y(1) || cursor.y > bottom) {
      marker.setAttribute("visibility", "hidden");
      return;
    }
    let best = Infinity, nearest, nearestYear;
    for (const year of visible) {
      for (const point of curves[year].points) {
        const distance = (cursor.x - x(point[0])) ** 2 + (cursor.y - y(point[1])) ** 2;
        if (distance < best) {
          best = distance;
          nearest = point;
          nearestYear = year;
        }
      }
    }
    const [fpr, tpr, cutoff] = nearest;
    marker.setAttribute("cx", x(fpr));
    marker.setAttribute("cy", y(tpr));
    marker.setAttribute("stroke", colors[nearestYear]);
    marker.setAttribute("visibility", "visible");
    const pct = rate => (100 * rate).toFixed(1) + "%";
    readout.textContent = nearestYear + " · True-positive rate " + pct(tpr)
      + " · False-positive rate " + pct(fpr)
      + (cutoff === null ? " · No predicted positives" : " · Cutoff " + pct(cutoff));
  });
  svg.addEventListener("pointerleave", () => {
    svg.querySelector(".roc-marker").setAttribute("visibility", "hidden");
    readout.textContent = "Hover over the chart to inspect a probability cutoff.";
  });
  buttons.forEach(button => {
    button.addEventListener("click", () => render(button.dataset.year));
    button.addEventListener("keydown", event => {
      if (event.key === " " || event.key === "Enter") event.stopPropagation();
    });
  });
  render("all");
})();
