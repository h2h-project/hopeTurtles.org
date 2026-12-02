/* /turtles/generate_control_tower — form layout only for now. Fills the
   bottle fields from a saved profile; generation is not wired up yet (the
   next step is driving turtle_body's control-tower SCAD modules). */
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

  const pending = document.querySelector('[data-cb-pending]');
  form.addEventListener('submit', (event) => {
    event.preventDefault();
    if (pending) pending.hidden = false;
  });
})();
