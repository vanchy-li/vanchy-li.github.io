(() => {
  const panel = document.querySelector("#wnv-observed-slide");
  const { years, towns, frames } = window.wnvObservedMapData;
  const find = (id) => panel.querySelector("#observed-" + id);
  const year = find("year");
  const month = find("month");
  const play = find("play");
  const stop = find("stop");
  const map = find("map");
  const monthNames = ["June", "July", "August", "September"];
  const bins = [
    [0, "0 reported", "#f2efe9"], [1, "1", "#fee0b6"], [2, "2", "#fdbb84"],
    [5, "3–5", "#fc8d59"], [10, "6–10", "#e34a33"], [25, "11–25", "#b30000"],
    [Infinity, "26+", "#6f0000"],
  ];
  let timer = null;
  let selected = null;
  year.max = years.length - 1;
  year.value = "0";
  month.value = "0";
  for (const [index, label] of years.entries()) {
    find("years").append(new Option(String(label), String(index)));
  }
  for (const [, label, color] of bins) {
    const item = document.createElement("li");
    const swatch = document.createElement("span");
    swatch.style.backgroundColor = color;
    item.append(swatch, label);
    find("legend").append(item);
  }

  const shapes = towns.map(([name, geometry], index) => {
    const shape = document.createElementNS(map.namespaceURI, "path");
    const tooltip = document.createElementNS(map.namespaceURI, "title");
    shape.setAttribute("d", geometry);
    shape.append(tooltip);
    shape.addEventListener("click", () => {
      selected = index;
      draw();
    });
    map.append(shape);
    return { name, shape, tooltip };
  });

  function draw() {
    const activeYear = years[Number(year.value)];
    const activeMonth = Number(month.value);
    const counts = frames[activeYear + "-" + (activeMonth + 6)];
    find("year-value").value = activeYear;
    find("month-value").value = monthNames[activeMonth];
    year.setAttribute("aria-valuetext", String(activeYear));
    month.setAttribute("aria-valuetext", monthNames[activeMonth]);
    shapes.forEach(({ name, shape, tooltip }, index) => {
      const count = counts[index];
      shape.setAttribute("fill", bins.find(([limit]) => count <= limit)[2]);
      shape.classList.toggle("observed-selected", index === selected);
      tooltip.textContent = name + " · " + count + " reported";
    });
    if (selected !== null) {
      const count = counts[selected];
      find("town").textContent = towns[selected][0] + " · " + count + " reported"
        + (count === 0 ? " · Sampling effort unknown" : "");
    }
  }

  function pause() {
    clearInterval(timer);
    timer = null;
    play.disabled = false;
    stop.disabled = true;
  }

  function advance() {
    const nextMonth = Number(month.value) + 1;
    month.value = nextMonth % monthNames.length;
    if (nextMonth === monthNames.length) {
      year.value = (Number(year.value) + 1) % years.length;
    }
    draw();
  }

  play.addEventListener("click", () => {
    if (timer !== null) return;
    play.disabled = true;
    stop.disabled = false;
    timer = setInterval(advance, 850);
  });
  stop.addEventListener("click", pause);
  for (const slider of [year, month]) {
    slider.addEventListener("input", () => {
      pause();
      draw();
    });
  }
  panel.addEventListener("keydown", (event) => {
    if (event.target.matches("input, button") &&
        [" ", "Enter", "ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown", "Home", "End"].includes(event.key)) {
      event.stopPropagation();
    }
  });
  const slide = panel.closest("section");
  new MutationObserver(() => {
    if (!slide.classList.contains("present")) pause();
  }).observe(slide, { attributes: true, attributeFilter: ["class"] });
  pause();
  draw();
})();
