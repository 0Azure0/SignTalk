const searchInput = document.getElementById("sample-search-input");
const columnsSelect = document.getElementById("sample-columns");
const sampleCards = [...document.querySelectorAll(".sample-card")];
const noResults = document.getElementById("sample-no-results");
const sampleGrid = document.getElementById("sample-grid");
const PAGE_SIZE = 6;
let currentPage = 1;

const sortedCards = [...sampleCards].sort((left, right) =>
  (left.querySelector("h3")?.textContent || "").localeCompare(
    right.querySelector("h3")?.textContent || "",
    "vi",
    {sensitivity: "base"},
  ),
);
sortedCards.forEach((card) => sampleGrid?.append(card));

const pager = document.createElement("nav");
pager.className = "sample-pagination";
pager.setAttribute("aria-label", "Phân trang từ vựng");
sampleGrid?.insertAdjacentElement("afterend", pager);

if (columnsSelect && sampleGrid) {
  columnsSelect.addEventListener("change", () => {
    sampleGrid.style.setProperty("--sample-columns", columnsSelect.value);
  });
}

for (const card of sampleCards) {
  const player = card.querySelector(".sample-player");
  const videoSelect = card.querySelector(".sample-video-select");
  if (!player) continue;

  player.muted = true;
  player.volume = 0;
  player.preload = "none";
  player.addEventListener("volumechange", () => {
    if (!player.muted || player.volume !== 0) {
      player.muted = true;
      player.volume = 0;
    }
  });
  if (!videoSelect) continue;

  videoSelect.addEventListener("change", () => {
    player.pause();
    const selectedOption = videoSelect.options[videoSelect.selectedIndex];
    player.dataset.src = videoSelect.value;
    player.poster = selectedOption.dataset.poster || "";
    player.removeAttribute("src");
    player.preload = "none";
  });
}

function activateVisiblePlayers() {
  for (const card of sortedCards) {
    const player = card.querySelector(".sample-player");
    if (!player) continue;
    if (card.hidden) {
      if (player.src) {
        player.pause();
        player.removeAttribute("src");
        player.load();
      }
      continue;
    }
    if (player.src) continue;
    const source = player.dataset.src;
    if (!source) continue;
    window.requestIdleCallback
      ? window.requestIdleCallback(() => {
          if (!player.isConnected || card.hidden) return;
          player.src = source;
        }, {timeout: 800})
      : window.setTimeout(() => {
          if (!player.isConnected || card.hidden) return;
          player.src = source;
        }, 0);
  }
}

document.addEventListener("pointerdown", (event) => {
  const player = event.target.closest?.(".sample-player");
  if (!player || player.src) return;
  player.src = player.dataset.src;
  player.load();
});

document.addEventListener("keydown", (event) => {
  if (!["Enter", " "].includes(event.key)) return;
  const player = event.target.closest?.(".sample-player");
  if (!player || player.src) return;
  player.src = player.dataset.src;
  player.load();
});

function filterSampleCards() {
  const query = searchInput.value.trim().toLocaleLowerCase("vi");
  let visibleCount = 0;
  const matchingCards = [];
  for (const card of sortedCards) {
    const matchesText = card.dataset.search.toLocaleLowerCase("vi").includes(query);
    card.hidden = true;
    if (matchesText) matchingCards.push(card);
  }
  visibleCount = matchingCards.length;
  const pageCount = Math.max(1, Math.ceil(visibleCount / PAGE_SIZE));
  if (currentPage > pageCount) currentPage = pageCount;
  const start = (currentPage - 1) * PAGE_SIZE;
  matchingCards.slice(start, start + PAGE_SIZE).forEach((card) => {
    card.hidden = false;
  });
  renderPagination(pageCount, visibleCount);
  if (noResults) noResults.hidden = visibleCount > 0;
  activateVisiblePlayers();
}

function renderPagination(pageCount, visibleCount) {
  pager.replaceChildren();
  if (!visibleCount) return;

  const previous = document.createElement("button");
  previous.type = "button";
  previous.textContent = "‹ Trước";
  previous.disabled = currentPage === 1;
  previous.addEventListener("click", () => {
    currentPage -= 1;
    filterSampleCards();
  });
  pager.append(previous);

  for (let page = 1; page <= pageCount; page += 1) {
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = String(page);
    button.classList.toggle("active", page === currentPage);
    button.setAttribute("aria-current", page === currentPage ? "page" : "false");
    button.addEventListener("click", () => {
      currentPage = page;
      filterSampleCards();
    });
    pager.append(button);
  }

  const next = document.createElement("button");
  next.type = "button";
  next.textContent = "Sau ›";
  next.disabled = currentPage === pageCount;
  next.addEventListener("click", () => {
    currentPage += 1;
    filterSampleCards();
  });
  pager.append(next);
}

let searchTimer = null;
searchInput.addEventListener("input", () => {
  window.clearTimeout(searchTimer);
  searchTimer = window.setTimeout(() => {
    currentPage = 1;
    filterSampleCards();
  }, 120);
});
filterSampleCards();
