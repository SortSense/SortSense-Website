"""
Pure-Python SSR Renderer for /dashboard (SortSense Operations Console).

Restores and unifies the complete Admin & Janitor Operations Console in pure
Python, wired directly to our FastAPI + Supabase backend:
  - Operations Console Header & Controls (Role badge,
    5s auto-sync timestamp, All Stations filter dropdown, manual Refresh)
  - Full Tab Navigation: Overview, Priority Queue, Station Management,
    Staff Areas, Analytics, and Disposal History (ADMIN); Overview &
    Priority Queue (JANITOR, work-area scoped)
  - Station Management:
      1. Station & Hierarchy Registry (thumbnails, location/GPS, F/A/B counts,
         status badge, + New Station, Edit with full Floors -> Areas -> Bins
         hierarchy & photo upload, View, Refresh)
      2. Campus Station Fleet (All / Normal <60% / Warning 60-84% / Critical >=85%
         filter pills, GPS coordinates, live/offline stale badges, last reading,
         QR GPS provisioning trigger, 4 compartment mini fill gauges)
      3. Station Inspector (GPS provisioning modal via /api/bins/provision,
         Compartment Fill Gauges with Max Fill %, per-compartment Empty +
         station-wide Confirm Emptying Bins)
      4. Hardware Controllers & Sensor Telemetry + ADMIN ToF Simulator
  - Staff Areas (Janitor On-Campus / Off-Campus work-area assignment manager)
  - Student Sorting Behavior Analytics (4x4 Confusion Matrix + CSV export)
  - Disposal History (AI Verified Waste Disposal Log)
"""

from __future__ import annotations

import json
from typing import Any, Dict

from api.ui.dashboard_components import (
    COMPARTMENT_META,
    COMPARTMENT_SLUGS,
    FLEET_FILTER_OPTIONS,
    build_console_header_section,
    get_dashboard_inline_icons,
    render_dashboard_access_denied_page,
)
from api.ui.html import div, main_el, raw
from api.ui.layout import render_page_shell

