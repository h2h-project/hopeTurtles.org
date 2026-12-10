/* /turtles/generate_control_tower — fills the bottle fields from a saved
   profile, then posts the form to /api/ecojoiner/generate (ecojoinerType
   "control_tower", generator/objects/control_tower.py) and lists the
   STL and SCAD downloads. */
(() => {
  const form = document.getElementById('cb-generate');
  const picker = document.querySelector('[data-cb-profile-picker]');
  if (!form || !picker) {
    return;
  }

  let profiles = [];
  try {
    profiles = JSON.parse(document.getElementById('cb-profiles')?.textContent || '[]');
  } catch {
    profiles = [];
  }

  const el = (id) => document.getElementById(id);
  const oneDecimal = (value) =>
    value === null || value === undefined || value === '' ? '' : String(Number(value));

  // Profile column → form field. Wall thickness and cut height aren't saved
  // in bottle profiles yet, so they're left for the user to fill in.
  const FIELD_MAP = [
    ['cb-brand', 'brand'],
    ['cb-volume', 'volume_ml'],
    ['cb-diameter', 'diameter_mm'],
    ['cb-height', 'height_mm'],
    ['cb-cap', 'cap_mm'],
    ['cb-collar', 'collar_mm'],
    ['cb-cap-height', 'cap_height_mm'],
    ['cb-top-tapper', 'top_tapper_mm'],
  ];

  const photoPreview = document.querySelector('[data-cb-photo-preview]');
  const photoPreviewImg = document.querySelector('[data-cb-photo-preview-img]');
  const showPhoto = (url) => {
    if (!photoPreview || !photoPreviewImg) return;
    photoPreview.hidden = !url;
    if (url) photoPreviewImg.src = url;
    else photoPreviewImg.removeAttribute('src');
  };

  const panelEl = (name) => document.querySelector(`.eco-panel[data-panel="${name}"]`);
  const setPanelOpen = (name, open) => {
    const panel = panelEl(name);
    if (panel) panel.open = open;
  };

  // Panels 1 and 2 swap their titles to name the chosen bottle
  // ("Alfamart 1.5L bottle selected"); the default title comes back for a
  // new bottle. A profile name that already ends in "bottle" isn't doubled.
  const titles = [...document.querySelectorAll('[data-cb-title]')].map((node) => ({
    node,
    plain: node.textContent,
    chosen: node.dataset.chosenTitle || '',
  }));
  const setTitles = (name) => {
    const clean = (name || '').trim().replace(/\s+bottle$/i, '');
    titles.forEach(({ node, plain, chosen }) => {
      node.textContent = clean && chosen ? chosen.replace('{name}', clean) : plain;
    });
  };

  picker.addEventListener('change', () => {
    picker.classList.remove('is-pulsing');
    const profile = profiles.find((p) => String(p.profile_id) === picker.value);
    FIELD_MAP.forEach(([id, key]) => {
      const input = el(id);
      if (!input) return;
      const value = profile ? profile[key] : '';
      input.value = key === 'brand' ? value || '' : oneDecimal(value);
    });
    showPhoto(profile?.bottle_photo_url);
    setTitles(profile ? profile.label || profile.brand : '');

    // A saved bottle is already measured: fold its two panels away and go
    // straight to choosing parts. A new bottle opens them to be filled in.
    setPanelOpen('bottle', !profile);
    setPanelOpen('specs', !profile);
    if (profile) setPanelOpen('components', true);
    panelEl(profile ? 'components' : 'bottle')?.scrollIntoView({
      behavior: 'smooth',
      block: 'start',
    });
  });

  const photoInput = el('cb-bottle-photo');
  if (photoInput) {
    photoInput.addEventListener('change', () => {
      const file = photoInput.files?.[0];
      if (file) showPhoto(URL.createObjectURL(file));
    });
  }

  let strings = {};
  try {
    strings = JSON.parse(document.getElementById('cb-i18n')?.textContent || '{}');
  } catch {
    strings = {};
  }
  const esc = (value) =>
    String(value ?? '').replace(
      /[&<>"']/g,
      (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c],
    );

  // File stem (see COMPONENT_FILES in generator/objects/control_tower.py) →
  // translated name; the server's English label is the fallback.
  const FILE_LABELS = [
    [/_hugger\.(scad|stl)$/, 'cbgen_part_hugger'],
    [/_control_cap\.(scad|stl)$/, 'cbgen_part_cap'],
    [/_bottom_plug\.(scad|stl)$/, 'cbgen_part_plug'],
    [/_ballast_tray\.(scad|stl)$/, 'cbgen_file_ballast_tray'],
    [/_ballast_lid\.(scad|stl)$/, 'cbgen_file_ballast_lid'],
    [/_board_a_curved\.(scad|stl)$/, 'cbgen_file_board_a'],
    [/_board_b\.(scad|stl)$/, 'cbgen_file_board_b'],
    [/_board_spacer\.(scad|stl)$/, 'cbgen_file_board_spacer'],
  ];
  const fileLabel = (file) => {
    const match = FILE_LABELS.find(([pattern]) => pattern.test(file.url || ''));
    return (match && strings[match[1]]) || file.label;
  };

  const results = el('cb-results');
  const submitBtn = el('cb-generate-btn');
  const submitHtml = submitBtn ? submitBtn.innerHTML : '';
  const setBusy = (busy) => {
    if (!submitBtn) return;
    submitBtn.disabled = busy;
    submitBtn.innerHTML = busy
      ? `<i class="fa-solid fa-circle-notch fa-spin" aria-hidden="true"></i> ${esc(strings.cbgen_generating)}`
      : submitHtml;
  };

  const showErrors = (errors) => {
    results.innerHTML = `
      <div class="eco-results__card eco-results__card--error" role="alert">
        <h3 class="eco-results__title">
          <i class="fa-solid fa-triangle-exclamation" aria-hidden="true"></i> ${esc(strings.cbgen_res_error_title)}
        </h3>
        <ul class="eco-results__errors">${errors.map((e) => `<li>${esc(e)}</li>`).join('')}</ul>
      </div>`;
    results.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
  };

  const showFiles = (data) => {
    const files = data.files || [];
    results.innerHTML = `
      <div class="eco-results__card">
        <h3 class="eco-results__subtitle">
          <i class="fa-solid fa-circle-check" aria-hidden="true"></i> ${esc(strings.gen_res_ready_title)}
        </h3>
        <p class="eco-results__lede">${esc(strings.cbgen_res_ready_lede)}</p>
        <ul class="eco-results__files">
          ${files
            .map(
              (f) => `<li>
                <a href="${esc(f.url)}" download>
                  <span class="eco-results__format">${esc(f.format)}</span>
                  <span>${esc(fileLabel(f))}</span>
                  <i class="fa-solid fa-download" aria-hidden="true"></i>
                </a>
              </li>`,
            )
            .join('')}
        </ul>
        <p class="eco-results__notice">${esc(strings.gen_res_retention)}</p>
      </div>`;
    results.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
  };

  const checkedValues = (name) =>
    [...form.querySelectorAll(`input[name="${name}"]:checked`)].map((input) => input.value);

  form.addEventListener('submit', async (event) => {
    event.preventDefault();
    const payload = {
      ecojoinerType: 'control_tower',
      brand: el('cb-brand')?.value,
      diameter: el('cb-diameter')?.value,
      height: el('cb-height')?.value,
      cap: el('cb-cap')?.value,
      collar: el('cb-collar')?.value,
      capHeight: el('cb-cap-height')?.value,
      topTapper: el('cb-top-tapper')?.value,
      clearance: el('cb-clearance')?.value,
      components: checkedValues('components'),
      formats: checkedValues('formats'),
    };

    setBusy(true);
    results.innerHTML = '';
    try {
      const response = await fetch('/api/ecojoiner/generate', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      });
      const body = await response.json().catch(() => ({}));
      if (response.ok && body.success) showFiles(body.data);
      else showErrors(body.errors || [body.message || `HTTP ${response.status}`]);
    } catch (error) {
      showErrors([error.message]);
    } finally {
      setBusy(false);
    }
  });
})();
