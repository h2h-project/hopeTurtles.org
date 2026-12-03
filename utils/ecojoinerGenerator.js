// Bridge between the turtle generate form and generator/generate_exports.py,
// the Python dispatcher whose object modules (generator/objects/*.py) own all
// geometry, validation and file writing. Node maps form fields onto each
// object's inputs, runs the script, and hands the manifest back to the
// frontend. Geometry itself is downstream of ../turtle_body/lib/params.scad —
// see CLAUDE.md "Turtle Generator".
import crypto from 'crypto';
import fs from 'fs/promises';
import { constants as fsConstants } from 'fs';
import os from 'os';
import path from 'path';
import { execFile } from 'child_process';
import { promisify } from 'util';
import { config } from '../config/env.js';

const execFileAsync = promisify(execFile);

const { ecojoiner } = config;

// Formats the Python generator can currently write.
const SUPPORTED_FORMATS = ['pdf', 'scad', 'svg', 'dxf'];

// One part list per object type, kept alongside each object's own
// PART_QUANTITIES in generator/objects/<type>.py so the confirmation screen
// can show what the user is about to cut (picked by manifest.object_type in
// runGenerator() below). `key` lets the page show a translated part name
// (locale key `gen_part_<key>`) and fall back to the English `part` when a
// language has not been filled in.
export const PART_QUANTITIES_BY_TYPE = {
  '6fc': [
    { key: 'long_john', part: 'Long John', quantity: 6 },
    { key: 'little_john', part: 'Little John', quantity: 5 },
    { key: 'master_john', part: 'Master John', quantity: 1 },
    { key: 'final_key', part: 'Final Key', quantity: 4 }
    // turtle_body v7.0.0: each Little/Master John end carries one centred M5
    // clamp screw + acorn nut and one centred bare M5 collar-lock screw
    // (hardware, not cut). The Pressers went in v5.0.0.
  ],
  fin: [
    { key: 'rear_fin', part: 'Rear Fin', quantity: 1 },
    { key: 'bottle_holder_shaft', part: 'Bottle Holder Shaft', quantity: 2 },
    { key: 'solar_panel_holder', part: 'Solar Panel Holder', quantity: 1 }
    // The v7.3.0 front solar holder was removed in turtle_body v7.9.0.
  ],
  ballast: [
    { key: 'ballast_bottom_board', part: 'Ballast Bottom Board', quantity: 1 },
    { key: 'core_slat', part: 'Core Slat', quantity: 2 },
    { key: 'ballast_lock_foot', part: 'Ballast Lock Foot', quantity: 2 },
    { key: 'bottom_ballast_fin', part: 'Bottom Ballast Fin', quantity: 1 }
  ],
  sails: [
    // turtle_body v6.0.0: the top crossbar is two halves on a centre connector.
    { key: 'top_sail_bar_half', part: 'Top Sail Bar Half', quantity: 2 },
    { key: 'sail_crossbar_connector', part: 'Sail Crossbar Connector', quantity: 1 },
    { key: 'sail_batten', part: 'Sail Batten', quantity: 2 },
    { key: 'non_sail_batten', part: 'Non-sail Batten', quantity: 2 },
    { key: 'bottom_sail_bar', part: 'Bottom Sail Bar', quantity: 2 },
    { key: 'joint_strengthener', part: 'Joint Strengthener', quantity: 2 },
    { key: 'c_end_piece', part: 'C End Piece', quantity: 2 }
  ],
  sail_cutout: [
    // One shape, cut twice — the second sail is the same outline rotated
    // 180deg in-plane, not a mirror (see generator/objects/sail_cutout.py).
    { key: 'sail', part: 'Sail', quantity: 2 }
  ],
  head_fin: [
    { key: 'head_fin', part: 'Head Fin', quantity: 1 },
    { key: 'head_fin_slat', part: 'Head Fin Slat', quantity: 2 }
  ],
  // 3D-printed; the board sandwich (boards + spacer) is wood but can be
  // printed instead. The page generates only the
  // components the builder switched on, so this is the full set.
  control_tower: [
    { key: 'turtle_cage', part: 'Turtle Cage', quantity: 1 },
    { key: 'control_cap', part: 'Control Cap', quantity: 1 },
    { key: 'bottom_plug', part: 'Bottom Plug', quantity: 1 },
    { key: 'ballast_container_tray', part: 'Ballast Container Tray', quantity: 1 },
    { key: 'ballast_container_lid', part: 'Ballast Container Lid', quantity: 1 },
    { key: 'board_a', part: 'Board A (curved edges)', quantity: 1 },
    { key: 'board_b', part: 'Board B', quantity: 1 },
    { key: 'board_spacer', part: 'Board Spacer', quantity: 1 }
  ]
};

