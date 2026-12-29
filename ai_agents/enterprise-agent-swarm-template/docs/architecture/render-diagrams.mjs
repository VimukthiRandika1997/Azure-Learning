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
  return `${rounded(x, y, w, h, '#ffffff', '#b7c7d8', 16)}${embeddedIcon(iconName, x + 18, y + 20, 50, prefix)}${text(x + 82, y + 40, title, 'cardTitle')}${lines(x + 82, y + 65, detail, 'cardBody', 19)}`;
}

function frame(x, y, w, h, title, iconName, prefix, fill = '#f0f7fd') {
  return `${rounded(x, y, w, h, fill, '#7aaed6', 22)}${embeddedIcon(iconName, x + 22, y + 17, 46, prefix)}${text(x + 80, y + 43, title, 'frameTitle')}`;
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
  .frameTitle{font-size:18px;font-weight:700}
  .cardTitle{font-size:15px;font-weight:700}
  .cardBody{font-size:12.5px;fill:#536577}
  .body{font-size:14px}
  .edgeLabel{font-size:12px;font-weight:600;fill:#425466;paint-order:stroke;stroke:#ffffff;stroke-width:5px;stroke-linejoin:round}
  .flow{fill:none;stroke:#536577;stroke-width:2.2;stroke-linecap:round;stroke-linejoin:round;marker-end:url(#arrow)}
  .dashed{fill:none;stroke:#8997a7;stroke-width:1.8;stroke-dasharray:7 6;stroke-linecap:round;stroke-linejoin:round;marker-end:url(#arrowMuted)}
  .badge rect{fill:#0078d4;stroke:#ffffff;stroke-width:2}
  .badge text{font-size:12px;font-weight:700;fill:#ffffff}
  .legend{font-size:12px;fill:#536577}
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
  const width = 1720, height = 1110;
  let s = header(width, height, 'High-level architecture', 'Runtime flow across the orchestrator, parallel sandboxes, and Azure services.');
  s += frame(260, 112, 1120, 492, 'Azure Container Apps managed environment', 'container-apps-environment.svg', 'hi-env');
  s += rounded(292, 190, 1056, 377, '#ffffff', '#d7e2ec', 18);
  s += text(316, 214, 'Orchestrator Container App', 'frameTitle');
  s += text(1320, 214, 'Custom application components', 'legend', 'end');
  s += person(28, 258);
  s += component(316, 250, 184, 102, 'REST / SSE API', ['FastAPI · port 8000']);
  s += component(568, 250, 215, 102, 'Workflow engine', ['Coordinates agent stages']);
  s += component(316, 412, 188, 104, 'Planner agent', ['Creates subtask plan']);
  s += component(560, 412, 210, 104, 'Sandbox manager', ['Creates, dispatches, cleans up'], 'orange');
  s += component(820, 412, 188, 104, 'Reviewer agent', ['Approves or requests follow-up'], 'purple');
  s += component(1055, 412, 235, 104, 'Synthesizer agent', ['Compiles verified findings'], 'purple');

  s += frame(365, 672, 960, 254, 'Azure Container Apps Sandbox Group', 'aca-sandboxes.svg', 'hi-sbx', '#fffaf4');
  s += component(404, 756, 382, 118, 'Ephemeral worker sandboxes', ['One isolated microVM per subtask', 'Worker HTTP API · port 8080'], 'orange');
  s += component(844, 756, 440, 118, 'Sandbox EgressPolicy', ['Default deny · host rules · token transform'], 'orange');
  s += azureService(30, 735, 270, 150, 'Azure Container Registry', ['Worker image → disk image'], 'container-registries.svg', 'hi-acr');
  s += azureService(1435, 235, 246, 150, 'Azure OpenAI', ['Model deployment', 'Orchestrator + worker calls'], 'azure-openai.svg', 'hi-openai');
  s += azureService(1435, 432, 246, 116, 'Foundry project', ['Provisioned · no current calls'], 'foundry-project.svg', 'hi-foundry');
  s += azureService(1435, 675, 246, 102, 'Application Insights', ['Orchestrator telemetry'], 'application-insights.svg', 'hi-ai');
  s += azureService(1435, 812, 246, 102, 'Log Analytics', ['ACA environment logs'], 'log-analytics-workspaces.svg', 'hi-la');

  s += flow('M228 294 H316', '1', 'HTTPS request', 272, 272, 272, 321);
  s += flow('M500 294 H568', '1', 'Start workflow', 534, 273, 534, 322);
  s += flow('M675 352 C675 380 570 389 412 412', '2', 'Plan objective', 564, 380, 510, 403);
  s += flow('M706 352 C735 375 698 384 666 412', '3', 'Dispatch task wave', 737, 384, 756, 405);
  s += flow('M739 352 C790 374 855 380 910 412', '4', 'Review findings', 823, 381, 870, 403);
  s += flow('M780 300 C875 280 1000 280 1055 300', '5', 'Synthesize', 923, 273, 923, 258);
  s += flow('M665 516 V756', '3a', 'Create + execute', 704, 628, 745, 647);
  s += flow('M752 756 V516', '3d', 'Worker findings', 798, 625, 823, 646);
  s += flow('M910 412 C910 370 780 365 748 352', '4', 'Approve / follow-up', 846, 367, 860, 390);
  s += flow('M786 813 H844', '3b', 'Optional model call', 815, 789, 815, 844);
  s += flow('M300 808 H365', '', 'Image source', 0, 0, 331, 790);
  s += flow('M1380 320 H1435', '2·4·5', 'Model calls', 1408, 292, 1407, 343);
  s += flow('M1284 813 C1380 930 1400 630 1480 385', '3', 'Egress token injection', 1374, 684, 1392, 710);
  s += flow('M1380 525 C1410 575 1410 715 1435 720', '', 'App telemetry', 0, 0, 1400, 624, { dashed: true });
  s += flow('M1380 548 C1420 620 1410 855 1435 860', '', 'Platform logs', 0, 0, 1405, 832, { dashed: true });
  s += flow('M316 318 H228', '6', 'JSON result / SSE', 272, 344, 272, 367);

  s += text(48, 975, 'Numbered arrows show the runtime sequence; dotted arrows show telemetry. Azure product names sit beside their official icons.', 'legend');
  s += footer(width, 1034, 'Solid arrows · runtime calls and data', 'Azure service icons · Microsoft Azure Architecture Center V25');
  return s + '</svg>\n';
}

function buildLow() {
  const width = 1800, height = 1260;
  let s = header(width, height, 'Low-level deployment architecture', 'Azure resources, managed identities, ports, and numbered request flow.');
  s += rounded(286, 108, 1445, 1078, '#ffffff', '#8ba2b7', 24);
  s += text(316, 141, 'Azure resource group', 'frameTitle');
  s += person(30, 235);
  s += component(30, 500, 210, 112, 'Developer / azd', ['Bicep provision', 'Build and push images'], 'purple');

  s += frame(320, 164, 635, 274, 'Azure Container Apps environment', 'container-apps-environment.svg', 'lo-env');
  s += component(354, 260, 220, 108, 'External ingress', ['HTTPS · target port 8000']);
  s += component(630, 260, 290, 108, 'Orchestrator Container App', ['FastAPI · min 1 / max 5 replicas']);

  s += rounded(1000, 164, 690, 274, '#f9f7ff', '#a99bd5', 20);
  s += text(1027, 197, 'Azure AI resources', 'frameTitle');
  s += azureService(1028, 235, 305, 150, 'Azure OpenAI', ['Model deployment', 'Public network access enabled'], 'azure-openai.svg', 'lo-openai');
  s += azureService(1360, 235, 300, 150, 'Foundry project', ['Role and host rule configured'], 'foundry-project.svg', 'lo-foundry');

  s += frame(320, 486, 1018, 345, 'Microsoft.App · ACA Sandbox Group and runtimes', 'aca-sandboxes.svg', 'lo-sbx', '#fffaf4');
  s += component(350, 602, 174, 116, 'Sandbox group', ['Control plane', 'Group UAMI'], 'orange');
  s += component(558, 602, 170, 116, 'Worker disk image', ['Cached from ACR'], 'orange');
  s += component(762, 602, 176, 116, 'Ephemeral sandbox', ['Isolated Linux microVM'], 'orange');
  s += component(972, 602, 170, 116, 'Worker API', ['FastAPI · port 8080', 'Anonymous port auth'], 'orange');
  s += component(1173, 602, 140, 116, 'Egress policy', ['Default deny', 'Full inspection'], 'orange');

  s += azureService(1430, 500, 248, 148, 'Container Registry', ['Admin user disabled'], 'container-registries.svg', 'lo-acr');
  s += azureService(1430, 690, 248, 116, 'Application Insights', ['Workspace-linked'], 'application-insights.svg', 'lo-ai');
  s += azureService(1430, 838, 248, 116, 'Log Analytics', ['30-day retention'], 'log-analytics-workspaces.svg', 'lo-la');

  s += rounded(320, 875, 490, 190, '#fffdf5', '#d7b75e', 16);
  s += embeddedIcon('managed-identities.svg', 342, 892, 44, 'lo-orch-id');
  s += text(398, 920, 'Orchestrator user-assigned identity', 'cardTitle');
  s += lines(342, 957, ['AcrPull · Cognitive Services OpenAI User', 'Sandbox Group Data Owner'], 'cardBody', 22);
  s += rounded(835, 875, 500, 190, '#fffdf5', '#d7b75e', 16);
  s += embeddedIcon('managed-identities.svg', 858, 892, 44, 'lo-group-id');
  s += text(914, 920, 'Sandbox group user-assigned identity', 'cardTitle');
  s += lines(858, 957, ['AcrPull · Cognitive Services OpenAI User', 'Foundry User · egress token source'], 'cardBody', 22);
  s += text(356, 1034, 'Attached to Container App', 'legend');
  s += text(871, 1034, 'Attached to sandbox group', 'legend');

  s += flow('M230 296 H354', '1', 'HTTPS', 292, 273, 292, 320);
  s += flow('M574 314 H630', '1', 'Route', 602, 293, 602, 339);
  s += flow('M630 345 H574', '6', 'JSON / SSE', 602, 369, 602, 395);
  s += flow('M920 295 C960 278 985 275 1028 290', '2·4·5', 'Entra-authenticated model calls', 973, 250, 973, 233);
  s += flow('M780 368 C780 440 435 430 435 602', '3', 'Create / delete sandboxes', 595, 476, 595, 499);
  s += flow('M524 660 H558', '3', 'Pull image', 541, 637, 541, 686);
  s += flow('M728 660 H762', '3', 'Start sandbox', 745, 637, 745, 686);
  s += flow('M938 660 H972', '3', 'Run worker', 955, 637, 955, 686);
  s += flow('M1142 660 H1173', '3', 'Optional LLM', 1157, 637, 1157, 686);
  s += flow('M1430 572 C1280 560 850 560 645 602', '', 'Group identity pulls worker image', 0, 0, 1038, 543, { dashed: true });
  s += flow('M1338 320 C1380 370 1348 500 1285 602', '3', 'Bearer token transform', 1370, 455, 1370, 480);
  s += flow('M1335 974 H1430', '', 'OpenTelemetry', 0, 0, 1382, 951, { dashed: true });
  s += flow('M955 438 C1160 460 1400 500 1510 838', '', 'ACA logs', 0, 0, 1310, 460, { dashed: true });
  s += flow('M240 556 C330 540 1270 460 1430 560', '', 'azd: provision + image builds', 0, 0, 920, 518, { dashed: true });

  s += text(322, 1118, 'External Container App ingress · public Azure AI endpoint · no VNet or private endpoints are defined in this template.', 'legend');
  s += footer(width, 1164, 'Solid arrows · runtime flow', 'Dotted arrows · provisioning, identity, and telemetry');
  return s + '</svg>\n';
}

writeFileSync(path.join(root, 'high-level.svg'), buildHigh(), 'utf8');
writeFileSync(path.join(root, 'low-level.svg'), buildLow(), 'utf8');
console.log('Rendered high-level.svg and low-level.svg with embedded Azure Architecture Icons.');