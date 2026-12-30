import { readFileSync, writeFileSync } from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const root = path.dirname(fileURLToPath(import.meta.url));
const iconCache = new Map();

function esc(value) {
  return String(value).replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('>', '&gt;').replaceAll('"', '&quot;');
}

function embeddedIcon(name, x, y, size, prefix) {
  let source = iconCache.get(name);
  if (!source) {
    source = readFileSync(path.join(root, 'icons', name), 'utf8');
    iconCache.set(name, source);
  }
  const match = source.match(/<svg\b([^>]*)>([\s\S]*?)<\/svg>/i);
  if (!match) throw new Error(`Could not parse Azure icon: ${name}`);
  const viewBox = match[1].match(/viewBox="([^"]+)"/i)?.[1];
  if (!viewBox) throw new Error(`Icon has no viewBox: ${name}`);
  let contents = match[2];
  const ids = [...contents.matchAll(/\bid="([^"]+)"/g)].map((item) => item[1]);
  for (const id of ids) {
    contents = contents.replaceAll(`id="${id}"`, `id="${prefix}-${id}"`);
    contents = contents.replaceAll(`#${id}`, `#${prefix}-${id}`);
  }
  return `<svg x="${x}" y="${y}" width="${size}" height="${size}" viewBox="${viewBox}" preserveAspectRatio="xMidYMid meet" aria-hidden="true">${contents}</svg>`;
}

function text(x, y, value, cls = 'body', anchor = 'start') {
  return `<text x="${x}" y="${y}" class="${cls}" text-anchor="${anchor}">${esc(value)}</text>`;
}

function lines(x, y, values, cls = 'body', gap = 21, anchor = 'start') {
  return values.map((value, index) => text(x, y + index * gap, value, cls, anchor)).join('');
}

function rounded(x, y, w, h, fill = '#ffffff', stroke = '#cbd5e1', r = 14, extra = '') {
  return `<rect x="${x}" y="${y}" width="${w}" height="${h}" rx="${r}" fill="${fill}" stroke="${stroke}" stroke-width="1.5" ${extra}/>`;
}

function badge(x, y, label) {
  const width = String(label).length > 1 ? 50 : 34;
  return `<g class="badge"><rect x="${x - width / 2}" y="${y - 16}" width="${width}" height="32" rx="16"/><text x="${x}" y="${y + 5}" text-anchor="middle">${esc(label)}</text></g>`;
}

function flow(d, step, label, bx, by, lx, ly, options = {}) {
  const stroke = options.color ?? '#536577';
  const dash = options.dashed ? 'stroke-dasharray="7 6"' : '';
  const marker = options.marker === false ? '' : 'marker-end="url(#arrow)"';
  const cls = options.className ?? 'flow';
  return `<path d="${d}" class="${cls}" stroke="${stroke}" ${dash} ${marker}/>${step ? badge(bx, by, step) : ''}${label ? text(lx, ly, label, 'edgeLabel', options.anchor ?? 'middle') : ''}`;
}

function component(x, y, w, h, title, detail, tone = 'blue') {
  const fill = tone === 'orange' ? '#fff7ed' : tone === 'purple' ? '#f5f3ff' : '#f8fbff';
  const stroke = tone === 'orange' ? '#f97316' : tone === 'purple' ? '#7c3aed' : '#5b9bd5';
  const dot = tone === 'orange' ? '#f97316' : tone === 'purple' ? '#7c3aed' : '#0078d4';
  return `${rounded(x, y, w, h, fill, stroke, 12)}<circle cx="${x + 18}" cy="${y + 22}" r="5" fill="${dot}"/>${text(x + 32, y + 28, title, 'cardTitle')}${lines(x + 18, y + 56, detail, 'cardBody', 19)}`;
}

function azureService(x, y, w, h, title, detail, iconName, prefix) {
  return `${rounded(x, y, w, h, '#ffffff', '#b7c7d8', 16)}${embeddedIcon(iconName, x + 18, y + 20, 56, prefix)}${text(x + 82, y + 40, title, 'cardTitle')}${lines(x + 82, y + 65, detail, 'cardBody', 19)}`;
}

function frame(x, y, w, h, title, iconName, prefix, fill = '#f0f7fd') {
  return `${rounded(x, y, w, h, fill, '#7aaed6', 22)}${embeddedIcon(iconName, x + 22, y + 17, 50, prefix)}${text(x + 80, y + 43, title, 'frameTitle')}`;
}