// Same idea for the download labels, which the Python script writes in English.
const FILE_LABEL_KEYS = [
  [/_carpenter_sheet\.pdf$/, 'gen_file_pdf'],
  [/_full_set_1to1\.svg$/, 'gen_file_svg_full'],
  [/_one_each_1to1\.svg$/, 'gen_file_svg_one'],
  [/_full_set_1to1\.dxf$/, 'gen_file_dxf_full'],
  [/_one_each_1to1\.dxf$/, 'gen_file_dxf_one'],
  [/\.scad$/, 'gen_file_scad']
];

const labelKeyFor = (url = '') => {
  const match = FILE_LABEL_KEYS.find(([pattern]) => pattern.test(url));
  return match ? match[1] : null;
};

export class EcojoinerRequestError extends Error {
  constructor(message, errors = []) {
    super(message);
    this.name = 'EcojoinerRequestError';
    this.status = 422;
    this.errors = errors.length ? errors : [message];
  }
}

const isTruthy = (value) =>
  value === true || value === 'true' || value === 'on' || value === 1 || value === '1';

// Numbers arrive as strings from a form post and as numbers from JSON.
const toNumber = (value) => {
  if (value === null || value === undefined || value === '') return null;
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed : NaN;
};

/**
 * Translate the frontend form body into the snake_case inputs the Python
 * generator expects. Throws EcojoinerRequestError for malformed requests only —
 * every dimensional rule (ranges, geometry, material margins) belongs to
 * validate_inputs() in the Python script, which stays the single source of truth.
 *
 * Dispatches on ecojoinerType: the "Fin Attachment", "Ballast Attachment"
 * and "Sail Frame" objects each have a different set of required fields and
 * Python inputs from the default 6FC ecojoiner, so they get their own mappers
 * rather than one function trying to branch throughout.
 */
const FIELD_MAPPERS = {
  fin: (body) => mapBackFinFields(body),
  ballast: (body) => mapBallastFields(body),
  sails: (body) => mapSailsFields(body),
  sail_cutout: (body) => mapSailCutoutFields(body),
  head_fin: (body) => mapHeadFinFields(body),
  control_tower: (body) => mapControlTowerFields(body)
};

export const mapFormFields = (body = {}) =>
  (FIELD_MAPPERS[body.ecojoinerType] || mapSixFcFields)(body);

