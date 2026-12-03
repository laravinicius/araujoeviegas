const mediaFields = document.querySelector("[data-media-limit]");

function setupDropZone(zone, clearFormMessage) {
  const input = zone.querySelector('input[type="file"]');
  const pending = zone.querySelector("[data-pending-files]");
  const status = zone.querySelector("[data-drop-status]");
  const accept = input.accept.split(",");
  const maxFiles = Number(input.dataset.limit);
  const maxSize = Number(input.dataset.maxSize);

  function selectionError(files) {
    if (files.length > maxFiles) return `Selecione até ${maxFiles} arquivos neste campo por envio.`;
    for (const file of files) {
      const filename = file.name.toLowerCase();
      const supported = accept.some((type) => type.startsWith(".") ? filename.endsWith(type) : file.type === type);
      if (!supported || !file.size) return `“${file.name}” não é um arquivo válido para este campo. Confira os formatos indicados.`;
      if (file.size > maxSize) return `“${file.name}” excede o limite de ${maxSize / 1_000_000} MB por arquivo.`;
    }
    return "";
  }

  function setFiles(files) {
    const transfer = new DataTransfer();
    for (const file of files) transfer.items.add(file);
    input.files = transfer.files;
    showSelection();
  }

  function showSelection() {
    const files = Array.from(input.files);
    const error = selectionError(files);
    input.setCustomValidity(error);
    pending.replaceChildren();
    for (const [index, file] of files.entries()) {
      const item = document.createElement("li");
      const name = document.createElement("span");
      name.textContent = file.name;
      const button = document.createElement("button");
      button.type = "button";
      button.className = "text-button";
      button.textContent = "Remover";
      button.setAttribute("aria-label", `Remover ${file.name}`);
      button.addEventListener("click", () => {
        setFiles(files.filter((_, position) => position !== index));
        input.focus();
      });
      item.append(name, button);
      pending.append(item);
    }
    pending.hidden = !files.length;
    const count = files.length === 1 ? "1 arquivo selecionado." : `${files.length} arquivos selecionados.`;
    status.textContent = error || (files.length ? count : "");
    clearFormMessage();
  }

  const fileHint = "Arraste arquivos do seu dispositivo ou use o seletor de arquivos.";
  zone.querySelector("[data-drop-hint]").hidden = false;
  input.addEventListener("change", showSelection);
  zone.addEventListener("dragover", (event) => {
    event.preventDefault();
    const hasFiles = event.dataTransfer.types.includes("Files");
    event.dataTransfer.dropEffect = hasFiles ? "copy" : "none";
    zone.classList.toggle("is-dragging", hasFiles);
    if (!hasFiles && status.textContent !== fileHint) status.textContent = fileHint;
  });
  zone.addEventListener("dragleave", (event) => {
    if (!zone.contains(event.relatedTarget)) zone.classList.remove("is-dragging");
  });
  zone.addEventListener("drop", (event) => {
    event.preventDefault();
    zone.classList.remove("is-dragging");
    const dropped = Array.from(event.dataTransfer.files);
    if (!dropped.length) {
      status.textContent = fileHint;
      return;
    }
    const files = [...input.files, ...dropped];
    const error = selectionError(files);
    if (error) {
      status.textContent = error;
      return;
    }
    setFiles(files);
  });
  showSelection();
}

if (mediaFields && typeof DataTransfer === "function") {
  const status = mediaFields.querySelector("[data-media-status]");
  const maxFiles = Number(mediaFields.dataset.mediaLimit);
  const maxSize = Number(mediaFields.dataset.mediaMaxSize);
  for (const zone of mediaFields.querySelectorAll("[data-media-drop]")) {
    setupDropZone(zone, () => { status.hidden = true; });
  }
  mediaFields.closest("form").addEventListener("submit", (event) => {
    const files = [...mediaFields.querySelectorAll('input[type="file"]')].flatMap((input) => [...input.files]);
    if (files.length <= maxFiles && files.reduce((size, file) => size + file.size, 0) <= maxSize) return;
    event.preventDefault();
    status.textContent = `Envie até ${maxFiles} arquivos e ${maxSize / 1_000_000} MB no total por envio.`;
    status.hidden = false;
    status.focus();
  });
}