function header(width, height, title, subtitle) {
  return `<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" width="${width}" height="${height}" viewBox="0 0 ${width} ${height}" role="img">
<title>${esc(title)}</title><desc>${esc(subtitle)}</desc>
<defs>
  <marker id="arrow" markerWidth="10" markerHeight="10" refX="8" refY="3" orient="auto" markerUnits="strokeWidth"><path d="M0,0 L0,6 L9,3 z" fill="#536577"/></marker>
  <marker id="arrowMuted" markerWidth="10" markerHeight="10" refX="8" refY="3" orient="auto" markerUnits="strokeWidth"><path d="M0,0 L0,6 L9,3 z" fill="#8997a7"/></marker>
</defs>
<style>
  text{font-family:Segoe UI,Arial,sans-serif;fill:#172b4d}
  .title{font-size:30px;font-weight:700}
  .subtitle{font-size:15px;fill:#536577}
  .frameTitle{font-size:19px;font-weight:700}
  .cardTitle{font-size:16px;font-weight:700}
  .cardBody{font-size:13.5px;fill:#536577}
  .body{font-size:14px}
  .edgeLabel{font-size:14px;font-weight:600;fill:#425466;paint-order:stroke;stroke:#ffffff;stroke-width:5px;stroke-linejoin:round}
  .flow{fill:none;stroke:#536577;stroke-width:2.6;stroke-linecap:round;stroke-linejoin:round;marker-end:url(#arrow)}
  .dashed{fill:none;stroke:#8997a7;stroke-width:2.1;stroke-dasharray:7 6;stroke-linecap:round;stroke-linejoin:round;marker-end:url(#arrowMuted)}
  .badge rect{fill:#0078d4;stroke:#ffffff;stroke-width:2}
  .badge text{font-size:14px;font-weight:700;fill:#ffffff}
  .legend{font-size:13px;fill:#536577}
</style>
<rect width="100%" height="100%" fill="#f7f9fc"/>
${text(48, 50, title, 'title')}${text(48, 78, subtitle, 'subtitle')}
`;
}

function footer(width, y, left, right) {
  return `<line x1="48" y1="${y - 20}" x2="${width - 48}" y2="${y - 20}" stroke="#d8e1ea"/>${text(50, y, left, 'legend')}${text(width - 50, y, right, 'legend', 'end')}`;
}

function person(x, y) {
  return `${rounded(x, y, 200, 124, '#ffffff', '#b7c7d8', 16)}<circle cx="${x + 40}" cy="${y + 39}" r="13" fill="#dbeafe" stroke="#0078d4" stroke-width="2"/><path d="M${x + 18} ${y + 83}c2-18 12-27 22-27s20 9 22 27" fill="#dbeafe" stroke="#0078d4" stroke-width="2" stroke-linecap="round"/>${text(x + 75, y + 42, 'User / client', 'cardTitle')}${lines(x + 75, y + 67, ['Business request', 'objective or document'], 'cardBody', 19)}`;
}