const mapSixFcFields = (body = {}) => {
  const errors = [];

  const required = {
    brand: body.brand,
    volume: body.volume,
    diameter: body.diameter,
    cap: body.cap,
    collar: body.collar,
    topTapper: body.topTapper,
    thickness: body.thickness
  };

  const brand = String(required.brand ?? '').trim();
  if (!brand) errors.push('Please tell us the bottle brand.');
  if (brand.length > 60) errors.push('Bottle brand must be 60 characters or fewer.');

  const numbers = {};
  for (const key of ['volume', 'diameter', 'cap', 'collar', 'topTapper', 'thickness']) {
    const parsed = toNumber(required[key]);
    if (parsed === null) {
      errors.push(`Missing value: ${key}.`);
    } else if (Number.isNaN(parsed)) {
      errors.push(`${key} must be a number.`);
    } else {
      numbers[key] = parsed;
    }
  }

  // Optional advanced overrides. The Python defaults apply when absent.
  const optional = {};
  for (const [field, target] of [
    ['screwDiameter', 'screw_diameter'],
    ['fitClearance', 'fit_clearance'],
    ['portAllowance', 'port_allowance'],
    ['portLength', 'port_length'],
    ['portFitMm', 'port_fit_mm'],
    // Not a 6FC sizing input -- only checked against the cut parts' widths.
    ['boardMaxWidth', 'board_max_width']
  ]) {
    const parsed = toNumber(body[field]);
    if (parsed === null) continue;
    if (Number.isNaN(parsed)) {
      errors.push(`${field} must be a number.`);
    } else {
      optional[target] = parsed;
    }
  }

  // Fabrication checkboxes → generator formats.
  const formats = new Set();
  if (isTruthy(body.fabCarpentry)) formats.add('pdf');
  if (isTruthy(body.fab3d)) formats.add('scad');
  if (isTruthy(body.fabSvg)) formats.add('svg');
  if (isTruthy(body.fabDxf)) formats.add('dxf');
  if (!formats.size) errors.push('Choose at least one fabrication format.');

  if (errors.length) {
    throw new EcojoinerRequestError('Please check the form values.', errors);
  }

  return {
    inputs: {
      object_type: '6fc',
      bottle_brand: brand,
      // The form collects millilitres; the generator works in litres.
      bottle_volume_l: numbers.volume / 1000,
      port_height: numbers.diameter, // bottle body diameter
      cap_diameter: numbers.cap,
      collar_diameter: numbers.collar,
      taper_height: numbers.topTapper, // port length = taper height + allowance
      slat_thickness: numbers.thickness,
      formats: SUPPORTED_FORMATS.filter((format) => formats.has(format)),
      ...optional
    },
    // Not generator inputs, but worth echoing back so the page can show the
    // full picture on the confirmation screen.
    context: {
      bottleHeight: toNumber(body.height),
      bottomTapper: toNumber(body.bottomTapper),
      capHeight: toNumber(body.capHeight),
      material: body.material ? String(body.material) : null,
      ecojoinerType: body.ecojoinerType ? String(body.ecojoinerType) : null,
      boardMaxWidth: toNumber(body.boardMaxWidth),
      solarPanelWidth: toNumber(body.solarPanelWidth),
      solarPanelThickness: toNumber(body.solarPanelThickness),
      solarPanelHeight: toNumber(body.solarPanelHeight)
    },
    notices: []
  };
};

// Fin Attachment: a different set of required bottle/board/solar-panel
// fields from the 6FC ecojoiner (no collar/top-tapper/bottom-tapper — those
// are port-fit specific to the 6FC's John boards). Only "present and
// numeric" is checked here; generator/objects/back_fin.py::validate_inputs()
// stays the single source of dimensional/geometric truth, same as 6FC.
const mapBackFinFields = (body = {}) => {
  const errors = [];

  const required = {
    brand: body.brand,
    diameter: body.diameter,
    cap: body.cap,
    thickness: body.thickness,
    height: body.height,
    capHeight: body.capHeight,
    boardMaxWidth: body.boardMaxWidth,
    solarPanelWidth: body.solarPanelWidth,
    solarPanelThickness: body.solarPanelThickness,
    solarPanelHeight: body.solarPanelHeight
  };

  const brand = String(required.brand ?? '').trim();
  if (!brand) errors.push('Please tell us the bottle brand.');
  if (brand.length > 60) errors.push('Bottle brand must be 60 characters or fewer.');

  const numbers = {};
  for (const key of [
    'diameter',
    'cap',
    'thickness',
    'height',
    'capHeight',
    'boardMaxWidth',
    'solarPanelWidth',
    'solarPanelThickness',
    'solarPanelHeight'
  ]) {
    const parsed = toNumber(required[key]);
    if (parsed === null) {
      errors.push(`Missing value: ${key}.`);
    } else if (Number.isNaN(parsed)) {
      errors.push(`${key} must be a number.`);
    } else {
      numbers[key] = parsed;
    }
  }

  // "Adjust connection" (Panel 5): the fin's green shafts sit against the
  // Ecojoiner's Little Johns, which are cut to bottle diameter + this offset,
  // so the shaft gap and hole positions must follow it too.
  const optional = {};
  const portFitMm = toNumber(body.portFitMm);
  if (portFitMm !== null) {
    if (Number.isNaN(portFitMm)) errors.push('portFitMm must be a number.');
    else optional.port_fit_mm = portFitMm;
  }
  // Top taper (turtle_body v7.0.0): sets the Ecojoiner port length, and so
  // where the shaft's collar-lock hole sits. Optional; Python defaults to 62.
  const finTaper = toNumber(body.topTapper);
  if (finTaper !== null) {
    if (Number.isNaN(finTaper)) errors.push('topTapper must be a number.');
    else optional.taper_height = finTaper;
  }

  // Fabrication checkboxes → generator formats.
  const formats = new Set();
  if (isTruthy(body.fabCarpentry)) formats.add('pdf');
  if (isTruthy(body.fab3d)) formats.add('scad');
  if (isTruthy(body.fabSvg)) formats.add('svg');
  if (isTruthy(body.fabDxf)) formats.add('dxf');
  if (!formats.size) errors.push('Choose at least one fabrication format.');

  if (errors.length) {
    throw new EcojoinerRequestError('Please check the form values.', errors);
  }

  return {
    inputs: {
      object_type: 'fin',
      bottle_brand: brand,
      bottle_diameter: numbers.diameter,
      cap_diameter: numbers.cap,
      wood_thickness: numbers.thickness,
      bottle_height: numbers.height,
      cap_height: numbers.capHeight,
      fin_board_width: numbers.boardMaxWidth,
      solar_panel_width: numbers.solarPanelWidth,
      solar_panel_thickness: numbers.solarPanelThickness,
      solar_panel_height: numbers.solarPanelHeight,
      formats: SUPPORTED_FORMATS.filter((format) => formats.has(format)),
      ...optional
    },
    // Not generator inputs, but worth echoing back so the page can show the
    // full picture on the confirmation screen.
    context: {
      material: body.material ? String(body.material) : null,
      ecojoinerType: 'fin'
    },
    notices: []
  };
};

