function setupVideoPlayer(frame) {
  const video = frame.querySelector("video");
  const play = frame.querySelector(".watch-player-button");

  function updatePlayback() {
    const playing = !video.paused && !video.ended;
    play.classList.toggle("is-playing", playing);
    play.setAttribute("aria-label", playing ? "Pausar vídeo" : "Reproduzir vídeo");
  }

  for (const event of ["play", "pause", "ended"]) video.addEventListener(event, updatePlayback);
  play.addEventListener("click", () => {
    if (video.paused || video.ended) {
      video.muted = true;
      video.play().catch(() => {});
    } else {
      video.pause();
    }
  });
  play.hidden = false;
}

function showMediaError(media) {
  const message = media.closest(".watch-slide").querySelector(".watch-media-error");
  const frame = media.closest(".watch-video") ?? media;
  frame.hidden = true;
  message.hidden = false;
}

function setupGallery(gallery) {
  const track = gallery.querySelector(".watch-slides");
  const slides = [...track.querySelectorAll(".watch-slide")];
  track.addEventListener("error", ({ target }) => {
    if (target.matches(".watch-slide > img, .watch-video > video")) {
      showMediaError(target);
    }
  }, true);
  for (const media of track.querySelectorAll("img, video")) {
    if (media.error || (media instanceof HTMLImageElement && media.complete && !media.naturalWidth)) {
      showMediaError(media);
    }
  }
  for (const frame of track.querySelectorAll(".watch-video")) setupVideoPlayer(frame);

  const navigation = gallery.querySelector(".watch-arrows");
  if (!navigation) return;

  const previous = navigation.querySelector('[data-step="-1"]');
  const next = navigation.querySelector('[data-step="1"]');
  const status = navigation.querySelector(".watch-gallery-status");
  let current = 0;
  let destination = null;
  let scrollTimer;
  let touchStart = null;
  let suppressSwipeClick = false;

  function updateArrows(index) {
    previous.setAttribute("aria-disabled", String(index === 0));
    next.setAttribute("aria-disabled", String(index === slides.length - 1));
  }

  function nearestSlide() {
    const left = track.scrollLeft;
    const distance = (slide) => Math.abs(slide.offsetLeft - left);
    return slides.reduce((nearest, slide, index) => (
      distance(slide) < distance(slides[nearest]) ? index : nearest
    ), 0);
  }

  function settleScroll() {
    const index = nearestSlide();
    if (index !== current) slides[current].querySelector("video")?.pause();
    current = index;
    destination = null;
    for (const [position, slide] of slides.entries()) {
      slide.inert = position !== current;
    }
    updateArrows(current);
    if (status.textContent !== slides[current].dataset.label) {
      status.textContent = slides[current].dataset.label;
    }
  }

  function step(direction) {
    const from = destination ?? nearestSlide();
    const index = from + direction;
    if (index < 0 || index >= slides.length) return;

    slides[current].querySelector("video")?.pause();
    destination = index;
    updateArrows(index);
    const left = slides[index].offsetLeft;
    track.scrollTo({ left });
    if (Math.abs(track.scrollLeft - left) < 1) settleScroll();
  }

  track.addEventListener("scroll", () => {
    window.clearTimeout(scrollTimer);
    scrollTimer = window.setTimeout(settleScroll, 120);
  }, { passive: true });
  gallery.addEventListener("pointerdown", (event) => {
    suppressSwipeClick = false;
    touchStart = event.pointerType === "touch" && event.isPrimary
      ? { id: event.pointerId, x: event.clientX, y: event.clientY }
      : null;
  });
  gallery.addEventListener("pointercancel", (event) => {
    if (touchStart?.id === event.pointerId) touchStart = null;
  });
  gallery.addEventListener("pointerup", (event) => {
    if (touchStart?.id !== event.pointerId) return;
    const dx = event.clientX - touchStart.x;
    const dy = event.clientY - touchStart.y;
    touchStart = null;
    if (Math.abs(dx) < 30 || Math.abs(dx) <= Math.abs(dy)) return;

    suppressSwipeClick = true;
    step(dx < 0 ? 1 : -1);
  });
  gallery.addEventListener("click", (event) => {
    // A swipe must not activate the card or a control that was under the finger.
    if (!suppressSwipeClick || event.detail === 0) return;
    suppressSwipeClick = false;
    event.preventDefault();
    event.stopPropagation();
  }, true);
  previous.addEventListener("click", () => step(-1));
  next.addEventListener("click", () => step(1));
  gallery.addEventListener("keydown", (event) => {
    if (event.target !== track && event.target !== previous && event.target !== next) return;
    if (event.key !== "ArrowLeft" && event.key !== "ArrowRight") return;
    if (event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return;
    event.preventDefault();
    step(event.key === "ArrowLeft" ? -1 : 1);
  });

  gallery.classList.add("has-arrows");
  settleScroll();
  navigation.hidden = false;
}

function pauseVideos(container, activeVideo) {
  for (const video of container.querySelectorAll("video")) {
    if (video !== activeVideo && !video.paused) video.pause();
  }
}

function setupDialogDismissal(dialog) {
  let pressedBackdrop = false;

  function clickedBackdrop(event) {
    if (event.target !== dialog) return false;
    const bounds = dialog.getBoundingClientRect();
    return event.clientX < bounds.left || event.clientX >= bounds.right
      || event.clientY < bounds.top || event.clientY >= bounds.bottom;
  }

  dialog.querySelector("[data-dialog-close]").addEventListener("click", () => dialog.close());
  dialog.addEventListener("pointerdown", (event) => {
    pressedBackdrop = clickedBackdrop(event);
  });
  dialog.addEventListener("click", (event) => {
    if (pressedBackdrop && clickedBackdrop(event)) dialog.close();
    pressedBackdrop = false;
  });
}

function setupWatchDialog(results, resultCount) {
  const dialog = document.querySelector("[data-watch-dialog]");
  if (typeof dialog?.showModal !== "function") return false;

  const content = dialog.querySelector("[data-dialog-content]");
  let opener;

  results.addEventListener("click", (event) => {
    const card = event.target.closest(".watch-card");
    if (!card || dialog.open) return;

    const trigger = card.querySelector(".watch-details-trigger");
    const control = event.target.closest("button, a");
    if (control && control !== trigger) return;

    const template = card.querySelector("[data-watch-details]");
    opener = trigger;
    pauseVideos(results);
    content.replaceChildren(template.content.cloneNode(true));
    dialog.showModal();
    dialog.scrollTop = 0;
    setupGallery(content.querySelector(".watch-gallery"));
  });

  setupDialogDismissal(dialog);
  dialog.addEventListener("play", ({ target }) => pauseVideos(content, target), true);
  dialog.addEventListener("close", () => {
    if (dialog.open) return;
    pauseVideos(content);
    content.replaceChildren();
    const trigger = (opener && document.getElementById(opener.id)) ?? resultCount;
    trigger.focus({ preventScroll: true });
    opener = null;
  });
  return true;
}

function setupSellerDialog() {
  const dialog = document.getElementById("seletor-vendedor");
  if (typeof dialog?.showModal !== "function") return;

  const links = dialog.querySelectorAll(".watch-seller-link");
  let opener;

  document.addEventListener("click", (event) => {
    const trigger = event.target.closest("[data-watch-contact]");
    if (!trigger || !isPlainClick(event) || dialog.open) return;

    event.preventDefault();
    opener = trigger;
    for (const link of links) link.search = `?text=${trigger.dataset.watchContact}`;
    dialog.showModal();
    dialog.scrollTop = 0;
    links[0].focus({ preventScroll: true });
  });

  setupDialogDismissal(dialog);
  dialog.addEventListener("click", (event) => {
    if (isPlainClick(event) && event.target.closest(".watch-seller-link")) dialog.close();
  });
  dialog.addEventListener("close", () => {
    if (!dialog.open) opener.focus({ preventScroll: true });
  });
}

function setupResults(results, resultCount) {
  const hasDialog = setupWatchDialog(results, resultCount);
  results.addEventListener("play", ({ target }) => pauseVideos(results, target), true);

  const observer = "IntersectionObserver" in window
    ? new IntersectionObserver((entries) => {
      for (const entry of entries) {
        if (entry.isIntersecting) {
          entry.target.classList.add("is-entering");
        } else {
          pauseVideos(entry.target);
        }
      }
    })
    : null;

  function prepareGalleries() {
    for (const card of results.querySelectorAll(".watch-card")) {
      setupGallery(card.querySelector(".watch-gallery"));
      card.querySelector(".watch-details-trigger").hidden = !hasDialog;
      observer?.observe(card);
    }
  }

  prepareGalleries();
  return (newResults) => {
    observer?.disconnect();
    pauseVideos(results);
    results.replaceChildren(...newResults.childNodes);
    prepareGalleries();
  };
}

function setupBrandRotation(strip, track, advance) {
  const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)");
  const dialogs = [...document.querySelectorAll("[data-filter-dialog], .watch-dialog")];
  const pixelsPerSecond = 60;
  let hovering = strip.matches(":hover") && window.matchMedia("(any-hover: hover)").matches;
  let touching = false;
  let resumeTimer = null;
  let frame = null;
  let previousTime = null;

  function animate(time) {
    if (previousTime !== null) advance(pixelsPerSecond * Math.min(time - previousTime, 50) / 1000);
    previousTime = time;
    frame = window.requestAnimationFrame(animate);
  }

  function sync() {
    const focused = document.activeElement;
    const keyboardFocus = strip.contains(focused) && focused.matches(":focus-visible");
    const paused = reducedMotion.matches || document.hidden || hovering || touching || resumeTimer !== null
      || keyboardFocus || dialogs.some((dialog) => dialog.open);

    if (!paused) {
      if (frame === null) frame = window.requestAnimationFrame(animate);
    } else if (frame !== null) {
      window.cancelAnimationFrame(frame);
      frame = null;
      previousTime = null;
    }
  }

  function resumeAfterInteraction() {
    window.clearTimeout(resumeTimer);
    resumeTimer = window.setTimeout(() => {
      resumeTimer = null;
      sync();
    }, 900);
    sync();
  }

  for (const name of ["pointerenter", "pointerleave"]) {
    strip.addEventListener(name, (event) => {
      if (event.pointerType === "touch") return;
      hovering = event.type === "pointerenter";
      sync();
    });
  }
  strip.addEventListener("focusin", sync);
  strip.addEventListener("focusout", () => queueMicrotask(sync));
  strip.addEventListener("touchstart", () => {
    touching = true;
    sync();
  }, { passive: true });
  for (const name of ["touchend", "touchcancel"]) {
    window.addEventListener(name, (event) => {
      if (!touching || event.touches.length) return;
      touching = false;
      resumeAfterInteraction();
    }, { passive: true });
  }
  track.addEventListener("wheel", resumeAfterInteraction, { passive: true });
  track.addEventListener("scroll", () => {
    // Wait for native touch inertia or a manual arrow animation; ignore our own scroll events.
    if (frame === null && !reducedMotion.matches) resumeAfterInteraction();
  }, { passive: true });
  reducedMotion.addEventListener?.("change", sync);
  document.addEventListener("visibilitychange", sync);
  const dialogObserver = new MutationObserver(sync);
  for (const dialog of dialogs) dialogObserver.observe(dialog, { attributes: true, attributeFilter: ["open"] });
  sync();
  return resumeAfterInteraction;
}