function buildHigh() {
  const width = 2100, height = 1280;
  let s = header(width, height, 'High-level architecture', 'Foundry-first model routing, parallel sandboxes, and Azure service fallbacks.');
  s += frame(250, 120, 1370, 500, 'Azure Container Apps managed environment', 'container-apps-environment.svg', 'hi-env');
  s += person(28, 245);
  s += component(280, 235, 170, 105, 'REST / SSE API', ['FastAPI · port 8000']);
  s += component(520, 235, 210, 105, 'Workflow engine', ['Coordinates agent stages']);
  s += component(800, 235, 210, 105, 'Model provider router', ['Foundry primary', 'Azure OpenAI fallback'], 'purple');
  s += component(520, 430, 210, 105, 'Planner agent', ['Creates subtask plan']);
  s += component(800, 430, 210, 105, 'Sandbox manager', ['Dispatches parallel tasks', 'Cleans up each sandbox'], 'orange');
  s += component(1080, 430, 210, 105, 'Reviewer agent', ['Approves findings', 'May request follow-up'], 'purple');
  s += component(1360, 430, 220, 105, 'Synthesizer agent', ['Compiles verified findings'], 'purple');

  s += frame(700, 650, 660, 280, 'Azure Container Apps Sandbox Group', 'aca-sandboxes.svg', 'hi-sbx', '#fffaf4');
  s += component(740, 755, 260, 110, 'Ephemeral worker sandboxes', ['One isolated microVM per subtask', 'Worker HTTP API · port 8080'], 'orange');
  s += component(1050, 755, 270, 110, 'Sandbox EgressPolicy', ['Foundry first · AOAI fallback', 'Entra token per host'], 'orange');
  s += azureService(28, 740, 300, 130, 'Azure Container Registry', ['Worker image source'], 'container-registries.svg', 'hi-acr');
  s += rounded(1670, 160, 390, 385, '#f9f7ff', '#a99bd5', 20);
  s += text(1700, 193, 'Azure AI Services account / Foundry', 'frameTitle');
  s += azureService(1740, 225, 320, 145, 'Azure OpenAI deployment', ['Account-level fallback model', 'Used when Foundry is unavailable'], 'azure-openai.svg', 'hi-openai');
  s += azureService(1740, 405, 320, 120, 'Foundry project', ['Primary model deployment', 'OpenAI-compatible project route'], 'foundry-project.svg', 'hi-foundry');
  s += azureService(1740, 650, 320, 145, 'Application Insights', ['Orchestrator telemetry', 'Workspace linked to Log Analytics'], 'application-insights.svg', 'hi-ai');
  s += azureService(1740, 840, 320, 145, 'Log Analytics', ['ACA environment logs', '30-day retention'], 'log-analytics-workspaces.svg', 'hi-la');

  s += flow('M228 280 H280', '1', 'HTTPS request', 254, 252, 254, 220);
  s += flow('M450 275 H520', '1', 'Start workflow', 485, 250, 485, 220);
  s += flow('M625 340 V430', '2', 'Plan objective', 665, 372, 705, 390, { anchor: 'start' });
  s += flow('M730 285 H800', '2·4·5', 'Model call', 765, 253, 765, 220);
  s += flow('M730 480 H800', '3', 'Task wave', 765, 454, 765, 420);
  s += flow('M1000 480 H1080', '4', 'Review findings', 1040, 454, 1040, 420);
  s += flow('M1290 480 H1360', '5', 'Approved findings', 1325, 454, 1325, 420);
  s += flow('M1150 430 C1150 365 930 365 930 430', '4b', 'Bounded follow-up loop', 1040, 355, 1040, 390);
  s += flow('M850 535 V755', '3a', 'Create sandbox', 810, 610, 880, 638, { anchor: 'start' });
  s += flow('M960 865 V950 H1400 V565 H1000 V535', '3d', 'Worker findings', 1160, 980, 1200, 985, { anchor: 'start' });
  s += flow('M1000 810 H1050', '3b', 'Optional model call', 1025, 785, 1025, 890);
  s += flow('M1320 810 H1580 V485 H1740', '', 'Worker model request · Foundry first', 0, 0, 1400, 840, { anchor: 'start' });
  s += flow('M328 805 H660 V690 H700', '', 'Worker image source', 0, 0, 490, 784, { dashed: true });
  s += flow('M1010 255 H1630 V465 H1740', '2·4·5', 'Foundry primary', 1450, 255, 1310, 225);
  s += flow('M1010 315 H1660 V297 H1740', '2·4·5', 'Azure OpenAI fallback', 1450, 315, 1310, 350);
  s += flow('M1620 560 H1680 V715 H1740', '', 'OpenTelemetry', 0, 0, 1680, 535, { dashed: true });
  s += flow('M1620 580 H1640 V915 H1740', '', 'Container logs', 0, 0, 1625, 815, { dashed: true, anchor: 'end' });
  s += flow('M280 330 H228', '6', 'JSON result / SSE', 254, 350, 254, 400);

  s += text(48, 1115, 'Numbered arrows follow the request from ingress through planning, sandbox execution, review, synthesis, and response.', 'legend');
  s += footer(width, 1200, 'Dotted arrows · image source and telemetry', 'Azure service icons · Microsoft Azure Architecture Center V25');
  return s + '</svg>\n';
}