// Ballast Attachment: reuses the exact same bottle/board fields as the Fin
// Attachment (no collar/top-tapper/bottom-tapper, no solar panel dims), plus
// the top-tapper height (already collected for the 6FC ecojoiner) since the
// ballast core slat's neck shoulder is derived from it - see
// generator/objects/ballast.py::derive_dimensions()'s port_length, which is
// computed the same way the 6FC ecojoiner derives its own port_length.
const mapBallastFields = (body = {}) => {
  const errors = [];

  const required = {
    brand: body.brand,
    diameter: body.diameter,
    cap: body.cap,
    thickness: body.thickness,
    height: body.height,
    capHeight: body.capHeight,
    boardMaxWidth: body.boardMaxWidth,
    topTapper: body.topTapper
  };

  const brand = String(required.brand ?? '').trim();
  if (!brand) errors.push('Please tell us the bottle brand.');
  if (brand.length > 60) errors.push('Bottle brand must be 60 characters or fewer.');

  const numbers = {};
  for (const key of ['diameter', 'cap', 'thickness', 'height', 'capHeight', 'boardMaxWidth', 'topTapper']) {
    const parsed = toNumber(required[key]);
    if (parsed === null) {
      errors.push(`Missing value: ${key}.`);
    } else if (Number.isNaN(parsed)) {
      errors.push(`${key} must be a number.`);
    } else {
      numbers[key] = parsed;
    }
  }

  // Optional advanced overrides, same tier as 6FC's own (not exposed on the
  // form). The Python default applies when absent.
  const optional = {};
  for (const [field, target] of [
    ['portAllowance', 'port_allowance'],
    ['portLength', 'port_length'],
    // "Adjust connection" (Panel 5): the green slats bolt against the
    // Little Johns, cut to bottle diameter + this offset.
    ['portFitMm', 'port_fit_mm']
  ]) {
    const parsed = toNumber(body[field]);
    if (parsed === null) continue;
    if (Number.isNaN(parsed)) {
      errors.push(`${field} must be a number.`);
    } else {
      optional[target] = parsed;
    }
  }

  // Fabrication checkboxes → generator formats.
  const formats = new Set();
  if (isTruthy(body.fabCarpentry)) formats.add('pdf');
  if (isTruthy(body.fab3d)) formats.add('scad');
  if (isTruthy(body.fabSvg)) formats.add('svg');
  if (isTruthy(body.fabDxf)) formats.add('dxf');
  if (!formats.size) errors.push('Choose at least one fabrication format.');

  if (errors.length) {
    throw new EcojoinerRequestError('Please check the form values.', errors);
  }

  return {
    inputs: {
      object_type: 'ballast',
      bottle_brand: brand,
      bottle_diameter: numbers.diameter,
      cap_diameter: numbers.cap,
      wood_thickness: numbers.thickness,
      bottle_height: numbers.height,
      cap_height: numbers.capHeight,
      fin_board_width: numbers.boardMaxWidth,
      taper_height: numbers.topTapper,
      formats: SUPPORTED_FORMATS.filter((format) => formats.has(format)),
      ...optional
    },
    // Not generator inputs, but worth echoing back so the page can show the
    // full picture on the confirmation screen.
    context: {
      material: body.material ? String(body.material) : null,
      ecojoinerType: 'ballast'
    },
    notices: []
  };
};

