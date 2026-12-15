/* Compare each selected photo locally; numeric valuation remains independent. */
(() => {
  const input = document.getElementById('visualImage');
  const previews = document.getElementById('visualPreviews');
  const status = document.getElementById('visualStatus');
  const results = document.getElementById('visualResults');
  let selected = [];
  let busy = false;

  function renderPreviews() {
    previews.replaceChildren();
    selected.forEach((entry, index) => {
      const card = document.createElement('div');
      card.className = 'assessment-photo';
      const image = document.createElement('img');
      image.src = entry.url;
      image.alt = entry.file.name;
      const remove = document.createElement('button');
      remove.type = 'button';
      remove.textContent = 'حذف عکس';
      remove.disabled = busy;
      remove.setAttribute('aria-label', `حذف ${entry.file.name}`);
      remove.addEventListener('click', () => {
        if (busy) return;
        URL.revokeObjectURL(entry.url);
        selected.splice(index, 1);
        results.replaceChildren();
        renderPreviews();
        status.textContent = selected.length ? `${selected.length.toLocaleString('fa-IR')} عکس آمادهٔ بررسی است.` : '';
      });
      card.append(image, remove);
      previews.append(card);
    });
  }

  function addFiles(files) {
    if (busy) return;
    const rejected = [];
    for (const file of files) {
      if (!['image/jpeg', 'image/png', 'image/webp'].includes(file.type) || file.size > 5 * 1024 * 1024 || !file.size) {
        rejected.push('عکس‌ها باید JPEG، PNG یا WebP و کمتر از ۵ مگابایت باشند.');
        continue;
      }
      if (selected.some((entry) => entry.file.name === file.name && entry.file.size === file.size && entry.file.lastModified === file.lastModified)) continue;
      if (selected.length >= 5) { rejected.push('حداکثر ۵ عکس انتخاب کنید.'); break; }
      selected.push({ file, url: URL.createObjectURL(file) });
    }
    results.replaceChildren();
    renderPreviews();
    status.textContent = [`${selected.length.toLocaleString('fa-IR')} عکس آمادهٔ بررسی است.`, ...new Set(rejected)].join(' ');
  }

  input.addEventListener('change', () => { addFiles(input.files); input.value = ''; });
  const dropzone = document.getElementById('visualDropzone');
  dropzone.addEventListener('dragover', (event) => event.preventDefault());
  dropzone.addEventListener('drop', (event) => { event.preventDefault(); addFiles(event.dataTransfer.files); });

  function renderMatches(data, container) {
    if (!data.matches.length) {
      const empty = document.createElement('p');
      empty.className = 'visual-note';
      empty.textContent = 'نمونهٔ مشابه با شباهت کافی در کاتالوگ پیدا نشد. می‌توانید عکس واضح‌تری با پس‌زمینهٔ ساده امتحان کنید.';
      container.append(empty);
      return;
    }
    const note = document.createElement('p');
    note.className = 'visual-note';
    note.textContent = data.notice;
    container.append(note);
    for (const match of data.matches) {
      const card = document.createElement('article');
      card.className = 'visual-match';
      const image = document.createElement('img');
      image.src = match.image;
      image.alt = match.title;
      const content = document.createElement('div');
      const title = document.createElement('h3');
      title.textContent = match.title;
      const explanation = document.createElement('p');
      explanation.textContent = match.explanation;
      const specs = document.createElement('ul');
      for (const spec of match.specs.slice(0, 3)) {
        const item = document.createElement('li');
        item.textContent = `${spec.label}: ${spec.value}`;
        specs.append(item);
      }
      const score = document.createElement('p');
      score.textContent = `امتیاز شباهت: ${match.similarity.toFixed(3)} (از ۱− تا ۱؛ احتمال نیست)`;
      const details = document.createElement('button');
      details.type = 'button';
      details.className = 'text-gold text-sm';
      details.textContent = 'مشاهدهٔ نمونه';
      details.addEventListener('click', () => showProduct(match.id));
      content.append(title, explanation, specs, score, details);
      card.append(image, content);
      container.append(card);
    }
    const next = document.createElement('p');
    next.className = 'assessment-hint';
    next.textContent = `برای بررسی تکمیلی: ${data.next_photos.join('؛ ')}.`;
    container.append(next);
  }

  async function analyze() {
    if (busy || !selected.length) return;
    busy = true;
    input.disabled = true;
    renderPreviews();
    results.replaceChildren();
    const heading = document.createElement('h3');
    heading.className = 'assessment-heading';
    heading.textContent = 'نتیجهٔ بررسی عکس‌ها';
    results.append(heading);
    let succeeded = 0;
    try {
      for (const [index, entry] of selected.entries()) {
        status.textContent = `در حال بررسی عکس ${(index + 1).toLocaleString('fa-IR')} از ${selected.length.toLocaleString('fa-IR')}…`;
        const section = document.createElement('details');
        section.className = 'assessment-details';
        section.open = selected.length === 1;
        const summary = document.createElement('summary');
        summary.textContent = `عکس ${(index + 1).toLocaleString('fa-IR')}: ${entry.file.name} — در حال بررسی`;
        section.append(summary);
        results.append(section);
        const controller = new AbortController();
        const timeout = setTimeout(() => controller.abort(), 180000);
        try {
          const body = new FormData();
          body.append('image', entry.file);
          const response = await fetch('/api/visual-search', { method: 'POST', body, signal: controller.signal });
          const data = await response.json();
          if (!response.ok) throw new Error(data.error || 'بررسی عکس ناموفق بود.');
          renderMatches(data, section);
          summary.textContent = `عکس ${(index + 1).toLocaleString('fa-IR')}: ${entry.file.name} — ${data.matches.length ? data.matches.length.toLocaleString('fa-IR') + ' نمونهٔ مشابه' : 'نمونهٔ مشابه پیدا نشد'}`;
          if (!data.matches.length) section.open = true;
          succeeded++;
        } catch (error) {
          section.open = true;
          summary.textContent = `عکس ${(index + 1).toLocaleString('fa-IR')}: ${entry.file.name} — بررسی ناموفق`;
          const message = document.createElement('p');
          message.className = 'assessment-hint';
          message.textContent = error.name === 'AbortError' ? 'بررسی بیش از حد طول کشید؛ دوباره امتحان کنید.' : error.message;
          section.append(message);
        } finally {
          clearTimeout(timeout);
        }
      }
      status.textContent = `${succeeded.toLocaleString('fa-IR')} از ${selected.length.toLocaleString('fa-IR')} عکس بررسی شد؛ نتیجه پایین فرم است.`;
    } finally {
      busy = false;
      input.disabled = false;
      renderPreviews();
    }
  }
  window.visualReview = { hasImages: () => selected.length > 0, analyze };
  window.addEventListener('pagehide', () => selected.forEach((entry) => URL.revokeObjectURL(entry.url)));
})();