_DASHBOARD_JS = r"""
(function() {
  var bootEl = document.getElementById('dashboard-boot-data');
  var boot = {
    role: 'JANITOR',
    fullName: 'Staff User',
    isAdmin: false,
    compartments: ['plastic', 'paper', 'metal', 'general'],
    catMeta: {},
    fleetFilters: [],
    icons: {}
  };
  try {
    if (bootEl) boot = JSON.parse(bootEl.textContent || '{}');
  } catch (e) {}

  var isAdmin = Boolean(boot.isAdmin);
  var COMPARTMENTS = boot.compartments || ['plastic', 'paper', 'metal', 'general'];
  var CAT_META = boot.catMeta || {
    plastic: { label: 'Plastic', color: '#38A6A0', bg_soft: '#E9F6F5' },
    paper: { label: 'Paper', color: '#D49A3A', bg_soft: '#FCF5E9' },
    metal: { label: 'Metal', color: '#71849A', bg_soft: '#F0F3F7' },
    general: { label: 'General Waste', color: '#776F68', bg_soft: '#F4F2F0' }
  };
  var ICONS = boot.icons || {};

  var keySeq = 0;
  function nextKey(prefix) {
    keySeq += 1;
    return prefix + '-' + Date.now() + '-' + keySeq;
  }

  var state = {
    tab: 'overview',
    stationFilter: 'all',
    focusedStationId: null,
    fleetFilter: 'all',
    stations: [],
    workArea: null,
    analytics: null,
    recentEvents: [],
    lastUpdated: null,
    // Overview emptying & compact station switcher controls
    emptyTarget: 'all',
    emptyNotes: '',
    ovStationSearch: '',
    ovStationZone: 'all',
    // Station Inspector emptying controls
    inspectorNotes: '',
    inspectorEmptying: null,
    inspectorSuccess: null,
    inspectorError: null,
    // Priority Queue confirmation modal
    priorityModalItem: null,
    priorityModalNotes: '',
    priorityModalError: null,
    priorityModalBusy: false,
    // GPS Provisioning QR modal
    provisionModalStation: null,
    provisionName: '',
    provisionLat: '',
    provisionLng: '',
    provisionError: null,
    provisionBusy: false,
    // Analytics tab
    behaviorRange: 'today',
    behaviorReport: null,
    behaviorEventFilter: 'all',
    // Station Management & Hierarchy Registry tab
    adminStations: [],
    adminStationsLoaded: false,
    regSearch: '',
    regFilter: 'all',
    hwSearch: '',
    hwFilter: 'all',
    wasteCategories: [],
    stationModalMode: null,
    editingCode: null,
    stationForm: null,
    collapsedFloors: {},
    stationModalError: null,
    stationPhotoError: null,
    stationUploadingPhoto: false,
    stationGpsBusy: false,
    stationGpsError: null,
    stationGpsStatus: null,
    // Delete Station confirmation modal
    deleteModalStation: null,
    deleteModalBusy: false,
    deleteModalError: null,
    deleteModalRequiresForce: false,
    // ToF Simulator (inside Station Management)
    simBinId: '',
    simFillPct: '75',
    simStatus: 'NORMAL',
    // Staff Areas tab
    janitors: [],
    janitorStations: [],
    janitorStationSearch: '',
    selectedJanitorId: null,
    janitorDraftCodes: [],
    janitorMigrationReq: false,
    janitorMigrationHint: '',
    // Polling guard
    fetching: false
  };

  function esc(str) {
    return String(str == null ? '' : str)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;');
  }

  function wrapSelect(selectHtml, wrapperCls, isCompact) {
    var iconPos = isCompact
      ? 'pointer-events-none absolute right-2.5 top-1/2 -translate-y-1/2 text-[#5E6D64] flex items-center'
      : 'pointer-events-none absolute right-3.5 top-1/2 -translate-y-1/2 text-[#5E6D64] flex items-center';
    return '<div class="relative ' + (wrapperCls || '') + '">' +
      selectHtml +
      '<span class="' + iconPos + '">' + (ICONS.chevron_down || '') + '</span>' +
    '</div>';
  }

  function fmtCat(slug) {
    if (slug === 'general') return 'General Waste';
    if (!slug) return 'Unknown';
    return slug.charAt(0).toUpperCase() + slug.slice(1);
  }

  function resolveCategoryStyle(slug, name) {
    var low = String(name || slug || '').trim().toLowerCase();
    var s = String(slug || '').trim().toLowerCase();
    if (s === 'plastic' || low.indexOf('plastic') !== -1) {
      return { color: '#38A6A0', bgSoft: '#E9F6F5', textColor: '#2B8580', shortLabel: 'Plastic', emptyTarget: 'plastic' };
    }
    if (s === 'paper' || low.indexOf('paper') !== -1) {
      return { color: '#D49A3A', bgSoft: '#FCF5E9', textColor: '#B57D24', shortLabel: 'Paper', emptyTarget: 'paper' };
    }
    if (s === 'metal' || low.indexOf('metal') !== -1 || low.indexOf('can') !== -1) {
      return { color: '#71849A', bgSoft: '#F0F3F7', textColor: '#56697F', shortLabel: low.indexOf('can') !== -1 ? 'Cans/Metal' : 'Metal', emptyTarget: 'metal' };
    }
    if (s === 'general' || low.indexOf('general') !== -1) {
      return { color: '#776F68', bgSoft: '#F4F2F0', textColor: '#5C554F', shortLabel: 'General', emptyTarget: 'general' };
    }
    if (low.indexOf('kitchen') !== -1 || low.indexOf('food') !== -1 || low.indexOf('organic') !== -1) {
      return { color: '#65A30D', bgSoft: '#F3F9E8', textColor: '#4D7C0F', shortLabel: 'Kitchen', emptyTarget: null };
    }
    if (low.indexOf('glass') !== -1) {
      return { color: '#0284C7', bgSoft: '#EBF6FC', textColor: '#0369A1', shortLabel: 'Glass', emptyTarget: null };
    }
    var fallbackLabel = String(name || slug || 'Other').trim();
    return { color: '#176B45', bgSoft: '#EDF6F0', textColor: '#14532D', shortLabel: fallbackLabel, emptyTarget: null };
  }

  function getStationCompartments(st) {
    var items = [];
    var byKey = {};
    var totalBins = 0;

    if (st && Array.isArray(st.floors) && st.floors.length > 0) {
      st.floors.forEach(function(fl) {
        (fl.disposal_areas || []).forEach(function(ar) {
          (ar.bins || []).forEach(function(b) {
            if (!b || b.is_active === false) return;
            totalBins += 1;
            var rawName = String(b.category_name || '').trim() || fmtCat(b.category_slug);
            var slug = b.category_slug || null;
            var key = String(b.category_id || rawName.toLowerCase());
            var style = resolveCategoryStyle(slug, rawName);
            var locTag = [fl.floor_name, ar.area_name].filter(Boolean).join(' · ');

            if (!byKey[key]) {
              var entry = {
                key: key,
                label: rawName,
                shortLabel: style.shortLabel,
                color: style.color,
                bgSoft: style.bgSoft,
                textColor: style.textColor,
                emptyTarget: style.emptyTarget,
                count: 0,
                locations: [],
                fill: null,
                hasError: false,
                hasValidFill: false
              };
              byKey[key] = entry;
              items.push(entry);
            }
            var cur = byKey[key];
            cur.count += 1;
            if (locTag && cur.locations.indexOf(locTag) === -1) cur.locations.push(locTag);

            var op = String(b.operational_status || '').toUpperCase();
            var f = b.fill_percentage;
            if (op === 'SENSOR_ERROR') {
              cur.hasError = true;
            } else if (typeof f === 'number' && isFinite(f)) {
              cur.hasValidFill = true;
              cur.fill = cur.fill === null ? f : Math.max(cur.fill, f);
            }
          });
        });
      });
    }

    if (items.length === 0 && st) {
      COMPARTMENTS.forEach(function(cat) {
        var meta = CAT_META[cat] || { label: fmtCat(cat), color: '#176B45', bg_soft: '#EDF6F0' };
        var style = resolveCategoryStyle(cat, meta.label);
        var fill = st.fill_levels ? st.fill_levels[cat] : null;
        var hasErr = (st.sensor_error_categories || []).indexOf(cat) !== -1;
        var valid = typeof fill === 'number' && isFinite(fill);
        totalBins += 1;
        items.push({
          key: cat,
          label: meta.label,
          shortLabel: style.shortLabel,
          color: style.color,
          bgSoft: style.bgSoft,
          textColor: style.textColor,
          emptyTarget: cat,
          count: 1,
          locations: [],
          fill: valid ? fill : null,
          hasError: hasErr,
          hasValidFill: valid
        });
      });
    }

    items.forEach(function(it) {
      if (it.hasValidFill) it.hasError = false;
    });

    return { items: items, totalBins: totalBins, categoryCount: items.length };
  }

  function fmtTimeShort(iso) {
    if (!iso) return 'No reading';
    try {
      return new Date(iso).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
    } catch (e) {
      return 'No reading';
    }
  }

  function fmtTimeFull(iso) {
    if (!iso) return '—';
    try {
      return new Date(iso).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' });
    } catch (e) {
      return '—';
    }
  }

  function hasValidCoords(st) {
    return (
      st &&
      typeof st.latitude === 'number' &&
      typeof st.longitude === 'number' &&
      isFinite(st.latitude) &&
      isFinite(st.longitude) &&
      (st.latitude !== 0 || st.longitude !== 0)
    );
  }

  function showToast(msg, isErr) {
    var el = document.getElementById('dash-toast');
    if (!el) return;
    el.className = isErr
      ? 'rounded-2xl bg-[#FFF0EE] border border-[#FADAD7] text-[#B93832] px-4 py-3 text-xs font-semibold flex items-center justify-between gap-3'
      : 'rounded-2xl bg-[#14532D] text-white px-4 py-3 text-xs font-semibold shadow-md flex items-center justify-between gap-3';
    el.innerHTML = '<span>' + esc(msg) + '</span><button type="button" id="dash-toast-close" class="opacity-80 hover:opacity-100 text-xs">Dismiss</button>';
    el.classList.remove('hidden');
    var c = document.getElementById('dash-toast-close');
    if (c) c.onclick = function() { el.classList.add('hidden'); };
    clearTimeout(window.__dashToastTimer);
    window.__dashToastTimer = setTimeout(function() { el.classList.add('hidden'); }, 5000);
  }

  function showAlert(msg) {
    var el = document.getElementById('dash-alert');
    if (!el) return;
    if (!msg) {
      el.classList.add('hidden');
      el.textContent = '';
    } else {
      el.textContent = msg;
      el.classList.remove('hidden');
    }
  }

  async function apiFetch(url, opts) {
    var res = await fetch(url, Object.assign({ credentials: 'same-origin', cache: 'no-store' }, opts || {}));
    if (res.status === 401) {
      window.location.assign('/login');
      throw new Error('Session expired');
    }
    return res;
  }

  function sortStations(list) {
    return list.slice().sort(function(a, b) {
      var aCal = hasValidCoords(a);
      var bCal = hasValidCoords(b);
      if (aCal !== bCal) return aCal ? -1 : 1;
      var aTest = /\btest\b/i.test(String(a.name || '')) || /\btest\b/i.test(String(a.station_id || ''));
      var bTest = /\btest\b/i.test(String(b.name || '')) || /\btest\b/i.test(String(b.station_id || ''));
      if (aTest !== bTest) return aTest ? 1 : -1;
      if (a.is_online !== b.is_online) return a.is_online ? -1 : 1;
      return String(a.name || '').localeCompare(String(b.name || ''));
    });
  }

  function resolveStationStatus(st) {
    if (st.has_sensor_error) {
      return {
        key: 'sensor-error',
        label: 'SENSOR ERROR',
        cls: 'bg-[#FFEDE5] text-[#9A3412] border-[#FDCBB9]'
      };
    }
    if (!st.is_online && (st.connectivity_status === 'UNKNOWN' || !st.updated_at)) {
      return {
        key: 'unavailable',
        label: 'UNKNOWN',
        cls: 'bg-[#EFF2EF] text-[#65736A] border-[#E1E8E1]'
      };
    }
    if (!st.is_online) {
      return {
        key: 'offline',
        label: st.is_stale ? 'OFFLINE (Stale)' : 'OFFLINE',
        cls: 'bg-[#EFF2EF] text-[#65736A] border-[#E1E8E1]'
      };
    }
    if (st.status_color === 'red') {
      return {
        key: 'critical',
        label: 'Critical (≥85%)',
        cls: 'bg-[#FFF0EE] text-[#C84F49] border-[#FADAD7]'
      };
    }
    if (st.status_color === 'yellow') {
      return {
        key: 'warning',
        label: 'Warning (60–84%)',
        cls: 'bg-[#FFF6E4] text-[#C48419] border-[#FDE8BF]'
      };
    }
    if (st.status_color === 'green') {
      return {
        key: 'normal',
        label: 'Normal (<60%)',
        cls: 'bg-[#E9F3ED] text-[#176B45] border-[#CDE3D5]'
      };
    }
    return {
      key: 'unavailable',
      label: 'UNKNOWN',
      cls: 'bg-[#EFF2EF] text-[#65736A] border-[#E1E8E1]'
    };
  }

  function renderStatusBadgeHtml(st) {
    var r = resolveStationStatus(st);
    return '<span class="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-[11px] font-semibold border whitespace-nowrap ' + r.cls + '">' + esc(r.label) + '</span>';
  }

  function computeStationHealth(st) {
    var isLive = Boolean(st.is_online && !st.is_stale);
    var flatBins = [];
    (st.floors || []).forEach(function(fl) {
      (fl.disposal_areas || []).forEach(function(ar) {
        (ar.bins || []).forEach(function(b) {
          if (b && b.is_active !== false) flatBins.push(b);
        });
      });
    });

    var totalBins = 0;
    var activeToF = 0;
    var cachedReadings = 0;
    var simulatedReadings = 0;
    var sensorErrors = 0;

    if (flatBins.length > 0) {
      flatBins.forEach(function(b) {
        totalBins += 1;
        var op = String(b.operational_status || '').toUpperCase();
        var src = String(b.reading_source || '').toUpperCase();
        var hasFill = typeof b.fill_percentage === 'number' && isFinite(b.fill_percentage);
        if (op === 'SENSOR_ERROR') {
          sensorErrors += 1;
          return;
        }
        if (hasFill) {
          if (src === 'SIMULATED') {
            simulatedReadings += 1;
          } else if (isLive && op !== 'OFFLINE') {
            activeToF += 1;
          } else {
            cachedReadings += 1;
          }
        }
      });
    } else {
      COMPARTMENTS.forEach(function(c) {
        totalBins += 1;
        var hasErr = (st.sensor_error_categories || []).indexOf(c) !== -1;
        var val = st.fill_levels ? st.fill_levels[c] : null;
        if (hasErr) {
          sensorErrors += 1;
        } else if (typeof val === 'number' && isFinite(val)) {
          if (isLive) activeToF += 1;
          else cachedReadings += 1;
        }
      });
    }

    return {
      isLive: isLive,
      totalBins: totalBins,
      activeToF: activeToF,
      cachedReadings: cachedReadings,
      simulatedReadings: simulatedReadings,
      sensorErrors: sensorErrors
    };
  }

  function formatSensorSummary(st, h) {
    if (h.totalBins === 0) return '0 configured bins';
    var fault = h.sensorErrors > 0 ? (' · ' + h.sensorErrors + ' fault' + (h.sensorErrors === 1 ? '' : 's')) : '';
    if (h.isLive) {
      var parts = [h.activeToF + ' / ' + h.totalBins + ' active ToF'];
      if (h.simulatedReadings > 0) parts.push(h.simulatedReadings + ' simulated');
      return parts.join(' · ') + fault;
    }
    if (st.is_stale) {
      var stDetail = h.cachedReadings > 0 ? (' (' + h.cachedReadings + ' stale cached)') : ' (stale)';
      return '0 / ' + h.totalBins + ' active' + stDetail + fault;
    }
    var cDetail = h.cachedReadings > 0 ? (' (' + h.cachedReadings + ' cached)') : '';
    return '0 / ' + h.totalBins + ' active' + cDetail + fault;
  }

  function getScopedStations() {
    if (state.stationFilter === 'all') return state.stations;
    var match = state.stations.filter(function(s) { return s.station_id === state.stationFilter; });
    return match.length ? match : state.stations;
  }

  function getScopedEvents() {
    if (state.stationFilter === 'all') return state.recentEvents;
    return state.recentEvents.filter(function(e) { return e.station_id === state.stationFilter; });
  }

  function getActiveStation() {
    if (state.stationFilter !== 'all') {
      return state.stations.find(function(s) { return s.station_id === state.stationFilter; }) || state.stations[0] || null;
    }
    return state.stations.find(function(s) { return s.station_id === state.focusedStationId; }) || state.stations[0] || null;
  }

  function computeKpis() {
    var scoped = getScopedStations();
    var events = getScopedEvents();
    var online = scoped.filter(function(s) { return s.is_online && !s.is_stale; }).length;
    var critical = 0;
    var totalBins = 0;
    var activeToF = 0;

    scoped.forEach(function(st) {
      var h = computeStationHealth(st);
      totalBins += h.totalBins;
      activeToF += h.activeToF;
      COMPARTMENTS.forEach(function(c) {
        var fill = st.fill_levels ? st.fill_levels[c] : null;
        var hasErr = (st.sensor_error_categories || []).indexOf(c) !== -1;
        if (!hasErr && typeof fill === 'number' && isFinite(fill) && fill >= 80) critical += 1;
      });
    });

    var eventsLogged = (state.stationFilter === 'all' && state.analytics)
      ? (state.analytics.total_items_today || 0)
      : events.length;
    var avgConf = events.length
      ? Math.round(events.reduce(function(sum, e) { return sum + (e.confidence <= 1 ? e.confidence * 100 : e.confidence); }, 0) / events.length)
      : null;

    return {
      totalStations: scoped.length,
      onlineStations: online,
      criticalBins: critical,
      totalBins: totalBins,
      activeToF: activeToF,
      offlineOrNa: Math.max(0, totalBins - activeToF),
      eventsLogged: eventsLogged,
      avgConfidence: avgConf
    };
  }

  function fillThresholdStyle(fill, hasErr) {
    if (hasErr) {
      return { level: 'error', statusText: 'Sensor Error', barColor: '#9A3412', badgeCls: 'bg-[#FFEDE5] text-[#9A3412] border-[#FDCBB9]' };
    }
    if (typeof fill !== 'number' || !isFinite(fill)) {
      return { level: 'offline', statusText: 'Sensor Offline / N/A', barColor: '#CBD5E1', badgeCls: 'bg-[#EFF2EF] text-[#606E66] border-[#DCE3DC]' };
    }
    if (fill >= 80) {
      return { level: 'critical', statusText: 'Critical', barColor: '#DC4C46', badgeCls: 'bg-[#FFF0EE] text-[#B93832] border-[#FAD6D2]' };
    }
    if (fill >= 50) {
      return { level: 'warning', statusText: 'Filling', barColor: '#D98A1C', badgeCls: 'bg-[#FFF6E4] text-[#9A6310] border-[#FDE8BF]' };
    }
    return { level: 'normal', statusText: 'Healthy', barColor: '#14532D', badgeCls: 'bg-[#E9F4EC] text-[#14532D] border-[#CBE4D3]' };
  }

  function syncHeaderControls() {
    var syncEl = document.getElementById('dash-sync-time');
    if (syncEl && state.lastUpdated) {
      syncEl.textContent = 'Synced ' + state.lastUpdated.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' }) + ' (5s auto)';
    }

    var areaEl = document.getElementById('dash-work-area-pill');
    if (areaEl && !isAdmin && state.workArea) {
      areaEl.textContent = state.workArea.summary_label || 'Assigned Area';
      areaEl.classList.remove('hidden');
    }

    var selEl = document.getElementById('dash-station-filter');
    if (selEl) {
      var prev = state.stationFilter;
      var firstLabel = (isAdmin ? 'All Stations' : 'My Work Area') + ' (' + state.stations.length + ')';
      var html = '<option value="all">' + esc(firstLabel) + '</option>';
      state.stations.forEach(function(st) {
        html += '<option value="' + esc(st.station_id) + '">' + esc(st.station_id + ' — ' + st.name) + '</option>';
      });
      selEl.innerHTML = html;
      selEl.value = state.stations.some(function(s) { return s.station_id === prev; }) ? prev : 'all';
    }

    var kpi = computeKpis();
    var badgeEl = document.getElementById('tab-priority-badge');
    if (badgeEl) {
      if (kpi.criticalBins > 0) {
        badgeEl.textContent = String(kpi.criticalBins);
        badgeEl.classList.remove('hidden');
      } else {
        badgeEl.classList.add('hidden');
      }
    }

    document.querySelectorAll('[data-dash-tab]').forEach(function(btn) {
      var id = btn.getAttribute('data-dash-tab');
      var active = id === state.tab;
      btn.setAttribute('aria-selected', active ? 'true' : 'false');
      btn.className = 'inline-flex items-center gap-1.5 rounded-full min-h-[38px] px-3.5 py-1.5 text-xs font-semibold transition-colors whitespace-nowrap shrink-0 ' +
        (active ? 'bg-[#14532D] text-white shadow-sm' : 'bg-transparent text-[#55655C] hover:bg-[#F2F6F2] hover:text-[#14532D]');
    });
  }

  async function executeEmptyBin(stationId, compartment, notes) {
    var res = await apiFetch('/api/bins/empty', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        station_id: stationId,
        compartment: compartment,
        notes: (notes || '').trim() || null
      })
    });
    var body = await res.json().catch(function() { return {}; });
    if (!res.ok) {
      throw new Error(body.detail || ('Failed to empty bin (HTTP ' + res.status + ')'));
    }
    return body;
  }

  /* =====================================================================
   * 1. OVERVIEW TAB (KPI Strip + Bento Station Control + Side Widgets)
   * ===================================================================== */
  function classifyStationGroup(st) {
    var code = String(st.station_id || '');
    var name = String(st.name || '');
    if (/\btest\b/i.test(code) || /\btest\b/i.test(name) || /^RLS-/i.test(code)) return 'other';
    if (/^ST-DORM-/i.test(code) || /\bdorm\b/i.test(name) || /\bdorms\b/i.test(name)) return 'dorm';
    return 'academic';
  }

  function getOverviewSwitcherStations(activeId) {
    var q = (state.ovStationSearch || '').trim().toLowerCase();
    var zone = state.ovStationZone || 'all';
    var list = (state.stations || []).filter(function(st) {
      if (zone !== 'all') {
        var stZone = st.campus_zone === 'OFF_CAMPUS' ? 'OFF_CAMPUS' : 'ON_CAMPUS';
        if (stZone !== zone) return false;
      }
      if (q) {
        var hay = (
          String(st.name || '') + ' ' +
          String(st.station_id || '') + ' ' +
          String(st.location_name || '')
        ).toLowerCase();
        if (hay.indexOf(q) === -1) return false;
      }
      return true;
    });

    var groups = [
      { key: 'academic', label: 'Academic & Shared', items: [] },
      { key: 'dorm', label: 'Dormitories', items: [] },
      { key: 'other', label: 'Test / Other', items: [] }
    ];
    var map = { academic: groups[0].items, dorm: groups[1].items, other: groups[2].items };
    list.forEach(function(st) {
      map[classifyStationGroup(st)].push(st);
    });
    groups.forEach(function(g) {
      g.items.sort(function(a, b) {
        return String(a.name || '').localeCompare(String(b.name || ''));
      });
    });

    var flat = [];
    groups.forEach(function(g) {
      g.items.forEach(function(st) { flat.push(st); });
    });

    var optsHtml = '';
    if (flat.length === 0) {
      optsHtml = '<option value="" disabled selected>No matching stations</option>';
    } else {
      var hasActive = flat.some(function(st) { return st.station_id === activeId; });
      if (!hasActive && activeId) {
        var cur = (state.stations || []).find(function(st) { return st.station_id === activeId; });
        if (cur) {
          optsHtml += '<optgroup label="Currently Viewing"><option value="' + esc(cur.station_id) + '" selected>' + esc(cur.name + ' (' + cur.station_id + ')') + '</option></optgroup>';
        }
      }
      groups.forEach(function(g) {
        if (!g.items.length) return;
        optsHtml += '<optgroup label="' + esc(g.label + ' (' + g.items.length + ')') + '">' +
          g.items.map(function(st) {
            var isSel = st.station_id === activeId;
            return '<option value="' + esc(st.station_id) + '"' + (isSel ? ' selected' : '') + '>' +
              esc(st.name + ' (' + st.station_id + ')') + '</option>';
          }).join('') +
        '</optgroup>';
      });
    }

    var idx = flat.findIndex(function(st) { return st.station_id === activeId; });
    return { flat: flat, optsHtml: optsHtml, index: idx };
  }

  function renderOverviewStationSwitcher(active) {
    if (state.stationFilter !== 'all' || state.stations.length <= 1) return '';
    var activeId = active ? active.station_id : null;
    var sw = getOverviewSwitcherStations(activeId);
    var posLabel = sw.flat.length === 0
      ? '0 / 0'
      : ((sw.index >= 0 ? (sw.index + 1) : 1) + ' / ' + sw.flat.length);
    var hasOffCampus = (state.stations || []).some(function(st) { return st.campus_zone === 'OFF_CAMPUS'; });

    return (
      '<div class="flex flex-col sm:flex-row sm:flex-wrap xl:flex-nowrap items-stretch sm:items-center gap-2 pt-1 min-w-0">' +
        '<div class="relative w-full sm:w-40 shrink-0">' +
          '<input id="ov-station-search" type="search" value="' + esc(state.ovStationSearch) + '" placeholder="Filter stations..." aria-label="Filter stations" class="w-full h-9 px-3 rounded-xl border border-[#DCE5DC] bg-[#F8FAF8] focus:bg-white text-xs text-[#202A25] focus:outline-none focus:border-[#14532D]" />' +
        '</div>' +
        '<div class="flex flex-nowrap items-center gap-2 flex-1 min-w-0">' +
          wrapSelect(
            '<select id="ov-station-switcher" aria-label="Select campus station" class="ss-select appearance-none w-full h-9 pl-3.5 pr-9 rounded-xl border border-[#DCE5DC] bg-white hover:bg-[#FAFBF9] text-xs font-semibold text-[#14231B] focus:outline-none focus:ring-2 focus:ring-[#14532D]/15 focus:border-[#14532D] truncate cursor-pointer transition-colors">' +
              sw.optsHtml +
            '</select>',
            'flex-1 min-w-0 sm:min-w-[180px]',
            false
          ) +
          '<div class="inline-flex items-center justify-center gap-1 shrink-0 rounded-xl border border-[#DCE5DC] bg-[#F8FAF8] px-1.5 h-9">' +
            '<button type="button" id="ov-station-prev" title="Previous station" aria-label="Previous station" class="h-7 w-7 rounded-lg hover:bg-white text-[#14532D] font-bold text-sm grid place-items-center transition-colors">‹</button>' +
            '<span id="ov-station-pos" class="px-1.5 text-[11px] font-semibold text-[#55655C] tabular-nums whitespace-nowrap">' + esc(posLabel) + '</span>' +
            '<button type="button" id="ov-station-next" title="Next station" aria-label="Next station" class="h-7 w-7 rounded-lg hover:bg-white text-[#14532D] font-bold text-sm grid place-items-center transition-colors">›</button>' +
          '</div>' +
        '</div>' +
        (hasOffCampus
          ? wrapSelect(
              '<select id="ov-station-zone" aria-label="Filter by campus zone" class="ss-select appearance-none w-full h-9 pl-3.5 pr-9 rounded-xl border border-[#DCE5DC] bg-white hover:bg-[#FAFBF9] text-xs font-semibold text-[#4B5B52] focus:outline-none focus:ring-2 focus:ring-[#14532D]/15 focus:border-[#14532D] cursor-pointer transition-colors">' +
                '<option value="all"' + (state.ovStationZone === 'all' ? ' selected' : '') + '>All Zones</option>' +
                '<option value="ON_CAMPUS"' + (state.ovStationZone === 'ON_CAMPUS' ? ' selected' : '') + '>On-Campus</option>' +
                '<option value="OFF_CAMPUS"' + (state.ovStationZone === 'OFF_CAMPUS' ? ' selected' : '') + '>Off-Campus</option>' +
              '</select>',
              'w-full sm:w-auto shrink-0',
              false
            )
          : '') +
      '</div>'
    );
  }

  function renderOverview() {
    var kpi = computeKpis();
    var active = getActiveStation();
    var scoped = getScopedStations();
    var events = getScopedEvents();

    var urgent = [];
    scoped.forEach(function(st) {
      COMPARTMENTS.forEach(function(cat) {
        var fill = st.fill_levels ? st.fill_levels[cat] : null;
        var hasErr = (st.sensor_error_categories || []).indexOf(cat) !== -1;
        if (!hasErr && typeof fill === 'number' && isFinite(fill) && fill >= 80) {
          urgent.push({ station_id: st.station_id, station_name: st.name, category: cat, fill: fill, updated_at: st.updated_at });
        }
      });
    });
    urgent.sort(function(a, b) { return b.fill - a.fill; });

    var stationSwitcherHtml = renderOverviewStationSwitcher(active);

    var telemetryHtml = '';
    if (!active) {
      telemetryHtml = '<div class="bg-white rounded-2xl border border-[#E5EAE4] p-8 text-center"><h2 class="font-jakarta text-base font-bold text-[#14231B]">No Active Station Available</h2><p class="mt-1 text-xs text-[#617067]">Stations assigned to your work area will appear here automatically.</p></div>';
    } else {
      var ovCompData = getStationCompartments(active);
      var ovTargetOpts = '<option value="all"' + (state.emptyTarget === 'all' ? ' selected' : '') + '>All Compartments (' + ovCompData.totalBins + ' bins)</option>';
      var seenTargets = {};
      ovCompData.items.forEach(function(it) {
        if (it.emptyTarget && !seenTargets[it.emptyTarget]) {
          seenTargets[it.emptyTarget] = true;
          ovTargetOpts += '<option value="' + esc(it.emptyTarget) + '"' + (state.emptyTarget === it.emptyTarget ? ' selected' : '') + '>' + esc(it.label) + ' Only</option>';
        }
      });

      var compCards = ovCompData.items.map(function(it) {
        var t = fillThresholdStyle(it.fill, it.hasError);
        var valid = t.level !== 'offline' && t.level !== 'error';
        var pct = valid ? Math.round(it.fill) : null;
        var barW = it.hasError ? 100 : (valid ? Math.min(100, Math.max(0, pct)) : 0);
        var canIsolate = Boolean(it.emptyTarget);
        var isSel = canIsolate && state.emptyTarget === it.emptyTarget;
        var numCls = !valid ? 'text-[#7A8880]' : (t.level === 'critical' ? 'text-[#B93832]' : (t.level === 'warning' ? 'text-[#9A6310]' : 'text-[#14532D]'));
        var countChip = it.count > 1
          ? '<span class="rounded-md bg-[#EEF3EE] px-1.5 py-0.5 text-[10px] font-mono font-bold text-[#4B5B52] shrink-0">×' + it.count + '</span>'
          : '';
        var subHint = !valid
          ? (it.count > 1 ? (it.count + ' bins · awaiting ToF') : 'Awaiting ToF reading')
          : (isSel ? 'Targeted to empty' : (canIsolate ? 'Click to isolate' : 'Reset via All Compartments'));
        return (
          '<button type="button" ' + (canIsolate ? ('data-ov-pick-comp="' + esc(it.emptyTarget) + '"') : 'disabled') + ' class="text-left rounded-xl border p-4 transition-all ' +
            (isSel ? 'bg-[#F4F9F5] border-[#14532D] ring-2 ring-[#14532D]/12 shadow-sm' : (canIsolate ? 'bg-[#FAFBFA] border-[#E5EAE4] hover:border-[#B6CEBE] hover:bg-white' : 'bg-[#FAFBFA] border-[#E5EAE4] cursor-default')) + '">' +
            '<div class="flex items-start justify-between gap-2">' +
              '<span class="inline-flex items-center gap-2 min-w-0 font-jakarta text-sm font-bold text-[#1A2620]"><span class="h-3 w-3 rounded-full shrink-0" style="background:' + it.color + '"></span><span class="truncate" title="' + esc(it.label) + '">' + esc(it.label) + '</span>' + countChip + '</span>' +
              '<span class="inline-flex items-center rounded-full px-2 py-0.5 text-[10px] font-bold border whitespace-nowrap ' + t.badgeCls + '">' + esc(t.statusText) + '</span>' +
            '</div>' +
            '<div class="mt-3 flex items-baseline justify-between gap-2">' +
              '<span class="font-jakarta text-2xl font-extrabold tabular-nums tracking-tight ' + numCls + '">' + (it.hasError ? 'ERR' : (valid ? pct + '%' : 'N/A')) + '</span>' +
              '<span class="text-[11px] text-[#6B7A71] truncate">' + esc(subHint) + '</span>' +
            '</div>' +
            '<div class="mt-2.5 h-2.5 w-full rounded-full bg-[#E5ECE6] overflow-hidden"><div class="h-full rounded-full transition-all duration-300" style="width:' + barW + '%;background:' + t.barColor + ';opacity:' + (it.hasError ? '0.35' : '1') + '"></div></div>' +
          '</button>'
        );
      }).join('');

      var zonePill = active.campus_zone === 'OFF_CAMPUS'
        ? '<span class="inline-flex items-center rounded-full px-2.5 py-0.5 text-[11px] font-semibold uppercase tracking-wide bg-[#FFF6E4] text-[#9A6310] border border-[#FDE8BF] whitespace-nowrap">Off-Campus</span>'
        : '<span class="inline-flex items-center rounded-full px-2.5 py-0.5 text-[11px] font-semibold uppercase tracking-wide bg-[#EEF5F0] text-[#14532D] border border-[#CBE4D3] whitespace-nowrap">On-Campus</span>';

      var locLabel = active.location_name
        ? active.location_name
        : (hasValidCoords(active) ? (active.latitude.toFixed(4) + ', ' + active.longitude.toFixed(4)) : 'Coordinates pending');

      telemetryHtml =
        '<section class="bg-white rounded-2xl border border-[#E5EAE4] shadow-[0_1px_3px_rgba(20,83,45,0.04)] overflow-hidden">' +
          '<div class="px-5 py-4 border-b border-[#EDF1EC] space-y-3">' +
            '<div class="space-y-1.5">' +
              '<div class="flex flex-wrap items-center justify-between gap-2">' +
                '<h2 class="font-jakarta text-base sm:text-lg font-extrabold text-[#14231B] min-w-0 truncate" title="' + esc(active.name) + '">' + esc(active.name) + '</h2>' +
                '<div class="flex items-center gap-1.5 shrink-0 flex-wrap">' +
                  zonePill +
                  renderStatusBadgeHtml(active) +
                '</div>' +
              '</div>' +
              '<div class="flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-[#617067]">' +
                '<span class="font-mono text-[11px] font-semibold px-2 py-0.5 rounded-md bg-[#F2F5F2] text-[#4B5B52] border border-[#E2E9E2] whitespace-nowrap">' + esc(active.station_id) + '</span>' +
                '<span class="text-[#D4DDD6]">•</span>' +
                '<span class="inline-flex items-center gap-1 min-w-0 max-w-full sm:max-w-[340px]" title="' + esc(locLabel) + '"><span class="text-[#14532D] shrink-0">' + (ICONS.map_pin || '') + '</span><span class="truncate">' + esc(locLabel) + '</span></span>' +
                '<span class="text-[#D4DDD6]">•</span>' +
                '<span class="inline-flex items-center gap-1 whitespace-nowrap">' + (ICONS.clock || '') + '<span>' + (active.updated_at ? 'Reading ' + fmtTimeShort(active.updated_at) + (active.is_stale ? ' (Stale)' : '') : 'No reading') + '</span></span>' +
              '</div>' +
            '</div>' +
            stationSwitcherHtml +
          '</div>' +
          '<div class="p-5 space-y-4">' +
            '<div class="flex flex-wrap items-center justify-between gap-2">' +
              '<p class="text-xs text-[#617067] m-0">Showing ' + ovCompData.categoryCount + ' configured ' + (ovCompData.categoryCount === 1 ? 'category' : 'categories') + ' (' + ovCompData.totalBins + ' ' + (ovCompData.totalBins === 1 ? 'bin' : 'bins') + '). Select a card to isolate, or reset all at once.</p>' +
              '<span class="hidden sm:inline-flex items-center gap-3 text-[11px] text-[#65736A]">' +
                '<span class="inline-flex items-center gap-1"><span class="w-2 h-2 rounded-full bg-[#14532D]"></span>&lt;50%</span>' +
                '<span class="inline-flex items-center gap-1"><span class="w-2 h-2 rounded-full bg-[#D98A1C]"></span>50–79%</span>' +
                '<span class="inline-flex items-center gap-1"><span class="w-2 h-2 rounded-full bg-[#DC4C46]"></span>≥80%</span>' +
              '</span>' +
            '</div>' +
            '<div class="grid grid-cols-1 sm:grid-cols-2 gap-3.5">' + compCards + '</div>' +
          '</div>' +
          '<div class="px-5 py-4 bg-[#F8FAF8] border-t border-[#EDF1EC] space-y-3">' +
            '<div class="flex flex-wrap items-center justify-between gap-2">' +
              '<span class="text-xs font-bold text-[#14231B]">Record Bin Emptying</span>' +
              '<span class="text-[11px] text-[#617067]">Logs to bin_emptying_events &amp; resets fill to 0%</span>' +
            '</div>' +
            '<div class="flex flex-col sm:flex-row sm:flex-wrap sm:items-center gap-2">' +
              wrapSelect(
                '<select id="ov-empty-target" aria-label="Target compartment to empty" class="ss-select appearance-none w-full h-10 pl-4 pr-10 rounded-xl border border-[#DCE5DC] bg-white hover:bg-[#FAFBF9] text-xs font-semibold text-[#14231B] focus:outline-none focus:ring-2 focus:ring-[#14532D]/15 focus:border-[#14532D] cursor-pointer transition-colors">' +
                  ovTargetOpts +
                '</select>',
                'w-full sm:w-auto shrink-0',
                false
              ) +
              '<input id="ov-empty-notes" type="text" value="' + esc(state.emptyNotes) + '" placeholder="Optional maintenance notes..." class="w-full sm:flex-1 sm:min-w-[160px] h-10 px-3 rounded-xl border border-[#DCE5DC] bg-white text-xs text-[#202A25]" />' +
              '<button type="button" id="ov-empty-submit" class="w-full sm:w-auto h-10 px-5 rounded-full bg-[#14532D] hover:bg-[#0F3F22] text-white text-xs font-semibold transition-colors">Confirm Emptying</button>' +
            '</div>' +
          '</div>' +
        '</section>';
    }

    var urgentWidget =
      '<section class="bg-white rounded-2xl border border-[#E5EAE4] p-5 shadow-[0_1px_2px_rgba(20,83,45,0.03)] space-y-3">' +
        '<div class="flex items-center justify-between gap-2">' +
          '<h3 class="font-jakarta text-sm font-bold text-[#14231B]">Priority Pickup Queue</h3>' +
          '<span class="text-[11px] font-bold px-2.5 py-0.5 rounded-full ' + (urgent.length ? 'bg-[#FFF0EE] text-[#B93832]' : 'bg-[#E9F4EC] text-[#14532D]') + '">' + urgent.length + ' critical</span>' +
        '</div>' +
        (urgent.length === 0
          ? '<p class="text-xs text-[#617067] py-4 text-center">All compartments in your scope are below 80%.</p>'
          : '<div class="space-y-2">' + urgent.slice(0, 5).map(function(u) {
              return '<div class="rounded-xl border border-[#FADAD7] bg-[#FFFDFC] p-3 flex items-center justify-between gap-2">' +
                '<button type="button" data-focus-station="' + esc(u.station_id) + '" class="text-left min-w-0 flex-1">' +
                  '<div class="text-xs font-bold text-[#14231B] truncate">' + esc(u.station_name) + '</div>' +
                  '<div class="text-[11px] text-[#617067]">' + esc(CAT_META[u.category].label) + ' · <strong class="text-[#B93832]">' + Math.round(u.fill) + '%</strong></div>' +
                '</button>' +
                '<button type="button" data-quick-empty="' + esc(u.station_id) + '|' + esc(u.category) + '" class="shrink-0 rounded-full bg-[#C84F49] hover:bg-[#A63D38] text-white px-3 py-1.5 text-[11px] font-semibold">Empty</button>' +
              '</div>';
            }).join('') + '</div>') +
      '</section>';

    var eventsWidget = isAdmin
      ? '<section class="bg-white rounded-2xl border border-[#E5EAE4] p-5 shadow-[0_1px_2px_rgba(20,83,45,0.03)] space-y-3">' +
          '<div class="flex items-center justify-between"><h3 class="font-jakarta text-sm font-bold text-[#14231B]">Recent AI Drop Events</h3><span class="text-[11px] text-[#617067]">' + events.length + ' recent</span></div>' +
          (events.length === 0
            ? '<p class="text-xs text-[#617067] py-4 text-center">No recent verified drops yet.</p>'
            : '<div class="divide-y divide-[#EFF3EE]">' + events.slice(0, 6).map(function(ev) {
                var badge = ev.is_correct_sort === true
                  ? '<span class="px-2 py-0.5 rounded-full text-[10px] font-bold bg-[#E9F4EC] text-[#14532D]">Correct</span>'
                  : (ev.is_correct_sort === false
                    ? '<span class="px-2 py-0.5 rounded-full text-[10px] font-bold bg-[#FFF0EE] text-[#B93832]">Error</span>'
                    : '<span class="px-2 py-0.5 rounded-full text-[10px] font-semibold bg-[#F3F6F3] text-[#65736A]">Recorded</span>');
                return '<div class="py-2 flex items-center justify-between gap-2 text-xs min-w-0">' +
                  '<div class="min-w-0 truncate"><span class="font-mono font-semibold text-[#14231B]">' + esc(ev.station_id) + '</span> <span class="text-[#617067]">' + esc(fmtCat(ev.waste_category)) + ' → ' + esc(fmtCat(ev.dropped_in_bin)) + '</span></div>' +
                  '<span class="shrink-0">' + badge + '</span>' +
                '</div>';
              }).join('') + '</div>') +
        '</section>'
      : '';

    var adminKpiCards = isAdmin
      ? '<div class="bg-white rounded-2xl border border-[#E5EAE4] p-5 space-y-2"><span class="text-xs font-semibold text-[#5E6D64]">AI Events Logged</span><div class="font-jakarta text-2xl font-extrabold text-[#14231B] tabular-nums">' + kpi.eventsLogged.toLocaleString() + '</div><span class="inline-flex rounded-full px-2.5 py-0.5 text-[11px] font-bold bg-[#EEF5F0] text-[#14532D]">' + (kpi.avgConfidence != null ? 'Avg ' + kpi.avgConfidence + '% AI confidence' : 'Awaiting drop events') + '</span></div>' +
        '<div class="bg-white rounded-2xl border border-[#E5EAE4] p-5 space-y-2"><span class="text-xs font-semibold text-[#5E6D64]">Sensor Health</span><div class="flex items-baseline gap-2"><span class="font-jakarta text-2xl font-extrabold text-[#14231B] tabular-nums">' + kpi.activeToF + ' / ' + kpi.totalBins + '</span><span class="text-xs font-semibold text-[#5E6D64]">Active ToF</span></div><span class="inline-flex rounded-full px-2.5 py-0.5 text-[11px] font-bold ' + (kpi.offlineOrNa > 0 ? 'bg-[#FFF6E4] text-[#9A6310]' : 'bg-[#E9F4EC] text-[#14532D]') + '">' + (kpi.totalBins === 0 ? 'No bins configured' : (kpi.offlineOrNa > 0 ? kpi.offlineOrNa + ' offline / N/A' : 'All sensors reporting')) + '</span></div>'
      : '';

    return (
      '<section class="grid grid-cols-1 sm:grid-cols-2 ' + (isAdmin ? 'xl:grid-cols-4 ' : '') + 'gap-4">' +
        '<div class="bg-white rounded-2xl border border-[#E5EAE4] p-5 space-y-2"><span class="text-xs font-semibold text-[#5E6D64]">Active Stations Online</span><div class="font-jakarta text-2xl font-extrabold text-[#14231B] tabular-nums">' + kpi.onlineStations + ' / ' + kpi.totalStations + '</div><span class="inline-flex rounded-full px-2.5 py-0.5 text-[11px] font-bold bg-[#E9F4EC] text-[#14532D]">' + (kpi.onlineStations > 0 ? 'Live heartbeat active' : 'Awaiting heartbeat') + '</span></div>' +
        '<div class="bg-white rounded-2xl border ' + (kpi.criticalBins > 0 ? 'border-[#F7CBC5]' : 'border-[#E5EAE4]') + ' p-5 space-y-2"><span class="text-xs font-semibold text-[#5E6D64]">Critical Bins (≥80%)</span><div class="font-jakarta text-2xl font-extrabold tabular-nums ' + (kpi.criticalBins > 0 ? 'text-[#B93832]' : 'text-[#14231B]') + '">' + kpi.criticalBins + '</div><span class="inline-flex rounded-full px-2.5 py-0.5 text-[11px] font-bold ' + (kpi.criticalBins > 0 ? 'bg-[#FFF0EE] text-[#B93832]' : 'bg-[#E9F4EC] text-[#14532D]') + '">' + (kpi.criticalBins > 0 ? 'Emptying required' : 'All compartments healthy') + '</span></div>' +
        adminKpiCards +
      '</section>' +
      '<section class="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start mt-5">' +
        '<div class="lg:col-span-7 min-w-0">' + telemetryHtml + '</div>' +
        '<div class="lg:col-span-5 min-w-0 space-y-5">' + urgentWidget + eventsWidget + '</div>' +
      '</section>'
    );
  }

  /* =====================================================================
   * 2. PRIORITY QUEUE TAB (Sorted >=80% + Confirm Bin Emptying Modal)
   * ===================================================================== */
  function renderPriorityQueue() {
    var scoped = getScopedStations();
    var urgent = [];
    scoped.forEach(function(st) {
      COMPARTMENTS.forEach(function(cat) {
        var fill = st.fill_levels ? st.fill_levels[cat] : null;
        var hasErr = (st.sensor_error_categories || []).indexOf(cat) !== -1;
        if (!hasErr && typeof fill === 'number' && isFinite(fill) && fill >= 80) {
          urgent.push({ station_id: st.station_id, station_name: st.name, category: cat, fill: fill, updated_at: st.updated_at });
        }
      });
    });
    urgent.sort(function(a, b) { return b.fill - a.fill; });

    return (
      '<div class="space-y-4">' +
        '<div class="bg-white rounded-2xl border border-[#E5EAE4] p-5 flex flex-wrap items-center justify-between gap-3">' +
          '<div><h2 class="font-jakarta text-base font-bold text-[#14231B]">Collection Priority Queue</h2><p class="text-xs text-[#617067] m-0">Sorted by fill percentage descending — immediate servicing required (≥80%)</p></div>' +
          '<span class="text-xs font-semibold px-3 py-1.5 rounded-full bg-[#FFF0EE] text-[#B93832] border border-[#FADAD7] font-mono">' + urgent.length + ' Critical ' + (urgent.length === 1 ? 'Bin' : 'Bins') + ' (≥80%)</span>' +
        '</div>' +
        (urgent.length === 0
          ? '<div class="bg-white rounded-2xl border border-[#E5EAE4] p-10 text-center"><h3 class="font-jakarta text-sm font-bold text-[#14231B]">No Urgent Bins</h3><p class="text-xs text-[#617067] mt-1">All monitored bins in your work area are below the 80% threshold.</p></div>'
          : '<div class="space-y-3">' + urgent.map(function(u, idx) {
              return '<div class="bg-white rounded-2xl border border-[#FADAD7] p-5 flex flex-col md:flex-row md:items-center justify-between gap-4">' +
                '<div class="space-y-1.5 flex-1 min-w-0">' +
                  '<div class="flex flex-wrap items-center gap-2">' +
                    '<span class="w-6 h-6 rounded-full bg-[#FFF0EE] text-[#B93832] font-mono font-bold text-xs grid place-items-center shrink-0">#' + (idx + 1) + '</span>' +
                    '<strong class="font-jakarta text-sm text-[#14231B]">' + esc(u.station_name) + '</strong>' +
                    '<span class="font-mono text-xs bg-[#EFF2EF] px-2 py-0.5 rounded text-[#65736A]">' + esc(u.station_id) + '</span>' +
                  '</div>' +
                  '<div class="max-w-md space-y-1">' +
                    '<div class="flex justify-between text-xs"><span class="font-semibold">' + esc(CAT_META[u.category].label) + '</span><span class="font-mono font-bold text-[#B93832]">' + Math.round(u.fill) + '%</span></div>' +
                    '<div class="h-2 rounded-full bg-[#E5ECE6] overflow-hidden"><div class="h-full rounded-full bg-[#C84F49]" style="width:' + Math.min(100, Math.round(u.fill)) + '%"></div></div>' +
                  '</div>' +
                '</div>' +
                '<button type="button" data-open-priority-modal="' + esc(u.station_id) + '|' + esc(u.category) + '|' + Math.round(u.fill) + '|' + esc(u.station_name) + '" class="h-10 px-4 rounded-full bg-[#C84F49] hover:bg-[#A63D38] text-white text-xs font-semibold shrink-0 inline-flex items-center justify-center gap-1.5">' + (ICONS.trash || '') + '<span>Record Emptying</span></button>' +
              '</div>';
            }).join('') + '</div>') +
        '<div class="bg-white rounded-2xl border border-[#E5EAE4] p-4 text-xs text-[#617067] leading-relaxed">' +
          '<strong class="text-[#14231B]">Sensor Offline / Error vs. Fill Percentage:</strong> When a ToF sensor reports <code>null</code> or <code>operational_status = \'SENSOR_ERROR\'</code>, it is explicitly shown as <strong>Sensor Offline / N/A</strong> rather than 0% or 100% full to prevent false dispatch assumptions.' +
        '</div>' +
      '</div>'
    );
  }

  /* =====================================================================
   * 3. STATION MANAGEMENT TAB
   *    (A) Station & Hierarchy Registry (Compact Scrollable + Quick Search)
   *    (B) Campus Station Fleet (7 cols) + Station Inspector (5 cols)
   *    (C) Hardware Controllers & Sensor Telemetry + ADMIN ToF Simulator
   * ===================================================================== */
  function getFilteredRegistryStations() {
    var q = (state.regSearch || '').trim().toLowerCase();
    var f = state.regFilter || 'all';
    return (state.adminStations || []).filter(function(st) {
      if (f === 'active' && !st.is_active) return false;
      if (f === 'inactive' && st.is_active) return false;
      if (f === 'on_campus' && st.campus_zone === 'OFF_CAMPUS') return false;
      if (f === 'off_campus' && st.campus_zone !== 'OFF_CAMPUS') return false;
      if (q) {
        var hay = (
          String(st.station_name || '') + ' ' +
          String(st.station_code || '') + ' ' +
          String(st.location_name || '') + ' ' +
          String(st.campus_zone || '')
        ).toLowerCase();
        if (hay.indexOf(q) === -1) return false;
      }
      return true;
    });
  }

  function renderRegistryTableRows(list) {
    if (!list.length) {
      return '<tr><td colspan="5" class="py-8 px-4 text-center text-xs text-[#617067]">No stations match your current search or filter.</td></tr>';
    }
    return list.map(function(st) {
      var flCount = (st.floors || []).length;
      var areaCount = (st.floors || []).reduce(function(s, f) { return s + (f.disposal_areas || []).length; }, 0);
      var binCount = (st.bins || []).length;
      var locText = st.location_name || 'Unset location';
      var zoneBadge = st.campus_zone === 'OFF_CAMPUS'
        ? '<span class="rounded-full px-2 py-0.5 text-[10px] font-bold uppercase bg-[#FFF6E4] text-[#9A6310] border border-[#FDE8BF] whitespace-nowrap">Off-Campus</span>'
        : '<span class="rounded-full px-2 py-0.5 text-[10px] font-bold uppercase bg-[#EEF5F0] text-[#14532D] border border-[#CBE4D3] whitespace-nowrap">On-Campus</span>';
      return '<tr class="hover:bg-[#F9FAFB] transition-colors">' +
        '<td class="px-4 py-2.5"><div class="flex items-center gap-2.5">' +
          (st.image_url
            ? '<img src="' + esc(st.image_url) + '" alt="' + esc(st.station_name) + '" class="h-9 w-12 rounded-lg object-cover border border-[#E5E7EB] shrink-0" />'
            : '<div class="h-9 w-12 rounded-lg bg-[#F3F6F3] border border-dashed border-[#D1DDD3] grid place-items-center text-[9px] text-[#8B9A91] shrink-0">No photo</div>') +
          '<div class="min-w-0"><div class="font-semibold text-xs text-[#14231B] truncate max-w-[210px]" title="' + esc(st.station_name) + '">' + esc(st.station_name) + '</div><div class="flex items-center gap-1.5 mt-0.5"><span class="text-[11px] font-mono text-[#6B7280] whitespace-nowrap">' + esc(st.station_code) + '</span>' + zoneBadge + '</div></div>' +
        '</div></td>' +
        '<td class="px-3 py-2.5"><div class="text-xs font-medium text-[#14231B] truncate max-w-[250px]" title="' + esc(locText) + '">' + esc(locText) + '</div><div class="text-[11px] font-mono text-[#6B7280] mt-0.5 inline-flex items-center gap-1 whitespace-nowrap">' + (ICONS.map_pin || '') + (st.latitude != null && st.longitude != null ? (Number(st.latitude).toFixed(5) + ', ' + Number(st.longitude).toFixed(5)) : 'GPS pending') + '</div></td>' +
        '<td class="px-3 py-2.5 whitespace-nowrap"><div class="inline-flex items-center gap-1.5 rounded-lg bg-[#F0FDF4] border border-[#D1FAE5] px-2.5 py-1 text-[11px] font-semibold text-[#176B45] whitespace-nowrap shrink-0">' + (ICONS.layers || '') + '<span>' + flCount + 'F · ' + areaCount + 'A · ' + binCount + 'B</span></div></td>' +
        '<td class="px-3 py-2.5 whitespace-nowrap"><span class="inline-flex rounded-full px-2.5 py-0.5 text-[11px] font-semibold whitespace-nowrap ' + (st.is_active ? 'bg-[#DCFCE7] text-[#166534]' : 'bg-[#F3F4F6] text-[#6B7280]') + '">' + (st.is_active ? 'Active' : 'Inactive') + '</span></td>' +
        '<td class="px-4 py-2.5 text-right whitespace-nowrap"><div class="inline-flex items-center gap-1.5 whitespace-nowrap">' +
          '<button type="button" data-edit-station="' + esc(st.station_code) + '" class="inline-flex items-center gap-1 rounded-lg border border-[#E5E7EB] bg-white hover:bg-[#F3F4F6] px-2.5 py-1 text-xs font-semibold text-[#14231B] whitespace-nowrap">' + (ICONS.edit || '') + '<span>Edit</span></button>' +
          '<a href="/stations/' + encodeURIComponent(st.station_code) + '" target="_blank" rel="noopener noreferrer" class="inline-flex items-center gap-1 rounded-lg border border-[#E5E7EB] bg-white hover:bg-[#F0FDF4] px-2.5 py-1 text-xs font-semibold text-[#176B45] whitespace-nowrap"><span>View</span>' + (ICONS.external || '') + '</a>' +
          '<button type="button" data-delete-station="' + esc(st.station_code) + '" title="Delete station" aria-label="Delete ' + esc(st.station_name) + '" class="inline-flex items-center gap-1 rounded-lg border border-[#FADAD7] bg-[#FFF8F7] hover:bg-[#FFF0EE] px-2 py-1 text-xs font-semibold text-[#C84F49] whitespace-nowrap">' + (ICONS.trash || '') + '<span class="hidden xl:inline">Delete</span></button>' +
        '</div></td>' +
      '</tr>';
    }).join('');
  }

  function renderRegistryMobileCards(list) {
    if (!list.length) {
      return '<div class="py-8 px-4 text-center text-xs text-[#617067]">No stations match your current search or filter.</div>';
    }
    return list.map(function(st) {
      var flCount = (st.floors || []).length;
      var areaCount = (st.floors || []).reduce(function(s, f) { return s + (f.disposal_areas || []).length; }, 0);
      var binCount = (st.bins || []).length;
      var locText = st.location_name || 'Unset location';
      var zoneBadge = st.campus_zone === 'OFF_CAMPUS'
        ? '<span class="rounded-full px-2 py-0.5 text-[10px] font-bold uppercase bg-[#FFF6E4] text-[#9A6310] border border-[#FDE8BF] whitespace-nowrap">Off-Campus</span>'
        : '<span class="rounded-full px-2 py-0.5 text-[10px] font-bold uppercase bg-[#EEF5F0] text-[#14532D] border border-[#CBE4D3] whitespace-nowrap">On-Campus</span>';
      var gpsStr = st.latitude != null && st.longitude != null
        ? (Number(st.latitude).toFixed(4) + ', ' + Number(st.longitude).toFixed(4))
        : 'GPS pending';
      return '<div class="p-3.5 space-y-2.5 text-left">' +
        '<div class="flex items-start justify-between gap-2.5">' +
          '<div class="flex items-center gap-2.5 min-w-0 flex-1">' +
            (st.image_url
              ? '<img src="' + esc(st.image_url) + '" alt="' + esc(st.station_name) + '" class="h-10 w-12 rounded-lg object-cover border border-[#E5E7EB] shrink-0" />'
              : '<div class="h-10 w-12 rounded-lg bg-[#F3F6F3] border border-dashed border-[#D1DDD3] grid place-items-center text-[9px] text-[#8B9A91] shrink-0">No photo</div>') +
            '<div class="min-w-0 flex-1">' +
              '<div class="font-semibold text-xs text-[#14231B] truncate" title="' + esc(st.station_name) + '">' + esc(st.station_name) + '</div>' +
              '<div class="flex flex-wrap items-center gap-1.5 mt-0.5"><span class="text-[11px] font-mono text-[#6B7280] whitespace-nowrap">' + esc(st.station_code) + '</span>' + zoneBadge + '</div>' +
            '</div>' +
          '</div>' +
          '<span class="inline-flex rounded-full px-2 py-0.5 text-[10px] font-semibold whitespace-nowrap shrink-0 ' + (st.is_active ? 'bg-[#DCFCE7] text-[#166534]' : 'bg-[#F3F4F6] text-[#6B7280]') + '">' + (st.is_active ? 'Active' : 'Inactive') + '</span>' +
        '</div>' +
        '<div class="text-[11px] text-[#55645C] space-y-0.5">' +
          '<div class="truncate" title="' + esc(locText) + '">' + esc(locText) + '</div>' +
          '<div class="font-mono text-[10px] text-[#6B7280] inline-flex items-center gap-1">' + (ICONS.map_pin || '') + esc(gpsStr) + '</div>' +
        '</div>' +
        '<div class="flex items-center justify-between gap-2 pt-1">' +
          '<div class="inline-flex items-center gap-1.5 rounded-lg bg-[#F0FDF4] border border-[#D1FAE5] px-2.5 py-1 text-[11px] font-semibold text-[#176B45] whitespace-nowrap">' + (ICONS.layers || '') + '<span>' + flCount + 'F · ' + areaCount + 'A · ' + binCount + 'B</span></div>' +
          '<div class="inline-flex items-center gap-1.5 shrink-0">' +
            '<button type="button" data-edit-station="' + esc(st.station_code) + '" class="inline-flex items-center gap-1 rounded-lg border border-[#E5E7EB] bg-white hover:bg-[#F3F4F6] px-2.5 py-1.5 text-xs font-semibold text-[#14231B] whitespace-nowrap">' + (ICONS.edit || '') + '<span>Edit</span></button>' +
            '<a href="/stations/' + encodeURIComponent(st.station_code) + '" target="_blank" rel="noopener noreferrer" class="inline-flex items-center gap-1 rounded-lg border border-[#E5E7EB] bg-white hover:bg-[#F0FDF4] px-2.5 py-1.5 text-xs font-semibold text-[#176B45] whitespace-nowrap"><span>View</span>' + (ICONS.external || '') + '</a>' +
            '<button type="button" data-delete-station="' + esc(st.station_code) + '" title="Delete station" aria-label="Delete ' + esc(st.station_name) + '" class="inline-flex items-center justify-center rounded-lg border border-[#FADAD7] bg-[#FFF8F7] hover:bg-[#FFF0EE] h-8 w-8 text-[#C84F49] shrink-0">' + (ICONS.trash || '') + '</button>' +
          '</div>' +
        '</div>' +
      '</div>';
    }).join('');
  }

  function renderStationRegistryCard() {
    var totalCount = (state.adminStations || []).length;
    var filtered = getFilteredRegistryStations();
    var hasOffCampus = (state.adminStations || []).some(function(st) { return st.campus_zone === 'OFF_CAMPUS'; });

    var filterDefs = [
      { id: 'all', label: 'All' },
      { id: 'active', label: 'Active' },
      { id: 'inactive', label: 'Inactive' },
      { id: 'on_campus', label: 'On-Campus' }
    ];
    if (hasOffCampus) filterDefs.push({ id: 'off_campus', label: 'Off-Campus' });

    var filterPillsHtml = filterDefs.map(function(f) {
      var act = state.regFilter === f.id;
      return '<button type="button" data-reg-filter="' + f.id + '" class="rounded-full px-2.5 py-1 text-[11px] font-semibold border transition-colors whitespace-nowrap shrink-0 ' +
        (act ? 'bg-[#14532D] text-white border-[#14532D]' : 'bg-white text-[#4B5B52] border-[#DCE5DC] hover:bg-[#EEF5F0]') + '">' +
        esc(f.label) + '</button>';
    }).join('');

    var toolbarHtml = totalCount > 0
      ? '<div class="px-4 sm:px-5 py-3 border-b border-[#EDF1EC] bg-[#FAFBF9] flex flex-col lg:flex-row lg:items-center justify-between gap-2.5">' +
          '<div class="flex flex-col sm:flex-row sm:items-center gap-2.5 flex-1 min-w-0">' +
            '<input id="reg-search" type="search" value="' + esc(state.regSearch) + '" placeholder="Search station name, code, or location..." aria-label="Search station registry" class="w-full sm:w-64 lg:w-72 h-9 px-3.5 rounded-full border border-[#DCE5DC] bg-white text-xs text-[#202A25] focus:outline-none focus:border-[#14532D]" />' +
            '<div class="mobile-h-scroll flex flex-nowrap sm:flex-wrap items-center justify-start gap-1.5 overflow-x-auto scrollbar-none pb-0.5 -mx-1 px-1">' + filterPillsHtml + '</div>' +
          '</div>' +
          '<span id="reg-count" class="text-[11px] font-semibold text-[#617067] tabular-nums whitespace-nowrap shrink-0">Showing ' + filtered.length + ' of ' + totalCount + ' stations</span>' +
        '</div>'
      : '';

    return (
      '<section class="bg-white rounded-2xl border border-[#E5EAE4] shadow-[0_1px_3px_rgba(20,83,45,0.03)] overflow-hidden min-w-0">' +
        '<div class="px-4 sm:px-5 py-4 border-b border-[#EDF1EC] flex flex-wrap items-center justify-between gap-3">' +
          '<div class="min-w-0">' +
            '<h2 class="font-jakarta text-base sm:text-lg font-extrabold text-[#14231B]">Station &amp; Hierarchy Registry</h2>' +
            '<p class="text-xs text-[#617067] m-0">Manage campus stations, photos, zones, floors, disposal areas, and bins directly in Supabase.</p>' +
          '</div>' +
          '<div class="flex flex-wrap items-center gap-2 shrink-0">' +
            '<button type="button" id="st-refresh-btn" class="h-9 px-3.5 rounded-full border border-[#DCE5DC] bg-white hover:bg-[#F3F7F4] text-xs font-semibold text-[#14532D] transition-colors">Refresh</button>' +
            '<button type="button" id="st-new-btn" class="h-9 px-4 rounded-full bg-[#14532D] hover:bg-[#0F3F22] text-white text-xs font-semibold transition-colors shadow-sm">+ New Station</button>' +
          '</div>' +
        '</div>' +
        toolbarHtml +
        (totalCount === 0
          ? '<div class="py-10 text-center text-xs text-[#617067]">' + (state.adminStationsLoaded ? 'No stations registered yet. Click + New Station to add one.' : 'Loading station registry from Supabase...') + '</div>'
          : '<div id="reg-mobile-list" data-scroll-key="reg-mobile" class="block md:hidden w-full max-w-full max-h-[420px] overflow-y-auto overflow-x-hidden divide-y divide-[#EDF1EC] pb-2 text-left">' + renderRegistryMobileCards(filtered) + '</div>' +
            '<div data-scroll-key="reg-table" class="table-scroll-container hidden md:block w-full max-h-[420px] overflow-y-auto overflow-x-auto pb-2 text-left"><table class="w-full min-w-[740px] text-left text-xs border-collapse"><thead class="sticky top-0 z-10 bg-white border-b border-[#E5E7EB] shadow-[0_1px_0_#E5E7EB] text-[#6B7280] uppercase text-[11px]"><tr><th class="px-4 py-2.5 whitespace-nowrap">Station</th><th class="px-3 py-2.5 whitespace-nowrap">Location &amp; GPS</th><th class="px-3 py-2.5 whitespace-nowrap">Hierarchy</th><th class="px-3 py-2.5 whitespace-nowrap">Status</th><th class="px-4 py-2.5 text-right whitespace-nowrap">Actions</th></tr></thead><tbody id="reg-table-body" class="divide-y divide-[#E5E7EB]">' + renderRegistryTableRows(filtered) + '</tbody></table></div>') +
      '</section>'
    );
  }

  function renderFleetFilterButtonsHtml() {
    var allStations = state.stations || [];
    return [
      { id: 'all', label: 'All (' + allStations.length + ')', actCls: 'bg-[#176B45] text-white', idleCls: 'bg-[#EFF2EF] text-[#65736A] hover:bg-[#E9F3ED] hover:text-[#176B45]' },
      { id: 'green', label: 'Normal (<60%)', actCls: 'bg-[#48A868] text-white', idleCls: 'bg-[#E9F3ED] text-[#176B45] hover:bg-[#CDE3D5]' },
      { id: 'yellow', label: 'Warning (60–84%)', actCls: 'bg-[#C48419] text-white', idleCls: 'bg-[#FFF6E4] text-[#C48419] hover:bg-[#FDE8BF]' },
      { id: 'red', label: 'Critical (≥85%)', actCls: 'bg-[#C84F49] text-white', idleCls: 'bg-[#FFF0EE] text-[#C84F49] hover:bg-[#FADAD7]' }
    ].map(function(f) {
      var isAct = state.fleetFilter === f.id;
      return '<button type="button" data-fleet-filter="' + f.id + '" class="px-2.5 py-1 text-[11px] font-semibold rounded-lg transition-colors whitespace-nowrap shrink-0 ' + (isAct ? f.actCls : f.idleCls) + '">' + esc(f.label) + '</button>';
    }).join('');
  }

  function renderFleetCardsHtml() {
    var allStations = state.stations || [];
    var filtered = allStations.filter(function(st) {
      if (state.fleetFilter === 'all') return true;
      return st.status_color === state.fleetFilter;
    });
    var active = getActiveStation();

    if (filtered.length === 0) {
      return '<div class="p-8 text-center rounded-xl border border-dashed border-[#DCE5DC] bg-[#FAFBF9] text-xs text-[#65736A]">No stations currently match this operational filter.</div>';
    }
    return '<div class="grid grid-cols-1 sm:grid-cols-2 gap-3 pb-2">' + filtered.map(function(st) {
      var isSel = active && active.station_id === st.station_id;
      var compData = getStationCompartments(st);
      var connLabel = st.has_sensor_error
        ? 'Sensor Error'
        : ((st.connectivity_status === 'UNKNOWN' || !st.updated_at)
          ? 'Status Unknown'
          : (st.is_online ? 'Online' : (st.is_stale ? 'Offline (Stale)' : 'Offline')));
      var sigColor = st.has_sensor_error ? 'text-[#9A3412]' : (st.is_online ? 'text-[#48A868]' : 'text-[#65736A]');

      var chipsHtml = compData.items.map(function(it) {
        var valStr = it.hasError ? 'ERR' : (it.hasValidFill ? (Math.round(it.fill) + '%') : 'N/A');
        var cntTag = it.count > 1 ? (' ×' + it.count) : '';
        return '<div class="min-w-0 px-2 py-1.5 rounded-lg flex items-center justify-between gap-1.5" style="background:' + it.bgSoft + '" title="' + esc(it.label + (it.count > 1 ? (' (' + it.count + ' bins)') : '') + ': ' + valStr) + '">' +
          '<span class="inline-flex items-center gap-1 min-w-0 text-[10px] font-semibold text-[#3C4B42] truncate"><span class="h-1.5 w-1.5 rounded-full shrink-0" style="background:' + it.color + '"></span><span class="truncate">' + esc(it.shortLabel + cntTag) + '</span></span>' +
          '<span class="text-[10px] font-mono font-bold shrink-0" style="color:' + it.textColor + '">' + esc(valStr) + '</span>' +
        '</div>';
      }).join('');

      return (
        '<div data-fleet-select="' + esc(st.station_id) + '" class="min-w-0 p-3.5 rounded-xl border cursor-pointer transition-all flex flex-col justify-between ' +
          (isSel ? 'border-[#176B45] bg-[#E9F3ED]/30 ring-1 ring-[#176B45]/25 shadow-sm' : 'border-[#E1E8E1] bg-white hover:border-[#B6CEBE]') + '">' +
          '<div>' +
            '<div class="flex items-start justify-between gap-2 mb-2.5">' +
              '<div class="min-w-0 flex-1">' +
                '<h4 class="font-bold text-xs sm:text-sm text-[#202A25] font-jakarta truncate" title="' + esc(st.name) + '">' + esc(st.name) + '</h4>' +
                '<div class="flex flex-wrap items-center gap-1.5 mt-1 text-[11px] text-[#65736A]">' +
                  '<span class="font-mono bg-[#EFF2EF] px-1.5 py-0.5 rounded text-[10px] font-semibold whitespace-nowrap">' + esc(st.station_id) + '</span>' +
                  (hasValidCoords(st)
                    ? '<span class="inline-flex items-center gap-1 text-[10px] font-mono whitespace-nowrap">' + (ICONS.map_pin || '') + st.latitude.toFixed(4) + ', ' + st.longitude.toFixed(4) + '</span>'
                    : '<span class="text-[10px] text-[#65736A]/70 italic whitespace-nowrap">GPS Pending</span>') +
                '</div>' +
              '</div>' +
              '<div class="flex items-center gap-1 shrink-0">' +
                renderStatusBadgeHtml(st) +
                '<button type="button" data-open-qr="' + esc(st.station_id) + '" title="QR GPS Provisioning" class="h-7 w-7 grid place-items-center rounded-lg border border-[#E1E8E1] bg-white hover:bg-[#E9F3ED] text-[#14532D] transition-colors shrink-0">' + (ICONS.qr_code || '') + '</button>' +
              '</div>' +
            '</div>' +
            '<div class="grid grid-cols-2 gap-1.5 pt-2.5 border-t border-[#E1E8E1]/80">' +
              chipsHtml +
            '</div>' +
          '</div>' +
          '<div class="flex flex-wrap items-center justify-between gap-x-2 gap-y-1 mt-2.5 text-[11px] text-[#65736A] pt-2 border-t border-[#E1E8E1]/50">' +
            '<span class="inline-flex items-center gap-1.5 min-w-0 truncate"><span class="' + sigColor + ' shrink-0">' + (ICONS.signal || '') + '</span><span class="truncate">' + esc(connLabel) + '</span><span class="text-[#B8C4BC] shrink-0">·</span><span class="font-mono text-[10px] whitespace-nowrap shrink-0">' + compData.totalBins + ' ' + (compData.totalBins === 1 ? 'bin' : 'bins') + '</span></span>' +
            '<span class="font-mono whitespace-nowrap shrink-0">' + (st.updated_at ? ('Reading ' + fmtTimeShort(st.updated_at)) : 'No reading') + '</span>' +
          '</div>' +
        '</div>'
      );
    }).join('') + '</div>';
  }

  function renderCampusStationFleetCard() {
    return (
      '<section class="flex flex-col h-full min-h-0 bg-white rounded-2xl border border-[#E5EAE4] shadow-[0_1px_3px_rgba(20,83,45,0.03)] overflow-hidden">' +
        '<div class="shrink-0 px-4 sm:px-5 py-3.5 border-b border-[#EDF1EC] flex flex-col gap-2.5 bg-white">' +
          '<div class="flex flex-wrap items-center justify-between gap-2">' +
            '<div class="min-w-0">' +
              '<h3 class="font-bold text-sm text-[#14231B] font-jakarta inline-flex items-center gap-2"><span class="text-[#176B45]">' + (ICONS.navigation || '') + '</span><span>Campus Station Fleet</span></h3>' +
              '<p class="text-xs text-[#65736A] m-0 mt-0.5">Real-time telemetry and operational condition across deployed university units</p>' +
            '</div>' +
          '</div>' +
          '<div id="fleet-filter-bar" class="mobile-h-scroll flex flex-nowrap sm:flex-wrap items-center justify-start gap-1.5 overflow-x-auto scrollbar-none pb-0.5 -mx-1 px-1">' + renderFleetFilterButtonsHtml() + '</div>' +
        '</div>' +
        '<div id="fleet-cards-slot" data-scroll-key="fleet-grid" class="flex-1 min-h-0 overflow-y-auto p-3.5 sm:p-4 max-h-[520px] lg:max-h-none bg-[#FAFBF9]/60">' +
          renderFleetCardsHtml() +
        '</div>' +
      '</section>'
    );
  }

  function renderStationInspectorCard() {
    var st = getActiveStation();
    if (!st) {
      return '<section class="flex flex-col h-full min-h-0 justify-center bg-white rounded-2xl border border-[#E5EAE4] p-8 text-center text-[#65736A] space-y-2"><h4 class="font-bold text-sm text-[#14231B] font-jakarta">No Station Selected</h4><p class="text-xs max-w-xs mx-auto m-0">Select a station from Campus Station Fleet to inspect compartment fill gauges, QR GPS provisioning, and emptying controls.</p></section>';
    }

    var compData = getStationCompartments(st);
    var maxFillStr = (typeof st.max_fill_pct === 'number' && isFinite(st.max_fill_pct)) ? (Math.round(st.max_fill_pct) + '%') : 'N/A';

    var gaugesHtml = compData.items.map(function(it) {
      var isUnavail = !it.hasValidFill;
      var num = isUnavail ? 0 : Math.min(100, Math.max(0, it.fill));
      var barColor = it.hasError ? '#9A3412' : (isUnavail ? '#CBD5E1' : (num >= 85 ? '#C84F49' : (num >= 60 ? '#C48419' : it.color)));
      var pctColor = num >= 85 ? 'text-[#C84F49]' : (num >= 60 ? 'text-[#C48419]' : 'text-[#1A2620]');
      var busy = it.emptyTarget && state.inspectorEmptying === it.emptyTarget;
      var countPill = it.count > 1
        ? '<span class="rounded-md bg-[#EEF3EE] px-1.5 py-0.5 text-[10px] font-mono font-bold text-[#4B5B52] shrink-0" title="' + esc(it.locations.join(', ')) + '">×' + it.count + '</span>'
        : '';
      var locNote = it.count > 1 && it.locations.length > 0
        ? '<div class="text-[10px] text-[#6B7A71] truncate" title="' + esc(it.locations.join(', ')) + '">' + esc(it.locations.join(' · ')) + '</div>'
        : '';
      var emptyBtnHtml = it.emptyTarget
        ? '<button type="button" data-insp-empty="' + esc(it.emptyTarget) + '" ' + (state.inspectorEmptying ? 'disabled' : '') + ' class="shrink-0 inline-flex items-center justify-center gap-1 h-8 px-3 rounded-full border border-[#DCE5DC] bg-white hover:bg-[#F2F7F3] text-[11px] font-semibold text-[#14231B] disabled:opacity-50 whitespace-nowrap">' +
            (ICONS.trash || '') + '<span>' + (busy ? 'Emptying…' : 'Empty') + '</span>' +
          '</button>'
        : '<span class="shrink-0 inline-flex items-center h-8 px-2.5 rounded-full bg-[#EFF3EF] text-[10px] font-semibold text-[#5E6D64] whitespace-nowrap" title="Use Confirm Emptying Bins below to reset all compartments">Reset via All</span>';

      return (
        '<div class="p-3 rounded-xl border border-[#E5EAE4] bg-[#F8F9F6] flex flex-col sm:flex-row sm:items-center justify-between gap-2.5">' +
          '<div class="flex-1 space-y-1.5 min-w-0">' +
            '<div class="flex items-center justify-between gap-2 text-xs">' +
              '<span class="inline-flex items-center gap-1.5 font-semibold text-[#1A2620] min-w-0"><span class="h-2.5 w-2.5 rounded-full shrink-0" style="background:' + it.color + '"></span><span class="truncate" title="' + esc(it.label) + '">' + esc(it.label) + '</span>' + countPill + '</span>' +
              (it.hasError
                ? '<span class="text-[10px] font-mono font-bold text-[#9A3412] bg-[#FFEDE5] px-1.5 py-0.5 rounded whitespace-nowrap">SENSOR ERROR</span>'
                : (isUnavail
                  ? '<span class="text-[10px] font-bold text-[#606E66] bg-[#EFF2EF] px-2 py-0.5 rounded-full whitespace-nowrap">N/A</span>'
                  : '<span class="font-mono font-bold text-xs whitespace-nowrap ' + pctColor + '">' + Math.round(num) + '%</span>')) +
            '</div>' +
            '<div class="w-full h-2 rounded-full bg-[#E5ECE6] overflow-hidden"><div class="h-full rounded-full transition-all duration-300" style="width:' + (it.hasError ? 100 : (isUnavail ? 0 : num)) + '%;background:' + barColor + ';opacity:' + (it.hasError ? '0.35' : '1') + '"></div></div>' +
            locNote +
          '</div>' +
          emptyBtnHtml +
        '</div>'
      );
    }).join('');

    return (
      '<section class="flex flex-col h-full min-h-0 bg-white rounded-2xl border border-[#E5EAE4] shadow-[0_1px_3px_rgba(20,83,45,0.03)] overflow-hidden">' +
        '<div class="shrink-0 px-5 py-4 border-b border-[#EDF1EC] space-y-2">' +
          '<h3 class="font-bold text-sm sm:text-base text-[#14231B] font-jakarta truncate" title="' + esc(st.name) + '">' + esc(st.name) + '</h3>' +
          '<div class="flex flex-wrap items-center justify-between gap-2">' +
            '<div class="flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-[#65736A] min-w-0">' +
              '<span class="font-mono text-[11px] px-2 py-0.5 rounded-md bg-[#EFF2EF] text-[#4B5B52] font-semibold whitespace-nowrap">' + esc(st.station_id) + '</span>' +
              (hasValidCoords(st)
                ? '<span class="inline-flex items-center gap-1 font-mono text-[11px] whitespace-nowrap"><span class="text-[#14532D]">' + (ICONS.map_pin || '') + '</span>' + st.latitude.toFixed(4) + ', ' + st.longitude.toFixed(4) + '</span>'
                : '<span class="italic text-[11px] whitespace-nowrap">GPS pending</span>') +
            '</div>' +
            '<div class="flex items-center gap-1.5 shrink-0">' +
              renderStatusBadgeHtml(st) +
              '<button type="button" data-open-qr="' + esc(st.station_id) + '" title="Station GPS Provisioning" class="h-8 w-8 grid place-items-center rounded-lg border border-[#DCE5DC] bg-white hover:bg-[#E9F3ED] text-[#14532D] transition-colors shrink-0">' + (ICONS.qr_code || '') + '</button>' +
            '</div>' +
          '</div>' +
          '<div class="text-[11px] text-[#65736A] inline-flex items-center gap-1">' +
            (ICONS.clock || '') +
            '<span>' + (st.updated_at ? ('Last bin reading: ' + fmtTimeShort(st.updated_at) + (st.is_stale ? ' (Stale)' : '')) : 'No reading yet') + '</span>' +
          '</div>' +
        '</div>' +
        '<div data-scroll-key="inspector-body" class="flex-1 min-h-0 overflow-y-auto p-4 sm:p-5 space-y-4">' +
          (state.inspectorSuccess ? '<div class="p-3 rounded-xl bg-[#E8F5EC] border border-[#BCE0C7] text-xs font-medium text-[#14532D]">' + esc(state.inspectorSuccess) + '</div>' : '') +
          (state.inspectorError ? '<div class="p-3 rounded-xl bg-[#FFF0EE] border border-[#FADAD7] text-xs font-medium text-[#C84F49]">' + esc(state.inspectorError) + '</div>' : '') +
          '<div class="space-y-2.5">' +
            '<div class="flex items-center justify-between text-xs font-bold text-[#65736A] uppercase tracking-wider font-jakarta">' +
              '<span>Compartment Fill Gauges (' + compData.categoryCount + ')</span>' +
              '<span class="font-mono text-[#14231B] whitespace-nowrap">Max Fill: ' + esc(maxFillStr) + '</span>' +
            '</div>' +
            '<div class="space-y-2">' + gaugesHtml + '</div>' +
          '</div>' +
          '<div class="pt-3 border-t border-[#E5EAE4] space-y-2.5 pb-1">' +
            '<div><label class="block text-[11px] font-semibold text-[#55645C] mb-1">Maintenance Notes (Optional)</label>' +
            '<input id="insp-empty-notes" type="text" value="' + esc(state.inspectorNotes) + '" placeholder="e.g., Full liner replacement &amp; ToF calibration check" class="w-full h-9 px-3 text-xs border border-[#DCE5DC] rounded-xl bg-white text-[#1A2620]" /></div>' +
            '<div class="flex flex-wrap items-center justify-between gap-2">' +
              '<span class="text-xs text-[#65736A]">Reset all ' + compData.totalBins + ' ' + (compData.totalBins === 1 ? 'compartment' : 'compartments') + ' at once:</span>' +
              '<button type="button" data-insp-empty="all" ' + (state.inspectorEmptying ? 'disabled' : '') + ' class="h-9 px-4 rounded-full bg-[#14532D] hover:bg-[#0F3F22] text-white text-xs font-semibold disabled:opacity-50 whitespace-nowrap">' +
                (state.inspectorEmptying === 'all' ? 'Emptying Bins...' : 'Confirm Emptying Bins') +
              '</button>' +
            '</div>' +
          '</div>' +
        '</div>' +
      '</section>'
    );
  }

  function getFilteredHardwareStations() {
    var q = (state.hwSearch || '').trim().toLowerCase();
    var f = state.hwFilter || 'all';
    return (state.stations || []).filter(function(st) {
      if (f === 'online' && !(st.is_online && !st.is_stale && !st.has_sensor_error)) return false;
      if (f === 'offline' && (st.is_online && !st.is_stale)) return false;
      if (f === 'error' && !st.has_sensor_error) return false;
      if (q) {
        var hay = (String(st.name || '') + ' ' + String(st.station_id || '') + ' ' + String(st.location_name || '')).toLowerCase();
        if (hay.indexOf(q) === -1) return false;
      }
      return true;
    });
  }

  function renderHardwareTableRows(list) {
    if (!list.length) {
      return '<tr><td colspan="5" class="py-8 px-4 text-center text-xs text-[#617067]">No hardware stations match your filter.</td></tr>';
    }
    return list.map(function(st) {
      var h = computeStationHealth(st);
      var wifiCls = st.has_sensor_error ? 'text-[#9A3412]' : (h.isLive ? 'text-[#48A868]' : 'text-[#65736A]');
      return '<tr class="hover:bg-[#E9F3ED]/30 transition-colors">' +
        '<td class="py-2.5 px-3 font-mono text-[11px] whitespace-nowrap"><span class="inline-flex items-center gap-1.5"><span class="' + wifiCls + '">' + (ICONS.wifi || '') + '</span><span class="text-[#65736A]">Unverified (devices restricted)</span></span></td>' +
        '<td class="py-2.5 px-3"><div class="flex items-center gap-1.5 min-w-0"><span class="font-medium text-[#14231B] truncate max-w-[220px]" title="' + esc(st.name) + '">' + esc(st.name) + '</span><span class="font-mono text-[11px] text-[#65736A] whitespace-nowrap shrink-0">(' + esc(st.station_id) + ')</span></div></td>' +
        '<td class="py-2.5 px-3 whitespace-nowrap">' + renderStatusBadgeHtml(st) + '</td>' +
        '<td class="py-2.5 px-3 font-mono text-[11px] text-[#65736A] whitespace-nowrap">' + esc(formatSensorSummary(st, h)) + '</td>' +
        '<td class="py-2.5 px-3 font-mono text-[11px] text-[#65736A] whitespace-nowrap"><span class="inline-flex items-center gap-1 whitespace-nowrap">' + (ICONS.clock || '') + (st.updated_at ? (fmtTimeShort(st.updated_at) + (st.is_stale ? ' (Stale)' : '')) : 'No reading') + '</span></td>' +
      '</tr>';
    }).join('');
  }

  function renderHardwareMobileCards(list) {
    if (!list.length) {
      return '<div class="py-8 px-4 text-center text-xs text-[#617067]">No hardware stations match your filter.</div>';
    }
    return list.map(function(st) {
      var h = computeStationHealth(st);
      var wifiCls = st.has_sensor_error ? 'text-[#9A3412]' : (h.isLive ? 'text-[#48A868]' : 'text-[#65736A]');
      return '<div class="p-3.5 space-y-2 text-left">' +
        '<div class="flex items-start justify-between gap-2">' +
          '<div class="min-w-0 flex-1">' +
            '<div class="font-semibold text-xs text-[#14231B] truncate" title="' + esc(st.name) + '">' + esc(st.name) + '</div>' +
            '<div class="font-mono text-[11px] text-[#65736A] mt-0.5">' + esc(st.station_id) + '</div>' +
          '</div>' +
          '<div class="shrink-0">' + renderStatusBadgeHtml(st) + '</div>' +
        '</div>' +
        '<div class="flex flex-wrap items-center justify-between gap-2 text-[11px] font-mono text-[#65736A]">' +
          '<span class="inline-flex items-center gap-1.5"><span class="' + wifiCls + '">' + (ICONS.wifi || '') + '</span><span>' + esc(formatSensorSummary(st, h)) + '</span></span>' +
          '<span class="inline-flex items-center gap-1 whitespace-nowrap">' + (ICONS.clock || '') + (st.updated_at ? (fmtTimeShort(st.updated_at) + (st.is_stale ? ' (Stale)' : '')) : 'No reading') + '</span>' +
        '</div>' +
      '</div>';
    }).join('');
  }

  function renderHardwareDiagnosticsSection() {
    var allStations = state.stations || [];
    var filteredHw = getFilteredHardwareStations();
    var hwPills = [
      { id: 'all', label: 'All' },
      { id: 'online', label: 'Online' },
      { id: 'offline', label: 'Offline / Unknown' },
      { id: 'error', label: 'Sensor Error' }
    ].map(function(p) {
      var act = state.hwFilter === p.id;
      return '<button type="button" data-hw-filter="' + p.id + '" class="rounded-full px-2.5 py-1 text-[11px] font-semibold border transition-colors whitespace-nowrap shrink-0 ' +
        (act ? 'bg-[#14532D] text-white border-[#14532D]' : 'bg-white text-[#4B5B52] border-[#DCE5DC] hover:bg-[#EEF5F0]') + '">' + esc(p.label) + '</button>';
    }).join('');

    var simBins = [];
    (state.adminStations || []).forEach(function(st) {
      (st.bins || []).forEach(function(b) {
        if (b && b.bin_id && b.is_active !== false) {
          simBins.push({
            bin_id: b.bin_id,
            label: st.station_code + ' — ' + (b.category_name || 'Bin') + ' (' + String(b.bin_id).slice(0, 8) + ')'
          });
        }
      });
    });
    if (!state.simBinId && simBins.length > 0) state.simBinId = simBins[0].bin_id;

    var simOpts = simBins.map(function(b) {
      return '<option value="' + esc(b.bin_id) + '"' + (b.bin_id === state.simBinId ? ' selected' : '') + '>' + esc(b.label) + '</option>';
    }).join('');

    return (
      '<section class="bg-white rounded-2xl border border-[#E5EAE4] shadow-[0_1px_3px_rgba(20,83,45,0.03)] overflow-hidden min-w-0">' +
        '<div class="px-4 sm:px-5 py-4 border-b border-[#EDF1EC]">' +
          '<h3 class="font-bold text-sm sm:text-base text-[#14231B] font-jakarta inline-flex items-center gap-2"><span class="text-[#176B45]">' + (ICONS.cpu || '') + '</span><span>Hardware Controllers &amp; Sensor Telemetry</span></h3>' +
          '<p class="text-xs text-[#65736A] m-0 mt-0.5">Live ESP32-S3 controller connectivity, ToF distance sensor telemetry stream, and safe non-hardware bin simulator</p>' +
        '</div>' +
        '<div class="px-4 sm:px-5 py-3 border-b border-[#EDF1EC] bg-[#FAFBF9] flex flex-col lg:flex-row lg:items-center justify-between gap-2.5">' +
          '<div class="flex flex-col sm:flex-row sm:items-center gap-2.5 flex-1 min-w-0">' +
            '<input id="hw-search" type="search" value="' + esc(state.hwSearch) + '" placeholder="Filter by station name or code..." aria-label="Filter hardware telemetry" class="w-full sm:w-64 h-9 px-3.5 rounded-full border border-[#DCE5DC] bg-white text-xs text-[#202A25] focus:outline-none focus:border-[#14532D]" />' +
            '<div class="mobile-h-scroll flex flex-nowrap sm:flex-wrap items-center justify-start gap-1.5 overflow-x-auto scrollbar-none pb-0.5 -mx-1 px-1">' + hwPills + '</div>' +
          '</div>' +
          '<span id="hw-count" class="text-[11px] font-semibold text-[#617067] tabular-nums whitespace-nowrap shrink-0">Showing ' + filteredHw.length + ' of ' + allStations.length + ' units</span>' +
        '</div>' +
        '<div id="hw-mobile-list" data-scroll-key="hw-mobile" class="block md:hidden w-full max-w-full max-h-[400px] overflow-y-auto overflow-x-hidden divide-y divide-[#EDF1EC] pb-2 text-left">' + renderHardwareMobileCards(filteredHw) + '</div>' +
        '<div data-scroll-key="hw-table" class="table-scroll-container hidden md:block w-full max-h-[400px] overflow-y-auto overflow-x-auto pb-2 text-left"><table class="w-full min-w-[740px] text-left text-xs border-collapse"><thead class="sticky top-0 z-10 bg-white text-[#65736A] uppercase tracking-wider font-semibold border-b border-[#E1E8E1] shadow-[0_1px_0_#E1E8E1] text-[11px]"><tr><th class="py-2.5 px-3 whitespace-nowrap">Device Registration</th><th class="py-2.5 px-3 whitespace-nowrap">Target Unit</th><th class="py-2.5 px-3 whitespace-nowrap">Telemetry Health</th><th class="py-2.5 px-3 whitespace-nowrap">Sensor Readings</th><th class="py-2.5 px-3 whitespace-nowrap">Last Bin Reading</th></tr></thead><tbody id="hw-table-body" class="divide-y divide-[#E1E8E1]">' + renderHardwareTableRows(filteredHw) + '</tbody></table></div>' +
        '<div class="p-5 border-t border-[#EDF1EC] space-y-4">' +
          '<div class="p-4 rounded-xl bg-[#F7F8F4] border border-[#E1E8E1] text-xs text-[#65736A] leading-relaxed">' +
            '<strong class="text-[#202A25]">Hardware Telemetry Stream:</strong> Live sensor telemetry is ingested from ESP32-S3 nodes via <code>POST /api/telemetry/fill-levels</code>. Below, ADMIN accounts can safely simulate fill readings on bins without active physical sensors (never overwrites live HARDWARE telemetry).' +
          '</div>' +
          (simBins.length > 0
            ? '<form id="diag-sim-form" class="grid grid-cols-1 md:grid-cols-12 gap-3 items-end text-xs">' +
                '<div class="md:col-span-5 min-w-0"><label class="block font-semibold text-[#14231B] mb-1">Simulate Target Bin</label>' +
                  wrapSelect(
                    '<select id="diag-sim-bin" class="ss-select appearance-none w-full h-9 pl-3.5 pr-9 rounded-xl border border-[#DCE5DC] bg-white hover:bg-[#FAFBF9] text-xs focus:outline-none focus:ring-2 focus:ring-[#14532D]/15 focus:border-[#14532D] truncate cursor-pointer">' + simOpts + '</select>',
                    'w-full',
                    false
                  ) +
                '</div>' +
                '<div class="md:col-span-3 min-w-0"><label class="block font-semibold text-[#14231B] mb-1">Status</label>' +
                  wrapSelect(
                    '<select id="diag-sim-status" class="ss-select appearance-none w-full h-9 pl-3.5 pr-9 rounded-xl border border-[#DCE5DC] bg-white hover:bg-[#FAFBF9] text-xs focus:outline-none focus:ring-2 focus:ring-[#14532D]/15 focus:border-[#14532D] cursor-pointer"><option value="NORMAL"' + (state.simStatus !== 'SENSOR_ERROR' ? ' selected' : '') + '>NORMAL</option><option value="SENSOR_ERROR"' + (state.simStatus === 'SENSOR_ERROR' ? ' selected' : '') + '>SENSOR_ERROR</option></select>',
                    'w-full',
                    false
                  ) +
                '</div>' +
                '<div class="md:col-span-2 min-w-0"><label class="block font-semibold text-[#14231B] mb-1">Fill % (0–100)</label><input id="diag-sim-fill" type="number" min="0" max="100" step="1" value="' + esc(state.simFillPct) + '" class="w-full h-9 px-3 rounded-xl border border-[#DCE5DC] bg-white" /></div>' +
                '<div class="md:col-span-2 min-w-0"><button type="submit" id="diag-sim-submit" class="w-full h-9 px-4 rounded-full bg-[#14532D] hover:bg-[#0F3F22] text-white font-semibold whitespace-nowrap">Simulate Fill</button></div>' +
              '</form>'
            : '') +
        '</div>' +
      '</section>'
    );
  }

  function renderStationManagement() {
    return (
      '<div class="space-y-5 min-w-0">' +
        renderStationRegistryCard() +
        '<div class="grid grid-cols-1 lg:grid-cols-[1.35fr_1fr] gap-5 items-stretch">' +
          '<div class="min-w-0 flex flex-col lg:h-[620px]">' + renderCampusStationFleetCard() + '</div>' +
          '<div id="station-inspector-slot" class="min-w-0 flex flex-col lg:h-[620px]">' + renderStationInspectorCard() + '</div>' +
        '</div>' +
        renderHardwareDiagnosticsSection() +
      '</div>'
    );
  }

  /* =====================================================================
   * 4. STAFF AREAS TAB (Janitor Work-Area Assignments — Bounded Scroll)
   * ===================================================================== */
  function renderStaffZoneCheckboxes(list, accentBorder) {
    if (!list.length) return '<p class="text-xs text-[#617067] italic py-1">No matching stations in this zone.</p>';
    return '<div class="grid grid-cols-1 sm:grid-cols-2 gap-2.5">' + list.map(function(st) {
      var checked = state.janitorDraftCodes.indexOf(st.station_code) !== -1;
      return '<label class="flex items-start gap-2.5 rounded-xl border p-2.5 cursor-pointer transition-colors min-w-0 ' + (checked ? accentBorder : 'border-[#E5EAE4] bg-white hover:border-[#C5D8CB]') + '">' +
        '<input type="checkbox" data-janitor-station="' + esc(st.station_code) + '"' + (checked ? ' checked' : '') + ' class="mt-0.5 h-4 w-4 accent-[#14532D] shrink-0" />' +
        '<div class="min-w-0 flex-1"><div class="text-xs font-bold text-[#14231B] truncate" title="' + esc(st.station_name) + '">' + esc(st.station_name) + '</div><div class="text-[11px] text-[#617067] truncate" title="' + esc(st.station_code + (st.location_name ? ' · ' + st.location_name : '')) + '"><span class="font-mono">' + esc(st.station_code) + '</span>' + (st.location_name ? ' · ' + esc(st.location_name) : '') + '</div></div>' +
      '</label>';
    }).join('') + '</div>';
  }

  function renderStaffStationSectionsHtml() {
    var q = (state.janitorStationSearch || '').trim().toLowerCase();
    var all = (state.janitorStations || []).filter(function(s) {
      if (!q) return true;
      var hay = (String(s.station_name || '') + ' ' + String(s.station_code || '') + ' ' + String(s.location_name || '')).toLowerCase();
      return hay.indexOf(q) !== -1;
    });
    var onCampus = all.filter(function(s) { return s.campus_zone !== 'OFF_CAMPUS'; });
    var offCampus = all.filter(function(s) { return s.campus_zone === 'OFF_CAMPUS'; });

    return (
      '<div class="space-y-2.5">' +
        '<div class="sticky top-0 z-10 bg-white/95 backdrop-blur-sm py-1.5 border-b border-[#F1F5F1] flex flex-wrap items-center justify-between gap-2">' +
          '<span class="text-xs font-bold text-[#14532D]">On-Campus Stations (' + onCampus.length + ')</span>' +
          '<span class="text-[11px] text-[#617067] whitespace-nowrap">Default coverage zone</span>' +
        '</div>' +
        renderStaffZoneCheckboxes(onCampus, 'border-[#14532D] bg-[#F3F8F4]') +
      '</div>' +
      '<div class="space-y-2.5 pt-2">' +
        '<div class="sticky top-0 z-10 bg-white/95 backdrop-blur-sm py-1.5 border-b border-[#F1F5F1] flex flex-wrap items-center justify-between gap-2">' +
          '<span class="text-xs font-bold text-[#9A6310]">Off-Campus / External Stations (' + offCampus.length + ')</span>' +
          '<span class="text-[11px] text-[#9A6310] whitespace-nowrap">Explicit assignment required</span>' +
        '</div>' +
        renderStaffZoneCheckboxes(offCampus, 'border-[#C48419] bg-[#FFF8EB]') +
      '</div>'
    );
  }

  function renderStaffAreas() {
    var sel = state.janitors.find(function(j) { return j.user_id === state.selectedJanitorId; }) || null;

    var migrationBanner = state.janitorMigrationReq
      ? '<div class="rounded-2xl border border-[#FDE8BF] bg-[#FFF6E4] px-4 py-3 text-xs text-[#9A6310]"><strong>Supabase Migration Needed:</strong> ' + esc(state.janitorMigrationHint) + '</div>'
      : '';

    var roster = state.janitors.map(function(j) {
      var isSel = j.user_id === state.selectedJanitorId;
      var isCustom = j.assignment_mode === 'CUSTOM';
      return '<button type="button" data-select-janitor="' + esc(j.user_id) + '" class="w-full text-left rounded-xl border p-3 transition-colors space-y-1 ' +
        (isSel ? 'border-[#14532D] bg-[#F3F8F4]' : 'border-[#E8EEE8] bg-white hover:bg-[#FAFBF9]') + '">' +
        '<div class="flex items-center justify-between gap-2"><span class="text-xs font-bold text-[#14231B] truncate">' + esc(j.full_name) + '</span><span class="rounded-full px-2 py-0.5 text-[10px] font-bold uppercase whitespace-nowrap shrink-0 ' + (j.is_active ? 'bg-[#E9F4EC] text-[#14532D]' : 'bg-[#F3F4F6] text-[#6B7280]') + '">' + (j.is_active ? 'Active' : 'Inactive') + '</span></div>' +
        (j.email ? '<div class="text-[11px] text-[#617067] truncate">' + esc(j.email) + '</div>' : '') +
        '<div><span class="inline-flex rounded-full px-2 py-0.5 text-[10px] font-semibold border whitespace-nowrap ' + (isCustom ? 'bg-[#EEF5F0] text-[#14532D] border-[#CBE4D3]' : 'bg-[#FFF6E4] text-[#9A6310] border-[#FDE8BF]') + '">' +
          (isCustom ? 'Custom · ' + j.assigned_station_codes.length + ' Station(s)' : 'Default · On-Campus Only (' + j.effective_station_count + ')') + '</span></div>' +
      '</button>';
    }).join('');

    return (
      '<div class="space-y-5 min-w-0">' +
        '<section class="bg-white rounded-2xl border border-[#E5EAE4] px-5 py-4 flex flex-wrap items-center justify-between gap-3">' +
          '<div class="min-w-0"><h2 class="font-jakarta text-base sm:text-lg font-extrabold text-[#14231B]">Janitor Work-Area Assignments</h2><p class="text-xs text-[#617067] m-0">Unassigned janitors default to On-Campus stations only. Off-Campus stations remain blocked unless explicitly assigned.</p></div>' +
          '<button type="button" id="janitors-refresh-btn" class="h-9 px-3.5 rounded-full border border-[#DCE5DC] bg-white hover:bg-[#F3F7F4] text-xs font-semibold text-[#14532D] shrink-0">Refresh</button>' +
        '</section>' +
        migrationBanner +
        (state.janitors.length === 0
          ? '<div class="bg-white rounded-2xl border border-[#E5EAE4] p-10 text-center text-xs text-[#617067]">No JANITOR accounts found yet.</div>'
          : '<div class="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start">' +
              '<div class="lg:col-span-4 min-w-0 bg-white rounded-2xl border border-[#E5EAE4] overflow-hidden flex flex-col max-h-[540px]">' +
                '<div class="sticky top-0 z-10 bg-white px-4 py-3 border-b border-[#EFF3EE] text-xs font-bold text-[#14231B]">Janitor Staff (' + state.janitors.length + ')</div>' +
                '<div data-scroll-key="jan-roster" class="flex-1 min-h-0 overflow-y-auto p-3.5 pb-4 space-y-2">' + roster + '</div>' +
              '</div>' +
              '<div class="lg:col-span-8 min-w-0 bg-white rounded-2xl border border-[#E5EAE4] overflow-hidden flex flex-col">' +
                (sel
                  ? '<div class="sticky top-0 z-10 bg-white px-4 sm:px-5 py-4 border-b border-[#EFF3EE] space-y-3">' +
                      '<div class="flex flex-col sm:flex-row sm:items-center justify-between gap-2.5">' +
                        '<div class="min-w-0"><h3 class="font-jakarta text-sm sm:text-base font-bold text-[#14231B] truncate">Work Area for ' + esc(sel.full_name) + '</h3><p id="jan-mode-summary" class="text-xs text-[#617067] m-0">' + (state.janitorDraftCodes.length === 0 ? 'Unassigned mode: covers all On-Campus stations and blocks Off-Campus.' : 'Custom mode: strictly limited to ' + state.janitorDraftCodes.length + ' selected station(s).') + '</p></div>' +
                        '<div class="mobile-h-scroll flex flex-nowrap sm:flex-wrap items-center justify-start gap-1.5 overflow-x-auto scrollbar-none pb-0.5 -mx-1 px-1 shrink-0"><button type="button" id="jan-sel-oncampus" class="rounded-full border border-[#DCE5DC] bg-[#F8FAF8] hover:bg-[#EEF5F0] px-3 py-1 text-[11px] font-semibold text-[#14532D] whitespace-nowrap shrink-0">Select On-Campus</button><button type="button" id="jan-sel-all" class="rounded-full border border-[#DCE5DC] bg-[#F8FAF8] hover:bg-[#EEF5F0] px-3 py-1 text-[11px] font-semibold text-[#14532D] whitespace-nowrap shrink-0">Select All</button><button type="button" id="jan-reset-def" class="rounded-full border border-[#E5EAE4] bg-white hover:bg-[#F7F8F4] px-3 py-1 text-[11px] font-semibold text-[#617067] whitespace-nowrap shrink-0">Reset Default</button></div>' +
                      '</div>' +
                      '<input id="jan-station-search" type="search" value="' + esc(state.janitorStationSearch) + '" placeholder="Search stations to assign by name, code, or location..." aria-label="Search work area stations" class="w-full sm:w-80 h-9 px-3.5 rounded-full border border-[#DCE5DC] bg-[#F8FAF8] focus:bg-white text-xs text-[#202A25] focus:outline-none focus:border-[#14532D]" />' +
                    '</div>' +
                    '<div id="jan-stations-scroll" data-scroll-key="jan-stations" class="block w-full max-h-[420px] overflow-y-auto overflow-x-hidden px-4 sm:px-5 py-3 pb-4 space-y-4 text-left">' +
                      renderStaffStationSectionsHtml() +
                    '</div>' +
                    '<div class="px-5 py-3.5 border-t border-[#EFF3EE] bg-[#FAFBF9] flex flex-wrap items-center justify-between gap-2">' +
                      '<span id="jan-selected-count" class="text-xs font-medium text-[#617067]">' + (state.janitorDraftCodes.length === 0 ? 'Using default On-Campus coverage' : (state.janitorDraftCodes.length + ' station(s) selected')) + '</span>' +
                      '<button type="button" id="jan-save-btn" class="h-10 px-5 rounded-full bg-[#14532D] hover:bg-[#0F3F22] text-white text-xs font-semibold whitespace-nowrap">Save Work Area</button>' +
                    '</div>'
                  : '') +
              '</div>' +
            '</div>') +
      '</div>'
    );
  }

  /* =====================================================================
   * 5. ANALYTICS TAB (Student Sorting Behavior Analytics + CSV Export)
   * ===================================================================== */
  function renderAnalytics() {
    var d = state.behaviorReport;
    var scopeLabel = state.stationFilter === 'all' ? 'All Campus Stations' : state.stationFilter;
    var rangeBtns = [
      ['today', 'Today'],
      ['7d', '7 Days'],
      ['30d', '30 Days'],
      ['all', 'All Time']
    ].map(function(pair) {
      var act = state.behaviorRange === pair[0];
      return '<button type="button" data-beh-range="' + pair[0] + '" class="rounded-full px-3 py-1 text-xs font-semibold transition-colors whitespace-nowrap shrink-0 ' +
        (act ? 'bg-[#14532D] text-white' : 'text-[#55655C] hover:text-[#14532D]') + '">' + pair[1] + '</button>';
    }).join('');

    var headerBar =
      '<section class="bg-white rounded-2xl border border-[#E5EAE4] px-4 sm:px-5 py-4 flex flex-col md:flex-row md:items-center justify-between gap-4">' +
        '<div class="min-w-0"><div class="flex flex-wrap items-center gap-2"><h2 class="font-jakarta text-base sm:text-lg font-extrabold text-[#14231B]">Student Sorting Behavior Analytics</h2><span class="rounded-full bg-[#F3F8F4] border border-[#D8E8DD] px-2.5 py-0.5 text-[11px] font-semibold text-[#14532D] whitespace-nowrap">' + esc(scopeLabel) + '</span></div><p class="text-xs text-[#617067] mt-0.5 m-0">Evaluates student sorting accuracy, stream contamination, and mis-sorting habits from verified drop events.</p></div>' +
        '<div class="flex items-center gap-2 min-w-0 max-w-full">' +
          '<div class="flex flex-nowrap items-center rounded-full bg-[#F4F7F4] border border-[#E2EAE2] p-1 gap-0.5 overflow-x-auto scrollbar-none min-w-0 flex-1 sm:flex-none">' + rangeBtns + '</div>' +
          '<button type="button" id="beh-export-csv" class="h-9 px-3.5 rounded-full border border-[#DCE5DC] bg-white hover:bg-[#F3F7F4] text-xs font-semibold text-[#14532D] whitespace-nowrap shrink-0">Export CSV</button>' +
        '</div>' +
      '</section>';

    if (!d) {
      return headerBar + '<div class="mt-4 bg-white rounded-2xl border border-[#E5EAE4] p-10 text-center text-xs text-[#617067]">Loading behavioral analytics...</div>';
    }

    var accStr = d.sorting_accuracy_pct != null ? d.sorting_accuracy_pct.toFixed(1) + '%' : '—';
    var confStr = d.avg_ai_confidence_pct != null ? d.avg_ai_confidence_pct.toFixed(1) + '%' : '—';
    var contamCls = d.contamination_rate_pct == null ? 'bg-[#F3F6F3] text-[#65736A]'
      : (d.contamination_rate_pct <= 15 ? 'bg-[#E9F4EC] text-[#14532D]' : (d.contamination_rate_pct <= 30 ? 'bg-[#FFF6E4] text-[#9A6310]' : 'bg-[#FFF0EE] text-[#B93832]'));

    var maxOff = 1;
    COMPARTMENTS.forEach(function(r) {
      COMPARTMENTS.forEach(function(c) {
        if (r !== c) maxOff = Math.max(maxOff, (d.confusion_matrix && d.confusion_matrix[r] && d.confusion_matrix[r][c]) || 0);
      });
    });

    var matrixRows = COMPARTMENTS.map(function(r) {
      var cells = COMPARTMENTS.map(function(c) {
        var cnt = (d.confusion_matrix && d.confusion_matrix[r] && d.confusion_matrix[r][c]) || 0;
        var diag = r === c;
        var cls = 'bg-[#F8FAF8] text-[#9CA8A0] border border-[#EEF2EE]';
        if (diag && cnt > 0) cls = 'bg-[#E9F4EC] text-[#14532D] border border-[#CBE4D3] font-extrabold';
        else if (diag) cls = 'bg-[#F4F8F5] text-[#6B7E73] border border-[#E4EDE7] font-semibold';
        else if (cnt > 0 && (cnt / maxOff) >= 0.5) cls = 'bg-[#FFF0EE] text-[#B93832] border border-[#FAD6D2] font-extrabold';
        else if (cnt > 0) cls = 'bg-[#FFF6E4] text-[#9A6310] border border-[#FDE8BF] font-bold';
        return '<td class="py-2 sm:py-2.5 px-2 text-center rounded-xl tabular-nums text-xs ' + cls + '">' + cnt + '</td>';
      }).join('');
      var shortRowLabel = r === 'general' ? 'General' : CAT_META[r].label;
      return '<tr><td class="sticky left-0 z-10 bg-white py-2 pl-1 pr-2 font-semibold text-[#14231B] whitespace-nowrap shadow-[2px_0_4px_-2px_rgba(20,83,45,0.08)]"><span class="inline-flex items-center gap-1.5"><span class="w-2 h-2 rounded-full shrink-0" style="background:' + CAT_META[r].color + '"></span><span class="sm:hidden">' + shortRowLabel + '</span><span class="hidden sm:inline">' + CAT_META[r].label + '</span></span></td>' + cells + '</tr>';
    }).join('');

    var mistakesHtml = (!d.top_mistakes || !d.top_mistakes.length)
      ? '<div class="rounded-xl bg-[#F3F8F4] border border-[#D8E8DD] px-3.5 py-3 text-xs text-[#14532D]">' + (d.evaluated_drops > 0 ? 'Zero sorting mistakes recorded in this window.' : 'No verified drops recorded in this window yet.') + '</div>'
      : '<div class="space-y-2">' + d.top_mistakes.slice(0, 3).map(function(m) {
          return '<div class="rounded-xl bg-[#FAFBF9] border border-[#E5EAE4] px-3.5 py-2.5"><div class="text-xs font-bold text-[#14231B]">' + esc(m.predicted_label) + ' → <span class="text-[#B93832]">' + esc(m.deposited_label) + '</span> <span class="font-semibold text-[#617067]">· ' + m.count + ' (' + m.share_of_errors_pct + '% of errors)</span></div><p class="text-[11px] text-[#617067] m-0 mt-0.5">' + esc(m.advice) + '</p></div>';
        }).join('') + '</div>';

    var streamsHtml = (d.streams || []).map(function(s) {
      var acc = s.accuracy_pct;
      var cls = acc == null ? 'bg-[#F3F6F3] text-[#65736A]' : (acc >= 85 ? 'bg-[#E9F4EC] text-[#14532D]' : (acc >= 70 ? 'bg-[#FFF6E4] text-[#9A6310]' : 'bg-[#FFF0EE] text-[#B93832]'));
      return '<div class="rounded-xl border border-[#EDF1EC] bg-[#FAFBF9] p-3.5 space-y-2">' +
        '<div class="flex items-center justify-between gap-2"><span class="inline-flex items-center gap-2 text-xs font-bold text-[#14231B]"><span class="w-2.5 h-2.5 rounded-full" style="background:' + esc(s.color) + '"></span>' + esc(s.label) + ' <span class="font-normal text-[#617067]">' + s.predicted_count + ' (' + s.share_pct + '%)</span></span><span class="rounded-full px-2 py-0.5 text-[11px] font-bold ' + cls + '">' + (acc != null ? acc.toFixed(1) + '% accurate' : 'No data') + '</span></div>' +
        '<div class="h-2 w-full rounded-full bg-[#E8EEE8] overflow-hidden"><div class="h-full rounded-full" style="width:' + Math.min(100, Math.max(s.share_pct, s.predicted_count > 0 ? 4 : 0)) + '%;background:' + esc(s.color) + '"></div></div>' +
        '<div class="flex justify-between text-[11px] text-[#617067]"><span>' + (s.evaluated_count > 0 ? s.correct_count + ' correct · ' + s.incorrect_count + ' mis-sorted' : 'Awaiting drops') + '</span><span>' + s.deposited_count + ' dropped in bin</span></div>' +
      '</div>';
    }).join('');

    var allEvs = d.recent_events || [];
    var errCount = allEvs.filter(function(e) { return e.is_correct_sort === false; }).length;
    var visEvs = state.behaviorEventFilter === 'errors' ? allEvs.filter(function(e) { return e.is_correct_sort === false; }) : allEvs;

    var evRows = visEvs.slice(0, 30).map(function(ev) {
      var conf = ev.confidence <= 1 ? Math.round(ev.confidence * 100) : Math.round(ev.confidence);
      var badge = ev.is_correct_sort === true
        ? '<span class="px-2.5 py-0.5 rounded-full text-[11px] font-semibold bg-[#E9F4EC] text-[#14532D] whitespace-nowrap">Correct Sort</span>'
        : (ev.is_correct_sort === false
          ? '<span class="px-2.5 py-0.5 rounded-full text-[11px] font-semibold bg-[#FFF0EE] text-[#B93832] whitespace-nowrap">Sorting Error</span>'
          : '<span class="px-2.5 py-0.5 rounded-full text-[11px] font-semibold bg-[#F3F6F3] text-[#617067] whitespace-nowrap">Recorded</span>');
      return '<tr class="hover:bg-[#F4F8F5]/70"><td class="py-2.5 px-3 text-[#617067] tabular-nums whitespace-nowrap">' + (ev.timestamp ? new Date(ev.timestamp).toLocaleString([], { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' }) : '—') + '</td><td class="py-2.5 px-3 font-mono font-semibold text-[#14231B] whitespace-nowrap">' + esc(ev.station_id) + '</td><td class="py-2.5 px-3 font-medium whitespace-nowrap">' + esc(fmtCat(ev.waste_category)) + '</td><td class="py-2.5 px-3 text-[#55655C] whitespace-nowrap">' + esc(fmtCat(ev.dropped_in_bin)) + '</td><td class="py-2.5 px-3 font-semibold tabular-nums whitespace-nowrap">' + conf + '%</td><td class="py-2.5 px-3 whitespace-nowrap">' + badge + '</td></tr>';
    }).join('');

    var evMobileCards = visEvs.slice(0, 30).map(function(ev) {
      var conf = ev.confidence <= 1 ? Math.round(ev.confidence * 100) : Math.round(ev.confidence);
      var badge = ev.is_correct_sort === true
        ? '<span class="px-2 py-0.5 rounded-full text-[10px] font-semibold bg-[#E9F4EC] text-[#14532D] whitespace-nowrap">Correct Sort</span>'
        : (ev.is_correct_sort === false
          ? '<span class="px-2 py-0.5 rounded-full text-[10px] font-semibold bg-[#FFF0EE] text-[#B93832] whitespace-nowrap">Sorting Error</span>'
          : '<span class="px-2 py-0.5 rounded-full text-[10px] font-semibold bg-[#F3F6F3] text-[#617067] whitespace-nowrap">Recorded</span>');
      var tsStr = ev.timestamp ? new Date(ev.timestamp).toLocaleString([], { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' }) : '—';
      return '<div class="py-3 px-1 space-y-1.5 text-left">' +
        '<div class="flex items-center justify-between gap-2">' +
          '<span class="font-mono text-xs font-semibold text-[#14231B] truncate">' + esc(ev.station_id) + '</span>' +
          badge +
        '</div>' +
        '<div class="flex items-center justify-between gap-2 text-xs">' +
          '<span class="text-[#1A2620] font-medium truncate">' + esc(fmtCat(ev.waste_category)) + ' → <span class="text-[#55655C]">' + esc(fmtCat(ev.dropped_in_bin)) + '</span></span>' +
          '<span class="font-mono text-[11px] font-semibold text-[#14231B] shrink-0">' + conf + '%</span>' +
        '</div>' +
        '<div class="text-[11px] text-[#617067] tabular-nums">' + esc(tsStr) + '</div>' +
      '</div>';
    }).join('');

    return (
      '<div class="space-y-5 min-w-0">' +
        headerBar +
        '<section class="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4">' +
          '<div class="bg-white rounded-2xl border border-[#E5EAE4] p-5 space-y-2 min-w-0"><span class="text-xs font-semibold text-[#5E6D64]">Student Sorting Accuracy</span><div class="flex items-baseline gap-2 flex-wrap"><span class="font-jakarta text-2xl font-extrabold text-[#14231B] tabular-nums">' + accStr + '</span><span class="text-xs text-[#617067]">' + (d.evaluated_drops > 0 ? d.correct_sorts + '/' + d.evaluated_drops + ' correct' : 'no verified drops') + '</span></div><span class="inline-flex rounded-full px-2.5 py-0.5 text-[11px] font-bold ' + contamCls + '">' + (d.contamination_rate_pct != null ? d.contamination_rate_pct.toFixed(1) + '% contamination' : 'Awaiting drops') + '</span></div>' +
          '<div class="bg-white rounded-2xl border border-[#E5EAE4] p-5 space-y-2 min-w-0"><span class="text-xs font-semibold text-[#5E6D64]">Clean Recyclables Diversion</span><div class="flex items-baseline gap-2 flex-wrap"><span class="font-jakarta text-2xl font-extrabold text-[#14231B] tabular-nums">' + (d.clean_diversion_rate_pct || 0).toFixed(1) + '%</span><span class="text-xs text-[#617067]">' + (d.clean_recyclables_count || 0) + ' clean items</span></div><span class="inline-flex rounded-full px-2.5 py-0.5 text-[11px] font-semibold bg-[#F3F8F4] text-[#14532D]">Est. ' + (d.estimated_diverted_mass_kg || 0).toFixed(2) + ' kg · ' + (d.estimated_co2e_saved_kg || 0).toFixed(2) + ' kg CO₂e</span></div>' +
          '<div class="bg-white rounded-2xl border border-[#E5EAE4] p-5 space-y-2 min-w-0"><span class="text-xs font-semibold text-[#5E6D64]">Total Verified Disposals</span><div class="flex items-baseline gap-2 flex-wrap"><span class="font-jakarta text-2xl font-extrabold text-[#14231B] tabular-nums">' + (d.total_drops || 0).toLocaleString() + '</span><span class="text-xs text-[#617067]">' + esc((d.range_label || '').toLowerCase()) + '</span></div><span class="inline-flex rounded-full px-2.5 py-0.5 text-[11px] font-semibold bg-[#F4F7F4] text-[#4B5B52]">' + (d.peak_hour_label ? 'Peak ' + esc(d.peak_hour_label) + ' (' + d.peak_hour_count + ')' : 'No peak activity yet') + '</span></div>' +
          '<div class="bg-white rounded-2xl border border-[#E5EAE4] p-5 space-y-2 min-w-0"><span class="text-xs font-semibold text-[#5E6D64]">AI Verification Reliability</span><div class="flex items-baseline gap-2 flex-wrap"><span class="font-jakarta text-2xl font-extrabold text-[#14231B] tabular-nums">' + confStr + '</span><span class="text-xs text-[#617067]">avg confidence</span></div><span class="inline-flex rounded-full px-2.5 py-0.5 text-[11px] font-semibold bg-[#FFF6E4] text-[#9A6310]">' + (d.high_confidence_errors || 0) + ' clear mistakes · ' + (d.low_confidence_drops || 0) + ' ambiguous</span></div>' +
        '</section>' +
        '<section class="grid grid-cols-1 lg:grid-cols-[1.35fr_1fr] gap-5 items-stretch">' +
          '<div class="min-w-0 h-full flex flex-col bg-white rounded-2xl border border-[#E5EAE4] p-4 sm:p-5 gap-4">' +
            '<div><h3 class="font-jakarta text-sm sm:text-base font-bold text-[#14231B]">Student Mistake Matrix (AI Predicted vs. Actual Bin)</h3><p class="text-xs text-[#617067] m-0">Green diagonal = correct sorts. Highlighted off-diagonal cells show recurring student mistakes.</p></div>' +
            '<div class="table-scroll-container block w-full overflow-x-auto text-left pb-2"><table class="w-full min-w-[330px] border-separate border-spacing-1 sm:border-spacing-1.5 text-xs"><thead><tr><th class="sticky left-0 z-10 bg-white text-left py-1.5 pl-1 pr-2 text-[11px] text-[#617067] whitespace-nowrap shadow-[2px_0_4px_-2px_rgba(20,83,45,0.08)]"><span class="sm:hidden">Pred ↓ / Bin →</span><span class="hidden sm:inline">Predicted ↓ / Bin →</span></th><th class="text-center py-1.5 px-1.5 sm:px-2 text-[11px] whitespace-nowrap">Plastic</th><th class="text-center py-1.5 px-1.5 sm:px-2 text-[11px] whitespace-nowrap">Paper</th><th class="text-center py-1.5 px-1.5 sm:px-2 text-[11px] whitespace-nowrap">Metal</th><th class="text-center py-1.5 px-1.5 sm:px-2 text-[11px] whitespace-nowrap">General</th></tr></thead><tbody>' + matrixRows + '</tbody></table></div>' +
            '<div class="mt-auto pt-3.5 border-t border-[#EFF3EE] space-y-2"><span class="text-xs font-bold text-[#14231B]">Top Student Mis-Sorting Patterns</span>' + mistakesHtml + '</div>' +
          '</div>' +
          '<div class="min-w-0 h-full flex flex-col bg-white rounded-2xl border border-[#E5EAE4] p-4 sm:p-5 gap-3.5">' +
            '<div><h3 class="font-jakarta text-sm sm:text-base font-bold text-[#14231B]">Stream Volume &amp; Accuracy</h3><p class="text-xs text-[#617067] m-0">Share of total volume and sorting accuracy per category.</p></div>' +
            '<div class="flex-1 flex flex-col justify-between gap-3">' + streamsHtml + '</div>' +
          '</div>' +
        '</section>' +
        '<section class="bg-white rounded-2xl border border-[#E5EAE4] p-4 sm:p-5 space-y-4 min-w-0">' +
          '<div class="flex flex-wrap items-center justify-between gap-2">' +
            '<div class="min-w-0"><h3 class="font-jakarta text-sm sm:text-base font-bold text-[#14231B]">Verified Drop Events Audit Log</h3><p class="text-xs text-[#617067] m-0">Confirmed by AI waste classification and physical IR break-beam sensors.</p></div>' +
            '<div class="inline-flex flex-nowrap rounded-full bg-[#F4F7F4] border border-[#E2EAE2] p-1 gap-1 shrink-0 overflow-x-auto scrollbar-none">' +
              '<button type="button" data-beh-evfilter="all" class="rounded-full px-3 py-1 text-xs font-semibold whitespace-nowrap shrink-0 ' + (state.behaviorEventFilter === 'all' ? 'bg-[#14532D] text-white' : 'text-[#55655C]') + '">All (' + allEvs.length + ')</button>' +
              '<button type="button" data-beh-evfilter="errors" class="rounded-full px-3 py-1 text-xs font-semibold whitespace-nowrap shrink-0 ' + (state.behaviorEventFilter === 'errors' ? 'bg-[#C84F49] text-white' : 'text-[#55655C]') + '">Errors Only (' + errCount + ')</button>' +
            '</div>' +
          '</div>' +
          (visEvs.length === 0
            ? '<div class="rounded-xl border border-dashed border-[#DCE5DC] py-8 text-center text-xs text-[#617067]">No matching drop events in this window.</div>'
            : '<div data-scroll-key="analytics-audit-mobile" class="block md:hidden w-full max-w-full max-h-[420px] overflow-y-auto overflow-x-hidden divide-y divide-[#EDF1EC] pb-2 text-left">' + evMobileCards + '</div>' +
              '<div data-scroll-key="analytics-audit" class="table-scroll-container hidden md:block w-full max-h-[420px] overflow-y-auto overflow-x-auto pb-3 text-left"><table class="w-full min-w-[640px] text-left text-xs border-collapse"><thead class="sticky top-0 z-10 bg-white text-[#5E6D64] font-semibold border-y border-[#E5EAE4] shadow-[0_1px_0_#E5EAE4]"><tr><th class="py-2.5 px-3 whitespace-nowrap">Timestamp</th><th class="py-2.5 px-3 whitespace-nowrap">Station</th><th class="py-2.5 px-3 whitespace-nowrap">AI Classification</th><th class="py-2.5 px-3 whitespace-nowrap">Deposited Bin</th><th class="py-2.5 px-3 whitespace-nowrap">Confidence</th><th class="py-2.5 px-3 whitespace-nowrap">Evaluation</th></tr></thead><tbody class="divide-y divide-[#EEF2EE]">' + evRows + '</tbody></table></div>') +
        '</section>' +
      '</div>'
    );
  }

  /* =====================================================================
   * 6. DISPOSAL HISTORY TAB (AI Verified Waste Disposal Log — Bounded Scroll)
   * ===================================================================== */
  function renderDisposalHistoryRowsHtml(evs) {
    return (evs || []).map(function(ev) {
      var conf = ev.confidence <= 1 ? Math.round(ev.confidence * 100) : Math.round(ev.confidence);
      var catDot = (CAT_META[ev.waste_category] && CAT_META[ev.waste_category].color) || '#65736A';
      var badge = ev.is_correct_sort === true
        ? '<span class="px-2.5 py-0.5 rounded-full text-[11px] font-semibold bg-[#E9F3ED] text-[#176B45] border border-[#CDE3D5] whitespace-nowrap">Correct Sort</span>'
        : (ev.is_correct_sort === false
          ? '<span class="px-2.5 py-0.5 rounded-full text-[11px] font-semibold bg-[#FFF0EE] text-[#C84F49] border border-[#FADAD7] whitespace-nowrap">Sorting Error</span>'
          : '<span class="px-2.5 py-0.5 rounded-full text-[11px] font-semibold bg-[#EFF2EF] text-[#65736A] border border-[#E1E8E1] whitespace-nowrap">Recorded</span>');
      return '<tr class="hover:bg-[#E9F3ED]/30 transition-colors">' +
        '<td class="py-2.5 px-3.5 font-mono text-[11px] text-[#65736A] whitespace-nowrap"><span class="inline-flex items-center gap-1 whitespace-nowrap">' + (ICONS.clock || '') + fmtTimeFull(ev.timestamp) + '</span></td>' +
        '<td class="py-2.5 px-3.5 font-mono font-semibold text-[#14231B] whitespace-nowrap">' + esc(ev.station_id) + '</td>' +
        '<td class="py-2.5 px-3.5 whitespace-nowrap"><span class="inline-flex items-center gap-1.5 font-medium whitespace-nowrap"><span class="w-2 h-2 rounded-full shrink-0" style="background:' + catDot + '"></span>' + esc(fmtCat(ev.waste_category)) + '</span></td>' +
        '<td class="py-2.5 px-3.5 font-medium text-[#65736A] whitespace-nowrap">' + esc(fmtCat(ev.dropped_in_bin)) + '</td>' +
        '<td class="py-2.5 px-3.5 font-mono font-semibold whitespace-nowrap">' + conf + '%</td>' +
        '<td class="py-2.5 px-3.5 whitespace-nowrap">' + badge + '</td>' +
      '</tr>';
    }).join('');
  }

  function renderDisposalHistoryMobileCardsHtml(evs) {
    return (evs || []).map(function(ev) {
      var conf = ev.confidence <= 1 ? Math.round(ev.confidence * 100) : Math.round(ev.confidence);
      var catDot = (CAT_META[ev.waste_category] && CAT_META[ev.waste_category].color) || '#65736A';
      var badge = ev.is_correct_sort === true
        ? '<span class="px-2 py-0.5 rounded-full text-[10px] font-semibold bg-[#E9F3ED] text-[#176B45] border border-[#CDE3D5] whitespace-nowrap">Correct Sort</span>'
        : (ev.is_correct_sort === false
          ? '<span class="px-2 py-0.5 rounded-full text-[10px] font-semibold bg-[#FFF0EE] text-[#C84F49] border border-[#FADAD7] whitespace-nowrap">Sorting Error</span>'
          : '<span class="px-2 py-0.5 rounded-full text-[10px] font-semibold bg-[#EFF2EF] text-[#65736A] border border-[#E1E8E1] whitespace-nowrap">Recorded</span>');
      return '<div class="p-3.5 space-y-1.5 text-left">' +
        '<div class="flex items-center justify-between gap-2">' +
          '<span class="font-mono text-xs font-semibold text-[#14231B] truncate">' + esc(ev.station_id) + '</span>' +
          badge +
        '</div>' +
        '<div class="flex items-center justify-between gap-2 text-xs">' +
          '<span class="inline-flex items-center gap-1.5 font-medium min-w-0 truncate"><span class="w-2 h-2 rounded-full shrink-0" style="background:' + catDot + '"></span><span class="truncate">' + esc(fmtCat(ev.waste_category)) + ' → ' + esc(fmtCat(ev.dropped_in_bin)) + '</span></span>' +
          '<span class="font-mono text-[11px] font-semibold text-[#14231B] shrink-0">' + conf + '%</span>' +
        '</div>' +
        '<div class="font-mono text-[11px] text-[#65736A] inline-flex items-center gap-1">' + (ICONS.clock || '') + fmtTimeFull(ev.timestamp) + '</div>' +
      '</div>';
    }).join('');
  }

  function renderDisposalHistory() {
    var evs = getScopedEvents();
    var rows = renderDisposalHistoryRowsHtml(evs);
    var mobileCards = renderDisposalHistoryMobileCardsHtml(evs);

    return (
      '<section class="bg-white rounded-2xl border border-[#E5EAE4] shadow-[0_1px_3px_rgba(20,83,45,0.03)] overflow-hidden min-w-0">' +
        '<div class="px-4 sm:px-5 py-4 border-b border-[#EDF1EC] flex flex-wrap items-center justify-between gap-2">' +
          '<div class="min-w-0">' +
            '<h2 class="font-jakarta text-base font-bold text-[#14231B]">AI Verified Waste Disposal Log</h2>' +
            '<p class="text-xs text-[#617067] m-0 mt-0.5">Ingested from AI inference backend and confirmed via physical IR break-beam sensor</p>' +
          '</div>' +
          '<span id="disposal-count" class="text-[11px] font-semibold text-[#617067] tabular-nums whitespace-nowrap">' + evs.length + ' ' + (evs.length === 1 ? 'event' : 'events') + '</span>' +
        '</div>' +
        (evs.length === 0
          ? '<div class="p-10 text-center text-xs text-[#617067]">No waste drop events recorded today yet.</div>'
          : '<div id="disposal-mobile-list" data-scroll-key="disposal-log-mobile" class="block md:hidden w-full max-w-full max-h-[450px] overflow-y-auto overflow-x-hidden divide-y divide-[#EDF1EC] pb-3 text-left">' + mobileCards + '</div>' +
            '<div data-scroll-key="disposal-log" class="table-scroll-container hidden md:block w-full max-h-[450px] overflow-y-auto overflow-x-auto pb-3 text-left"><table class="w-full min-w-[660px] text-left text-xs border-collapse"><thead class="sticky top-0 z-10 bg-white text-[#65736A] uppercase tracking-wider text-[11px] border-b border-[#E1E8E1] shadow-[0_1px_0_#E1E8E1]"><tr><th class="py-2.5 px-3.5 whitespace-nowrap">Timestamp</th><th class="py-2.5 px-3.5 whitespace-nowrap">Station</th><th class="py-2.5 px-3.5 whitespace-nowrap">AI Prediction</th><th class="py-2.5 px-3.5 whitespace-nowrap">Deposited In</th><th class="py-2.5 px-3.5 whitespace-nowrap">Confidence</th><th class="py-2.5 px-3.5 whitespace-nowrap">Result</th></tr></thead><tbody id="disposal-table-body" class="divide-y divide-[#E1E8E1]">' + rows + '</tbody></table></div>') +
      '</section>'
    );
  }

  /* =====================================================================
   * MODALS: (1) Station & Full Hierarchy CRUD, (2) QR GPS Provisioning,
   *         (3) Priority Queue Confirm Emptying
   * ===================================================================== */
  function makeDefaultStationForm() {
    var defCat = (state.wasteCategories[0] && state.wasteCategories[0].category_id) || '';
    return {
      station_code: '',
      station_name: '',
      location_name: '',
      campus_zone: 'ON_CAMPUS',
      latitude: '',
      longitude: '',
      description: '',
      image_url: null,
      is_active: true,
      floors: [
        {
          clientKey: nextKey('floor'),
          floor_id: null,
          floor_name: '1F',
          floor_order: '1',
          is_active: true,
          disposal_areas: [
            {
              clientKey: nextKey('area'),
              area_id: null,
              area_name: 'Main Entrance',
              description: '',
              is_active: true,
              bins: defCat ? [{ clientKey: nextKey('bin'), bin_id: null, category_id: defCat, capacity_liters: '60', is_active: true }] : []
            }
          ]
        }
      ]
    };
  }

  function adminStationToForm(st) {
    var floors = (st.floors || []).map(function(f, fi) {
      return {
        clientKey: f.floor_id || nextKey('fl-' + fi),
        floor_id: f.floor_id || null,
        floor_name: f.floor_name || ((fi + 1) + 'F'),
        floor_order: String(f.floor_order != null ? f.floor_order : (fi + 1)),
        is_active: f.is_active !== false,
        disposal_areas: (f.disposal_areas || []).map(function(a, ai) {
          return {
            clientKey: a.area_id || nextKey('ar-' + ai),
            area_id: a.area_id || null,
            area_name: a.area_name || 'Main Area',
            description: a.description || '',
            is_active: a.is_active !== false,
            bins: (a.bins || []).map(function(b, bi) {
              return {
                clientKey: b.bin_id || nextKey('bn-' + bi),
                bin_id: b.bin_id || null,
                category_id: b.category_id,
                capacity_liters: String(b.capacity_liters || 60),
                is_active: b.is_active !== false
              };
            })
          };
        })
      };
    });

    if (floors.length === 0) {
      floors = [{
        clientKey: nextKey('floor'),
        floor_id: null,
        floor_name: '1F',
        floor_order: '1',
        is_active: true,
        disposal_areas: [{
          clientKey: nextKey('area'),
          area_id: null,
          area_name: 'Main Area',
          description: '',
          is_active: true,
          bins: (st.bins || []).map(function(b, bi) {
            return {
              clientKey: b.bin_id || nextKey('bn-' + bi),
              bin_id: b.bin_id || null,
              category_id: b.category_id,
              capacity_liters: String(b.capacity_liters || 60),
              is_active: b.is_active !== false
            };
          })
        }]
      }];
    }

    return {
      station_code: st.station_code,
      station_name: st.station_name,
      location_name: st.location_name || '',
      campus_zone: st.campus_zone === 'OFF_CAMPUS' ? 'OFF_CAMPUS' : 'ON_CAMPUS',
      latitude: st.latitude != null ? String(st.latitude) : '',
      longitude: st.longitude != null ? String(st.longitude) : '',
      description: st.description || '',
      image_url: st.image_url || null,
      is_active: Boolean(st.is_active),
      floors: floors
    };
  }

  function syncStationFormDraft() {
    var f = state.stationForm;
    if (!f) return;
    var codeEl = document.getElementById('st-f-code');
    var nameEl = document.getElementById('st-f-name');
    var locEl = document.getElementById('st-f-loc');
    var zoneEl = document.getElementById('st-f-zone');
    var latEl = document.getElementById('st-f-lat');
    var lngEl = document.getElementById('st-f-lng');
    var descEl = document.getElementById('st-f-desc');
    var actEl = document.getElementById('st-f-active');
    if (codeEl && state.stationModalMode === 'create') f.station_code = codeEl.value;
    if (nameEl) f.station_name = nameEl.value;
    if (locEl) f.location_name = locEl.value;
    if (zoneEl) f.campus_zone = zoneEl.value;
    if (latEl) f.latitude = latEl.value;
    if (lngEl) f.longitude = lngEl.value;
    if (descEl) f.description = descEl.value;
    if (actEl) f.is_active = actEl.checked;
  }

  var stationModalMap = null;
  var stationModalMarker = null;

  function destroyStationModalMap() {
    if (stationModalMap) {
      try { stationModalMap.remove(); } catch (e) {}
      stationModalMap = null;
      stationModalMarker = null;
    }
  }

  function createModalPinIcon() {
    if (typeof L === 'undefined') return null;
    var svg = '<div style="width:34px;height:42px;display:flex;align-items:center;justify-content:center;filter:drop-shadow(0 4px 10px rgba(15,40,28,0.3));">' +
      '<svg width="34" height="42" viewBox="0 0 36 44" fill="none" xmlns="http://www.w3.org/2000/svg">' +
      '<path d="M18 2C9.71573 2 3 8.71573 3 17C3 27.625 18 41.5 18 41.5C18 41.5 33 27.625 33 17C33 8.71573 26.2843 2 18 2Z" fill="#14532D" stroke="#FFFFFF" stroke-width="2.5"/>' +
      '<circle cx="18" cy="16.5" r="5.5" fill="#FFFFFF"/>' +
      '<circle cx="18" cy="16.5" r="2.4" fill="#14532D"/>' +
      '</svg></div>';
    return L.divIcon({
      html: svg,
      className: '',
      iconSize: [34, 42],
      iconAnchor: [17, 42]
    });
  }

  function renderStationModal() {
    destroyStationModalMap();
    var modal = document.getElementById('station-crud-modal');
    if (!modal) return;
    if (!state.stationModalMode || !state.stationForm) {
      modal.classList.add('hidden');
      modal.innerHTML = '';
      return;
    }

    var f = state.stationForm;
    var areaOpts = [];
    (f.floors || []).forEach(function(fl) {
      (fl.disposal_areas || []).forEach(function(ar) {
        areaOpts.push({
          key: ar.clientKey,
          label: (fl.floor_name || 'Floor') + ' → ' + (ar.area_name || 'Area')
        });
      });
    });

    var floorsHtml = (f.floors || []).map(function(fl, fi) {
      var collapsed = Boolean(state.collapsedFloors[fl.clientKey]);
      var areasHtml = (fl.disposal_areas || []).map(function(ar, ai) {
        var binsHtml = (ar.bins || []).map(function(bn, bi) {
          var moveSel = areaOpts.length > 1
            ? wrapSelect(
                '<select data-move-bin="' + fi + '|' + ai + '|' + bi + '" title="Move bin to another area" class="ss-select appearance-none h-8 max-w-[180px] pl-2.5 pr-8 rounded-lg border border-[#D1D5DB] bg-white text-[11px] truncate cursor-pointer">' +
                  areaOpts.map(function(o) { return '<option value="' + esc(o.key) + '"' + (o.key === ar.clientKey ? ' selected' : '') + '>' + esc(o.label) + '</option>'; }).join('') +
                '</select>',
                'inline-block',
                true
              )
            : '';
          return '<div class="flex flex-wrap items-center gap-2 p-2 rounded-lg border border-[#E5EAE4] bg-white">' +
            wrapSelect(
              '<select data-bin-cat="' + fi + '|' + ai + '|' + bi + '" class="ss-select appearance-none h-8 pl-2.5 pr-8 rounded-lg border border-[#D1D5DB] bg-white text-xs cursor-pointer">' +
                state.wasteCategories.map(function(c) {
                  return '<option value="' + esc(c.category_id) + '"' + (c.category_id === bn.category_id ? ' selected' : '') + '>' + esc(c.category_name) + '</option>';
                }).join('') +
              '</select>',
              'inline-block',
              true
            ) +
            '<input type="number" min="1" data-bin-cap="' + fi + '|' + ai + '|' + bi + '" value="' + esc(bn.capacity_liters || '60') + '" class="w-20 h-8 px-2 rounded-lg border border-[#D1D5DB] text-xs" />' +
            '<span class="text-[11px] text-[#617067]">L</span>' +
            '<label class="inline-flex items-center gap-1 text-[11px] font-medium"><input type="checkbox" data-bin-act="' + fi + '|' + ai + '|' + bi + '"' + (bn.is_active ? ' checked' : '') + ' class="h-3.5 w-3.5 accent-[#14532D]" /> Active</label>' +
            '<div class="ml-auto flex items-center gap-1.5">' + moveSel +
              (!bn.bin_id ? '<button type="button" data-del-bin="' + fi + '|' + ai + '|' + bi + '" class="text-[11px] font-semibold text-[#C84F49] px-1.5 py-0.5 rounded hover:bg-[#FFF0EE]">Remove</button>' : '') +
            '</div>' +
          '</div>';
        }).join('');

        return '<div class="rounded-xl border border-[#DCE5DC] bg-[#FAFBF9] p-3 space-y-2.5">' +
          '<div class="flex flex-wrap items-center gap-2">' +
            '<input type="text" data-area-name="' + fi + '|' + ai + '" value="' + esc(ar.area_name) + '" placeholder="Disposal Area Name *" class="w-full sm:flex-1 min-w-0 h-8 px-2.5 rounded-lg border border-[#D1D5DB] bg-white text-xs font-semibold" />' +
            '<input type="text" data-area-desc="' + fi + '|' + ai + '" value="' + esc(ar.description || '') + '" placeholder="Area description (optional)" class="w-full sm:flex-1 min-w-0 h-8 px-2.5 rounded-lg border border-[#D1D5DB] bg-white text-xs" />' +
            '<label class="inline-flex items-center gap-1 text-[11px] font-medium"><input type="checkbox" data-area-act="' + fi + '|' + ai + '"' + (ar.is_active ? ' checked' : '') + ' class="h-3.5 w-3.5 accent-[#14532D]" /> Active</label>' +
            (!ar.area_id ? '<button type="button" data-del-area="' + fi + '|' + ai + '" class="text-[11px] font-semibold text-[#C84F49]">Remove</button>' : '') +
          '</div>' +
          '<div class="space-y-1.5">' + (binsHtml || '<p class="text-[11px] text-[#617067] m-0">No bins in this area yet.</p>') + '</div>' +
          '<button type="button" data-add-bin="' + fi + '|' + ai + '" class="rounded-full bg-[#EEF5F0] hover:bg-[#DCECE1] text-[#14532D] px-3 py-1 text-[11px] font-semibold">+ Add Bin</button>' +
        '</div>';
      }).join('');

      return '<div class="rounded-xl border border-[#DCE5DC] bg-white overflow-hidden">' +
        '<div class="px-3.5 py-2.5 bg-[#F4F7F4] border-b border-[#E5EAE4] flex flex-wrap items-center gap-2">' +
          '<button type="button" data-toggle-floor="' + esc(fl.clientKey) + '" class="text-xs font-bold text-[#14532D] px-1">' + (collapsed ? '▸' : '▾') + '</button>' +
          '<input type="text" data-floor-name="' + fi + '" value="' + esc(fl.floor_name) + '" placeholder="Floor (e.g. 1F)" class="w-28 h-8 px-2.5 rounded-lg border border-[#D1D5DB] bg-white text-xs font-bold" />' +
          '<input type="number" data-floor-order="' + fi + '" value="' + esc(fl.floor_order) + '" title="Floor sort order" class="w-16 h-8 px-2 rounded-lg border border-[#D1D5DB] bg-white text-xs" />' +
          '<label class="inline-flex items-center gap-1 text-[11px] font-medium"><input type="checkbox" data-floor-act="' + fi + '"' + (fl.is_active ? ' checked' : '') + ' class="h-3.5 w-3.5 accent-[#14532D]" /> Active</label>' +
          '<button type="button" data-add-area="' + fi + '" class="ml-auto rounded-full bg-white border border-[#DCE5DC] text-[#14532D] px-2.5 py-1 text-[11px] font-semibold">+ Add Area</button>' +
          (!fl.floor_id ? '<button type="button" data-del-floor="' + fi + '" class="text-[11px] font-semibold text-[#C84F49]">Remove Floor</button>' : '') +
        '</div>' +
        (collapsed ? '' : '<div class="p-3 space-y-2.5">' + (areasHtml || '<p class="text-[11px] text-[#617067] m-0">Add at least one disposal area on this floor.</p>') + '</div>') +
      '</div>';
    }).join('');

    modal.innerHTML =
      '<div id="st-modal-backdrop" class="fixed inset-0 z-[1100] flex items-center justify-center bg-black/50 backdrop-blur-xs p-3 sm:p-5">' +
        '<form id="st-modal-form" class="w-full max-w-3xl max-h-[92vh] flex flex-col rounded-2xl bg-white border border-[#DCE5DC] shadow-2xl overflow-hidden">' +
          '<div class="shrink-0 px-5 sm:px-6 py-4 bg-[#F7F8F4] border-b border-[#E5E7EB] flex items-center justify-between">' +
            '<h3 class="font-jakarta text-base font-bold text-[#14231B]">' + (state.stationModalMode === 'create' ? 'Create Campus Station' : 'Edit Station: ' + esc(state.editingCode)) + '</h3>' +
            '<button type="button" id="st-modal-close" class="text-sm text-[#617067] hover:text-[#14231B] px-1">✕</button>' +
          '</div>' +
          '<div class="flex-1 min-h-0 overflow-y-auto p-5 sm:p-6 space-y-4 text-xs">' +
            (state.stationModalError ? '<div class="p-3 rounded-xl bg-[#FFF0EE] border border-[#FADAD7] text-[#B93832] font-medium">' + esc(state.stationModalError) + '</div>' : '') +
            '<div class="grid grid-cols-1 sm:grid-cols-2 gap-3">' +
              '<div><label class="block font-semibold mb-1">Station Code *</label><input id="st-f-code" required ' + (state.stationModalMode === 'edit' ? 'disabled' : '') + ' value="' + esc(f.station_code) + '" placeholder="e.g. ST-DELTA-1F" class="w-full h-9 px-3 rounded-xl border border-[#D1D5DB] disabled:bg-[#F3F4F6]" /></div>' +
              '<div><label class="block font-semibold mb-1">Station Name *</label><input id="st-f-name" required value="' + esc(f.station_name) + '" placeholder="Delta Building 1F" class="w-full h-9 px-3 rounded-xl border border-[#D1D5DB]" /></div>' +
              '<div><label class="block font-semibold mb-1">Location Name *</label><input id="st-f-loc" required value="' + esc(f.location_name) + '" placeholder="Main Lobby" class="w-full h-9 px-3 rounded-xl border border-[#D1D5DB]" /></div>' +
              '<div class="min-w-0"><label class="block font-semibold mb-1">Campus Area Zone *</label>' +
                wrapSelect(
                  '<select id="st-f-zone" class="ss-select appearance-none w-full h-9 pl-3.5 pr-9 rounded-xl border border-[#D1D5DB] bg-white focus:outline-none focus:ring-2 focus:ring-[#14532D]/15 focus:border-[#14532D] truncate cursor-pointer"><option value="ON_CAMPUS"' + (f.campus_zone !== 'OFF_CAMPUS' ? ' selected' : '') + '>On-Campus (Default Janitor Coverage)</option><option value="OFF_CAMPUS"' + (f.campus_zone === 'OFF_CAMPUS' ? ' selected' : '') + '>Off-Campus (Requires Explicit Assignment)</option></select>',
                  'w-full',
                  false
                ) +
              '</div>' +
            '</div>' +
            '<div class="rounded-xl border border-[#DCE5DC] bg-[#F8FAF8] p-3.5 space-y-3">' +
              '<div class="flex flex-col sm:flex-row sm:items-center justify-between gap-2.5">' +
                '<div class="min-w-0">' +
                  '<div class="font-bold text-[#14231B] flex items-center gap-1.5">' + (ICONS.map_pin || '') + '<span>GPS Coordinates &amp; Campus Pin</span></div>' +
                  '<div class="text-[11px] text-[#617067]">Use your device GPS on-site, click the map, or drag the pin to fine-tune.</div>' +
                '</div>' +
                '<div class="flex flex-wrap items-center gap-2 shrink-0">' +
                  '<button type="button" id="st-f-gps-btn" ' + (state.stationGpsBusy ? 'disabled' : '') + ' class="inline-flex items-center justify-center gap-1.5 min-h-[38px] px-3.5 rounded-full bg-[#14532D] hover:bg-[#0F3F22] text-white text-xs font-semibold shadow-sm transition-colors disabled:opacity-60 whitespace-nowrap">' +
                    (ICONS.locate || '') + '<span id="st-f-gps-btn-label">' + (state.stationGpsBusy ? 'Locating...' : 'Use Current GPS') + '</span>' +
                  '</button>' +
                  '<button type="button" id="st-f-gps-clear" class="inline-flex items-center justify-center min-h-[38px] px-3 rounded-full border border-[#DCE5DC] bg-white hover:bg-[#F3F7F4] text-[11px] font-semibold text-[#55655C] whitespace-nowrap ' + ((f.latitude || f.longitude) ? '' : 'hidden') + '">Clear Pin</button>' +
                '</div>' +
              '</div>' +
              '<div class="grid grid-cols-1 sm:grid-cols-2 gap-3">' +
                '<div><label class="block font-semibold text-[#14231B] mb-1">Latitude</label><input id="st-f-lat" type="text" inputmode="decimal" value="' + esc(f.latitude) + '" placeholder="24.796100" class="w-full h-9 px-3 rounded-xl border border-[#D1D5DB] bg-white font-mono text-xs focus:outline-none focus:border-[#14532D]" /></div>' +
                '<div><label class="block font-semibold text-[#14231B] mb-1">Longitude</label><input id="st-f-lng" type="text" inputmode="decimal" value="' + esc(f.longitude) + '" placeholder="120.996700" class="w-full h-9 px-3 rounded-xl border border-[#D1D5DB] bg-white font-mono text-xs focus:outline-none focus:border-[#14532D]" /></div>' +
              '</div>' +
              '<div id="st-f-gps-feedback" class="' + (state.stationGpsError ? 'p-2.5 rounded-xl bg-[#FFF0EE] border border-[#FADAD7] text-[11px] font-medium text-[#B93832]' : (state.stationGpsStatus ? 'p-2.5 rounded-xl bg-[#E9F4EC] border border-[#CBE4D3] text-[11px] font-medium text-[#14532D]' : 'hidden')) + '">' + esc(state.stationGpsError || state.stationGpsStatus || '') + '</div>' +
              '<div class="space-y-1.5">' +
                '<div id="st-f-map-picker" class="w-full h-[210px] sm:h-[230px] rounded-xl border border-[#DCE5DC] overflow-hidden bg-[#E9F0EA] relative z-0 isolate"></div>' +
                '<div class="flex flex-wrap items-center justify-between gap-2 text-[10px] text-[#617067]">' +
                  '<span>Click anywhere on the map to drop a pin, or drag the marker to adjust.</span>' +
                  '<span id="st-f-map-hint" class="font-mono">' + ((f.latitude && f.longitude) ? (esc(f.latitude) + ', ' + esc(f.longitude)) : 'Default view: NTHU Campus') + '</span>' +
                '</div>' +
              '</div>' +
            '</div>' +
            '<div><label class="block font-semibold mb-1">Description</label><input id="st-f-desc" value="' + esc(f.description) + '" placeholder="Optional landmark notes" class="w-full h-9 px-3 rounded-xl border border-[#D1D5DB]" /></div>' +
            '<div class="rounded-xl border border-[#DCE5DC] bg-[#F8FAF8] p-3.5 flex flex-wrap items-center gap-3">' +
              (f.image_url
                ? '<img src="' + esc(f.image_url) + '" alt="Preview" class="h-14 w-20 rounded-lg object-cover border border-[#DCE5DC]" />'
                : '<div class="h-14 w-20 rounded-lg border border-dashed border-[#C7D6CA] bg-white grid place-items-center text-[10px] text-[#7D8C83]">No photo</div>') +
              '<div class="flex-1 min-w-[160px]"><div class="font-bold text-[#14231B]">Station Photo</div><div class="text-[11px] text-[#617067]">JPEG, PNG, or WebP up to 5 MB (Supabase station-photos bucket)</div>' +
                (state.stationPhotoError ? '<div class="text-[11px] text-[#C84F49] mt-0.5">' + esc(state.stationPhotoError) + '</div>' : '') +
              '</div>' +
              '<div class="flex items-center gap-2">' +
                '<label class="inline-flex items-center gap-1.5 rounded-full border border-[#DCE5DC] bg-white px-3 py-1.5 font-semibold text-[#14532D] cursor-pointer hover:bg-[#F3F8F4]">' + (state.stationUploadingPhoto ? 'Uploading…' : 'Upload Photo') + '<input id="st-f-photo" type="file" accept="image/jpeg,image/png,image/webp" class="hidden" /></label>' +
                (f.image_url ? '<button type="button" id="st-f-remove-photo" class="rounded-full border border-[#FADAD7] bg-[#FFF0EE] px-3 py-1.5 font-semibold text-[#C84F49]">Remove</button>' : '') +
              '</div>' +
            '</div>' +
            '<label class="inline-flex items-center gap-2 font-semibold"><input id="st-f-active" type="checkbox"' + (f.is_active ? ' checked' : '') + ' class="h-4 w-4 accent-[#14532D]" /> Station is Active</label>' +
            '<div class="space-y-3 pt-3 border-t border-[#EFF3EE]">' +
              '<div class="flex items-center justify-between gap-2"><span class="font-bold text-sm text-[#14231B] font-jakarta">Floors → Disposal Areas → Bins</span><button type="button" id="st-add-floor" class="rounded-full bg-[#14532D] text-white px-3 py-1.5 text-[11px] font-semibold">+ Add Floor</button></div>' +
              '<div class="space-y-3">' + (floorsHtml || '<p class="text-[#617067]">Add at least one floor, disposal area, and bin.</p>') + '</div>' +
            '</div>' +
          '</div>' +
          '<div class="shrink-0 px-5 sm:px-6 py-4 bg-white border-t border-[#E5E7EB] flex flex-wrap items-center justify-between gap-2">' +
            (state.stationModalMode === 'edit'
              ? '<button type="button" id="st-modal-delete" class="inline-flex items-center gap-1.5 h-10 px-3.5 rounded-full border border-[#FADAD7] bg-[#FFF8F7] hover:bg-[#FFF0EE] text-xs font-semibold text-[#C84F49] whitespace-nowrap">' + (ICONS.trash || '') + '<span>Delete Station</span></button>'
              : '<span></span>') +
            '<div class="flex items-center gap-2 ml-auto">' +
              '<button type="button" id="st-modal-cancel" class="h-10 px-4 rounded-full border border-[#DCE5DC] text-xs font-semibold">Cancel</button>' +
              '<button type="submit" id="st-modal-submit" class="h-10 px-5 rounded-full bg-[#14532D] hover:bg-[#0F3F22] text-white text-xs font-semibold">' + (state.stationModalMode === 'create' ? 'Create Station' : 'Save Changes') + '</button>' +
            '</div>' +
          '</div>' +
        '</form>' +
      '</div>';
    modal.classList.remove('hidden');

    var closeFn = function() {
      destroyStationModalMap();
      state.stationModalMode = null;
      state.stationForm = null;
      state.stationModalError = null;
      state.stationPhotoError = null;
      state.stationGpsBusy = false;
      state.stationGpsError = null;
      state.stationGpsStatus = null;
      renderStationModal();
    };
    document.getElementById('st-modal-close').onclick = closeFn;
    document.getElementById('st-modal-cancel').onclick = closeFn;
    var delFromEditBtn = document.getElementById('st-modal-delete');
    if (delFromEditBtn) {
      delFromEditBtn.onclick = function() {
        var targetCode = state.editingCode;
        var stObj = (state.adminStations || []).find(function(x) { return x.station_code === targetCode; });
        closeFn();
        if (stObj) openDeleteStationModal(stObj);
      };
    }
    document.getElementById('st-modal-backdrop').onclick = function(e) {
      if (e.target && e.target.id === 'st-modal-backdrop') closeFn();
    };

    // GPS Coordinates ("Use Current GPS") + 2-way interactive Leaflet mini-map pin picker
    var latInput = document.getElementById('st-f-lat');
    var lngInput = document.getElementById('st-f-lng');
    var gpsBtn = document.getElementById('st-f-gps-btn');
    var gpsBtnLabel = document.getElementById('st-f-gps-btn-label');
    var gpsClearBtn = document.getElementById('st-f-gps-clear');
    var gpsFeedback = document.getElementById('st-f-gps-feedback');
    var mapHintEl = document.getElementById('st-f-map-hint');
    var mapEl = document.getElementById('st-f-map-picker');

    function setGpsFeedback(errMsg, okMsg) {
      state.stationGpsError = errMsg || null;
      state.stationGpsStatus = okMsg || null;
      if (!gpsFeedback) return;
      if (errMsg) {
        gpsFeedback.className = 'p-2.5 rounded-xl bg-[#FFF0EE] border border-[#FADAD7] text-[11px] font-medium text-[#B93832]';
        gpsFeedback.textContent = errMsg;
      } else if (okMsg) {
        gpsFeedback.className = 'p-2.5 rounded-xl bg-[#E9F4EC] border border-[#CBE4D3] text-[11px] font-medium text-[#14532D]';
        gpsFeedback.textContent = okMsg;
      } else {
        gpsFeedback.className = 'hidden';
        gpsFeedback.textContent = '';
      }
    }

    function parseValidLatLng(latStr, lngStr) {
      var la = parseFloat(String(latStr || '').trim());
      var ln = parseFloat(String(lngStr || '').trim());
      if (!isFinite(la) || !isFinite(ln)) return null;
      if (la < -90 || la > 90 || ln < -180 || ln > 180) return null;
      if (la === 0 && ln === 0) return null;
      return [la, ln];
    }

    function placeOrMoveModalMarker(latNum, lngNum, shouldCenter) {
      if (!stationModalMap || typeof L === 'undefined') return;
      var pos = [latNum, lngNum];
      if (!stationModalMarker) {
        stationModalMarker = L.marker(pos, {
          draggable: true,
          icon: createModalPinIcon()
        }).addTo(stationModalMap);
        stationModalMarker.on('dragend', function() {
          var ll = stationModalMarker.getLatLng();
          applyModalCoords(ll.lat, ll.lng, false, 'Pin adjusted on map.');
        });
      } else {
        stationModalMarker.setLatLng(pos);
      }
      if (shouldCenter) {
        stationModalMap.setView(pos, Math.max(stationModalMap.getZoom(), 17), { animate: true });
      }
    }

    function applyModalCoords(latNum, lngNum, shouldCenter, statusMsg) {
      var latStr = Number(latNum).toFixed(6);
      var lngStr = Number(lngNum).toFixed(6);
      if (state.stationForm) {
        state.stationForm.latitude = latStr;
        state.stationForm.longitude = lngStr;
      }
      if (latInput) latInput.value = latStr;
      if (lngInput) lngInput.value = lngStr;
      if (mapHintEl) mapHintEl.textContent = latStr + ', ' + lngStr;
      if (gpsClearBtn) gpsClearBtn.classList.remove('hidden');
      placeOrMoveModalMarker(parseFloat(latStr), parseFloat(lngStr), shouldCenter);
      if (statusMsg) setGpsFeedback(null, statusMsg);
    }

    if (mapEl && typeof L !== 'undefined') {
      var initCoords = parseValidLatLng(f.latitude, f.longitude);
      var centerLatLng = initCoords || [24.7946, 120.9956];
      var initZoom = initCoords ? 17 : 16;
      stationModalMap = L.map(mapEl, { zoomControl: true, scrollWheelZoom: true }).setView(centerLatLng, initZoom);
      L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
        maxZoom: 19,
        attribution: '&copy; OpenStreetMap'
      }).addTo(stationModalMap);
      if (initCoords) {
        placeOrMoveModalMarker(initCoords[0], initCoords[1], false);
      }
      stationModalMap.on('click', function(e) {
        if (!e || !e.latlng) return;
        applyModalCoords(e.latlng.lat, e.latlng.lng, false, 'Pin dropped on map.');
      });
      setTimeout(function() {
        if (stationModalMap) stationModalMap.invalidateSize();
      }, 120);
    } else if (mapEl) {
      mapEl.innerHTML = '<div class="w-full h-full grid place-items-center text-[11px] text-[#617067] px-4 text-center">Map preview unavailable offline. Use Current GPS or enter coordinates manually.</div>';
    }

    function onManualCoordInput() {
      var laStr = latInput ? latInput.value : '';
      var lnStr = lngInput ? lngInput.value : '';
      if (state.stationForm) {
        state.stationForm.latitude = laStr;
        state.stationForm.longitude = lnStr;
      }
      var parsed = parseValidLatLng(laStr, lnStr);
      if (parsed) {
        placeOrMoveModalMarker(parsed[0], parsed[1], true);
        if (mapHintEl) mapHintEl.textContent = parsed[0].toFixed(6) + ', ' + parsed[1].toFixed(6);
        if (gpsClearBtn) gpsClearBtn.classList.remove('hidden');
        setGpsFeedback(null, null);
      } else if (!laStr.trim() && !lnStr.trim()) {
        if (stationModalMarker && stationModalMap) {
          stationModalMap.removeLayer(stationModalMarker);
          stationModalMarker = null;
        }
        if (mapHintEl) mapHintEl.textContent = 'Default view: NTHU Campus';
        if (gpsClearBtn) gpsClearBtn.classList.add('hidden');
      }
    }
    if (latInput) latInput.oninput = onManualCoordInput;
    if (lngInput) lngInput.oninput = onManualCoordInput;

    if (gpsClearBtn) {
      gpsClearBtn.onclick = function() {
        if (state.stationForm) {
          state.stationForm.latitude = '';
          state.stationForm.longitude = '';
        }
        if (latInput) latInput.value = '';
        if (lngInput) lngInput.value = '';
        if (stationModalMarker && stationModalMap) {
          stationModalMap.removeLayer(stationModalMarker);
          stationModalMarker = null;
        }
        if (mapHintEl) mapHintEl.textContent = 'Default view: NTHU Campus';
        gpsClearBtn.classList.add('hidden');
        setGpsFeedback(null, null);
      };
    }

    if (gpsBtn) {
      gpsBtn.onclick = function() {
        if (state.stationGpsBusy) return;
        if (!navigator.geolocation) {
          setGpsFeedback('Geolocation is not supported by this browser. Click the map or enter Latitude/Longitude manually.', null);
          return;
        }
        state.stationGpsBusy = true;
        gpsBtn.disabled = true;
        if (gpsBtnLabel) gpsBtnLabel.textContent = 'Locating...';
        setGpsFeedback(null, null);
        navigator.geolocation.getCurrentPosition(
          function(pos) {
            state.stationGpsBusy = false;
            gpsBtn.disabled = false;
            if (gpsBtnLabel) gpsBtnLabel.textContent = 'Use Current GPS';
            var acc = pos.coords && isFinite(pos.coords.accuracy) ? (' (±' + Math.round(pos.coords.accuracy) + 'm)') : '';
            applyModalCoords(pos.coords.latitude, pos.coords.longitude, true, 'Pinned from device GPS' + acc + '. Drag the pin to fine-tune if needed.');
          },
          function(err) {
            state.stationGpsBusy = false;
            gpsBtn.disabled = false;
            if (gpsBtnLabel) gpsBtnLabel.textContent = 'Use Current GPS';
            var msg = 'Could not capture device GPS. Click the map or enter coordinates manually.';
            if (err && err.code === 1) {
              msg = 'Location permission denied. Enable location access in your browser, drop a pin on the map, or enter coordinates manually.';
            } else if (err && err.code === 2) {
              msg = 'GPS position is currently unavailable on this device. Drop a pin on the map or enter coordinates manually.';
            } else if (err && err.code === 3) {
              msg = 'GPS request timed out after 10 seconds. Try again outdoors, drop a pin on the map, or enter coordinates manually.';
            }
            setGpsFeedback(msg, null);
          },
          { enableHighAccuracy: true, timeout: 10000, maximumAge: 0 }
        );
      };
    }

    var rmPhoto = document.getElementById('st-f-remove-photo');
    if (rmPhoto) rmPhoto.onclick = function() {
      syncStationFormDraft();
      state.stationForm.image_url = null;
      renderStationModal();
    };

    var photoInp = document.getElementById('st-f-photo');
    if (photoInp) {
      photoInp.onchange = async function() {
        syncStationFormDraft();
        var file = photoInp.files && photoInp.files[0];
        if (!file) return;
        state.stationPhotoError = null;
        state.stationUploadingPhoto = true;
        renderStationModal();
        try {
          var codeVal = (state.stationForm.station_code || state.editingCode || 'station').trim();
          var res = await apiFetch('/api/admin/stations/photo?station_code=' + encodeURIComponent(codeVal), {
            method: 'POST',
            headers: { 'Content-Type': file.type || 'image/jpeg' },
            body: file
          });
          var body = await res.json().catch(function() { return {}; });
          if (!res.ok) throw new Error(body.detail || 'Photo upload failed');
          state.stationForm.image_url = body.public_url;
          showToast('Uploaded station photo cleanly.');
        } catch (err) {
          state.stationPhotoError = err.message || 'Photo upload failed.';
        } finally {
          state.stationUploadingPhoto = false;
          renderStationModal();
        }
      };
    }

    document.getElementById('st-add-floor').onclick = function() {
      syncStationFormDraft();
      var n = (state.stationForm.floors || []).length + 1;
      state.stationForm.floors.push({
        clientKey: nextKey('floor'),
        floor_id: null,
        floor_name: n + 'F',
        floor_order: String(n),
        is_active: true,
        disposal_areas: []
      });
      renderStationModal();
    };

    modal.querySelectorAll('[data-toggle-floor]').forEach(function(btn) {
      btn.onclick = function() {
        syncStationFormDraft();
        var k = btn.getAttribute('data-toggle-floor');
        state.collapsedFloors[k] = !state.collapsedFloors[k];
        renderStationModal();
      };
    });
    modal.querySelectorAll('[data-floor-name]').forEach(function(inp) {
      inp.oninput = function() { state.stationForm.floors[parseInt(inp.getAttribute('data-floor-name'), 10)].floor_name = inp.value; };
    });
    modal.querySelectorAll('[data-floor-order]').forEach(function(inp) {
      inp.oninput = function() { state.stationForm.floors[parseInt(inp.getAttribute('data-floor-order'), 10)].floor_order = inp.value; };
    });
    modal.querySelectorAll('[data-floor-act]').forEach(function(cb) {
      cb.onchange = function() { state.stationForm.floors[parseInt(cb.getAttribute('data-floor-act'), 10)].is_active = cb.checked; };
    });
    modal.querySelectorAll('[data-del-floor]').forEach(function(btn) {
      btn.onclick = function() {
        syncStationFormDraft();
        state.stationForm.floors.splice(parseInt(btn.getAttribute('data-del-floor'), 10), 1);
        renderStationModal();
      };
    });
    modal.querySelectorAll('[data-add-area]').forEach(function(btn) {
      btn.onclick = function() {
        syncStationFormDraft();
        var fi = parseInt(btn.getAttribute('data-add-area'), 10);
        state.stationForm.floors[fi].disposal_areas.push({
          clientKey: nextKey('area'),
          area_id: null,
          area_name: '',
          description: '',
          is_active: true,
          bins: []
        });
        renderStationModal();
      };
    });
    modal.querySelectorAll('[data-area-name]').forEach(function(inp) {
      inp.oninput = function() {
        var p = inp.getAttribute('data-area-name').split('|');
        state.stationForm.floors[+p[0]].disposal_areas[+p[1]].area_name = inp.value;
      };
    });
    modal.querySelectorAll('[data-area-desc]').forEach(function(inp) {
      inp.oninput = function() {
        var p = inp.getAttribute('data-area-desc').split('|');
        state.stationForm.floors[+p[0]].disposal_areas[+p[1]].description = inp.value;
      };
    });
    modal.querySelectorAll('[data-area-act]').forEach(function(cb) {
      cb.onchange = function() {
        var p = cb.getAttribute('data-area-act').split('|');
        state.stationForm.floors[+p[0]].disposal_areas[+p[1]].is_active = cb.checked;
      };
    });
    modal.querySelectorAll('[data-del-area]').forEach(function(btn) {
      btn.onclick = function() {
        syncStationFormDraft();
        var p = btn.getAttribute('data-del-area').split('|');
        state.stationForm.floors[+p[0]].disposal_areas.splice(+p[1], 1);
        renderStationModal();
      };
    });
    modal.querySelectorAll('[data-add-bin]').forEach(function(btn) {
      btn.onclick = function() {
        syncStationFormDraft();
        var p = btn.getAttribute('data-add-bin').split('|');
        var defCat = (state.wasteCategories[0] && state.wasteCategories[0].category_id) || '';
        state.stationForm.floors[+p[0]].disposal_areas[+p[1]].bins.push({
          clientKey: nextKey('bin'),
          bin_id: null,
          category_id: defCat,
          capacity_liters: '60',
          is_active: true
        });
        renderStationModal();
      };
    });
    modal.querySelectorAll('[data-bin-cat]').forEach(function(sel) {
      sel.onchange = function() {
        var p = sel.getAttribute('data-bin-cat').split('|');
        state.stationForm.floors[+p[0]].disposal_areas[+p[1]].bins[+p[2]].category_id = sel.value;
      };
    });
    modal.querySelectorAll('[data-bin-cap]').forEach(function(inp) {
      inp.oninput = function() {
        var p = inp.getAttribute('data-bin-cap').split('|');
        state.stationForm.floors[+p[0]].disposal_areas[+p[1]].bins[+p[2]].capacity_liters = inp.value;
      };
    });
    modal.querySelectorAll('[data-bin-act]').forEach(function(cb) {
      cb.onchange = function() {
        var p = cb.getAttribute('data-bin-act').split('|');
        state.stationForm.floors[+p[0]].disposal_areas[+p[1]].bins[+p[2]].is_active = cb.checked;
      };
    });
    modal.querySelectorAll('[data-del-bin]').forEach(function(btn) {
      btn.onclick = function() {
        syncStationFormDraft();
        var p = btn.getAttribute('data-del-bin').split('|');
        state.stationForm.floors[+p[0]].disposal_areas[+p[1]].bins.splice(+p[2], 1);
        renderStationModal();
      };
    });
    modal.querySelectorAll('[data-move-bin]').forEach(function(sel) {
      sel.onchange = function() {
        syncStationFormDraft();
        var p = sel.getAttribute('data-move-bin').split('|');
        var targetKey = sel.value;
        var moved = state.stationForm.floors[+p[0]].disposal_areas[+p[1]].bins.splice(+p[2], 1)[0];
        if (!moved) return;
        state.stationForm.floors.forEach(function(fl) {
          fl.disposal_areas.forEach(function(ar) {
            if (ar.clientKey === targetKey) ar.bins.push(moved);
          });
        });
        renderStationModal();
      };
    });

    document.getElementById('st-modal-form').onsubmit = async function(e) {
      e.preventDefault();
      syncStationFormDraft();
      var sf = state.stationForm;
      var lat = sf.latitude.trim() ? parseFloat(sf.latitude.trim()) : null;
      var lng = sf.longitude.trim() ? parseFloat(sf.longitude.trim()) : null;
      var floorsPayload = (sf.floors || []).map(function(fl, idx) {
        var fObj = {
          floor_name: (fl.floor_name || '').trim() || ((idx + 1) + 'F'),
          floor_order: parseInt(fl.floor_order, 10) || (idx + 1),
          is_active: Boolean(fl.is_active),
          disposal_areas: (fl.disposal_areas || []).map(function(ar) {
            var aObj = {
              area_name: (ar.area_name || '').trim() || 'Main Area',
              description: (ar.description || '').trim() || null,
              is_active: Boolean(ar.is_active),
              bins: (ar.bins || []).map(function(bn) {
                var bObj = {
                  category_id: bn.category_id,
                  capacity_liters: Number(bn.capacity_liters) || 60,
                  is_active: Boolean(bn.is_active)
                };
                if (bn.bin_id) bObj.bin_id = bn.bin_id;
                return bObj;
              })
            };
            if (ar.area_id) aObj.area_id = ar.area_id;
            return aObj;
          })
        };
        if (fl.floor_id) fObj.floor_id = fl.floor_id;
        return fObj;
      });

      var payload = {
        station_name: sf.station_name.trim(),
        location_name: sf.location_name.trim(),
        campus_zone: sf.campus_zone,
        description: sf.description.trim() || null,
        image_url: sf.image_url || null,
        latitude: isFinite(lat) ? lat : null,
        longitude: isFinite(lng) ? lng : null,
        is_active: Boolean(sf.is_active),
        floors: floorsPayload
      };
      if (state.stationModalMode === 'create') payload.station_code = sf.station_code.trim();

      var subBtn = document.getElementById('st-modal-submit');
      if (subBtn) { subBtn.disabled = true; subBtn.textContent = 'Saving…'; }
      try {
        var url = state.stationModalMode === 'create'
          ? '/api/admin/stations'
          : '/api/admin/stations/' + encodeURIComponent(state.editingCode);
        var res = await apiFetch(url, {
          method: state.stationModalMode === 'create' ? 'POST' : 'PATCH',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(payload)
        });
        var body = await res.json().catch(function() { return {}; });
        if (!res.ok) throw new Error(body.detail || ('Failed to save station (' + res.status + ')'));
        showToast(state.stationModalMode === 'create' ? 'Created station ' + payload.station_code : 'Updated station ' + state.editingCode);
        closeFn();
        await Promise.all([loadAdminStations(), fetchCoreData()]);
      } catch (err) {
        state.stationModalError = err.message || 'Could not save station.';
        renderStationModal();
      }
    };
  }

  function renderProvisionModal() {
    var modal = document.getElementById('station-provision-modal');
    if (!modal) return;
    var st = state.provisionModalStation;
    if (!st) {
      modal.classList.add('hidden');
      modal.innerHTML = '';
      return;
    }
    var stationUrl = window.location.origin + '/stations/' + encodeURIComponent(st.station_id);
    modal.innerHTML =
      '<div id="prov-backdrop" class="fixed inset-0 z-[1100] flex items-center justify-center bg-black/50 backdrop-blur-xs p-4">' +
        '<form id="prov-form" class="w-full max-w-md rounded-2xl bg-white border border-[#DCE5DC] shadow-2xl overflow-hidden">' +
          '<div class="px-5 py-4 bg-[#F7F8F4] border-b border-[#E5E7EB] flex items-center justify-between">' +
            '<h3 class="font-jakarta text-sm font-bold text-[#14231B] inline-flex items-center gap-2"><span class="text-[#14532D]">' + (ICONS.qr_code || '') + '</span><span>Station GPS Provisioning</span></h3>' +
            '<button type="button" id="prov-close" class="text-xs text-[#65736A]">✕</button>' +
          '</div>' +
          '<div class="p-5 space-y-3.5 text-xs">' +
            '<div class="p-3 rounded-xl bg-[#F8FAF8] border border-[#E5EAE4] space-y-1">' +
              '<div class="flex justify-between"><span class="text-[#65736A]">Station Code:</span><span class="font-mono font-bold text-[#14231B]">' + esc(st.station_id) + '</span></div>' +
              '<div class="text-[11px] text-[#617067] break-all">QR Public Link: <a href="' + esc(stationUrl) + '" target="_blank" rel="noopener noreferrer" class="text-[#14532D] underline">' + esc(stationUrl) + '</a></div>' +
            '</div>' +
            (state.provisionError ? '<div class="p-3 rounded-xl bg-[#FFF0EE] border border-[#FADAD7] text-[#C84F49]">' + esc(state.provisionError) + '</div>' : '') +
            '<div><label class="block font-semibold mb-1">Station Name</label><input id="prov-name" required value="' + esc(state.provisionName) + '" class="w-full h-9 px-3 rounded-xl border border-[#DCE5DC]" /></div>' +
            '<div class="grid grid-cols-1 sm:grid-cols-2 gap-3">' +
              '<div><label class="block font-semibold mb-1">Latitude</label><input id="prov-lat" required value="' + esc(state.provisionLat) + '" placeholder="24.7956" class="w-full h-9 px-3 rounded-xl border border-[#DCE5DC] font-mono" /></div>' +
              '<div><label class="block font-semibold mb-1">Longitude</label><input id="prov-lng" required value="' + esc(state.provisionLng) + '" placeholder="120.9923" class="w-full h-9 px-3 rounded-xl border border-[#DCE5DC] font-mono" /></div>' +
            '</div>' +
            '<button type="button" id="prov-gps-btn" class="inline-flex items-center gap-1.5 text-xs font-semibold text-[#14532D] hover:underline">' + (ICONS.map_pin || '') + '<span>Capture Current Browser GPS</span></button>' +
          '</div>' +
          '<div class="px-5 py-4 bg-white border-t border-[#E5EAE4] flex justify-end gap-2">' +
            '<button type="button" id="prov-cancel" class="h-9 px-4 rounded-full border border-[#DCE5DC] text-xs font-semibold">Cancel</button>' +
            '<button type="submit" id="prov-save" ' + (state.provisionBusy ? 'disabled' : '') + ' class="h-9 px-4 rounded-full bg-[#14532D] hover:bg-[#0F3F22] text-white text-xs font-semibold">' + (state.provisionBusy ? 'Saving…' : 'Save GPS Coordinates') + '</button>' +
          '</div>' +
        '</form>' +
      '</div>';
    modal.classList.remove('hidden');

    var closeProv = function() { state.provisionModalStation = null; state.provisionError = null; renderProvisionModal(); };
    document.getElementById('prov-close').onclick = closeProv;
    document.getElementById('prov-cancel').onclick = closeProv;
    document.getElementById('prov-backdrop').onclick = function(e) { if (e.target && e.target.id === 'prov-backdrop') closeProv(); };

    var gpsBtn = document.getElementById('prov-gps-btn');
    if (gpsBtn) gpsBtn.onclick = function() {
      if (!navigator.geolocation) { state.provisionError = 'Geolocation not supported.'; renderProvisionModal(); return; }
      navigator.geolocation.getCurrentPosition(
        function(pos) {
          state.provisionLat = pos.coords.latitude.toFixed(6);
          state.provisionLng = pos.coords.longitude.toFixed(6);
          state.provisionError = null;
          renderProvisionModal();
        },
        function() { state.provisionError = 'Could not capture device GPS.'; renderProvisionModal(); }
      );
    };

    document.getElementById('prov-form').onsubmit = async function(e) {
      e.preventDefault();
      var nameVal = document.getElementById('prov-name').value.trim();
      var latVal = parseFloat(document.getElementById('prov-lat').value.trim());
      var lngVal = parseFloat(document.getElementById('prov-lng').value.trim());
      if (!isFinite(latVal) || !isFinite(lngVal)) {
        state.provisionError = 'Valid numeric latitude and longitude are required.';
        renderProvisionModal();
        return;
      }
      state.provisionBusy = true;
      state.provisionError = null;
      renderProvisionModal();
      try {
        var res = await apiFetch('/api/bins/provision', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ station_id: st.station_id, name: nameVal, latitude: latVal, longitude: lngVal })
        });
        var body = await res.json().catch(function() { return {}; });
        if (!res.ok) throw new Error(body.detail || ('Failed to save GPS (HTTP ' + res.status + ')'));
        showToast('Updated GPS coordinates for ' + st.station_id + '.');
        state.provisionBusy = false;
        closeProv();
        await Promise.all([fetchCoreData(), loadAdminStations()]);
      } catch (err) {
        state.provisionBusy = false;
        state.provisionError = err.message || 'Failed to save coordinates.';
        renderProvisionModal();
      }
    };
  }

  function renderPriorityModal() {
    var modal = document.getElementById('priority-empty-modal');
    if (!modal) return;
    var item = state.priorityModalItem;
    if (!item) {
      modal.classList.add('hidden');
      modal.innerHTML = '';
      return;
    }
    modal.innerHTML =
      '<div id="pq-backdrop" class="fixed inset-0 z-[1100] flex items-center justify-center bg-black/50 backdrop-blur-xs p-4">' +
        '<div class="w-full max-w-md rounded-2xl bg-white border border-[#E5EAE4] shadow-2xl overflow-hidden">' +
          '<div class="px-5 py-4 border-b border-[#E5EAE4] flex items-center justify-between">' +
            '<h3 class="font-jakarta text-sm font-bold text-[#14231B] inline-flex items-center gap-2"><span class="text-[#C84F49]">' + (ICONS.trash || '') + '</span><span>Confirm Bin Emptying</span></h3>' +
            '<button type="button" id="pq-close" class="text-xs text-[#65736A]">✕</button>' +
          '</div>' +
          '<div class="p-5 space-y-4 text-xs">' +
            '<div class="p-3.5 rounded-xl bg-[#F8F9F6] border border-[#E5EAE4] space-y-1.5">' +
              '<div class="flex justify-between"><span class="text-[#65736A]">Target Station:</span><span class="font-bold text-[#14231B]">' + esc(item.station_name) + '</span></div>' +
              '<div class="flex justify-between"><span class="text-[#65736A]">Compartment:</span><span class="font-bold capitalize">' + esc(item.category) + '</span></div>' +
              '<div class="flex justify-between"><span class="text-[#65736A]">Fill Before Emptying:</span><span class="font-mono font-bold text-[#C84F49]">' + esc(item.fill) + '%</span></div>' +
            '</div>' +
            (state.priorityModalError ? '<div class="p-3 rounded-xl bg-[#FFF0EE] border border-[#FADAD7] text-[#C84F49]">' + esc(state.priorityModalError) + '</div>' : '') +
            '<div><label class="block font-semibold text-[#202A25] mb-1">Maintenance Notes (Optional)</label>' +
              '<textarea id="pq-notes" rows="2" placeholder="e.g., Replaced liner, cleaned ToF sensor lens" class="w-full px-3 py-2 rounded-xl border border-[#DCE5DC] text-xs">' + esc(state.priorityModalNotes) + '</textarea></div>' +
          '</div>' +
          '<div class="px-5 py-4 bg-white border-t border-[#E5EAE4] flex justify-end gap-2">' +
            '<button type="button" id="pq-cancel" class="h-9 px-4 rounded-full border border-[#DCE5DC] text-xs font-semibold">Close</button>' +
            '<button type="button" id="pq-confirm" ' + (state.priorityModalBusy ? 'disabled' : '') + ' class="h-9 px-4 rounded-full bg-[#C84F49] hover:bg-[#A63D38] text-white text-xs font-semibold">' + (state.priorityModalBusy ? 'Emptying...' : 'Confirm Emptying Bins') + '</button>' +
          '</div>' +
        '</div>' +
      '</div>';
    modal.classList.remove('hidden');

    var closePq = function() { state.priorityModalItem = null; state.priorityModalNotes = ''; state.priorityModalError = null; renderPriorityModal(); };
    document.getElementById('pq-close').onclick = closePq;
    document.getElementById('pq-cancel').onclick = closePq;
    document.getElementById('pq-backdrop').onclick = function(e) { if (e.target && e.target.id === 'pq-backdrop' && !state.priorityModalBusy) closePq(); };
    var notesEl = document.getElementById('pq-notes');
    if (notesEl) notesEl.oninput = function() { state.priorityModalNotes = notesEl.value; };
    document.getElementById('pq-confirm').onclick = async function() {
      if (state.priorityModalBusy) return;
      state.priorityModalBusy = true;
      state.priorityModalError = null;
      renderPriorityModal();
      try {
        await executeEmptyBin(item.station_id, item.category, state.priorityModalNotes);
        showToast('Emptied ' + item.category + ' compartment at ' + item.station_name + '.');
        state.priorityModalBusy = false;
        closePq();
        await fetchCoreData();
      } catch (err) {
        state.priorityModalBusy = false;
        state.priorityModalError = err.message || 'Failed to empty bin.';
        renderPriorityModal();
      }
    };
  }

  function openDeleteStationModal(st) {
    state.deleteModalStation = st;
    state.deleteModalBusy = false;
    state.deleteModalError = null;
    state.deleteModalRequiresForce = false;
    renderDeleteStationModal();
  }

  function renderDeleteStationModal() {
    var modal = document.getElementById('station-delete-modal');
    if (!modal) return;
    var st = state.deleteModalStation;
    if (!st) {
      modal.classList.add('hidden');
      modal.innerHTML = '';
      return;
    }

    var flCount = (st.floors || []).length;
    var areaCount = (st.floors || []).reduce(function(s, f) { return s + (f.disposal_areas || []).length; }, 0);
    var binCount = (st.bins || []).length;
    var needsForce = Boolean(state.deleteModalRequiresForce);

    modal.innerHTML =
      '<div id="del-st-backdrop" class="fixed inset-0 z-[1150] flex items-center justify-center bg-black/50 backdrop-blur-xs p-4">' +
        '<div class="w-full max-w-md rounded-2xl bg-white border border-[#FADAD7] shadow-2xl overflow-hidden">' +
          '<div class="px-5 py-4 border-b border-[#F5E0DD] bg-[#FFF8F7] flex items-center justify-between gap-2">' +
            '<h3 class="font-jakarta text-sm font-bold text-[#991B1B] inline-flex items-center gap-2"><span>' + (ICONS.trash || '') + '</span><span>' + (needsForce ? 'Station Has Historical Records' : 'Delete Waste Station') + '</span></h3>' +
            '<button type="button" id="del-st-close" class="text-xs text-[#65736A] hover:text-[#14231B]">✕</button>' +
          '</div>' +
          '<div class="p-5 space-y-3.5 text-xs">' +
            '<div class="p-3.5 rounded-xl bg-[#F8F9F6] border border-[#E5EAE4] space-y-1.5">' +
              '<div class="flex justify-between gap-2"><span class="text-[#65736A]">Station:</span><span class="font-bold text-[#14231B] text-right">' + esc(st.station_name) + '</span></div>' +
              '<div class="flex justify-between gap-2"><span class="text-[#65736A]">Code:</span><span class="font-mono font-semibold text-[#14231B]">' + esc(st.station_code) + '</span></div>' +
              '<div class="flex justify-between gap-2"><span class="text-[#65736A]">Hierarchy:</span><span class="font-mono font-semibold text-[#176B45]">' + flCount + 'F · ' + areaCount + 'A · ' + binCount + 'B</span></div>' +
            '</div>' +
            (state.deleteModalError
              ? '<div class="p-3 rounded-xl bg-[#FFF0EE] border border-[#FADAD7] text-[#B93832] leading-relaxed">' + esc(state.deleteModalError) + '</div>'
              : '<p class="text-[#55645C] leading-relaxed m-0">This permanently removes the station, its floors, disposal areas, bins, and janitor assignments from Supabase. This action cannot be undone.</p>') +
          '</div>' +
          '<div class="px-5 py-4 bg-white border-t border-[#E5EAE4] flex flex-wrap items-center justify-end gap-2">' +
            '<button type="button" id="del-st-cancel" ' + (state.deleteModalBusy ? 'disabled' : '') + ' class="h-9 px-4 rounded-full border border-[#DCE5DC] text-xs font-semibold text-[#4B5B52]">Cancel</button>' +
            (needsForce && st.is_active
              ? '<button type="button" id="del-st-deactivate" ' + (state.deleteModalBusy ? 'disabled' : '') + ' class="h-9 px-4 rounded-full border border-[#14532D] bg-[#EEF5F0] hover:bg-[#DCECE1] text-[#14532D] text-xs font-semibold whitespace-nowrap">Deactivate Instead</button>'
              : '') +
            '<button type="button" id="del-st-confirm" ' + (state.deleteModalBusy ? 'disabled' : '') + ' class="h-9 px-4 rounded-full bg-[#C84F49] hover:bg-[#A63D38] text-white text-xs font-semibold disabled:opacity-60 whitespace-nowrap">' +
              (state.deleteModalBusy ? 'Deleting...' : (needsForce ? 'Force Delete Everything' : 'Delete Permanently')) +
            '</button>' +
          '</div>' +
        '</div>' +
      '</div>';
    modal.classList.remove('hidden');

    var closeDel = function() {
      if (state.deleteModalBusy) return;
      state.deleteModalStation = null;
      state.deleteModalError = null;
      state.deleteModalRequiresForce = false;
      renderDeleteStationModal();
    };
    document.getElementById('del-st-close').onclick = closeDel;
    document.getElementById('del-st-cancel').onclick = closeDel;
    document.getElementById('del-st-backdrop').onclick = function(e) {
      if (e.target && e.target.id === 'del-st-backdrop') closeDel();
    };

    var deactBtn = document.getElementById('del-st-deactivate');
    if (deactBtn) {
      deactBtn.onclick = async function() {
        if (state.deleteModalBusy) return;
        state.deleteModalBusy = true;
        renderDeleteStationModal();
        try {
          var res = await apiFetch('/api/admin/stations/' + encodeURIComponent(st.station_code), {
            method: 'PATCH',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
              station_name: st.station_name,
              location_name: st.location_name || st.station_name,
              campus_zone: st.campus_zone || 'ON_CAMPUS',
              description: st.description || null,
              latitude: st.latitude != null ? st.latitude : null,
              longitude: st.longitude != null ? st.longitude : null,
              is_active: false
            })
          });
          var body = await res.json().catch(function() { return {}; });
          if (!res.ok) throw new Error(body.detail || ('Deactivate failed (HTTP ' + res.status + ')'));
          showToast('Deactivated station ' + st.station_code + ' (history preserved).');
          state.deleteModalBusy = false;
          closeDel();
          await Promise.all([loadAdminStations(), fetchCoreData(false)]);
        } catch (err) {
          state.deleteModalBusy = false;
          state.deleteModalError = err.message || 'Failed to deactivate station.';
          renderDeleteStationModal();
        }
      };
    }

    document.getElementById('del-st-confirm').onclick = async function() {
      if (state.deleteModalBusy) return;
      state.deleteModalBusy = true;
      state.deleteModalError = null;
      renderDeleteStationModal();
      try {
        var qs = state.deleteModalRequiresForce ? '?force=true' : '';
        var res = await apiFetch('/api/admin/stations/' + encodeURIComponent(st.station_code) + qs, {
          method: 'DELETE'
        });
        var body = await res.json().catch(function() { return {}; });
        if (res.status === 409 && !state.deleteModalRequiresForce) {
          state.deleteModalBusy = false;
          state.deleteModalRequiresForce = true;
          state.deleteModalError = body.detail || 'This station has historical records. Deactivate it or force delete permanently.';
          renderDeleteStationModal();
          return;
        }
        if (!res.ok) throw new Error(body.detail || ('Failed to delete station (HTTP ' + res.status + ')'));
        if (state.stationFilter === st.station_code) state.stationFilter = 'all';
        if (state.focusedStationId === st.station_code) state.focusedStationId = null;
        showToast('Deleted station ' + st.station_code + ' (' + st.station_name + ').');
        state.deleteModalBusy = false;
        closeDel();
        await Promise.all([loadAdminStations(), fetchCoreData(false)]);
      } catch (err) {
        state.deleteModalBusy = false;
        state.deleteModalError = err.message || 'Failed to delete station.';
        renderDeleteStationModal();
      }
    };
  }

  /* =====================================================================
   * MAIN RENDER, SCROLL PRESERVATION & IN-PLACE LIVE UPDATES
   * ===================================================================== */
  var lastRenderedTab = null;

  function captureScrollPositions(root) {
    var saved = {};
    if (!root) return saved;
    root.querySelectorAll('[data-scroll-key]').forEach(function(el) {
      var k = el.getAttribute('data-scroll-key');
      if (k) saved[k] = { top: el.scrollTop, left: el.scrollLeft };
    });
    return saved;
  }

  function restoreScrollPositions(root, saved) {
    if (!root || !saved) return;
    root.querySelectorAll('[data-scroll-key]').forEach(function(el) {
      var k = el.getAttribute('data-scroll-key');
      if (k && saved[k]) {
        el.scrollTop = saved[k].top;
        el.scrollLeft = saved[k].left;
      }
    });
  }

  function bindQrTriggers(container) {
    if (!container) return;
    container.querySelectorAll('[data-open-qr]').forEach(function(btn) {
      btn.onclick = function(e) {
        e.stopPropagation();
        var sid = btn.getAttribute('data-open-qr');
        var st = state.stations.find(function(x) { return x.station_id === sid; });
        if (!st) return;
        state.provisionModalStation = st;
        state.provisionName = st.name || '';
        state.provisionLat = st.latitude != null ? String(st.latitude) : '';
        state.provisionLng = st.longitude != null ? String(st.longitude) : '';
        state.provisionError = null;
        renderProvisionModal();
      };
    });
  }

  function bindInspectorEvents(container) {
    if (!container) return;
    bindQrTriggers(container);
    var inspNotesEl = container.querySelector('#insp-empty-notes');
    if (inspNotesEl) inspNotesEl.oninput = function() { state.inspectorNotes = inspNotesEl.value; };
    container.querySelectorAll('[data-insp-empty]').forEach(function(btn) {
      btn.onclick = async function() {
        var active = getActiveStation();
        if (!active || state.inspectorEmptying) return;
        var tgt = btn.getAttribute('data-insp-empty');
        state.inspectorEmptying = tgt;
        state.inspectorSuccess = null;
        state.inspectorError = null;
        updateStationInspectorInPlace();
        try {
          await executeEmptyBin(active.station_id, tgt, state.inspectorNotes);
          var lbl = tgt === 'all' ? 'all compartments' : (CAT_META[tgt].label + ' compartment');
          state.inspectorSuccess = 'Emptied ' + lbl + ' at ' + active.name + '.';
          state.inspectorNotes = '';
          showToast(state.inspectorSuccess);
          await fetchCoreData(false);
        } catch (err) {
          state.inspectorError = err.message || 'Failed to empty bin.';
        } finally {
          state.inspectorEmptying = null;
          updateStationInspectorInPlace();
        }
      };
    });
  }

  function updateStationInspectorInPlace() {
    var slot = document.getElementById('station-inspector-slot');
    if (!slot) return false;
    var saved = captureScrollPositions(slot);
    slot.innerHTML = renderStationInspectorCard();
    restoreScrollPositions(slot, saved);
    bindInspectorEvents(slot);
    return true;
  }

  function bindFleetEvents(container) {
    if (!container) return;
    bindQrTriggers(container);
    container.querySelectorAll('[data-fleet-filter]').forEach(function(btn) {
      btn.onclick = function() {
        state.fleetFilter = btn.getAttribute('data-fleet-filter') || 'all';
        updateFleetInPlace(false);
      };
    });
    container.querySelectorAll('[data-fleet-select]').forEach(function(card) {
      card.onclick = function(e) {
        if (e.target && e.target.closest && e.target.closest('[data-open-qr]')) return;
        var sid = card.getAttribute('data-fleet-select');
        state.focusedStationId = sid;
        state.inspectorSuccess = null;
        state.inspectorError = null;
        // Highlight selected fleet card in place without touching scrollTop
        var fleetSlot = document.getElementById('fleet-cards-slot');
        if (fleetSlot) {
          fleetSlot.querySelectorAll('[data-fleet-select]').forEach(function(el) {
            var isSel = el.getAttribute('data-fleet-select') === sid;
            el.className = 'min-w-0 p-3.5 rounded-xl border cursor-pointer transition-all flex flex-col justify-between ' +
              (isSel ? 'border-[#176B45] bg-[#E9F3ED]/30 ring-1 ring-[#176B45]/25 shadow-sm' : 'border-[#E1E8E1] bg-white hover:border-[#B6CEBE]');
          });
        }
        updateStationInspectorInPlace();
      };
    });
  }

  function updateFleetInPlace(preserveScroll) {
    var filterBar = document.getElementById('fleet-filter-bar');
    var cardsSlot = document.getElementById('fleet-cards-slot');
    if (!filterBar || !cardsSlot) return false;
    var prevTop = cardsSlot.scrollTop;
    var prevLeft = cardsSlot.scrollLeft;
    filterBar.innerHTML = renderFleetFilterButtonsHtml();
    cardsSlot.innerHTML = renderFleetCardsHtml();
    if (preserveScroll) {
      cardsSlot.scrollTop = prevTop;
      cardsSlot.scrollLeft = prevLeft;
    }
    bindFleetEvents(filterBar.parentElement.parentElement);
    return true;
  }

  function updateStationManagementLiveInPlace() {
    var hwBody = document.getElementById('hw-table-body');
    var hwMob = document.getElementById('hw-mobile-list');
    var hwCount = document.getElementById('hw-count');
    var cardsSlot = document.getElementById('fleet-cards-slot');
    var inspSlot = document.getElementById('station-inspector-slot');
    if ((!hwBody && !hwMob) || !cardsSlot || !inspSlot) return false;
    // Update hardware rows/cards, fleet cards, and inspector in place without remounting any scrollable container
    var filteredHw = getFilteredHardwareStations();
    if (hwBody) hwBody.innerHTML = renderHardwareTableRows(filteredHw);
    if (hwMob) hwMob.innerHTML = renderHardwareMobileCards(filteredHw);
    if (hwCount) hwCount.textContent = 'Showing ' + filteredHw.length + ' of ' + state.stations.length + ' units';
    updateFleetInPlace(true);
    updateStationInspectorInPlace();
    return true;
  }

  function updateDisposalHistoryInPlace() {
    var tbody = document.getElementById('disposal-table-body');
    var mobList = document.getElementById('disposal-mobile-list');
    var cntEl = document.getElementById('disposal-count');
    if (!tbody && !mobList) return false;
    var evs = getScopedEvents();
    if (evs.length === 0) return false;
    if (tbody) tbody.innerHTML = renderDisposalHistoryRowsHtml(evs);
    if (mobList) mobList.innerHTML = renderDisposalHistoryMobileCardsHtml(evs);
    if (cntEl) cntEl.textContent = evs.length + ' ' + (evs.length === 1 ? 'event' : 'events');
    return true;
  }

  function renderMainView() {
    syncHeaderControls();
    var root = document.getElementById('dash-content-root');
    if (!root) return;
    var sameTab = lastRenderedTab === state.tab;
    var savedScroll = sameTab ? captureScrollPositions(root) : null;
    if (state.tab === 'overview') root.innerHTML = renderOverview();
    else if (state.tab === 'priority') root.innerHTML = renderPriorityQueue();
    else if (state.tab === 'stations' && isAdmin) root.innerHTML = renderStationManagement();
    else if (state.tab === 'staff-areas' && isAdmin) root.innerHTML = renderStaffAreas();
    else if (state.tab === 'analytics' && isAdmin) root.innerHTML = renderAnalytics();
    else if (state.tab === 'disposal-history' && isAdmin) root.innerHTML = renderDisposalHistory();
    lastRenderedTab = state.tab;
    if (savedScroll) restoreScrollPositions(root, savedScroll);
    bindViewEvents();
  }

  function bindRegistryEditButtons(container) {
    if (!container) return;
    container.querySelectorAll('[data-edit-station]').forEach(function(btn) {
      btn.onclick = function() {
        var code = btn.getAttribute('data-edit-station');
        var st = state.adminStations.find(function(x) { return x.station_code === code; });
        if (!st) return;
        state.stationModalMode = 'edit';
        state.editingCode = code;
        state.stationForm = adminStationToForm(st);
        state.stationModalError = null;
        state.stationPhotoError = null;
        state.stationGpsBusy = false;
        state.stationGpsError = null;
        state.stationGpsStatus = null;
        renderStationModal();
      };
    });
    container.querySelectorAll('[data-delete-station]').forEach(function(btn) {
      btn.onclick = function() {
        var code = btn.getAttribute('data-delete-station');
        var st = state.adminStations.find(function(x) { return x.station_code === code; });
        if (!st) return;
        openDeleteStationModal(st);
      };
    });
  }

  function bindViewEvents() {
    var root = document.getElementById('dash-content-root');
    if (!root) return;

    root.querySelectorAll('[data-focus-station]').forEach(function(btn) {
      btn.onclick = function() {
        state.focusedStationId = btn.getAttribute('data-focus-station');
        state.inspectorSuccess = null;
        state.inspectorError = null;
        renderMainView();
      };
    });

    // Overview compact grouped station switcher (search, dropdown, zone, prev/next)
    var ovSwitchSel = document.getElementById('ov-station-switcher');
    var ovSearchIn = document.getElementById('ov-station-search');
    var ovZoneSel = document.getElementById('ov-station-zone');
    var ovPrevBtn = document.getElementById('ov-station-prev');
    var ovNextBtn = document.getElementById('ov-station-next');
    var ovPosEl = document.getElementById('ov-station-pos');

    function stepOverviewStation(delta) {
      var active = getActiveStation();
      var sw = getOverviewSwitcherStations(active ? active.station_id : null);
      if (!sw.flat.length) return;
      var curIdx = sw.index >= 0 ? sw.index : 0;
      var nextIdx = (curIdx + delta + sw.flat.length) % sw.flat.length;
      state.focusedStationId = sw.flat[nextIdx].station_id;
      state.inspectorSuccess = null;
      state.inspectorError = null;
      renderMainView();
    }

    if (ovSwitchSel) {
      ovSwitchSel.onchange = function() {
        if (!ovSwitchSel.value) return;
        state.focusedStationId = ovSwitchSel.value;
        state.inspectorSuccess = null;
        state.inspectorError = null;
        renderMainView();
      };
    }
    if (ovSearchIn) {
      ovSearchIn.oninput = function() {
        state.ovStationSearch = ovSearchIn.value || '';
        var active = getActiveStation();
        var sw = getOverviewSwitcherStations(active ? active.station_id : null);
        if (ovSwitchSel) ovSwitchSel.innerHTML = sw.optsHtml;
        if (ovPosEl) {
          ovPosEl.textContent = sw.flat.length === 0
            ? '0 / 0'
            : ((sw.index >= 0 ? (sw.index + 1) : 1) + ' / ' + sw.flat.length);
        }
      };
      ovSearchIn.onkeydown = function(e) {
        if (e.key === 'Enter') {
          e.preventDefault();
          var active = getActiveStation();
          var sw = getOverviewSwitcherStations(active ? active.station_id : null);
          if (sw.flat.length > 0) {
            state.focusedStationId = sw.flat[0].station_id;
            renderMainView();
          }
        }
      };
    }
    if (ovZoneSel) {
      ovZoneSel.onchange = function() {
        state.ovStationZone = ovZoneSel.value || 'all';
        var active = getActiveStation();
        var sw = getOverviewSwitcherStations(active ? active.station_id : null);
        if (sw.flat.length > 0 && sw.index === -1) {
          state.focusedStationId = sw.flat[0].station_id;
        }
        renderMainView();
      };
    }
    if (ovPrevBtn) ovPrevBtn.onclick = function() { stepOverviewStation(-1); };
    if (ovNextBtn) ovNextBtn.onclick = function() { stepOverviewStation(1); };

    root.querySelectorAll('[data-ov-pick-comp]').forEach(function(btn) {
      btn.onclick = function() {
        var cat = btn.getAttribute('data-ov-pick-comp');
        state.emptyTarget = state.emptyTarget === cat ? 'all' : cat;
        renderMainView();
      };
    });

    var tgtSel = document.getElementById('ov-empty-target');
    if (tgtSel) tgtSel.onchange = function() { state.emptyTarget = tgtSel.value; renderMainView(); };
    var notesIn = document.getElementById('ov-empty-notes');
    if (notesIn) notesIn.oninput = function() { state.emptyNotes = notesIn.value; };
    var empBtn = document.getElementById('ov-empty-submit');
    if (empBtn) {
      empBtn.onclick = async function() {
        var active = getActiveStation();
        if (!active) return;
        empBtn.disabled = true;
        empBtn.textContent = 'Emptying...';
        try {
          await executeEmptyBin(active.station_id, state.emptyTarget, state.emptyNotes);
          state.emptyNotes = '';
          showToast('Emptied ' + state.emptyTarget + ' at ' + active.name + '.');
          await fetchCoreData();
        } catch (err) {
          showToast(err.message || 'Failed to empty bin.', true);
        } finally {
          empBtn.disabled = false;
          empBtn.textContent = 'Confirm Emptying';
        }
      };
    }

    root.querySelectorAll('[data-quick-empty]').forEach(function(btn) {
      btn.onclick = async function() {
        var parts = btn.getAttribute('data-quick-empty').split('|');
        btn.disabled = true;
        try {
          await executeEmptyBin(parts[0], parts[1], '');
          showToast('Emptied ' + parts[1] + ' compartment at ' + parts[0] + '.');
          await fetchCoreData();
        } catch (err) {
          showToast(err.message || 'Failed to empty bin.', true);
        } finally {
          btn.disabled = false;
        }
      };
    });

    // Priority Queue modal trigger
    root.querySelectorAll('[data-open-priority-modal]').forEach(function(btn) {
      btn.onclick = function() {
        var p = btn.getAttribute('data-open-priority-modal').split('|');
        state.priorityModalItem = { station_id: p[0], category: p[1], fill: p[2], station_name: p[3] || p[0] };
        state.priorityModalNotes = '';
        state.priorityModalError = null;
        renderPriorityModal();
      };
    });

    // Campus Station Fleet, QR Provisioning, and Station Inspector events
    bindFleetEvents(root);
    var inspSlotEl = document.getElementById('station-inspector-slot');
    if (inspSlotEl) bindInspectorEvents(inspSlotEl);

    // Station Registry actions, quick search & filter pills
    var stRef = document.getElementById('st-refresh-btn');
    if (stRef) stRef.onclick = function() { loadAdminStations(); fetchCoreData(); };
    var stNew = document.getElementById('st-new-btn');
    if (stNew) stNew.onclick = function() {
      state.stationModalMode = 'create';
      state.editingCode = null;
      state.stationForm = makeDefaultStationForm();
      state.stationModalError = null;
      state.stationPhotoError = null;
      state.stationGpsBusy = false;
      state.stationGpsError = null;
      state.stationGpsStatus = null;
      renderStationModal();
    };
    function refreshRegistryListInPlace() {
      var filtered = getFilteredRegistryStations();
      var tbody = document.getElementById('reg-table-body');
      var mobList = document.getElementById('reg-mobile-list');
      var countEl = document.getElementById('reg-count');
      if (tbody) {
        tbody.innerHTML = renderRegistryTableRows(filtered);
        bindRegistryEditButtons(tbody);
      }
      if (mobList) {
        mobList.innerHTML = renderRegistryMobileCards(filtered);
        bindRegistryEditButtons(mobList);
      }
      if (countEl) {
        countEl.textContent = 'Showing ' + filtered.length + ' of ' + state.adminStations.length + ' stations';
      }
    }
    var regSearchEl = document.getElementById('reg-search');
    if (regSearchEl) {
      regSearchEl.oninput = function() {
        state.regSearch = regSearchEl.value || '';
        refreshRegistryListInPlace();
      };
    }
    root.querySelectorAll('[data-reg-filter]').forEach(function(btn) {
      btn.onclick = function() {
        state.regFilter = btn.getAttribute('data-reg-filter') || 'all';
        refreshRegistryListInPlace();
        root.querySelectorAll('[data-reg-filter]').forEach(function(p) {
          var act = p.getAttribute('data-reg-filter') === state.regFilter;
          p.className = 'rounded-full px-2.5 py-1 text-[11px] font-semibold border transition-colors whitespace-nowrap shrink-0 ' +
            (act ? 'bg-[#14532D] text-white border-[#14532D]' : 'bg-white text-[#4B5B52] border-[#DCE5DC] hover:bg-[#EEF5F0]');
        });
      };
    });
    bindRegistryEditButtons(root);

    // Hardware Controllers search & filter pills
    function refreshHardwareListInPlace() {
      var filteredHw = getFilteredHardwareStations();
      var hwBody = document.getElementById('hw-table-body');
      var hwMob = document.getElementById('hw-mobile-list');
      var hwCount = document.getElementById('hw-count');
      if (hwBody) hwBody.innerHTML = renderHardwareTableRows(filteredHw);
      if (hwMob) hwMob.innerHTML = renderHardwareMobileCards(filteredHw);
      if (hwCount) hwCount.textContent = 'Showing ' + filteredHw.length + ' of ' + state.stations.length + ' units';
    }
    var hwSearchEl = document.getElementById('hw-search');
    if (hwSearchEl) {
      hwSearchEl.oninput = function() {
        state.hwSearch = hwSearchEl.value || '';
        refreshHardwareListInPlace();
      };
    }
    root.querySelectorAll('[data-hw-filter]').forEach(function(btn) {
      btn.onclick = function() {
        state.hwFilter = btn.getAttribute('data-hw-filter') || 'all';
        refreshHardwareListInPlace();
        root.querySelectorAll('[data-hw-filter]').forEach(function(p) {
          var act = p.getAttribute('data-hw-filter') === state.hwFilter;
          p.className = 'rounded-full px-2.5 py-1 text-[11px] font-semibold border transition-colors whitespace-nowrap shrink-0 ' +
            (act ? 'bg-[#14532D] text-white border-[#14532D]' : 'bg-white text-[#4B5B52] border-[#DCE5DC] hover:bg-[#EEF5F0]');
        });
      };
    });

    // ToF Simulator (inside Station Management)
    var simBinSel = document.getElementById('diag-sim-bin');
    if (simBinSel) simBinSel.onchange = function() { state.simBinId = simBinSel.value; };
    var simStatusSel = document.getElementById('diag-sim-status');
    if (simStatusSel) simStatusSel.onchange = function() { state.simStatus = simStatusSel.value; };
    var simFillInp = document.getElementById('diag-sim-fill');
    if (simFillInp) simFillInp.oninput = function() { state.simFillPct = simFillInp.value; };
    var simForm = document.getElementById('diag-sim-form');
    if (simForm) {
      simForm.onsubmit = async function(e) {
        e.preventDefault();
        var binId = (document.getElementById('diag-sim-bin') && document.getElementById('diag-sim-bin').value) || state.simBinId;
        var opStatus = (document.getElementById('diag-sim-status') && document.getElementById('diag-sim-status').value) || 'NORMAL';
        var fillVal = parseFloat((document.getElementById('diag-sim-fill') && document.getElementById('diag-sim-fill').value) || '0');
        var btn = document.getElementById('diag-sim-submit');
        if (btn) { btn.disabled = true; btn.textContent = 'Applying...'; }
        try {
          var item = { bin_id: binId, operational_status: opStatus };
          if (opStatus === 'NORMAL') item.fill_percentage = isFinite(fillVal) ? fillVal : 0;
          var res = await apiFetch('/api/admin/telemetry/simulate', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ readings: [item] })
          });
          var body = await res.json().catch(function() { return {}; });
          if (!res.ok) throw new Error(body.detail || ('Simulation failed (' + res.status + ')'));
          showToast('Applied simulated ToF telemetry reading cleanly.');
          await fetchCoreData();
        } catch (err) {
          showToast(err.message || 'Telemetry simulation failed.', true);
        } finally {
          if (btn) { btn.disabled = false; btn.textContent = 'Simulate Fill'; }
        }
      };
    }

    // Analytics events
    root.querySelectorAll('[data-beh-range]').forEach(function(btn) {
      btn.onclick = function() { state.behaviorRange = btn.getAttribute('data-beh-range'); loadBehaviorAnalytics(); };
    });
    root.querySelectorAll('[data-beh-evfilter]').forEach(function(btn) {
      btn.onclick = function() { state.behaviorEventFilter = btn.getAttribute('data-beh-evfilter'); renderMainView(); };
    });
    var csvBtn = document.getElementById('beh-export-csv');
    if (csvBtn) {
      csvBtn.onclick = function() {
        var params = new URLSearchParams({ format: 'csv', scope: 'analytics', range: state.behaviorRange });
        if (state.stationFilter !== 'all') params.set('station_id', state.stationFilter);
        window.location.assign('/api/dashboard/analytics/export?' + params.toString());
      };
    }

    // Staff Areas events
    function bindJanitorStationCheckboxes(container) {
      if (!container) return;
      container.querySelectorAll('[data-janitor-station]').forEach(function(cb) {
        cb.onchange = function() {
          var code = cb.getAttribute('data-janitor-station');
          if (cb.checked) {
            if (state.janitorDraftCodes.indexOf(code) === -1) state.janitorDraftCodes.push(code);
          } else {
            state.janitorDraftCodes = state.janitorDraftCodes.filter(function(c) { return c !== code; });
          }
          state.janitorDraftCodes.sort();
          var cntEl = document.getElementById('jan-selected-count');
          var modeEl = document.getElementById('jan-mode-summary');
          if (cntEl) cntEl.textContent = state.janitorDraftCodes.length === 0 ? 'Using default On-Campus coverage' : (state.janitorDraftCodes.length + ' station(s) selected');
          if (modeEl) modeEl.textContent = state.janitorDraftCodes.length === 0 ? 'Unassigned mode: covers all On-Campus stations and blocks Off-Campus.' : ('Custom mode: strictly limited to ' + state.janitorDraftCodes.length + ' selected station(s).');
        };
      });
    }

    var janRef = document.getElementById('janitors-refresh-btn');
    if (janRef) janRef.onclick = function() { loadJanitors(); };
    root.querySelectorAll('[data-select-janitor]').forEach(function(btn) {
      btn.onclick = function() {
        var uid = btn.getAttribute('data-select-janitor');
        state.selectedJanitorId = uid;
        var found = state.janitors.find(function(j) { return j.user_id === uid; });
        state.janitorDraftCodes = found ? found.assigned_station_codes.slice() : [];
        renderMainView();
      };
    });
    var janSearchEl = document.getElementById('jan-station-search');
    if (janSearchEl) {
      janSearchEl.oninput = function() {
        state.janitorStationSearch = janSearchEl.value || '';
        var scrollBox = document.getElementById('jan-stations-scroll');
        if (scrollBox) {
          scrollBox.innerHTML = renderStaffStationSectionsHtml();
          bindJanitorStationCheckboxes(scrollBox);
        }
      };
    }
    bindJanitorStationCheckboxes(root);
    var jOn = document.getElementById('jan-sel-oncampus');
    if (jOn) jOn.onclick = function() {
      state.janitorDraftCodes = state.janitorStations.filter(function(s) { return s.campus_zone !== 'OFF_CAMPUS'; }).map(function(s) { return s.station_code; }).sort();
      renderMainView();
    };
    var jAll = document.getElementById('jan-sel-all');
    if (jAll) jAll.onclick = function() {
      state.janitorDraftCodes = state.janitorStations.map(function(s) { return s.station_code; }).sort();
      renderMainView();
    };
    var jDef = document.getElementById('jan-reset-def');
    if (jDef) jDef.onclick = function() {
      state.janitorDraftCodes = [];
      renderMainView();
    };
    var jSave = document.getElementById('jan-save-btn');
    if (jSave) jSave.onclick = async function() {
      if (!state.selectedJanitorId) return;
      jSave.disabled = true;
      jSave.textContent = 'Saving...';
      try {
        var res = await apiFetch('/api/admin/janitors/' + encodeURIComponent(state.selectedJanitorId) + '/stations', {
          method: 'PUT',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ station_codes: state.janitorDraftCodes })
        });
        var body = await res.json().catch(function() { return {}; });
        if (!res.ok) throw new Error(body.detail || ('Failed to save (' + res.status + ')'));
        showToast('Updated janitor work area cleanly.');
        await loadJanitors();
      } catch (err) {
        showToast(err.message || 'Failed to save janitor work area.', true);
      } finally {
        jSave.disabled = false;
        jSave.textContent = 'Save Work Area';
      }
    };
  }

  /* =====================================================================
   * DATA LOADERS & 5-SECOND AUTO-SYNC POLLING
   * ===================================================================== */
  async function loadBehaviorAnalytics() {
    if (!isAdmin) return;
    try {
      var params = new URLSearchParams({ range: state.behaviorRange });
      if (state.stationFilter !== 'all') params.set('station_id', state.stationFilter);
      var res = await apiFetch('/api/dashboard/analytics/behavior?' + params.toString());
      var body = await res.json().catch(function() { return {}; });
      if (!res.ok) throw new Error(body.detail || ('Analytics error ' + res.status));
      state.behaviorReport = body;
      showAlert(null);
      renderMainView();
    } catch (err) {
      showAlert(err.message || 'Could not load behavioral analytics.');
    }
  }

  async function loadJanitors() {
    if (!isAdmin) return;
    try {
      var res = await apiFetch('/api/admin/janitors');
      var body = await res.json().catch(function() { return {}; });
      if (!res.ok) throw new Error(body.detail || ('Staff areas error ' + res.status));
      state.janitors = body.janitors || [];
      state.janitorStations = body.stations || [];
      state.janitorMigrationReq = Boolean(body.migration_required);
      state.janitorMigrationHint = body.migration_hint || '';
      if (!state.selectedJanitorId || !state.janitors.some(function(j) { return j.user_id === state.selectedJanitorId; })) {
        state.selectedJanitorId = state.janitors[0] ? state.janitors[0].user_id : null;
      }
      var sel = state.janitors.find(function(j) { return j.user_id === state.selectedJanitorId; });
      state.janitorDraftCodes = sel ? sel.assigned_station_codes.slice() : [];
      showAlert(null);
      renderMainView();
    } catch (err) {
      showAlert(err.message || 'Failed to load janitor work areas.');
    }
  }

  async function loadAdminStations() {
    if (!isAdmin) return;
    try {
      var [stRes, catRes] = await Promise.all([
        apiFetch('/api/admin/stations'),
        apiFetch('/api/waste-categories')
      ]);
      var stBody = await stRes.json().catch(function() { return {}; });
      var catBody = await catRes.json().catch(function() { return {}; });
      if (!stRes.ok) throw new Error(stBody.detail || 'Failed to load admin stations');
      state.adminStations = stBody.stations || [];
      state.adminStationsLoaded = true;
      state.wasteCategories = catBody.categories || [];
      showAlert(null);
      renderMainView();
    } catch (err) {
      showAlert(err.message || 'Failed to load station registry.');
    }
  }

  async function fetchCoreData(isManual) {
    if (state.fetching) return;
    state.fetching = true;
    var spinIcon = document.getElementById('dash-refresh-icon');
    if (isManual && spinIcon) spinIcon.classList.add('animate-spin');
    try {
      var reqs = [apiFetch('/api/dashboard/staff-stations')];
      if (isAdmin) {
        reqs.push(apiFetch('/api/dashboard/analytics'));
        reqs.push(apiFetch('/api/dashboard/recent-events?limit=25'));
      }
      var results = await Promise.allSettled(reqs);
      var failed = [];
      if (results[0].status === 'fulfilled' && results[0].value.ok) {
        var stData = await results[0].value.json();
        state.stations = sortStations(stData.stations || []);
        state.workArea = stData.work_area || null;
        if (state.stationFilter !== 'all' && !state.stations.some(function(s) { return s.station_id === state.stationFilter; })) {
          state.stationFilter = 'all';
        }
        if (!state.focusedStationId || !state.stations.some(function(s) { return s.station_id === state.focusedStationId; })) {
          state.focusedStationId = state.stations[0] ? state.stations[0].station_id : null;
        }
      } else {
        failed.push('station telemetry');
      }
      if (isAdmin && results[1]) {
        if (results[1].status === 'fulfilled' && results[1].value.ok) {
          state.analytics = await results[1].value.json();
        } else {
          failed.push('analytics');
        }
      }
      if (isAdmin && results[2]) {
        if (results[2].status === 'fulfilled' && results[2].value.ok) {
          var evData = await results[2].value.json();
          state.recentEvents = evData.events || [];
        } else {
          failed.push('disposal logs');
        }
      }
      state.lastUpdated = new Date();
      showAlert(failed.length ? ('Partial update: Could not refresh ' + failed.join(', ') + '.') : null);
      var activeEl = document.activeElement;
      var rootEl = document.getElementById('dash-content-root');
      var typingInsideView = Boolean(
        !isManual &&
        activeEl &&
        rootEl &&
        rootEl.contains(activeEl) &&
        (activeEl.tagName === 'INPUT' || activeEl.tagName === 'TEXTAREA')
      );
      if (typingInsideView) {
        syncHeaderControls();
      } else if (!isManual && state.tab === 'stations' && updateStationManagementLiveInPlace()) {
        syncHeaderControls();
      } else if (!isManual && state.tab === 'disposal-history' && updateDisposalHistoryInPlace()) {
        syncHeaderControls();
      } else {
        renderMainView();
      }
    } catch (err) {
      if (err && err.message !== 'Session expired') {
        showAlert('Network error communicating with SortSense API.');
      }
    } finally {
      state.fetching = false;
      if (spinIcon) spinIcon.classList.remove('animate-spin');
    }
  }

  document.querySelectorAll('[data-dash-tab]').forEach(function(btn) {
    btn.addEventListener('click', function() {
      state.tab = btn.getAttribute('data-dash-tab') || 'overview';
      renderMainView();
      if (state.tab === 'analytics') loadBehaviorAnalytics();
      else if (state.tab === 'staff-areas') loadJanitors();
      else if (state.tab === 'stations') loadAdminStations();
    });
  });

  var filterSel = document.getElementById('dash-station-filter');
  if (filterSel) {
    filterSel.addEventListener('change', function() {
      state.stationFilter = filterSel.value || 'all';
      if (state.stationFilter !== 'all') state.focusedStationId = state.stationFilter;
      renderMainView();
      if (state.tab === 'analytics') loadBehaviorAnalytics();
    });
  }

  var refBtn = document.getElementById('dash-refresh-btn');
  if (refBtn) {
    refBtn.addEventListener('click', function() {
      fetchCoreData(true);
      if (state.tab === 'analytics') loadBehaviorAnalytics();
      else if (state.tab === 'staff-areas') loadJanitors();
      else if (state.tab === 'stations') loadAdminStations();
    });
  }

  document.addEventListener('visibilitychange', function() {
    if (!document.hidden) fetchCoreData(false);
  });

  document.addEventListener('keydown', function(e) {
    if (e.key === 'Escape') {
      if (state.deleteModalStation && !state.deleteModalBusy) { state.deleteModalStation = null; state.deleteModalError = null; state.deleteModalRequiresForce = false; renderDeleteStationModal(); }
      if (state.stationModalMode) { state.stationModalMode = null; state.stationForm = null; renderStationModal(); }
      if (state.provisionModalStation) { state.provisionModalStation = null; renderProvisionModal(); }
      if (state.priorityModalItem && !state.priorityModalBusy) { state.priorityModalItem = null; renderPriorityModal(); }
    }
  });

  fetchCoreData(false);
  setInterval(function() {
    if (!document.hidden && (state.tab === 'overview' || state.tab === 'priority' || state.tab === 'stations' || state.tab === 'disposal-history')) {
      fetchCoreData(false);
    }
  }, 5000);
})();
"""