// Sail Frame: reuses the same bottle/board fields as the Fin and Ballast
// Attachments (see generator/objects/sails.py::DEFAULTS - all of these are
// real inputs to generate_sails.build_scad(), not just wood_thickness/
// bottle_diameter). As of 2026-09-08 the object writes SVG/DXF/PDF as well
// as SCAD (generator/SYNC_PLAN.md item S-3, completed), so format selection
// works the same way as fin/ballast now.
const mapSailsFields = (body = {}) => {
  const errors = [];

  const required = {
    brand: body.brand,
    diameter: body.diameter,
    cap: body.cap,
    collar: body.collar,
    thickness: body.thickness,
    height: body.height,
    capHeight: body.capHeight,
    topTapper: body.topTapper,
    bottomTapper: body.bottomTapper
  };

  const brand = String(required.brand ?? '').trim();
  if (!brand) errors.push('Please tell us the bottle brand.');
  if (brand.length > 60) errors.push('Bottle brand must be 60 characters or fewer.');

  const numbers = {};
  for (const key of ['diameter', 'cap', 'collar', 'thickness', 'height', 'capHeight', 'topTapper', 'bottomTapper']) {
    const parsed = toNumber(required[key]);
    if (parsed === null) {
      errors.push(`Missing value: ${key}.`);
    } else if (Number.isNaN(parsed)) {
      errors.push(`${key} must be a number.`);
    } else {
      numbers[key] = parsed;
    }
  }

  // Fabrication checkboxes → generator formats.
  const formats = new Set();
  if (isTruthy(body.fabCarpentry)) formats.add('pdf');
  if (isTruthy(body.fab3d)) formats.add('scad');
  if (isTruthy(body.fabSvg)) formats.add('svg');
  if (isTruthy(body.fabDxf)) formats.add('dxf');
  if (!formats.size) errors.push('Choose at least one fabrication format.');

  if (errors.length) {
    throw new EcojoinerRequestError('Please check the form values.', errors);
  }

  return {
    inputs: {
      object_type: 'sails',
      bottle_brand: brand,
      bottle_diameter: numbers.diameter,
      cap_diameter: numbers.cap,
      collar_diameter: numbers.collar,
      wood_thickness: numbers.thickness,
      bottle_height: numbers.height,
      cap_height: numbers.capHeight,
      top_dome_height: numbers.topTapper,
      bottom_dome_height: numbers.bottomTapper,
      formats: SUPPORTED_FORMATS.filter((format) => formats.has(format)),
      // Optional: only checked against the wooden parts' widths.
      ...(Number.isFinite(toNumber(body.boardMaxWidth)) ? { board_max_width: toNumber(body.boardMaxWidth) } : {})
    },
    context: {
      material: body.material ? String(body.material) : null,
      ecojoinerType: 'sails'
    },
    notices: []
  };
};