function setupBrandStrip(strip) {
  const track = strip.querySelector("[data-brand-track]");
  const links = [...track.querySelectorAll("[data-brand-value]")];
  const slides = links.map((link) => link.parentElement);
  const arrows = [...strip.querySelectorAll("[data-brand-scroll]")];
  let first = 0;
  let destination = null;
  let fractionalDistance = 0;

  function leftOf(index) {
    return slides[index].offsetLeft;
  }

  function nearestSlide() {
    const left = track.scrollLeft;
    return slides.reduce((nearest, slide, index) => (
      Math.abs(slide.offsetLeft - left) < Math.abs(leftOf(nearest) - left) ? index : nearest
    ), 0);
  }

  function recenter(index, inset = 0) {
    const width = track.scrollWidth;
    const before = Math.round(slides.length * (width - track.clientWidth) / (2 * width));
    const start = (index - before + slides.length) % slides.length;
    if (start !== first) {
      // Rotate the visible order while keeping one link per brand in alphabetical tab order.
      for (const [position, slide] of slides.entries()) {
        slide.style.order = (position - start + slides.length) % slides.length;
      }
      first = start;
    }
    track.scrollTo({ left: leftOf(index) - inset, behavior: "instant" });
  }

  function keepRoom() {
    if (destination !== null) return;
    const left = track.scrollLeft;
    const limit = track.scrollWidth - track.clientWidth;
    const margin = Math.min(track.clientWidth, limit / 4);
    if (left >= margin && left <= limit - margin) return;
    const index = nearestSlide();
    recenter(index, leftOf(index) - left);
  }

  function settleScroll() {
    // A previous reposition can finish while a newer step is still animating.
    if (destination !== null && Math.abs(track.scrollLeft - leftOf(destination)) >= 1) return;
    destination = null;
    keepRoom();
  }

  function step(direction, from = destination ?? nearestSlide()) {
    holdRotation();
    const index = (from + direction + slides.length) % slides.length;
    const left = leftOf(index);
    if (Math.sign(left - leftOf(from)) !== direction || left > track.scrollWidth - track.clientWidth) {
      recenter(from, leftOf(from) - track.scrollLeft);
    }
    destination = index;
    track.scrollTo({ left: leftOf(index) });
    settleScroll();
    return index;
  }

  function advance(distance) {
    destination = null;
    fractionalDistance += distance;
    const pixels = Math.floor(fractionalDistance);
    if (!pixels) return;
    fractionalDistance -= pixels;
    keepRoom();
    track.scrollTo({ left: track.scrollLeft + pixels, behavior: "instant" });
  }

  for (const arrow of arrows) {
    arrow.hidden = false;
    arrow.addEventListener("click", () => step(Number(arrow.dataset.brandScroll)));
  }
  strip.addEventListener("keydown", (event) => {
    if (event.key !== "ArrowLeft" && event.key !== "ArrowRight") return;
    if (event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return;
    event.preventDefault();
    const direction = event.key === "ArrowLeft" ? -1 : 1;
    const focused = links.indexOf(event.target);
    if (focused === -1) step(direction);
    else links[step(direction, focused)].focus({ preventScroll: true });
  });
  for (const event of ["pointerdown", "wheel"]) {
    track.addEventListener(event, () => { destination = null; }, { passive: true });
  }
  track.addEventListener("focusin", (event) => {
    if (links[destination] !== event.target) destination = null;
  });
  if ("onscrollend" in track) {
    track.addEventListener("scrollend", settleScroll);
  } else {
    let timer;
    track.addEventListener("scroll", () => {
      window.clearTimeout(timer);
      timer = window.setTimeout(settleScroll, 130);
    }, { passive: true });
  }
  track.classList.add("is-looping");
  recenter(0);
  if ("ResizeObserver" in window) new ResizeObserver(keepRoom).observe(track);
  const holdRotation = setupBrandRotation(strip, track, advance);

  return (params) => {
    const selected = new Set(params.getAll("marca"));
    const active = [];
    for (const [index, link] of links.entries()) {
      const isSelected = selected.has(link.dataset.brandValue);
      link.toggleAttribute("data-selected", isSelected);
      link.querySelector("[data-brand-selected]").hidden = !isSelected;
      if (isSelected) active.push(index);
    }
    if (!active.length) return;

    const left = track.scrollLeft;
    const right = left + track.clientWidth;
    const visible = active.some((index) => (
      leftOf(index) >= left - 1 && leftOf(index) + slides[index].offsetWidth <= right + 1
    ));
    if (!visible) {
      destination = null;
      recenter(active[0]);
    }
  };
}

function isPlainClick(event) {
  return event.button === 0 && !event.altKey && !event.ctrlKey && !event.metaKey && !event.shiftKey;
}

async function fetchCatalog(address, fragment, signal) {
  const request = new URL(address);
  request.hash = "";
  request.searchParams.set("fragmento", fragment);
  const response = await fetch(request, { signal });
  if (!response.ok) throw new Error("Falha ao carregar a coleção.");
  return response;
}

function readFilterState(root) {
  return JSON.parse(root.querySelector("#catalog-filter-state").textContent);
}

function setupFilterPanel(form, draftAddress, desiredParams, committedState) {
  const dialog = form.querySelector("[data-filter-dialog]");
  const panel = form.querySelector("[data-filter-panel]");
  const body = panel.querySelector("[data-filter-body]");
  const groups = [...panel.querySelectorAll("[data-facet-group]")];
  const close = panel.querySelector("[data-filter-close]");
  const reset = panel.querySelector("[data-filter-reset]");
  const apply = panel.querySelector("[data-filter-apply]");
  const status = panel.querySelector("[data-filter-preview-status]");
  const options = [...panel.querySelectorAll(".facet-option")].map((option) => ({
    checkbox: option.querySelector("input"),
    count: option.querySelector("[data-facet-count]"),
  }));
  const modalSupported = typeof dialog.showModal === "function";
  let pending;
  let opener;

  function syncSelections(params) {
    const selections = new Map(groups.map((group) => {
      const name = group.dataset.facetGroup;
      return [name, new Set(params.getAll(name))];
    }));
    for (const { checkbox } of options) checkbox.checked = selections.get(checkbox.name).has(checkbox.value);
    reset.disabled = !options.some(({ checkbox }) => checkbox.checked);
  }

  function showCounts({ total, counts }, announce = false) {
    apply.textContent = `Filtrar (${total})`;
    if (announce) status.textContent = `${total} ${total === 1 ? "relógio" : "relógios"} na seleção`;
    for (const { checkbox, count } of options) {
      count.textContent = `(${counts[checkbox.name][checkbox.value] ?? 0})`;
    }
  }

  async function preview() {
    pending?.abort();
    const controller = new AbortController();
    pending = controller;
    reset.disabled = !options.some(({ checkbox }) => checkbox.checked);
    apply.textContent = "Filtrar";
    status.textContent = "";
    try {
      const response = await fetchCatalog(draftAddress(), "filtros", controller.signal);
      const state = await response.json();
      if (!controller.signal.aborted) showCounts(state, true);
    } catch {
      if (!controller.signal.aborted) status.textContent = "Prévia indisponível. Os filtros podem ser aplicados.";
    }
  }

  if (modalSupported) {
    dialog.append(panel);
    close.hidden = false;
    reset.hidden = false;
    form.querySelector("[data-filter-shortcuts]").hidden = false;
    for (const trigger of form.querySelectorAll("[data-filter-open]")) {
      trigger.addEventListener("click", () => {
        pending?.abort();
        opener = trigger;
        const params = desiredParams();
        syncSelections(params);
        const name = trigger.dataset.filterOpen;
        const group = groups.find((item) => item.dataset.facetGroup === name);
        for (const item of groups) item.open = item === group || (!group && item.querySelector(":checked") !== null);
        status.textContent = "";
        showCounts(committedState());
        dialog.showModal();
        body.scrollTop = 0;
        (group?.querySelector("summary") ?? close).focus();
        if (params.toString() !== committedState().query) preview();
      });
    }
    close.addEventListener("click", () => dialog.close());
    dialog.addEventListener("close", () => {
      if (dialog.open) return;
      pending?.abort();
      opener?.focus({ preventScroll: true });
    });

    const isBackdrop = (event) => {
      if (event.target !== dialog) return false;
      const bounds = dialog.getBoundingClientRect();
      return event.clientX < bounds.left || event.clientX >= bounds.right;
    };
    let pressedBackdrop = false;
    dialog.addEventListener("pointerdown", (event) => { pressedBackdrop = isBackdrop(event); });
    dialog.addEventListener("click", (event) => {
      if (pressedBackdrop && isBackdrop(event)) dialog.close();
    });

    body.addEventListener("change", preview);
    reset.addEventListener("click", () => {
      for (const { checkbox } of options) checkbox.checked = false;
      apply.focus();
      preview();
    });
  }

  return {
    hasDraft: () => dialog.open || !modalSupported,
    close: () => { if (dialog.open) dialog.close(); },
    refresh(state, params) {
      if (dialog.open) return;
      syncSelections(params);
      showCounts(state);
    },
  };
}

function setupLineDialog(results) {
  const dialog = document.querySelector("[data-line-dialog]");
  if (typeof dialog?.showModal !== "function") return;

  const trigger = document.querySelector("[data-line-open]");
  const options = document.querySelector("[data-line-options]");
  const content = dialog.querySelector("[data-line-dialog-content]");
  const brandName = dialog.querySelector("#line-dialog-brand");
  const brandOptions = dialog.querySelector("[data-brand-line-options]");
  const brandLineLinks = brandOptions.querySelectorAll("[data-brand-line-value]");
  let opener;
  if (options) content.append(options);

  function open(source = trigger) {
    if (!source || source.hidden || dialog.open) return;
    opener = source;
    const brand = source.dataset.brandLine;
    content.hidden = Boolean(brand);
    brandOptions.hidden = brandName.hidden = !brand;
    if (brand) {
      brandName.textContent = brand;
      dialog.setAttribute("aria-describedby", brandName.id);
      for (const link of brandLineLinks) {
        const address = new URL(source.href);
        address.searchParams.set("linha", link.dataset.brandLineValue);
        link.href = address.href;
      }
    } else {
      dialog.removeAttribute("aria-describedby");
    }
    if (results) pauseVideos(results);
    dialog.showModal();
    const choices = brand ? brandOptions : options;
    (choices.querySelector('[aria-current="true"]') ?? choices.querySelector("a"))?.focus();
  }

  function close() {
    if (dialog.open) dialog.close();
  }

  function sync(selected) {
    trigger.hidden = options.hidden;
    trigger.textContent = selected ? "Trocar linha" : "Escolher linha";
    if (trigger.hidden) close();
  }

  setupDialogDismissal(dialog);
  trigger?.addEventListener("click", () => open());
  for (const link of document.querySelectorAll("[data-brand-line]")) {
    link.setAttribute("aria-haspopup", "dialog");
    link.setAttribute("aria-controls", dialog.id);
    link.addEventListener("click", (event) => {
      if (!isPlainClick(event)) return;
      event.preventDefault();
      open(link);
    });
  }
  dialog.addEventListener("close", () => {
    if (!dialog.open && opener && !opener.hidden) opener.focus({ preventScroll: true });
  });
  return { open, close, sync, trigger };
}

function setupFilters(form, results, lineDialog) {
  const brandLogo = document.querySelector("[data-brand-logo]");
  const resultCount = document.querySelector("[data-result-count]");
  const activeFilters = document.querySelector("[data-active-filters]");
  const lineOptions = document.querySelector("[data-line-options]");
  const replaceResults = setupResults(results, resultCount);
  const strip = document.querySelector("[data-brand-strip]");
  const updateBrands = strip ? setupBrandStrip(strip) : () => {};
  const error = document.querySelector("[data-filter-error]");
  const retry = error.querySelector("[data-filter-retry]");
  const search = form.querySelector('input[type="search"]');
  const order = form.elements.ordem;
  const facetNames = [...form.querySelectorAll("[data-facet-group]")].map((group) => group.dataset.facetGroup);
  const anchor = new URL(form.action).hash;
  let committed = readFilterState(document);
  let appliedAddress = new URL(window.location.href);
  appliedAddress.search = committed.query;
  let desiredAddress = new URL(appliedAddress);
  lineDialog?.sync(appliedAddress.searchParams.has("linha"));
  if (lineOptions.hasAttribute("data-awaiting-line")) lineDialog?.open();
  let timer;
  let pending;

  function formAddress(withDraft) {
    const address = new URL(desiredAddress);
    address.hash = anchor;
    for (const input of [search, order]) {
      const value = input.value.trim();
      if (value) address.searchParams.set(input.name, value);
      else address.searchParams.delete(input.name);
    }
    if (withDraft) {
      const fields = new FormData(form);
      for (const name of facetNames) {
        address.searchParams.delete(name);
        for (const value of fields.getAll(name)) address.searchParams.append(name, value);
      }
    }
    return address;
  }

  const panel = setupFilterPanel(form, () => formAddress(true), () => desiredAddress.searchParams, () => committed);

  function syncForm(address) {
    search.value = address.searchParams.get("q") ?? "";
    order.value = address.searchParams.get("ordem") ?? "";
    for (const input of form.querySelectorAll('input[type="hidden"]')) {
      input.value = address.searchParams.get(input.name) ?? "";
    }
  }

  async function refresh(address, { focus, fromHistory = false, restoreForm = false }) {
    const controller = new AbortController();
    pending = controller;
    results.setAttribute("aria-busy", "true");
    try {
      const response = await fetchCatalog(address, "1", controller.signal);
      const fragment = document.createElement("template");
      fragment.innerHTML = await response.text();
      if (controller.signal.aborted) return;
      const newLogo = fragment.content.querySelector("[data-brand-logo]");
      const newCount = fragment.content.querySelector("[data-result-count]");
      const newResults = fragment.content.querySelector("[data-watch-results]");
      const newFilters = fragment.content.querySelector("[data-active-filters]");
      const newLines = fragment.content.querySelector("[data-line-options]");
      if (!newLogo || !newCount || !newResults || !newFilters || !newLines) {
        throw new Error("Resposta da coleção inválida.");
      }

      committed = readFilterState(fragment.content);
      appliedAddress = new URL(address);
      appliedAddress.search = committed.query;
      desiredAddress = new URL(appliedAddress);
      const params = appliedAddress.searchParams;
      const focusWasInResults = results.contains(document.activeElement) || activeFilters.contains(document.activeElement);
      const focusedLine = lineOptions.contains(document.activeElement) ? document.activeElement.dataset.lineValue : undefined;
      if (brandLogo.dataset.brandLogo !== newLogo.dataset.brandLogo) {
        brandLogo.replaceChildren(...newLogo.childNodes);
        brandLogo.dataset.brandLogo = newLogo.dataset.brandLogo;
        brandLogo.hidden = newLogo.hidden;
      }
      const count = newCount.textContent.trim();
      if (resultCount.textContent.trim() !== count) resultCount.textContent = count;
      resultCount.hidden = newCount.hidden;
      const awaitingLine = newLines.hasAttribute("data-awaiting-line");
      const promptForLine = awaitingLine && !lineOptions.hasAttribute("data-awaiting-line");
      lineOptions.toggleAttribute("data-awaiting-line", awaitingLine);
      lineOptions.hidden = newLines.hidden;
      lineOptions.replaceChildren(...newLines.childNodes);
      lineDialog?.sync(params.has("linha"));
      activeFilters.replaceChildren(...newFilters.childNodes);
      replaceResults(newResults);
      updateBrands(params);
      panel.refresh(committed, params);
      if (!fromHistory && appliedAddress.href !== window.location.href) history.pushState(null, "", appliedAddress);

      const matchingLine = [...lineOptions.querySelectorAll("[data-line-value]")].find(
        (link) => link.dataset.lineValue === focusedLine,
      );
      const resultsFocus = resultCount.hidden ? (lineDialog?.trigger ?? lineOptions.querySelector("a")) : resultCount;
      const target = focus === resultCount ? resultsFocus : focus;
      (target ?? matchingLine ?? (focusWasInResults ? resultsFocus : null))?.focus({ preventScroll: true });
      if (promptForLine) lineDialog?.open();
    } catch {
      if (!controller.signal.aborted) {
        retry.href = address;
        error.hidden = false;
        desiredAddress = new URL(appliedAddress);
        if (restoreForm) syncForm(appliedAddress);
        else order.value = appliedAddress.searchParams.get("ordem") ?? "";
        panel.refresh(committed, appliedAddress.searchParams);
        if (fromHistory) window.location.replace(address);
      }
    } finally {
      if (pending === controller) {
        pending = null;
        results.removeAttribute("aria-busy");
      }
    }
  }

  function scheduleRefresh(address, { delay = 0, ...options } = {}) {
    window.clearTimeout(timer);
    pending?.abort();
    error.hidden = true;
    desiredAddress = new URL(address);
    const run = () => refresh(address, options);
    if (delay) timer = window.setTimeout(run, delay);
    else run();
  }

  form.addEventListener("submit", (event) => {
    event.preventDefault();
    scheduleRefresh(formAddress(panel.hasDraft()));
    panel.close();
  });
  form.addEventListener("input", (event) => {
    if (event.target === search && !event.isComposing) scheduleRefresh(formAddress(false), { delay: 300 });
  });
  search.addEventListener("compositionend", () => scheduleRefresh(formAddress(false), { delay: 300 }));
  order.addEventListener("change", () => scheduleRefresh(formAddress(false)));

  function followFilterLink(event, focus) {
    const link = event.target.closest("a[href]");
    if (!link || !isPlainClick(event)) return;
    event.preventDefault();
    const address = new URL(link.href);
    syncForm(address);
    scheduleRefresh(address, { focus, restoreForm: true });
  }

  lineOptions.addEventListener("click", (event) => {
    const link = event.target.closest("[data-line-value]");
    if (!link || !isPlainClick(event)) return;
    event.preventDefault();
    const address = formAddress(false);
    address.hash = link.hash;
    address.searchParams.delete("linha");
    if (link.dataset.lineValue) address.searchParams.set("linha", link.dataset.lineValue);
    lineDialog?.close();
    scheduleRefresh(address);
  });
  activeFilters.addEventListener("click", (event) => {
    followFilterLink(event, event.target.closest("[data-clear-search]") ? search : resultCount);
  });
  window.addEventListener("popstate", () => {
    const address = new URL(window.location.href);
    if (address.search === appliedAddress.search && address.search === desiredAddress.search) return;
    panel.close();
    lineDialog?.close();
    syncForm(address);
    scheduleRefresh(address, { fromHistory: true });
  });

  form.querySelector("[data-order-submit]").hidden = true;
  updateBrands(appliedAddress.searchParams);
}

const results = document.querySelector("[data-watch-results]");
const filters = document.querySelector("[data-catalog-filters]");
setupSellerDialog();
const lineDialog = setupLineDialog(results);
if (results && filters) setupFilters(filters, results, lineDialog);

const detailGallery = document.querySelector("[data-watch-detail] .watch-gallery");
if (detailGallery) setupGallery(detailGallery);