function buildLow() {
  const width = 2100, height = 1380;
  let s = header(width, height, 'Low-level deployment architecture', 'Foundry-first inference, Azure OpenAI fallback, identities, and runtime flow.');
  s += rounded(260, 120, 1800, 1120, '#ffffff', '#8ba2b7', 24);
  s += text(290, 153, 'Azure resource group', 'frameTitle');
  s += person(28, 245);
  s += component(28, 1035, 200, 124, 'Developer / azd', ['Bicep provision', 'Build and push images'], 'purple');

  s += frame(300, 160, 1200, 335, 'Azure Container Apps environment', 'container-apps-environment.svg', 'lo-env');
  s += component(330, 255, 195, 120, 'External ingress', ['HTTPS · target port 8000']);
  s += component(610, 255, 350, 120, 'Orchestrator Container App', ['FastAPI · port 8000', 'Foundry-first model routing', 'Min 1 / max 5 replicas']);

  s += rounded(1700, 160, 360, 340, '#f9f7ff', '#a99bd5', 20);
  s += text(1730, 193, 'Azure AI Services account + Foundry', 'frameTitle');
  s += azureService(1730, 215, 310, 145, 'Azure OpenAI deployment', ['Account-level fallback model', 'Used when Foundry is unavailable'], 'azure-openai.svg', 'lo-openai');
  s += azureService(1730, 385, 310, 100, 'Foundry project', ['Primary model deployment', 'Project OpenAI-compatible route'], 'foundry-project.svg', 'lo-foundry');

  s += frame(300, 600, 1200, 350, 'Microsoft.App · ACA Sandbox Group and runtimes', 'aca-sandboxes.svg', 'lo-sbx', '#fffaf4');
  s += component(335, 700, 180, 100, 'Sandbox group', ['Control plane', 'Group UAMI'], 'orange');
  s += component(575, 700, 180, 100, 'Worker disk image', ['Cached from ACR'], 'orange');
  s += component(815, 700, 180, 100, 'Ephemeral sandbox', ['Isolated Linux microVM'], 'orange');
  s += component(1055, 700, 180, 100, 'Worker API', ['FastAPI · port 8080', 'Anonymous port auth'], 'orange');
  s += component(1295, 700, 180, 100, 'Egress policy', ['Foundry first · AOAI fallback', 'Token transform per host'], 'orange');

  s += azureService(1650, 780, 330, 125, 'Application Insights', ['Orchestrator telemetry', 'Workspace linked'], 'application-insights.svg', 'lo-ai');
  s += azureService(1650, 970, 330, 125, 'Log Analytics', ['ACA platform logs', '30-day retention'], 'log-analytics-workspaces.svg', 'lo-la');

  s += rounded(540, 1010, 260, 140, '#ffffff', '#b7c7d8', 16);
  s += embeddedIcon('container-registries.svg', 558, 1025, 44, 'lo-acr');
  s += text(610, 1048, 'Container Registry', 'cardTitle');
  s += lines(558, 1082, ['Admin user disabled', 'App + worker images'], 'cardBody', 20);

  s += rounded(820, 1010, 380, 150, '#fffdf5', '#d7b75e', 16);
  s += embeddedIcon('managed-identities.svg', 842, 1028, 44, 'lo-orch-id');
  s += text(898, 1056, 'Orchestrator user-assigned identity', 'cardTitle');
  s += lines(842, 1092, ['AcrPull · Cognitive Services OpenAI User', 'Foundry User · Sandbox Group Data Owner'], 'cardBody', 20);
  s += text(842, 1140, 'Attached to Container App', 'legend');
  s += rounded(1250, 1010, 380, 150, '#fffdf5', '#d7b75e', 16);
  s += embeddedIcon('managed-identities.svg', 1272, 1028, 44, 'lo-group-id');
  s += text(1328, 1056, 'Sandbox group user-assigned identity', 'cardTitle');
  s += lines(1272, 1092, ['AcrPull · Cognitive Services OpenAI User', 'Foundry User · egress token source'], 'cardBody', 20);
  s += text(1272, 1140, 'Attached to sandbox group', 'legend');

  s += flow('M228 280 H330', '1', 'HTTPS request', 279, 252, 279, 307);
  s += flow('M525 315 H610', '1', 'Route to API', 567, 285, 567, 405);
  s += flow('M330 340 H228', '6', 'JSON result / SSE', 279, 375, 279, 415);
  s += flow('M960 315 H1570 V435 H1730', '2·4·5', 'Foundry-first model calls', 1340, 315, 1340, 285);
  s += flow('M785 375 V520 H280 V745 H335', '3', 'Create / delete sandboxes', 550, 548, 590, 552, { anchor: 'start' });
  s += flow('M1145 700 V560 H1000 V350 H960', '3d', 'Worker findings', 1040, 530, 1080, 535, { anchor: 'start' });
  s += flow('M515 750 H575', '3', 'Use cached image', 545, 720, 545, 832);
  s += flow('M755 750 H815', '3', 'Start isolated worker', 785, 720, 785, 832);
  s += flow('M995 750 H1055', '3', 'Run task', 1025, 720, 1025, 832);
  s += flow('M1235 750 H1295', '3', 'Optional model call', 1265, 720, 1265, 832);
  s += flow('M665 1010 V800', '', 'Pull worker disk image', 0, 0, 690, 925, { dashed: true, anchor: 'start' });
  s += flow('M228 1097 H540', '', 'azd · provision and push images', 0, 0, 384, 1070, { dashed: true });
  s += flow('M1500 430 H1550 V840 H1650', '', 'OpenTelemetry', 0, 0, 1525, 410, { dashed: true });
  s += flow('M1500 480 H1520 V945 H2025 V1030 H1980', '', 'ACA container logs', 0, 0, 1840, 923, { dashed: true });

  s += text(290, 1280, 'External Container App ingress · public Azure AI endpoint · no VNet or private endpoints are defined in this template.', 'legend');
  s += footer(width, 1340, 'Numbered arrows · runtime flow', 'Dotted arrows · image source, provisioning, and telemetry');
  return s + '</svg>\n';
}

writeFileSync(path.join(root, 'high-level.svg'), buildHigh(), 'utf8');
writeFileSync(path.join(root, 'low-level.svg'), buildLow(), 'utf8');
console.log('Rendered high-level.svg and low-level.svg with embedded Azure Architecture Icons.');