// Head Fin (turtle_body v5.8.0+; tested and kept, 2026-11-28): the front fin and its two
// bottle-holder slats. Same bottle/board fields as the Fin Attachment minus
// the cap diameter and solar panel - see generator/objects/head_fin.py. The
// slats bolt against the front port's Little Johns, so like the rear fin they
// follow the "Adjust connection" offset (portFitMm).
const mapHeadFinFields = (body = {}) => {
  const errors = [];

  const required = {
    brand: body.brand,
    diameter: body.diameter,
    thickness: body.thickness,
    height: body.height,
    capHeight: body.capHeight,
    boardMaxWidth: body.boardMaxWidth
  };

  const brand = String(required.brand ?? '').trim();
  if (!brand) errors.push('Please tell us the bottle brand.');
  if (brand.length > 60) errors.push('Bottle brand must be 60 characters or fewer.');

  const numbers = {};
  for (const key of ['diameter', 'thickness', 'height', 'capHeight', 'boardMaxWidth']) {
    const parsed = toNumber(required[key]);
    if (parsed === null) {
      errors.push(`Missing value: ${key}.`);
    } else if (Number.isNaN(parsed)) {
      errors.push(`${key} must be a number.`);
    } else {
      numbers[key] = parsed;
    }
  }

  const optional = {};
  const portFitMm = toNumber(body.portFitMm);
  if (portFitMm !== null) {
    if (Number.isNaN(portFitMm)) errors.push('portFitMm must be a number.');
    else optional.port_fit_mm = portFitMm;
  }
  // Top taper (turtle_body v7.0.0): sets where the slats' collar-lock hole sits.
  const headTaper = toNumber(body.topTapper);
  if (headTaper !== null) {
    if (Number.isNaN(headTaper)) errors.push('topTapper must be a number.');
    else optional.taper_height = headTaper;
  }

  // Fabrication checkboxes → generator formats.
  const formats = new Set();
  if (isTruthy(body.fabCarpentry)) formats.add('pdf');
  if (isTruthy(body.fab3d)) formats.add('scad');
  if (isTruthy(body.fabSvg)) formats.add('svg');
  if (isTruthy(body.fabDxf)) formats.add('dxf');
  if (!formats.size) errors.push('Choose at least one fabrication format.');

  if (errors.length) {
    throw new EcojoinerRequestError('Please check the form values.', errors);
  }

  return {
    inputs: {
      object_type: 'head_fin',
      bottle_brand: brand,
      bottle_diameter: numbers.diameter,
      wood_thickness: numbers.thickness,
      bottle_height: numbers.height,
      cap_height: numbers.capHeight,
      fin_board_width: numbers.boardMaxWidth,
      formats: SUPPORTED_FORMATS.filter((format) => formats.has(format)),
      ...optional
    },
    context: {
      material: body.material ? String(body.material) : null,
      ecojoinerType: 'head_fin'
    },
    notices: []
  };
};

// Sail Cutout: the flat 1:1 sail-membrane pattern (PDF/SVG only — it isn't a
// sawn wooden part, so it doesn't offer the 3D/CNC formats). Same required
// bottle/board fields as the Sail Frame object above (they feed the same
// derivation chain in generator/objects/sails.py, which
// generator/objects/sail_cutout.py delegates to for the trapezoid's corner
// radii/height — see that module's docstring).
const mapSailCutoutFields = (body = {}) => {
  const errors = [];

  const required = {
    brand: body.brand,
    diameter: body.diameter,
    cap: body.cap,
    collar: body.collar,
    thickness: body.thickness,
    height: body.height,
    capHeight: body.capHeight,
    topTapper: body.topTapper,
    bottomTapper: body.bottomTapper
  };

  const brand = String(required.brand ?? '').trim();
  if (!brand) errors.push('Please tell us the bottle brand.');
  if (brand.length > 60) errors.push('Bottle brand must be 60 characters or fewer.');

  const numbers = {};
  for (const key of ['diameter', 'cap', 'collar', 'thickness', 'height', 'capHeight', 'topTapper', 'bottomTapper']) {
    const parsed = toNumber(required[key]);
    if (parsed === null) {
      errors.push(`Missing value: ${key}.`);
    } else if (Number.isNaN(parsed)) {
      errors.push(`${key} must be a number.`);
    } else {
      numbers[key] = parsed;
    }
  }

  // Fabrication checkboxes → generator formats. Only PDF/SVG are meaningful
  // here (no SCAD/DXF — see generator/objects/sail_cutout.py::SUPPORTED_FORMATS),
  // so fab3d/fabDxf are ignored rather than surfaced as a silent no-op file.
  const formats = new Set();
  if (isTruthy(body.fabCarpentry)) formats.add('pdf');
  if (isTruthy(body.fabSvg)) formats.add('svg');
  if (!formats.size) errors.push('Choose at least one fabrication format.');

  if (errors.length) {
    throw new EcojoinerRequestError('Please check the form values.', errors);
  }

  return {
    inputs: {
      object_type: 'sail_cutout',
      bottle_brand: brand,
      bottle_diameter: numbers.diameter,
      cap_diameter: numbers.cap,
      collar_diameter: numbers.collar,
      wood_thickness: numbers.thickness,
      bottle_height: numbers.height,
      cap_height: numbers.capHeight,
      top_dome_height: numbers.topTapper,
      bottom_dome_height: numbers.bottomTapper,
      formats: Array.from(formats)
    },
    context: {
      material: body.material ? String(body.material) : null,
      ecojoinerType: 'sail_cutout'
    },
    notices: []
  };
};

