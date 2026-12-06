(() => {
  'use strict';

  const $ = (id) => document.getElementById(id);
  const svg = $('world-map');
  const content = $('map-content');
  const loading = $('map-loading');
  const status = $('map-status');
  const details = $('selection-details');
  const BASE_VIEW = { x: 0, y: 0, w: 1400, h: 565 };
  const PALETTE = ['#5d87a6', '#6f9c83', '#9c805a', '#7d79a9', '#9b7589', '#668c99', '#a18b64', '#6b91a7', '#8e8a69', '#8a719e', '#648d7c', '#9b7867'];

  let mapData = null;
  let mode = 'regions';
  let currentView = { ...BASE_VIEW };
  let selectedElement = null;
  let isDragging = false;
  let dragStart = null;
  let dragMoved = false;
  let featureIndex = [];
  let regionLabelIndex = new Map();
  let countryLabelIndex = new Map();

  const ns = 'http://www.w3.org/2000/svg';
  const fmt = (value) => value === null || value === undefined || value === '' ? '—' : (typeof value === 'number' ? value.toLocaleString('en-US') : String(value));
  const safeText = (value) => value === null || value === undefined ? '—' : String(value);
  const normalized = (value) => String(value ?? '').normalize('NFKD').toLowerCase().trim();

  function setStatus(message, kind = '') {
    status.textContent = message;
    status.dataset.kind = kind;
  }

  function svgNode(tag, attrs = {}) {
    const node = document.createElementNS(ns, tag);
    for (const [key, value] of Object.entries(attrs)) node.setAttribute(key, String(value));
    return node;
  }

  function project(position) {
    const lon = Number(position?.[0]);
    const lat = Number(position?.[1]);
    if (!Number.isFinite(lon) || !Number.isFinite(lat)) return null;
    const x = ((lon + 180) / 360) * 1400;
    const y = ((85 - lat) / 145) * 565;
    return [x, y];
  }

  function decodeArc(topology, ref) {
    const index = ref < 0 ? ~ref : ref;
    const arc = topology?.arcs?.[index];
    if (!Array.isArray(arc)) return [];
    const scale = topology.transform?.scale || [1, 1];
    const translate = topology.transform?.translate || [0, 0];
    let x = 0;
    let y = 0;
    const points = arc.map((delta) => {
      x += Number(delta[0] ?? 0);
      y += Number(delta[1] ?? 0);
      return [x * scale[0] + translate[0], y * scale[1] + translate[1]];
    });
    return ref < 0 ? points.reverse() : points;
  }

  function stitchArcRefs(topology, refs) {
    const output = [];
    for (const ref of refs || []) {
      const points = decodeArc(topology, ref);
      if (!points.length) continue;
      output.push(...(output.length ? points.slice(1) : points));
    }
    return output;
  }

  function stitchRing(topology, ringRefs) {
    return stitchArcRefs(topology, ringRefs);
  }

  function linePath(points, close = false) {
    if (!Array.isArray(points) || points.length < 2) return '';
    const projected = points.map(project).filter(Boolean);
    if (projected.length < 2) return '';
    let path = `M${projected[0][0].toFixed(2)},${projected[0][1].toFixed(2)}`;
    for (let i = 1; i < projected.length; i++) path += `L${projected[i][0].toFixed(2)},${projected[i][1].toFixed(2)}`;
    return close ? `${path}Z` : path;
  }

  function geometryPath(topology, geometry) {
    if (!geometry) return '';
    const type = geometry.type;
    if (type === 'Polygon') {
      return (geometry.arcs || []).map((ring) => linePath(stitchRing(topology, ring), true)).join(' ');
    }
    if (type === 'MultiPolygon') {
      return (geometry.arcs || []).map((polygon) => polygon.map((ring) => linePath(stitchRing(topology, ring), true)).join(' ')).join(' ');
    }
    if (type === 'LineString') return linePath(stitchArcRefs(topology, geometry.arcs || []));
    if (type === 'MultiLineString') return (geometry.arcs || []).map((line) => linePath(stitchArcRefs(topology, line))).join(' ');
    if (type === 'Point') return '';
    return '';
  }

  function pointGeometryPath(geometry) {
    return geometry?.type === 'Point' ? project(geometry.coordinates) : null;
  }

  function colorFor(seed) {
    const text = String(seed ?? 'warera');
    let hash = 0;
    for (let i = 0; i < text.length; i++) hash = ((hash << 5) - hash + text.charCodeAt(i)) | 0;
    return PALETTE[Math.abs(hash) % PALETTE.length];
  }

  function validCssColor(candidate) {
    if (typeof candidate !== 'string') return null;
    const value = candidate.trim();
    if (/^#[0-9a-f]{3,8}$/i.test(value) || /^(rgb|rgba|hsl|hsla)\(/i.test(value)) return value;
    if (/^(red|blue|green|orange|yellow|purple|teal|cyan|magenta|white|black|gray|grey)$/i.test(value)) return value;
    return null;
  }

  function fillColor(properties, seed) {
    return validCssColor(properties?.mapAccent) || validCssColor(properties?.scheme) || colorFor(seed);
  }

  function buildLabelIndexes(topology) {
    regionLabelIndex = new Map();
    countryLabelIndex = new Map();
    const objects = topology?.objects || {};
    for (const geom of objects.regionLabels?.geometries || []) {
      const p = geom.properties || {};
      if (p.regionId != null) regionLabelIndex.set(String(p.regionId), p);
    }
    for (const geom of objects.countryLabels?.geometries || []) {
      const p = geom.properties || {};
      if (p.countryId != null) countryLabelIndex.set(String(p.countryId), p);
    }
  }

  function updateStats() {
    const objects = mapData?.map?.objects || {};
    const regions = objects.regions?.geometries?.length || 0;
    const countries = objects.countries?.geometries?.length || 0;
    const attacks = mapData?.dynamicData?.attackLines?.filter((item) => Array.isArray(item.from) && Array.isArray(item.to)).length || 0;
    $('stat-regions').textContent = fmt(regions);
    $('stat-countries').textContent = fmt(countries);
    $('stat-attacks').textContent = fmt(attacks);
    $('stat-updated').textContent = mapData?.updatedAt ? new Date(mapData.updatedAt).toLocaleString() : 'غير متاح';
  }

  function makeInteractivePath(d, className, kind, id, title, properties = {}) {
    if (!d) return null;
    const path = svgNode('path', { d, class: className, 'data-kind': kind, 'data-id': id ?? '', tabindex: 0 });
    if (title) path.appendChild(svgNode('title')).textContent = title;
    path._mapProperties = properties;
    return path;
  }

  function drawAreas() {
    const topology = mapData?.map;
    const objects = topology?.objects || {};
    const collectionName = mode === 'regions' ? 'regions' : 'countries';
    const geometries = objects[collectionName]?.geometries || [];
    const group = svgNode('g', { id: 'area-layer' });
    const labelIndex = mode === 'regions' ? regionLabelIndex : countryLabelIndex;
    featureIndex = [];

    for (const geom of geometries) {
      const p = geom.properties || {};
      const id = String(mode === 'regions' ? (p.regionId ?? geom.id ?? '') : (p.countryId ?? geom.id ?? ''));
      if (!id) continue;
      const countryId = String(p.countryId ?? id);
      const label = labelIndex.get(id) || {};
      const name = mode === 'regions'
        ? (label.name || p.regionCode || id)
        : (p.countryData?.name || label.countryName || id);
      const color = fillColor(p, countryId);
      const d = geometryPath(topology, geom);
      const activeBattleId = p.activeBattleId || label.activeBattleId || null;
      const kind = mode === 'regions' ? 'region' : 'country';
      const path = makeInteractivePath(d, `${mode === 'regions' ? 'region' : 'country'}-shape${activeBattleId ? ' battle-active' : ''}`, kind, id, `${name} · ${id}`, p);
      if (!path) continue;
      path.setAttribute('fill', color);
      path.setAttribute('fill-opacity', mode === 'regions' ? '0.79' : '0.9');
      path.setAttribute('data-name', name);
      path.setAttribute('data-country-id', countryId);
      group.appendChild(path);
      featureIndex.push({ kind, id, name, countryId, properties: p, label, geometry: geom });
    }
    content.appendChild(group);
  }

  function drawBorderMeshes() {
    const topology = mapData?.map;
    const objects = topology?.objects || {};
    const specs = [
      ['countriesMesh', '#b5c9d8', 0.9, 0.75],
      ['regionsMeshes', '#071725', 0.45, 0.45],
      ['countriesAlliesMesh', '#4fd6a0', 1.8, 0.95],
      ['countriesEnemiesMesh', '#ff647c', 1.8, 0.95],
      ['countriesNeutralMesh', '#90a7bd', 0.7, 0.5]
    ];
    for (const [key, color, width, opacity] of specs) {
      const geometries = objects[key]?.geometries || [];
      if (!geometries.length) continue;
      const group = svgNode('g', { class: `mesh-group mesh-${key}` });
      for (const geom of geometries) {
        const d = geometryPath(topology, geom);
        if (!d) continue;
        group.appendChild(svgNode('path', { d, class: 'mesh-line', stroke: color, 'stroke-width': width, opacity }));
      }
      content.appendChild(group);
    }
  }

  function drawOverseasLinks() {
    const features = mapData?.overseasLinks?.features || [];
    const group = svgNode('g', { id: 'overseas-layer' });
    for (const feature of features) {
      const coords = feature?.geometry?.coordinates;
      if (!Array.isArray(coords)) continue;
      const d = linePath(coords);
      if (d) group.appendChild(svgNode('path', { d, class: 'overseas-line' }));
    }
    content.appendChild(group);
  }

  function drawAttackLines() {
    const lines = mapData?.dynamicData?.attackLines || [];
    const group = svgNode('g', { id: 'attack-layer' });
    for (const item of lines) {
      const from = project(item?.from);
      const to = project(item?.to);
      if (!from || !to) continue;
      const middleX = (from[0] + to[0]) / 2;
      const middleY = (from[1] + to[1]) / 2 - Math.max(9, Math.abs(to[0] - from[0]) * 0.055);
      const d = `M${from[0].toFixed(2)},${from[1].toFixed(2)} Q${middleX.toFixed(2)},${middleY.toFixed(2)} ${to[0].toFixed(2)},${to[1].toFixed(2)}`;
      group.appendChild(svgNode('path', { d, class: 'attack-line' }));
    }
    content.appendChild(group);
    group.style.display = $('toggle-attack-lines').checked ? '' : 'none';
  }

  function drawLabels() {
    const topology = mapData?.map;
    const objects = topology?.objects || {};
    const countryGroup = svgNode('g', { id: 'country-label-layer' });
    for (const geom of objects.countryLabels?.geometries || []) {
      const p = geom.properties || {};
      const xy = pointGeometryPath(geom);
      const name = p.countryName || p.countryCode;
      if (!xy || !name) continue;
      const text = svgNode('text', { x: xy[0], y: xy[1], class: 'country-label', 'font-size': Math.max(7, Math.min(16, Number(p.textSize) || 10)) });
      text.textContent = name;
      countryGroup.appendChild(text);
    }
    content.appendChild(countryGroup);
    countryGroup.style.display = $('toggle-country-labels').checked ? '' : 'none';

    const regionGroup = svgNode('g', { id: 'region-label-layer' });
    for (const geom of objects.regionLabels?.geometries || []) {
      const p = geom.properties || {};
      const xy = pointGeometryPath(geom);
      if (!xy || !p.name) continue;
      const text = svgNode('text', { x: xy[0], y: xy[1], class: 'region-label', 'font-size': 5.8 });
      text.textContent = p.isCapital ? `★ ${p.name}` : p.name;
      regionGroup.appendChild(text);
    }
    content.appendChild(regionGroup);
    regionGroup.style.display = $('toggle-region-labels').checked ? '' : 'none';
  }

  function renderMap() {
    content.replaceChildren();
    if (!mapData?.map?.objects) throw new Error('استجابة الخريطة لا تحتوي على طبقات جغرافية معروفة.');
    buildLabelIndexes(mapData.map);
    drawAreas();
    drawOverseasLinks();
    drawBorderMeshes();
    drawAttackLines();
    drawLabels();
    updateStats();
    $('map-view-title').textContent = mode === 'regions' ? 'خريطة المناطق' : 'خريطة الدول';
    applyViewBox();
  }

  function applyViewBox() {
    svg.setAttribute('viewBox', `${currentView.x} ${currentView.y} ${currentView.w} ${currentView.h}`);
  }

  function appendDetailItem(container, label, value) {
    const item = document.createElement('div');
    item.className = 'detail-item';
    const key = document.createElement('span');
    key.textContent = label;
    const val = document.createElement('strong');
    val.textContent = fmt(value);
    item.append(key, val);
    container.appendChild(item);
  }

  function showSelection(feature, clickedPath = null) {
    if (selectedElement) selectedElement.classList.remove('selected');
    selectedElement = clickedPath;
    if (selectedElement) selectedElement.classList.add('selected');
    details.className = 'selection-details';
    details.replaceChildren();

    const p = feature.properties || {};
    const label = feature.label || {};
    const title = document.createElement('div');
    title.className = 'detail-title';
    title.textContent = feature.name || feature.id;
    const subtitle = document.createElement('div');
    subtitle.className = 'detail-subtitle';
    subtitle.textContent = `${feature.kind.toUpperCase()} ID: ${feature.id}`;
    details.append(title, subtitle);

    const grid = document.createElement('div');
    grid.className = 'detail-grid';
    if (feature.kind === 'region') {
      appendDetailItem(grid, 'معرّف الدولة', p.countryId);
      appendDetailItem(grid, 'رمز المنطقة', p.regionCode);
      appendDetailItem(grid, 'السكان', p.population ?? label.population);
      appendDetailItem(grid, 'التطوير', p.development ?? label.development);
      appendDetailItem(grid, 'الإيرادات', p.revenue ?? label.revenue);
      appendDetailItem(grid, 'المقيمون', p.residents ?? label.residents);
      appendDetailItem(grid, 'الموظفون', p.employees ?? label.employees);
      appendDetailItem(grid, 'المورد الاستراتيجي', p.resourceType || label.strategicResource);
      appendDetailItem(grid, 'المناخ', p.climate || label.climate);
      appendDetailItem(grid, 'المنطقة الحيوية', p.biome || label.biome);
    } else {
      const data = p.countryData || {};
      const mapInfo = p.mapData || {};
      appendDetailItem(grid, 'رمز الدولة', data.code || label.countryCode);
      appendDetailItem(grid, 'معرّف الدولة', p.countryId || data.id || feature.id);
      appendDetailItem(grid, 'التحالف', p.allianceScheme || label.allianceName);
      appendDetailItem(grid, 'المساحة على الخريطة', mapInfo.area);
      appendDetailItem(grid, 'مركز الخريطة', Array.isArray(mapInfo.centroid) ? mapInfo.centroid.join(', ') : null);
    }
    details.appendChild(grid);

    const activeBattleId = p.activeBattleId || label.activeBattleId;
    if (activeBattleId) {
      const note = document.createElement('div');
      note.className = 'detail-note';
      note.textContent = `معركة نشطة مرتبطة بهذه المنطقة · Battle ID: ${activeBattleId}`;
      details.appendChild(note);
      const battleLink = document.createElement('a');
      battleLink.className = 'detail-game-link';
      battleLink.href = `https://app.warera.io/battle/${encodeURIComponent(activeBattleId)}`;
      battleLink.target = '_blank';
      battleLink.rel = 'noopener noreferrer';
      battleLink.textContent = 'فتح المعركة داخل WarEra ↗';
      details.appendChild(battleLink);
    }
    const selectedCountryId = feature.countryId || p.countryId || p.countryData?.id || (feature.kind === 'country' ? feature.id : null);
    if (selectedCountryId) {
      const countryLink = document.createElement('a');
      countryLink.className = 'detail-game-link';
      countryLink.href = `https://app.warera.io/country/${encodeURIComponent(selectedCountryId)}`;
      countryLink.target = '_blank';
      countryLink.rel = 'noopener noreferrer';
      countryLink.textContent = 'فتح الدولة داخل WarEra ↗';
      details.appendChild(countryLink);
    }
  }

  function searchFeature(query) {
    const term = normalized(query);
    if (!term) return null;
    return featureIndex.find((item) => normalized(item.name).includes(term) || normalized(item.id).includes(term) || normalized(item.countryId).includes(term));
  }

  function zoomToFeature(feature) {
    let center = null;
    if (feature.kind === 'region') center = feature.label?.position || feature.properties?.position;
    else center = feature.properties?.mapData?.centroid;
    if (!Array.isArray(center)) return;
    const point = project(center);
    if (!point) return;
    const w = 500;
    const h = w * BASE_VIEW.h / BASE_VIEW.w;
    currentView = { x: point[0] - w / 2, y: point[1] - h / 2, w, h };
    clampView();
    applyViewBox();
  }

  function clampView() {
    const minW = 125;
    const maxW = BASE_VIEW.w;
    currentView.w = Math.max(minW, Math.min(maxW, currentView.w));
    currentView.h = currentView.w * BASE_VIEW.h / BASE_VIEW.w;
    const marginX = currentView.w * 0.45;
    const marginY = currentView.h * 0.45;
    currentView.x = Math.max(-marginX, Math.min(BASE_VIEW.w - currentView.w + marginX, currentView.x));
    currentView.y = Math.max(-marginY, Math.min(BASE_VIEW.h - currentView.h + marginY, currentView.y));
  }

  async function loadMap(force = false) {
    loading.classList.remove('hidden');
    setStatus(force ? 'جارٍ تحديث بيانات الخريطة من WarEra…' : 'جارٍ الاتصال بمصدر بيانات خريطة WarEra…');
    $('refresh-map').disabled = true;
    try {
      const response = await fetch(`/api/map${force ? '?refresh=true' : ''}`, { headers: { Accept: 'application/json' } });
      const payload = await response.json();
      if (!response.ok) throw new Error(payload.detail || `HTTP ${response.status}`);
      mapData = payload;
      renderMap();
      const when = payload.updatedAt ? new Date(payload.updatedAt).toLocaleString() : 'وقت غير معروف';
      const cacheNote = payload.cached ? ' · من الذاكرة المؤقتة' : ' · تم الجلب من WarEra';
      const staleNote = payload.stale ? ' · تنبيه: البيانات المعروضة قديمة مؤقتاً' : '';
      setStatus(`تم تحميل الخريطة: ${when}${cacheNote}${staleNote}`, payload.stale ? 'warning' : 'ok');
    } catch (error) {
      setStatus(`تعذّر تحميل الخريطة: ${error.message}`, 'error');
      details.className = 'selection-details empty-details';
      details.textContent = 'تحقق من اتصال الإنترنت وإعدادات WarEra API، ثم حاول التحديث مجدداً.';
    } finally {
      loading.classList.add('hidden');
      $('refresh-map').disabled = false;
    }
  }

  function setMode(nextMode) {
    if (nextMode === mode || !mapData) return;
    mode = nextMode;
    document.querySelectorAll('.view-button').forEach((button) => button.classList.toggle('active', button.dataset.mode === mode));
    selectedElement = null;
    renderMap();
    details.className = 'selection-details empty-details';
    details.innerHTML = '<div class="empty-icon">⌖</div><strong>لا يوجد اختيار بعد</strong><span>اضغط على أي مساحة ملوّنة في الخريطة.</span>';
  }

  content.addEventListener('click', (event) => {
    if (dragMoved) { dragMoved = false; return; }
    const path = event.target.closest('[data-kind]');
    if (!path) return;
    const id = path.dataset.id;
    const feature = featureIndex.find((item) => item.kind === path.dataset.kind && item.id === id);
    if (feature) showSelection(feature, path);
  });

  content.addEventListener('keydown', (event) => {
    if (event.key !== 'Enter' && event.key !== ' ') return;
    const path = event.target.closest('[data-kind]');
    if (!path) return;
    event.preventDefault();
    path.dispatchEvent(new MouseEvent('click', { bubbles: true }));
  });

  document.querySelectorAll('.view-button').forEach((button) => button.addEventListener('click', () => setMode(button.dataset.mode)));
  $('toggle-country-labels').addEventListener('change', (event) => { const layer = $('country-label-layer'); if (layer) layer.style.display = event.target.checked ? '' : 'none'; });
  $('toggle-region-labels').addEventListener('change', (event) => { const layer = $('region-label-layer'); if (layer) layer.style.display = event.target.checked ? '' : 'none'; });
  $('toggle-attack-lines').addEventListener('change', (event) => { const layer = $('attack-layer'); if (layer) layer.style.display = event.target.checked ? '' : 'none'; });
  $('refresh-map').addEventListener('click', () => loadMap(true));
  $('reset-view').addEventListener('click', () => { currentView = { ...BASE_VIEW }; applyViewBox(); });
  const myCountryButton = $('my-country');
  if (myCountryButton) {
    myCountryButton.addEventListener('click', () => {
      const countryId = String(myCountryButton.dataset.countryId || '');
      if (!countryId || !mapData) return;
      setMode('countries');
      const feature = featureIndex.find((item) => item.id === countryId || item.countryId === countryId);
      if (!feature) {
        setStatus('لم أجد دولتك ضمن طبقة الدول الحالية. جرّب تحديث الخريطة.', 'warning');
        return;
      }
      const path = content.querySelector(`[data-kind="country"][data-id="${CSS.escape(feature.id)}"]`);
      showSelection(feature, path);
      zoomToFeature(feature);
      setStatus(`تم الانتقال إلى دولتك: ${feature.name}`, 'ok');
    });
  }
  $('search-form').addEventListener('submit', (event) => {
    event.preventDefault();
    const term = $('map-search').value;
    const feature = searchFeature(term);
    if (!feature) { setStatus('لم أعثر على دولة أو منطقة مطابقة في الطبقة الحالية.', 'warning'); return; }
    const path = content.querySelector(`[data-kind="${feature.kind}"][data-id="${CSS.escape(feature.id)}"]`);
    showSelection(feature, path);
    zoomToFeature(feature);
    setStatus(`تم العثور على: ${feature.name} · ${feature.id}`, 'ok');
  });

  // Pan and zoom are implemented with SVG viewBox, so the map has no external JS map dependency.
  svg.addEventListener('pointerdown', (event) => {
    if (event.button !== 0) return;
    const rect = svg.getBoundingClientRect();
    dragStart = { x: event.clientX, y: event.clientY, view: { ...currentView }, width: rect.width, height: rect.height };
    dragMoved = false;
  });
  window.addEventListener('pointermove', (event) => {
    if (!dragStart) return;
    const dx = event.clientX - dragStart.x;
    const dy = event.clientY - dragStart.y;
    if (Math.abs(dx) + Math.abs(dy) > 4) { dragMoved = true; svg.classList.add('dragging'); }
    if (!dragMoved) return;
    currentView = {
      ...dragStart.view,
      x: dragStart.view.x - dx * dragStart.view.w / Math.max(1, dragStart.width),
      y: dragStart.view.y - dy * dragStart.view.h / Math.max(1, dragStart.height)
    };
    clampView();
    applyViewBox();
  });
  const endPan = () => {
    if (!dragStart) return;
    dragStart = null;
    svg.classList.remove('dragging');
  };
  window.addEventListener('pointerup', endPan);
  window.addEventListener('pointercancel', endPan);
  svg.addEventListener('wheel', (event) => {
    event.preventDefault();
    const rect = svg.getBoundingClientRect();
    const fx = (event.clientX - rect.left) / Math.max(1, rect.width);
    const fy = (event.clientY - rect.top) / Math.max(1, rect.height);
    const anchorX = currentView.x + fx * currentView.w;
    const anchorY = currentView.y + fy * currentView.h;
    const factor = event.deltaY < 0 ? 0.82 : 1.22;
    const nextW = currentView.w * factor;
    const nextH = nextW * BASE_VIEW.h / BASE_VIEW.w;
    currentView = { x: anchorX - fx * nextW, y: anchorY - fy * nextH, w: nextW, h: nextH };
    clampView();
    applyViewBox();
  }, { passive: false });

  loadMap(false);
})();