def render_dashboard_page(*, current_user: Dict[str, Any]) -> str:
    """Render the full SortSense Operations Console (/dashboard) in pure Python."""
    role = str(current_user.get("role") or "JANITOR").upper()
    is_admin = role == "ADMIN"
    full_name = str(current_user.get("full_name") or "Staff User")

    boot_payload = {
        "role": role,
        "fullName": full_name,
        "isAdmin": is_admin,
        "compartments": list(COMPARTMENT_SLUGS),
        "catMeta": COMPARTMENT_META,
        "fleetFilters": FLEET_FILTER_OPTIONS,
        "icons": get_dashboard_inline_icons(),
    }
    boot_json = json.dumps(boot_payload, ensure_ascii=False).replace("</", "<\\/")

    content = main_el(
        div(id="dash-toast", role="status", class_="hidden"),
        div(
            id="dash-alert",
            role="alert",
            class_="hidden px-4 py-2.5 bg-[#FFF0EE] border border-[#FADAD7] rounded-2xl text-[#B93832] text-xs font-medium",
        ),
        build_console_header_section(
            role=role,
            full_name=full_name,
            is_admin=is_admin,
        ),
        div(
            div(
                "Loading Operations Console...",
                class_="bg-white rounded-2xl border border-[#E5EAE4] p-10 text-center text-xs text-[#617067] animate-pulse",
            ),
            id="dash-content-root",
            class_="w-full min-w-0 max-w-full",
        ),
        div(id="station-crud-modal", class_="hidden"),
        div(id="station-delete-modal", class_="hidden"),
        div(id="station-provision-modal", class_="hidden"),
        div(id="priority-empty-modal", class_="hidden"),
        raw(f'<script id="dashboard-boot-data" type="application/json">{boot_json}</script>'),
        class_="flex-1 w-full min-w-0 max-w-[1360px] mx-auto px-3 sm:px-6 lg:px-10 py-4 sm:py-6 space-y-4 sm:space-y-5 overflow-x-clip",
    )

    return render_page_shell(
        page_title="Operations Console — SortSense",
        description="SortSense University Smart Waste Operations Console.",
        active_path="/dashboard",
        content=content,
        current_user=current_user,
        include_leaflet=True,
        docked_header=True,
        extra_scripts=_DASHBOARD_JS,
    )


__all__ = [
    "render_dashboard_page",
    "render_dashboard_access_denied_page",
]