// Control tower (/turtles/generate_control_tower): 3D-printed parts, one file
// set per chosen component (generator/objects/control_tower.py). Only the plug's
// mouth and the ballast container follow the bottle; the rest is sized to the
// PVC pipe. Height is optional (it only reaches the ballast container).
const CONTROL_TOWER_COMPONENTS = ['cage', 'cap', 'plug', 'ballast', 'boards'];
// STL is prebuilt for the pipe-sized parts; the generator falls back to SCAD for the rest.
const CONTROL_TOWER_FORMATS = ['scad', 'stl'];

const mapControlTowerFields = (body = {}) => {
  const errors = [];

  const brand = String(body.brand ?? '').trim();
  if (!brand) errors.push('Please tell us the bottle brand.');
  if (brand.length > 60) errors.push('Bottle brand must be 60 characters or fewer.');

  const numbers = {};
  for (const key of ['diameter', 'cap', 'collar', 'capHeight', 'topTapper']) {
    const parsed = toNumber(body[key]);
    if (parsed === null) errors.push(`Missing value: ${key}.`);
    else if (Number.isNaN(parsed)) errors.push(`${key} must be a number.`);
    else numbers[key] = parsed;
  }

  const optional = {};
  const height = toNumber(body.height);
  if (height !== null) {
    if (Number.isNaN(height)) errors.push('height must be a number.');
    else optional.bottle_height = height;
  }
  const clearance = toNumber(body.clearance);
  if (clearance !== null) {
    if (Number.isNaN(clearance)) errors.push('clearance must be a number.');
    else optional.print_clearance = clearance;
  }

  const asList = (value) => (Array.isArray(value) ? value : value ? [value] : []).map(String);
  const components = CONTROL_TOWER_COMPONENTS.filter((c) => asList(body.components).includes(c));
  if (!components.length) errors.push('Choose at least one component.');

  const formats = CONTROL_TOWER_FORMATS.filter((f) => asList(body.formats).includes(f));
  if (!formats.length) errors.push('Choose at least one file format.');

  if (errors.length) {
    throw new EcojoinerRequestError('Please check the form values.', errors);
  }

  return {
    inputs: {
      object_type: 'control_tower',
      bottle_brand: brand,
      bottle_diameter: numbers.diameter,
      cap_diameter: numbers.cap,
      collar_diameter: numbers.collar,
      cap_height: numbers.capHeight,
      taper_height: numbers.topTapper,
      components,
      formats,
      ...optional
    },
    context: { ecojoinerType: 'control_tower' },
    notices: []
  };
};

// The Python slugifier strips brand text to [a-z0-9-], but assert containment
// here too: nothing derived from user input may escape the exports directory.
const assertInsideExports = (jobSlug) => {
  const root = path.resolve(ecojoiner.exportsDir);
  const resolved = path.resolve(root, jobSlug || '');
  if (resolved !== root && !resolved.startsWith(root + path.sep)) {
    throw new Error(`Refusing job slug outside the exports directory: ${jobSlug}`);
  }
  return resolved;
};

/**
 * Run the generator. With `dryRun` it validates and returns derived dimensions
 * without touching the disk; otherwise it writes one job folder under
 * public/ecojoiner_exports/ and returns the manifest.
 */
// The Python generator only ships translations for these; any other site
// language falls back to English there too, but resolving it here avoids
// shipping an unsupported code through at all.
const SUPPORTED_PDF_LANGS = ['en', 'id', 'tr'];

export const runGenerator = async (body, { dryRun = false, lang = 'en' } = {}) => {
  const { inputs, context, notices } = mapFormFields(body);

  const payload = {
    ...inputs,
    job_id: dryRun ? '' : crypto.randomBytes(4).toString('hex'),
    lang: SUPPORTED_PDF_LANGS.includes(lang) ? lang : 'en'
  };

  // User values travel in a temp JSON file, never as argv, so no form text can
  // ever be interpreted as a command-line option or a path.
  const tmpPath = path.join(
    os.tmpdir(),
    `ecojoiner-${crypto.randomBytes(8).toString('hex')}.json`
  );
  await fs.writeFile(tmpPath, JSON.stringify(payload), { encoding: 'utf-8', mode: 0o600 });

  const args = [
    ecojoiner.script,
    '--json',
    tmpPath,
    '--output-dir',
    ecojoiner.exportsDir,
    '--public-url-prefix',
    ecojoiner.urlPrefix,
    '--font-dir',
    ecojoiner.fontDir
  ];
  if (dryRun) args.push('--dry-run');

  let stdout;
  try {
    if (!dryRun) {
      await fs.mkdir(ecojoiner.exportsDir, { recursive: true });
    }
    ({ stdout } = await execFileAsync(ecojoiner.python, args, {
      cwd: ecojoiner.rootDir,
      timeout: ecojoiner.timeoutMs,
      maxBuffer: 8 * 1024 * 1024
    }));
  } catch (error) {
    // Exit code 2 means the script rejected the inputs and still printed a
    // manifest describing why. Anything else is a genuine failure.
    if (error.code === 2 && error.stdout) {
      stdout = error.stdout;
    } else {
      const detail = error.stderr || error.message || '';
      console.error('Ecojoiner generator failed:', detail);
      // The reportlab import is guarded inside the script, so a missing install
      // only shows up here, when the PDF is written — long after validation
      // succeeded. Name it explicitly instead of returning a generic failure.
      if (/ReportLab is not installed/i.test(detail)) {
        throw new Error(
          'The PDF generator is not installed on this server. Run `npm run generator:setup` and restart.'
        );
      }
      if (/ezdxf is not installed/i.test(detail)) {
        throw new Error(
          'The DXF generator is not installed on this server. Run `npm run generator:setup` and restart.'
        );
      }
      if (error.code === 'ENOENT') {
        throw new Error(`Python interpreter not found: ${ecojoiner.python}`);
      }
      if (/EACCES|Permission denied/i.test(detail)) {
        throw new Error('The server cannot write to the ecojoiner exports directory.');
      }
      throw new Error('The Ecojoiner generator could not be run.');
    }
  } finally {
    await fs.rm(tmpPath, { force: true });
  }

  let manifest;
  try {
    manifest = JSON.parse(stdout);
  } catch {
    console.error('Ecojoiner generator returned unparseable output:', stdout?.slice(0, 500));
    throw new Error('The Ecojoiner generator returned an unexpected response.');
  }

  if (!manifest.ok) {
    throw new EcojoinerRequestError(
      'These measurements will not make a working ecojoiner.',
      manifest.errors || []
    );
  }

  assertInsideExports(manifest.job_slug);

  return {
    ...manifest,
    files: (manifest.files || []).map((file) => ({
      ...file,
      label_key: manifest.object_type === 'control_tower' ? null : labelKeyFor(file.url)
    })),
    parts: PART_QUANTITIES_BY_TYPE[manifest.object_type] || PART_QUANTITIES_BY_TYPE['6fc'],
    context,
    notices
  };
};

/**
 * Boot-time probe. Validation runs fine without reportlab/ezdxf and only the
 * PDF/DXF write fails, so an unhealthy install would otherwise stay invisible
 * until a visitor pressed "generate". Warns rather than throws — SCAD and SVG
 * still work, and the site should not refuse to start over this.
 */
export const checkGeneratorHealth = async () => {
  try {
    await execFileAsync(ecojoiner.python, ['-c', 'import reportlab'], { timeout: 10000 });
  } catch {
    console.warn(
      `⚠️  Ecojoiner PDF generation is unavailable: ${ecojoiner.python} cannot import reportlab.\n` +
        '   Run `npm run generator:setup` (or set ECOJOINER_PYTHON) and restart.'
    );
    return false;
  }

  try {
    await execFileAsync(ecojoiner.python, ['-c', 'import ezdxf'], { timeout: 10000 });
  } catch {
    console.warn(
      `⚠️  Ecojoiner DXF generation is unavailable: ${ecojoiner.python} cannot import ezdxf.\n` +
        '   Run `npm run generator:setup` (or set ECOJOINER_PYTHON) and restart.'
    );
    return false;
  }

  try {
    await fs.mkdir(ecojoiner.exportsDir, { recursive: true });
    await fs.access(ecojoiner.exportsDir, fsConstants.W_OK);
  } catch {
    console.warn(`⚠️  Ecojoiner exports directory is not writable: ${ecojoiner.exportsDir}`);
    return false;
  }

  return true;
};

export default {
  runGenerator,
  mapFormFields,
  checkGeneratorHealth,
  PART_QUANTITIES_BY_TYPE,
  EcojoinerRequestError
};
