"""
Pure-Python SSR Renderer for /dashboard (SortSense Operations Console).

Replaces app/dashboard/page.tsx and all components/admin/*, components/janitor/*,
and components/analytics-view.tsx with a unified FastAPI-powered console supporting:
  - Role-gated ADMIN (6 tabs) and JANITOR (2 tabs, work-area scoped) views
  - Overview KPIs, live 5s polling, Station Telemetry Control & bin emptying
  - Collection Priority Queue with Record Emptying modal
  - ADMIN Station & Hierarchy Management (Floors -> Disposal Areas -> Bins,
    On-Campus/Off-Campus zone tagging, photo upload, and ToF telemetry simulation)
  - ADMIN Staff Areas (Janitor work-area station assignment manager)
  - ADMIN Student Sorting Behavior Analytics (Time range, Confusion Matrix,
    Stream Accuracy, Audit Log, and CSV export)
  - ADMIN Disposal History log
"""

from __future__ import annotations

import json
from typing import Any, Dict, Optional

from api.ui import icons
from api.ui.html import (
    a,
    button,
    div,
    form,
    h1,
    h2,
    input_el,
    main_el,
    option,
    p,
    raw,
    section,
    select,
    span,
    strong,
)
from api.ui.layout import render_page_shell

_DASHBOARD_JS = r"""
(function() {
  var bootEl = document.getElementById('dashboard-boot-data');
  var boot = { role: 'JANITOR', fullName: 'Staff User', isAdmin: false };
  try {
    if (bootEl) boot = JSON.parse(bootEl.textContent || '{}');
  } catch (e) {}

  var isAdmin = Boolean(boot.isAdmin);
  var COMPARTMENTS = ['plastic', 'paper', 'metal', 'general'];
  var CAT_META = {
    plastic: { label: 'Plastic', color: '#38A6A0' },
    paper: { label: 'Paper', color: '#D49A3A' },
    metal: { label: 'Metal', color: '#71849A' },
    general: { label: 'General Waste', color: '#776F68' }
  };

  var state = {
    tab: 'overview',
    stationFilter: 'all',
    focusedStationId: null,
    stations: [],
    workArea: null,
    analytics: null,
    recentEvents: [],
    lastUpdated: null,
    emptyTarget: 'all',
    emptyNotes: '',
    isEmptying: false,
    modalEmptyItem: null,
    // Analytics tab
    behaviorRange: 'today',
    behaviorReport: null,
    behaviorEventFilter: 'all',
    // Station Management & Diagnostics tabs
    adminStations: [],
    wasteCategories: [],
    sensorHealth: null,
    simBinId: '',
    simFillPct: '75',
    simStatus: 'NORMAL',
    stationModalMode: null,
    editingCode: null,
    stationForm: null,
    // Staff Areas tab
    janitors: [],
    janitorStations: [],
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

  function fmtCat(slug) {
    if (slug === 'general') return 'General Waste';
    if (!slug) return 'Unknown';
    return slug.charAt(0).toUpperCase() + slug.slice(1);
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
      var aCal = typeof a.latitude === 'number' && typeof a.longitude === 'number' && (a.latitude !== 0 || a.longitude !== 0);
      var bCal = typeof b.latitude === 'number' && typeof b.longitude === 'number' && (b.latitude !== 0 || b.longitude !== 0);
      if (aCal !== bCal) return aCal ? -1 : 1;
      if (a.is_online !== b.is_online) return a.is_online ? -1 : 1;
      return String(a.name || '').localeCompare(String(b.name || ''));
    });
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
      var floors = st.floors || [];
      var flatBins = [];
      floors.forEach(function(fl) {
        (fl.disposal_areas || []).forEach(function(ar) {
          (ar.bins || []).forEach(function(b) { flatBins.push(b); });
        });
      });
      if (flatBins.length > 0) {
        flatBins.forEach(function(b) {
          totalBins++;
          var op = String(b.operational_status || '').toUpperCase();
          if (st.is_online && !st.is_stale && op !== 'SENSOR_ERROR' && op !== 'OFFLINE' && typeof b.fill_percentage === 'number') {
            activeToF++;
          }
        });
      } else {
        COMPARTMENTS.forEach(function(c) {
          totalBins++;
          var hasErr = (st.sensor_error_categories || []).indexOf(c) !== -1;
          if (st.is_online && !st.is_stale && !hasErr && typeof st.fill_levels[c] === 'number') activeToF++;
        });
      }
      COMPARTMENTS.forEach(function(c) {
        var fill = st.fill_levels ? st.fill_levels[c] : null;
        var hasErr = (st.sensor_error_categories || []).indexOf(c) !== -1;
        if (!hasErr && typeof fill === 'number' && fill >= 80) critical++;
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

  function fillBarColor(fill) {
    if (fill >= 85) return '#C84F49';
    if (fill >= 60) return '#C48419';
    return '#176B45';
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
      btn.className = 'inline-flex items-center gap-1.5 rounded-full px-3.5 py-1.5 text-xs font-semibold transition-colors ' +
        (active ? 'bg-[#14532D] text-white shadow-xs' : 'bg-transparent text-[#55655C] hover:bg-[#F2F6F2] hover:text-[#14532D]');
    });
  }

  async function executeEmptyBin(stationId, compartment, notes) {
    var res = await apiFetch('/api/bins/empty', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ station_id: stationId, compartment: compartment, notes: (notes || '').trim() || null })
    });
    var body = await res.json().catch(function() { return {}; });
    if (!res.ok) {
      throw new Error(body.detail || ('Failed to empty bin (HTTP ' + res.status + ')'));
    }
    return body;
  }

  function renderOverview() {
    var kpi = computeKpis();
    var active = getActiveStation();
    var scoped = getScopedStations();
    var events = getScopedEvents();

    // Critical list for right side panel
    var urgent = [];
    scoped.forEach(function(st) {
      COMPARTMENTS.forEach(function(cat) {
        var fill = st.fill_levels ? st.fill_levels[cat] : null;
        var hasErr = (st.sensor_error_categories || []).indexOf(cat) !== -1;
        if (!hasErr && typeof fill === 'number' && fill >= 80) {
          urgent.push({ station_id: st.station_id, station_name: st.name, category: cat, fill: fill });
        }
      });
    });
    urgent.sort(function(a, b) { return b.fill - a.fill; });

    var stationPills = state.stationFilter === 'all' && state.stations.length > 1
      ? '<div class="flex flex-wrap gap-1.5 pt-1">' + state.stations.map(function(st) {
          var sel = active && st.station_id === active.station_id;
          return '<button type="button" data-focus-station="' + esc(st.station_id) + '" class="rounded-full px-2.5 py-1 text-[11px] font-semibold border transition-colors ' +
            (sel ? 'bg-[#14532D] text-white border-[#14532D]' : 'bg-[#F8FAF8] text-[#4B5B52] border-[#DCE5DC] hover:bg-[#EEF5F0]') + '">' +
            esc(st.station_id) + '</button>';
        }).join('') + '</div>'
      : '';

    var telemetryHtml = '';
    if (!active) {
      telemetryHtml = '<div class="bg-white rounded-2xl border border-[#E5EAE4] p-8 text-center"><h2 class="font-jakarta text-base font-bold text-[#14231B]">No Active Station Available</h2><p class="mt-1 text-xs text-[#617067]">Stations assigned to your work area will appear here automatically.</p></div>';
    } else {
      var compRows = COMPARTMENTS.map(function(cat) {
        var meta = CAT_META[cat];
        var fill = active.fill_levels ? active.fill_levels[cat] : null;
        var hasErr = (active.sensor_error_categories || []).indexOf(cat) !== -1;
        var valid = !hasErr && typeof fill === 'number' && isFinite(fill);
        var pct = valid ? Math.round(fill) : null;
        var barW = valid ? Math.min(100, Math.max(0, pct)) : 0;
        var statusTxt = valid ? (pct >= 85 ? 'Critical' : (pct >= 60 ? 'Nearly Full' : 'Healthy')) : 'Sensor Offline / N/A';
        var statusCls = valid
          ? (pct >= 85 ? 'text-[#B93832]' : (pct >= 60 ? 'text-[#9A6310]' : 'text-[#14532D]'))
          : 'text-[#65736A]';
        return (
          '<div class="rounded-xl border border-[#EDF1EC] bg-[#FAFBF9] p-3.5 space-y-2">' +
            '<div class="flex items-center justify-between gap-2 text-xs">' +
              '<span class="inline-flex items-center gap-2 font-bold text-[#14231B]"><span class="w-2.5 h-2.5 rounded-full" style="background:' + meta.color + '"></span>' + meta.label + '</span>' +
              '<span class="font-mono font-bold ' + statusCls + '">' + (valid ? pct + '% · ' + statusTxt : statusTxt) + '</span>' +
            '</div>' +
            '<div class="h-2.5 w-full rounded-full bg-[#E5ECE6] overflow-hidden"><div class="h-full rounded-full transition-all" style="width:' + barW + '%;background:' + (valid ? fillBarColor(pct) : '#CBD5E1') + '"></div></div>' +
          '</div>'
        );
      }).join('');

      var zonePill = active.campus_zone === 'OFF_CAMPUS'
        ? '<span class="rounded-full px-2 py-0.5 text-[10px] font-bold uppercase bg-[#FFF6E4] text-[#9A6310] border border-[#FDE8BF]">Off-Campus</span>'
        : '<span class="rounded-full px-2 py-0.5 text-[10px] font-bold uppercase bg-[#EEF5F0] text-[#14532D] border border-[#CBE4D3]">On-Campus</span>';

      telemetryHtml =
        '<section class="bg-white rounded-2xl border border-[#E5EAE4] shadow-[0_1px_3px_rgba(20,83,45,0.04)] overflow-hidden">' +
          '<div class="px-5 py-4 border-b border-[#EDF1EC] space-y-2">' +
            '<div class="flex flex-wrap items-center justify-between gap-2">' +
              '<div class="flex flex-wrap items-center gap-2">' +
                '<h2 class="font-jakarta text-lg font-extrabold text-[#14231B]">' + esc(active.name) + '</h2>' +
                '<span class="font-mono text-[11px] font-semibold px-2 py-0.5 rounded-md bg-[#F2F5F2] text-[#55645C] border border-[#E2E9E2]">' + esc(active.station_id) + '</span>' +
                zonePill +
              '</div>' +
              '<span class="inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-[11px] font-bold ' +
                (active.is_online ? 'bg-[#E9F4EC] text-[#14532D]' : 'bg-[#F3F4F6] text-[#6B7280]') + '">' +
                (active.is_online ? 'Online' : 'Offline') + '</span>' +
            '</div>' +
            stationPills +
          '</div>' +
          '<div class="p-5 grid grid-cols-1 sm:grid-cols-2 gap-3">' + compRows + '</div>' +
          '<div class="px-5 py-4 bg-[#F8FAF8] border-t border-[#EDF1EC] space-y-3">' +
            '<div class="flex flex-wrap items-center justify-between gap-2">' +
              '<span class="text-xs font-bold text-[#14231B]">Record Bin Emptying</span>' +
              '<span class="text-[11px] text-[#617067]">Logs to bin_emptying_events &amp; resets fill to 0%</span>' +
            '</div>' +
            '<div class="flex flex-col sm:flex-row sm:flex-wrap sm:items-center gap-2">' +
              '<select id="ov-empty-target" class="w-full sm:w-auto h-10 px-3 rounded-xl border border-[#DCE5DC] bg-white text-xs font-semibold text-[#14231B]">' +
                '<option value="all"' + (state.emptyTarget === 'all' ? ' selected' : '') + '>All Compartments</option>' +
                '<option value="plastic"' + (state.emptyTarget === 'plastic' ? ' selected' : '') + '>Plastic Only</option>' +
                '<option value="paper"' + (state.emptyTarget === 'paper' ? ' selected' : '') + '>Paper Only</option>' +
                '<option value="metal"' + (state.emptyTarget === 'metal' ? ' selected' : '') + '>Metal Only</option>' +
                '<option value="general"' + (state.emptyTarget === 'general' ? ' selected' : '') + '>General Waste Only</option>' +
              '</select>' +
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
                '<div class="min-w-0">' +
                  '<div class="text-xs font-bold text-[#14231B] truncate">' + esc(u.station_name) + '</div>' +
                  '<div class="text-[11px] text-[#617067]">' + esc(CAT_META[u.category].label) + ' · <strong class="text-[#B93832]">' + Math.round(u.fill) + '%</strong></div>' +
                '</div>' +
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
                return '<div class="py-2 flex items-center justify-between gap-2 text-xs">' +
                  '<div class="min-w-0"><span class="font-mono font-semibold text-[#14231B]">' + esc(ev.station_id) + '</span> <span class="text-[#617067]">' + esc(fmtCat(ev.waste_category)) + ' → ' + esc(fmtCat(ev.dropped_in_bin)) + '</span></div>' +
                  badge +
                '</div>';
              }).join('') + '</div>') +
        '</section>'
      : '';

    return (
      '<section class="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4">' +
        '<div class="bg-white rounded-2xl border border-[#E5EAE4] p-5 space-y-2"><span class="text-xs font-semibold text-[#5E6D64]">Active Stations Online</span><div class="font-jakarta text-2xl font-extrabold text-[#14231B] tabular-nums">' + kpi.onlineStations + ' / ' + kpi.totalStations + '</div><span class="inline-flex rounded-full px-2.5 py-0.5 text-[11px] font-bold bg-[#E9F4EC] text-[#14532D]">' + (kpi.onlineStations > 0 ? 'Live heartbeat active' : 'Awaiting heartbeat') + '</span></div>' +
        '<div class="bg-white rounded-2xl border ' + (kpi.criticalBins > 0 ? 'border-[#F7CBC5]' : 'border-[#E5EAE4]') + ' p-5 space-y-2"><span class="text-xs font-semibold text-[#5E6D64]">Critical Bins (≥80%)</span><div class="font-jakarta text-2xl font-extrabold tabular-nums ' + (kpi.criticalBins > 0 ? 'text-[#B93832]' : 'text-[#14231B]') + '">' + kpi.criticalBins + '</div><span class="inline-flex rounded-full px-2.5 py-0.5 text-[11px] font-bold ' + (kpi.criticalBins > 0 ? 'bg-[#FFF0EE] text-[#B93832]' : 'bg-[#E9F4EC] text-[#14532D]') + '">' + (kpi.criticalBins > 0 ? 'Emptying required' : 'All compartments healthy') + '</span></div>' +
        '<div class="bg-white rounded-2xl border border-[#E5EAE4] p-5 space-y-2"><span class="text-xs font-semibold text-[#5E6D64]">AI Events Logged</span><div class="font-jakarta text-2xl font-extrabold text-[#14231B] tabular-nums">' + (isAdmin ? kpi.eventsLogged.toLocaleString() : '—') + '</div><span class="inline-flex rounded-full px-2.5 py-0.5 text-[11px] font-bold bg-[#EEF5F0] text-[#14532D]">' + (isAdmin ? (kpi.avgConfidence != null ? 'Avg ' + kpi.avgConfidence + '% AI confidence' : 'Awaiting drop events') : 'Field dispatch view') + '</span></div>' +
        '<div class="bg-white rounded-2xl border border-[#E5EAE4] p-5 space-y-2"><span class="text-xs font-semibold text-[#5E6D64]">Sensor Health</span><div class="font-jakarta text-2xl font-extrabold text-[#14231B] tabular-nums">' + kpi.activeToF + ' / ' + kpi.totalBins + '</div><span class="inline-flex rounded-full px-2.5 py-0.5 text-[11px] font-bold ' + (kpi.offlineOrNa > 0 ? 'bg-[#FFF6E4] text-[#9A6310]' : 'bg-[#E9F4EC] text-[#14532D]') + '">' + (kpi.totalBins === 0 ? 'No bins configured' : (kpi.offlineOrNa > 0 ? kpi.offlineOrNa + ' offline / N/A' : 'All sensors reporting')) + '</span></div>' +
      '</section>' +
      '<section class="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start mt-5">' +
        '<div class="lg:col-span-7 min-w-0">' + telemetryHtml + '</div>' +
        '<div class="lg:col-span-5 min-w-0 space-y-5">' + urgentWidget + eventsWidget + '</div>' +
      '</section>'
    );
  }

  function renderPriorityQueue() {
    var scoped = getScopedStations();
    var urgent = [];
    scoped.forEach(function(st) {
      COMPARTMENTS.forEach(function(cat) {
        var fill = st.fill_levels ? st.fill_levels[cat] : null;
        var hasErr = (st.sensor_error_categories || []).indexOf(cat) !== -1;
        if (!hasErr && typeof fill === 'number' && fill >= 80) {
          urgent.push({ station_id: st.station_id, station_name: st.name, category: cat, fill: fill, updated_at: st.updated_at });
        }
      });
    });
    urgent.sort(function(a, b) { return b.fill - a.fill; });

    return (
      '<div class="space-y-4">' +
        '<div class="bg-white rounded-2xl border border-[#E5EAE4] p-5 flex flex-wrap items-center justify-between gap-3">' +
          '<div><h2 class="font-jakarta text-base font-bold text-[#14231B]">Collection Priority Queue</h2><p class="text-xs text-[#617067] m-0">Sorted by fill percentage descending — immediate servicing required (≥80%)</p></div>' +
          '<span class="text-xs font-semibold px-3 py-1.5 rounded-full bg-[#FFF0EE] text-[#B93832] border border-[#FADAD7] font-mono">' + urgent.length + ' Critical Bins</span>' +
        '</div>' +
        (urgent.length === 0
          ? '<div class="bg-white rounded-2xl border border-[#E5EAE4] p-10 text-center"><h3 class="font-jakarta text-sm font-bold text-[#14231B]">No Urgent Bins</h3><p class="text-xs text-[#617067] mt-1">All monitored bins in your work area are below the 80% threshold.</p></div>'
          : '<div class="space-y-3">' + urgent.map(function(u, idx) {
              return '<div class="bg-white rounded-2xl border border-[#FADAD7] p-5 flex flex-col md:flex-row md:items-center justify-between gap-4">' +
                '<div class="space-y-1.5 flex-1">' +
                  '<div class="flex flex-wrap items-center gap-2">' +
                    '<span class="w-6 h-6 rounded-full bg-[#FFF0EE] text-[#B93832] font-mono font-bold text-xs grid place-items-center">#' + (idx + 1) + '</span>' +
                    '<strong class="font-jakarta text-sm text-[#14231B]">' + esc(u.station_name) + '</strong>' +
                    '<span class="font-mono text-xs bg-[#EFF2EF] px-2 py-0.5 rounded text-[#65736A]">' + esc(u.station_id) + '</span>' +
                  '</div>' +
                  '<div class="max-w-md space-y-1">' +
                    '<div class="flex justify-between text-xs"><span class="font-semibold">' + esc(CAT_META[u.category].label) + '</span><span class="font-mono font-bold text-[#B93832]">' + Math.round(u.fill) + '%</span></div>' +
                    '<div class="h-2 rounded-full bg-[#E5ECE6] overflow-hidden"><div class="h-full rounded-full bg-[#C84F49]" style="width:' + Math.min(100, Math.round(u.fill)) + '%"></div></div>' +
                  '</div>' +
                '</div>' +
                '<button type="button" data-quick-empty="' + esc(u.station_id) + '|' + esc(u.category) + '" class="h-9 px-4 rounded-full bg-[#C84F49] hover:bg-[#A63D38] text-white text-xs font-semibold shrink-0">Record Emptying</button>' +
              '</div>';
            }).join('') + '</div>') +
      '</div>'
    );
  }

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
      return '<button type="button" data-beh-range="' + pair[0] + '" class="rounded-full px-3 py-1 text-xs font-semibold transition-colors ' +
        (act ? 'bg-[#14532D] text-white' : 'text-[#55655C] hover:text-[#14532D]') + '">' + pair[1] + '</button>';
    }).join('');

    var headerBar =
      '<section class="bg-white rounded-2xl border border-[#E5EAE4] px-5 py-4 flex flex-col md:flex-row md:items-center justify-between gap-4">' +
        '<div><div class="flex flex-wrap items-center gap-2"><h2 class="font-jakarta text-base sm:text-lg font-extrabold text-[#14231B]">Student Sorting Behavior Analytics</h2><span class="rounded-full bg-[#F3F8F4] border border-[#D8E8DD] px-2.5 py-0.5 text-[11px] font-semibold text-[#14532D]">' + esc(scopeLabel) + '</span></div><p class="text-xs text-[#617067] mt-0.5 m-0">Evaluates student sorting accuracy, stream contamination, and mis-sorting habits from verified drop events.</p></div>' +
        '<div class="flex flex-wrap items-center gap-2.5">' +
          '<div class="inline-flex items-center rounded-full bg-[#F4F7F4] border border-[#E2EAE2] p-1 gap-0.5">' + rangeBtns + '</div>' +
          '<button type="button" id="beh-export-csv" class="h-9 px-3.5 rounded-full border border-[#DCE5DC] bg-white hover:bg-[#F3F7F4] text-xs font-semibold text-[#14532D]">Export CSV</button>' +
        '</div>' +
      '</section>';

    if (!d) {
      return headerBar + '<div class="mt-4 bg-white rounded-2xl border border-[#E5EAE4] p-10 text-center text-xs text-[#617067]">Loading behavioral analytics...</div>';
    }

    var accStr = d.sorting_accuracy_pct != null ? d.sorting_accuracy_pct.toFixed(1) + '%' : '—';
    var confStr = d.avg_ai_confidence_pct != null ? d.avg_ai_confidence_pct.toFixed(1) + '%' : '—';
    var contamCls = d.contamination_rate_pct == null ? 'bg-[#F3F6F3] text-[#65736A]'
      : (d.contamination_rate_pct <= 15 ? 'bg-[#E9F4EC] text-[#14532D]' : (d.contamination_rate_pct <= 30 ? 'bg-[#FFF6E4] text-[#9A6310]' : 'bg-[#FFF0EE] text-[#B93832]'));

    // Confusion Matrix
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
        return '<td class="py-2.5 px-2 text-center rounded-xl tabular-nums text-xs ' + cls + '">' + cnt + '</td>';
      }).join('');
      return '<tr><td class="py-2 px-2 font-semibold text-[#14231B] whitespace-nowrap"><span class="inline-flex items-center gap-1.5"><span class="w-2 h-2 rounded-full" style="background:' + CAT_META[r].color + '"></span>' + CAT_META[r].label + '</span></td>' + cells + '</tr>';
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

    var evRows = visEvs.slice(0, 15).map(function(ev) {
      var conf = ev.confidence <= 1 ? Math.round(ev.confidence * 100) : Math.round(ev.confidence);
      var badge = ev.is_correct_sort === true
        ? '<span class="px-2.5 py-0.5 rounded-full text-[11px] font-semibold bg-[#E9F4EC] text-[#14532D]">Correct Sort</span>'
        : (ev.is_correct_sort === false
          ? '<span class="px-2.5 py-0.5 rounded-full text-[11px] font-semibold bg-[#FFF0EE] text-[#B93832]">Sorting Error</span>'
          : '<span class="px-2.5 py-0.5 rounded-full text-[11px] font-semibold bg-[#F3F6F3] text-[#617067]">Recorded</span>');
      return '<tr class="hover:bg-[#F4F8F5]/70"><td class="py-2.5 px-3 text-[#617067] tabular-nums">' + (ev.timestamp ? new Date(ev.timestamp).toLocaleString([], { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' }) : '—') + '</td><td class="py-2.5 px-3 font-mono font-semibold text-[#14231B]">' + esc(ev.station_id) + '</td><td class="py-2.5 px-3 font-medium">' + esc(fmtCat(ev.waste_category)) + '</td><td class="py-2.5 px-3 text-[#55655C]">' + esc(fmtCat(ev.dropped_in_bin)) + '</td><td class="py-2.5 px-3 font-semibold tabular-nums">' + conf + '%</td><td class="py-2.5 px-3">' + badge + '</td></tr>';
    }).join('');

    return (
      '<div class="space-y-5">' +
        headerBar +
        '<section class="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4">' +
          '<div class="bg-white rounded-2xl border border-[#E5EAE4] p-5 space-y-2"><span class="text-xs font-semibold text-[#5E6D64]">Student Sorting Accuracy</span><div class="flex items-baseline gap-2"><span class="font-jakarta text-2xl font-extrabold text-[#14231B] tabular-nums">' + accStr + '</span><span class="text-xs text-[#617067]">' + (d.evaluated_drops > 0 ? d.correct_sorts + '/' + d.evaluated_drops + ' correct' : 'no verified drops') + '</span></div><span class="inline-flex rounded-full px-2.5 py-0.5 text-[11px] font-bold ' + contamCls + '">' + (d.contamination_rate_pct != null ? d.contamination_rate_pct.toFixed(1) + '% contamination' : 'Awaiting drops') + '</span></div>' +
          '<div class="bg-white rounded-2xl border border-[#E5EAE4] p-5 space-y-2"><span class="text-xs font-semibold text-[#5E6D64]">Clean Recyclables Diversion</span><div class="flex items-baseline gap-2"><span class="font-jakarta text-2xl font-extrabold text-[#14231B] tabular-nums">' + (d.clean_diversion_rate_pct || 0).toFixed(1) + '%</span><span class="text-xs text-[#617067]">' + (d.clean_recyclables_count || 0) + ' clean items</span></div><span class="inline-flex rounded-full px-2.5 py-0.5 text-[11px] font-semibold bg-[#F3F8F4] text-[#14532D]">Est. ' + (d.estimated_diverted_mass_kg || 0).toFixed(2) + ' kg · ' + (d.estimated_co2e_saved_kg || 0).toFixed(2) + ' kg CO₂e</span></div>' +
          '<div class="bg-white rounded-2xl border border-[#E5EAE4] p-5 space-y-2"><span class="text-xs font-semibold text-[#5E6D64]">Total Verified Disposals</span><div class="flex items-baseline gap-2"><span class="font-jakarta text-2xl font-extrabold text-[#14231B] tabular-nums">' + (d.total_drops || 0).toLocaleString() + '</span><span class="text-xs text-[#617067]">' + esc((d.range_label || '').toLowerCase()) + '</span></div><span class="inline-flex rounded-full px-2.5 py-0.5 text-[11px] font-semibold bg-[#F4F7F4] text-[#4B5B52]">' + (d.peak_hour_label ? 'Peak ' + esc(d.peak_hour_label) + ' (' + d.peak_hour_count + ')' : 'No peak activity yet') + '</span></div>' +
          '<div class="bg-white rounded-2xl border border-[#E5EAE4] p-5 space-y-2"><span class="text-xs font-semibold text-[#5E6D64]">AI Verification Reliability</span><div class="flex items-baseline gap-2"><span class="font-jakarta text-2xl font-extrabold text-[#14231B] tabular-nums">' + confStr + '</span><span class="text-xs text-[#617067]">avg confidence</span></div><span class="inline-flex rounded-full px-2.5 py-0.5 text-[11px] font-semibold bg-[#FFF6E4] text-[#9A6310]">' + (d.high_confidence_errors || 0) + ' clear mistakes · ' + (d.low_confidence_drops || 0) + ' ambiguous</span></div>' +
        '</section>' +
        '<section class="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start">' +
          '<div class="lg:col-span-7 bg-white rounded-2xl border border-[#E5EAE4] p-5 space-y-4">' +
            '<div><h3 class="font-jakarta text-sm sm:text-base font-bold text-[#14231B]">Student Mistake Matrix (AI Predicted vs. Actual Bin)</h3><p class="text-xs text-[#617067] m-0">Green diagonal = correct sorts. Highlighted off-diagonal cells show recurring student mistakes.</p></div>' +
            '<div class="overflow-x-auto"><table class="w-full border-separate border-spacing-1.5 text-xs"><thead><tr><th class="text-left py-1.5 px-2 text-[11px] text-[#617067]">Predicted ↓ / Bin →</th><th class="text-center py-1.5 px-2 text-[11px]">Plastic</th><th class="text-center py-1.5 px-2 text-[11px]">Paper</th><th class="text-center py-1.5 px-2 text-[11px]">Metal</th><th class="text-center py-1.5 px-2 text-[11px]">General</th></tr></thead><tbody>' + matrixRows + '</tbody></table></div>' +
            '<div class="pt-3 border-t border-[#EFF3EE] space-y-2"><span class="text-xs font-bold text-[#14231B]">Top Student Mis-Sorting Patterns</span>' + mistakesHtml + '</div>' +
          '</div>' +
          '<div class="lg:col-span-5 bg-white rounded-2xl border border-[#E5EAE4] p-5 space-y-3.5">' +
            '<div><h3 class="font-jakarta text-sm sm:text-base font-bold text-[#14231B]">Stream Volume &amp; Accuracy</h3><p class="text-xs text-[#617067] m-0">Share of total volume and sorting accuracy per category.</p></div>' +
            streamsHtml +
          '</div>' +
        '</section>' +
        '<section class="bg-white rounded-2xl border border-[#E5EAE4] p-5 space-y-4">' +
          '<div class="flex flex-wrap items-center justify-between gap-2">' +
            '<div><h3 class="font-jakarta text-sm sm:text-base font-bold text-[#14231B]">Verified Drop Events Audit Log</h3><p class="text-xs text-[#617067] m-0">Confirmed by AI waste classification and physical IR break-beam sensors.</p></div>' +
            '<div class="inline-flex rounded-full bg-[#F4F7F4] border border-[#E2EAE2] p-1 gap-1">' +
              '<button type="button" data-beh-evfilter="all" class="rounded-full px-3 py-1 text-xs font-semibold ' + (state.behaviorEventFilter === 'all' ? 'bg-[#14532D] text-white' : 'text-[#55655C]') + '">All (' + allEvs.length + ')</button>' +
              '<button type="button" data-beh-evfilter="errors" class="rounded-full px-3 py-1 text-xs font-semibold ' + (state.behaviorEventFilter === 'errors' ? 'bg-[#C84F49] text-white' : 'text-[#55655C]') + '">Errors Only (' + errCount + ')</button>' +
            '</div>' +
          '</div>' +
          (visEvs.length === 0
            ? '<div class="rounded-xl border border-dashed border-[#DCE5DC] py-8 text-center text-xs text-[#617067]">No matching drop events in this window.</div>'
            : '<div class="overflow-x-auto"><table class="w-full text-left text-xs"><thead class="bg-[#F7F9F6] text-[#5E6D64] font-semibold border-y border-[#E5EAE4]"><tr><th class="py-2.5 px-3">Timestamp</th><th class="py-2.5 px-3">Station</th><th class="py-2.5 px-3">AI Classification</th><th class="py-2.5 px-3">Deposited Bin</th><th class="py-2.5 px-3">Confidence</th><th class="py-2.5 px-3">Evaluation</th></tr></thead><tbody class="divide-y divide-[#EEF2EE]">' + evRows + '</tbody></table></div>') +
        '</section>' +
      '</div>'
    );
  }

  function renderStaffAreas() {
    var sel = state.janitors.find(function(j) { return j.user_id === state.selectedJanitorId; }) || null;
    var onCampus = state.janitorStations.filter(function(s) { return s.campus_zone !== 'OFF_CAMPUS'; });
    var offCampus = state.janitorStations.filter(function(s) { return s.campus_zone === 'OFF_CAMPUS'; });

    var migrationBanner = state.janitorMigrationReq
      ? '<div class="rounded-2xl border border-[#FDE8BF] bg-[#FFF6E4] px-4 py-3 text-xs text-[#9A6310]"><strong>Supabase Migration Needed:</strong> ' + esc(state.janitorMigrationHint) + '</div>'
      : '';

    var roster = state.janitors.map(function(j) {
      var isSel = j.user_id === state.selectedJanitorId;
      var isCustom = j.assignment_mode === 'CUSTOM';
      return '<button type="button" data-select-janitor="' + esc(j.user_id) + '" class="w-full text-left rounded-xl border p-3 transition-colors space-y-1 ' +
        (isSel ? 'border-[#14532D] bg-[#F3F8F4]' : 'border-[#E8EEE8] bg-white hover:bg-[#FAFBF9]') + '">' +
        '<div class="flex items-center justify-between gap-2"><span class="text-xs font-bold text-[#14231B] truncate">' + esc(j.full_name) + '</span><span class="rounded-full px-2 py-0.5 text-[10px] font-bold uppercase ' + (j.is_active ? 'bg-[#E9F4EC] text-[#14532D]' : 'bg-[#F3F4F6] text-[#6B7280]') + '">' + (j.is_active ? 'Active' : 'Inactive') + '</span></div>' +
        (j.email ? '<div class="text-[11px] text-[#617067] truncate">' + esc(j.email) + '</div>' : '') +
        '<div><span class="inline-flex rounded-full px-2 py-0.5 text-[10px] font-semibold border ' + (isCustom ? 'bg-[#EEF5F0] text-[#14532D] border-[#CBE4D3]' : 'bg-[#FFF6E4] text-[#9A6310] border-[#FDE8BF]') + '">' +
          (isCustom ? 'Custom · ' + j.assigned_station_codes.length + ' Station(s)' : 'Default · On-Campus Only (' + j.effective_station_count + ')') + '</span></div>' +
      '</button>';
    }).join('');

    function renderZoneBoxes(list, accentBorder) {
      if (!list.length) return '<p class="text-xs text-[#617067] italic">No stations in this zone yet.</p>';
      return '<div class="grid grid-cols-1 sm:grid-cols-2 gap-2.5">' + list.map(function(st) {
        var checked = state.janitorDraftCodes.indexOf(st.station_code) !== -1;
        return '<label class="flex items-start gap-3 rounded-xl border p-3 cursor-pointer ' + (checked ? accentBorder : 'border-[#E5EAE4] bg-white') + '">' +
          '<input type="checkbox" data-janitor-station="' + esc(st.station_code) + '"' + (checked ? ' checked' : '') + ' class="mt-0.5 h-4 w-4 accent-[#14532D]" />' +
          '<div class="min-w-0"><div class="text-xs font-bold text-[#14231B] truncate">' + esc(st.station_name) + '</div><div class="text-[11px] text-[#617067] truncate"><span class="font-mono">' + esc(st.station_code) + '</span>' + (st.location_name ? ' · ' + esc(st.location_name) : '') + '</div></div>' +
        '</label>';
      }).join('') + '</div>';
    }

    return (
      '<div class="space-y-5">' +
        '<section class="bg-white rounded-2xl border border-[#E5EAE4] px-5 py-4 flex flex-wrap items-center justify-between gap-3">' +
          '<div><h2 class="font-jakarta text-base sm:text-lg font-extrabold text-[#14231B]">Janitor Work-Area Assignments</h2><p class="text-xs text-[#617067] m-0">Unassigned janitors default to On-Campus stations only. Off-Campus stations remain blocked unless explicitly assigned.</p></div>' +
          '<button type="button" id="janitors-refresh-btn" class="h-9 px-3.5 rounded-full border border-[#DCE5DC] bg-white hover:bg-[#F3F7F4] text-xs font-semibold text-[#14532D]">Refresh</button>' +
        '</section>' +
        migrationBanner +
        (state.janitors.length === 0
          ? '<div class="bg-white rounded-2xl border border-[#E5EAE4] p-10 text-center text-xs text-[#617067]">No JANITOR accounts found yet.</div>'
          : '<div class="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start">' +
              '<div class="lg:col-span-4 bg-white rounded-2xl border border-[#E5EAE4] p-4 space-y-2"><div class="text-xs font-bold text-[#14231B] pb-1 border-b border-[#EFF3EE]">Janitor Staff (' + state.janitors.length + ')</div>' + roster + '</div>' +
              '<div class="lg:col-span-8 bg-white rounded-2xl border border-[#E5EAE4] p-5 space-y-4">' +
                (sel
                  ? '<div class="flex flex-wrap items-center justify-between gap-2 pb-3 border-b border-[#EFF3EE]"><div><h3 class="font-jakarta text-sm sm:text-base font-bold text-[#14231B]">Work Area for ' + esc(sel.full_name) + '</h3><p class="text-xs text-[#617067] m-0">' + (state.janitorDraftCodes.length === 0 ? 'Unassigned mode: covers all On-Campus stations and blocks Off-Campus.' : 'Custom mode: strictly limited to ' + state.janitorDraftCodes.length + ' selected station(s).') + '</p></div><div class="flex flex-wrap gap-1.5"><button type="button" id="jan-sel-oncampus" class="rounded-full border border-[#DCE5DC] bg-[#F8FAF8] px-3 py-1 text-[11px] font-semibold text-[#14532D]">Select On-Campus</button><button type="button" id="jan-sel-all" class="rounded-full border border-[#DCE5DC] bg-[#F8FAF8] px-3 py-1 text-[11px] font-semibold text-[#14532D]">Select All</button><button type="button" id="jan-reset-def" class="rounded-full border border-[#E5EAE4] bg-white px-3 py-1 text-[11px] font-semibold text-[#617067]">Reset Default</button></div></div>' +
                    '<div class="space-y-2"><div class="text-xs font-bold text-[#14532D]">On-Campus Stations (' + onCampus.length + ')</div>' + renderZoneBoxes(onCampus, 'border-[#14532D] bg-[#F3F8F4]') + '</div>' +
                    '<div class="space-y-2 pt-2 border-t border-[#EFF3EE]"><div class="text-xs font-bold text-[#9A6310]">Off-Campus / External Stations (' + offCampus.length + ')</div>' + renderZoneBoxes(offCampus, 'border-[#C48419] bg-[#FFF8EB]') + '</div>' +
                    '<div class="pt-3 border-t border-[#EFF3EE] flex justify-end"><button type="button" id="jan-save-btn" class="h-10 px-5 rounded-full bg-[#14532D] hover:bg-[#0F3F22] text-white text-xs font-semibold">Save Work Area</button></div>'
                  : '') +
              '</div>' +
            '</div>') +
      '</div>'
    );
  }

  function renderStationManagement() {
    var rows = state.adminStations.map(function(st) {
      var flCount = (st.floors || []).length;
      var areaCount = (st.floors || []).reduce(function(s, f) { return s + (f.disposal_areas || []).length; }, 0);
      var binCount = (st.bins || []).length;
      var zoneBadge = st.campus_zone === 'OFF_CAMPUS'
        ? '<span class="rounded-full px-2 py-0.5 text-[10px] font-bold uppercase bg-[#FFF6E4] text-[#9A6310] border border-[#FDE8BF]">Off-Campus</span>'
        : '<span class="rounded-full px-2 py-0.5 text-[10px] font-bold uppercase bg-[#EEF5F0] text-[#14532D] border border-[#CBE4D3]">On-Campus</span>';
      return '<tr class="hover:bg-[#F9FAFB]">' +
        '<td class="px-5 py-3.5"><div class="flex items-center gap-3">' +
          (st.image_url ? '<img src="' + esc(st.image_url) + '" alt="" class="h-10 w-14 rounded-lg object-cover border border-[#E5E7EB]" />' : '<div class="h-10 w-14 rounded-lg bg-[#F3F6F3] border border-dashed border-[#D1DDD3] grid place-items-center text-[10px] text-[#8B9A91]">No photo</div>') +
          '<div><div class="font-semibold text-[#14231B]">' + esc(st.station_name) + '</div><div class="text-xs font-mono text-[#6B7280]">' + esc(st.station_code) + '</div></div>' +
        '</div></td>' +
        '<td class="px-5 py-3.5"><div class="flex items-center gap-1.5 text-xs">' + esc(st.location_name || 'Unset') + ' ' + zoneBadge + '</div><div class="text-[11px] text-[#6B7280] mt-0.5">' + (st.latitude != null && st.longitude != null ? st.latitude.toFixed(5) + ', ' + st.longitude.toFixed(5) : 'No GPS') + '</div></td>' +
        '<td class="px-5 py-3.5"><span class="rounded-lg bg-[#F0FDF4] px-2.5 py-1 text-xs font-semibold text-[#176B45]">' + flCount + 'F · ' + areaCount + 'A · ' + binCount + 'B</span></td>' +
        '<td class="px-5 py-3.5"><span class="rounded-full px-2.5 py-0.5 text-xs font-semibold ' + (st.is_active ? 'bg-[#DCFCE7] text-[#166534]' : 'bg-[#F3F4F6] text-[#6B7280]') + '">' + (st.is_active ? 'Active' : 'Inactive') + '</span></td>' +
        '<td class="px-5 py-3.5 text-right"><div class="inline-flex gap-2"><button type="button" data-edit-station="' + esc(st.station_code) + '" class="rounded-lg border border-[#E5E7EB] bg-white hover:bg-[#F3F4F6] px-3 py-1.5 text-xs font-semibold">Edit</button><a href="/stations/' + encodeURIComponent(st.station_code) + '" target="_blank" class="rounded-lg border border-[#E5E7EB] bg-white hover:bg-[#F0FDF4] px-2.5 py-1.5 text-xs font-semibold text-[#176B45]">View</a></div></td>' +
      '</tr>';
    }).join('');

    return (
      '<div class="space-y-5">' +
        '<div class="bg-white rounded-2xl border border-[#E5EAE4] px-5 py-4 flex flex-wrap items-center justify-between gap-3">' +
          '<div><h2 class="font-jakarta text-base sm:text-lg font-extrabold text-[#14231B]">Station &amp; Hierarchy Registry</h2><p class="text-xs text-[#617067] m-0">Manage stations, campus zones (On-Campus / Off-Campus), floors, disposal areas, photos, and bins.</p></div>' +
          '<div class="flex items-center gap-2">' +
            '<button type="button" id="st-refresh-btn" class="h-9 px-3.5 rounded-full border border-[#DCE5DC] bg-white text-xs font-semibold text-[#14532D]">Refresh</button>' +
            '<button type="button" id="st-new-btn" class="h-9 px-4 rounded-full bg-[#14532D] hover:bg-[#0F3F22] text-white text-xs font-semibold">+ New Station</button>' +
          '</div>' +
        '</div>' +
        '<div class="bg-white rounded-2xl border border-[#E5EAE4] overflow-hidden">' +
          (state.adminStations.length === 0
            ? '<div class="py-12 text-center text-xs text-[#617067]">No stations loaded yet. Click Refresh or + New Station.</div>'
            : '<div class="overflow-x-auto"><table class="w-full text-left text-xs"><thead class="border-b border-[#E5E7EB] bg-[#F7F8F4] text-[#6B7280] uppercase"><tr><th class="px-5 py-3">Station</th><th class="px-5 py-3">Location &amp; Zone</th><th class="px-5 py-3">Hierarchy</th><th class="px-5 py-3">Status</th><th class="px-5 py-3 text-right">Actions</th></tr></thead><tbody class="divide-y divide-[#E5E7EB]">' + rows + '</tbody></table></div>') +
        '</div>' +
      '</div>'
    );
  }

  function renderDisposalHistory() {
    var evs = getScopedEvents();
    var rows = evs.map(function(ev) {
      var conf = ev.confidence <= 1 ? Math.round(ev.confidence * 100) : Math.round(ev.confidence);
      var badge = ev.is_correct_sort === true
        ? '<span class="px-2 py-0.5 rounded-full text-[11px] font-semibold bg-[#E9F4EC] text-[#14532D]">Correct Sort</span>'
        : (ev.is_correct_sort === false
          ? '<span class="px-2 py-0.5 rounded-full text-[11px] font-semibold bg-[#FFF0EE] text-[#B93832]">Sorting Error</span>'
          : '<span class="px-2 py-0.5 rounded-full text-[11px] font-semibold bg-[#F3F6F3] text-[#617067]">Recorded</span>');
      return '<tr class="hover:bg-[#F4F8F5]/70"><td class="py-2.5 px-3 font-mono text-[11px] text-[#617067]">' + (ev.timestamp ? new Date(ev.timestamp).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' }) : '—') + '</td><td class="py-2.5 px-3 font-mono font-semibold">' + esc(ev.station_id) + '</td><td class="py-2.5 px-3 font-medium">' + esc(fmtCat(ev.waste_category)) + '</td><td class="py-2.5 px-3 text-[#55655C]">' + esc(fmtCat(ev.dropped_in_bin)) + '</td><td class="py-2.5 px-3 font-mono font-semibold">' + conf + '%</td><td class="py-2.5 px-3">' + badge + '</td></tr>';
    }).join('');

    return (
      '<section class="bg-white rounded-2xl border border-[#E5EAE4] p-5 space-y-4">' +
        '<div><h2 class="font-jakarta text-base font-bold text-[#14231B]">AI Verified Waste Disposal Log</h2><p class="text-xs text-[#617067] m-0">Confirmed via AI classification and physical IR break-beam sensors.</p></div>' +
        (evs.length === 0
          ? '<div class="py-8 text-center text-xs text-[#617067]">No waste drop events recorded yet.</div>'
          : '<div class="overflow-x-auto"><table class="w-full text-left text-xs"><thead class="bg-[#F7F9F6] text-[#5E6D64] border-y border-[#E5EAE4]"><tr><th class="py-2.5 px-3">Timestamp</th><th class="py-2.5 px-3">Station</th><th class="py-2.5 px-3">AI Prediction</th><th class="py-2.5 px-3">Deposited In</th><th class="py-2.5 px-3">Confidence</th><th class="py-2.5 px-3">Result</th></tr></thead><tbody class="divide-y divide-[#EEF2EE]">' + rows + '</tbody></table></div>') +
      '</section>'
    );
  }

  function renderStationModal() {
    var modal = document.getElementById('station-crud-modal');
    if (!modal) return;
    if (!state.stationModalMode || !state.stationForm) {
      modal.classList.add('hidden');
      modal.innerHTML = '';
      return;
    }
    var f = state.stationForm;
    var catOpts = state.wasteCategories.map(function(c) {
      return '<option value="' + esc(c.category_id) + '">' + esc(c.category_name) + '</option>';
    }).join('');

    var binsHtml = (f.bins || []).map(function(b, idx) {
      return '<div class="flex flex-wrap items-center gap-2 p-2.5 rounded-xl border border-[#E5EAE4] bg-[#FAFBF9]">' +
        '<select data-bin-cat="' + idx + '" class="h-8 px-2 rounded-lg border border-[#D1D5DB] bg-white text-xs">' +
          state.wasteCategories.map(function(c) {
            return '<option value="' + esc(c.category_id) + '"' + (c.category_id === b.category_id ? ' selected' : '') + '>' + esc(c.category_name) + '</option>';
          }).join('') +
        '</select>' +
        '<input type="number" min="1" data-bin-cap="' + idx + '" value="' + esc(b.capacity_liters || 60) + '" class="w-20 h-8 px-2 rounded-lg border border-[#D1D5DB] text-xs" placeholder="Liters" />' +
        '<span class="text-[11px] text-[#617067]">L</span>' +
        '<button type="button" data-del-bin="' + idx + '" class="ml-auto text-xs font-semibold text-[#C84F49]">Remove</button>' +
      '</div>';
    }).join('');

    modal.innerHTML =
      '<div class="fixed inset-0 z-[1100] flex items-center justify-center bg-black/50 p-4">' +
        '<form id="st-modal-form" class="w-full max-w-2xl max-h-[90vh] flex flex-col rounded-2xl bg-white border border-[#DCE5DC] shadow-2xl overflow-hidden">' +
          '<div class="px-6 py-4 bg-[#F7F8F4] border-b border-[#E5E7EB] flex items-center justify-between"><h3 class="font-jakarta text-base font-bold text-[#14231B]">' + (state.stationModalMode === 'create' ? 'Create Station' : 'Edit Station: ' + esc(state.editingCode)) + '</h3><button type="button" id="st-modal-close" class="text-sm text-[#617067]">✕</button></div>' +
          '<div class="p-6 overflow-y-auto space-y-4 text-xs">' +
            '<div class="grid grid-cols-1 sm:grid-cols-2 gap-3">' +
              '<div><label class="block font-semibold mb-1">Station Code *</label><input id="st-f-code" required ' + (state.stationModalMode === 'edit' ? 'disabled' : '') + ' value="' + esc(f.station_code) + '" class="w-full h-9 px-3 rounded-xl border border-[#D1D5DB] disabled:bg-[#F3F4F6]" /></div>' +
              '<div><label class="block font-semibold mb-1">Station Name *</label><input id="st-f-name" required value="' + esc(f.station_name) + '" class="w-full h-9 px-3 rounded-xl border border-[#D1D5DB]" /></div>' +
              '<div><label class="block font-semibold mb-1">Location Name *</label><input id="st-f-loc" required value="' + esc(f.location_name) + '" class="w-full h-9 px-3 rounded-xl border border-[#D1D5DB]" /></div>' +
              '<div><label class="block font-semibold mb-1">Campus Area Zone *</label><select id="st-f-zone" class="w-full h-9 px-3 rounded-xl border border-[#D1D5DB] bg-white"><option value="ON_CAMPUS"' + (f.campus_zone !== 'OFF_CAMPUS' ? ' selected' : '') + '>On-Campus (Default Janitor Coverage)</option><option value="OFF_CAMPUS"' + (f.campus_zone === 'OFF_CAMPUS' ? ' selected' : '') + '>Off-Campus (Requires Explicit Assignment)</option></select></div>' +
              '<div><label class="block font-semibold mb-1">Latitude</label><input id="st-f-lat" value="' + esc(f.latitude) + '" placeholder="24.7961" class="w-full h-9 px-3 rounded-xl border border-[#D1D5DB]" /></div>' +
              '<div><label class="block font-semibold mb-1">Longitude</label><input id="st-f-lng" value="' + esc(f.longitude) + '" placeholder="120.9967" class="w-full h-9 px-3 rounded-xl border border-[#D1D5DB]" /></div>' +
            '</div>' +
            '<div><label class="block font-semibold mb-1">Description</label><input id="st-f-desc" value="' + esc(f.description) + '" class="w-full h-9 px-3 rounded-xl border border-[#D1D5DB]" /></div>' +
            '<div class="flex flex-wrap items-center gap-3">' +
              '<label class="inline-flex items-center gap-2 font-semibold"><input id="st-f-active" type="checkbox"' + (f.is_active ? ' checked' : '') + ' class="h-4 w-4 accent-[#14532D]" /> Station is Active</label>' +
              '<label class="ml-auto inline-flex items-center gap-2 rounded-full border border-[#DCE5DC] px-3 py-1.5 font-semibold text-[#14532D] cursor-pointer hover:bg-[#F3F8F4]">Upload Photo<input id="st-f-photo" type="file" accept="image/jpeg,image/png,image/webp" class="hidden" /></label>' +
            '</div>' +
            (f.image_url ? '<div class="text-[11px] text-[#14532D]">Photo attached: <span class="font-mono">' + esc(f.image_url.slice(0, 60)) + '...</span></div>' : '') +
            '<div class="space-y-2 pt-2 border-t border-[#EFF3EE]">' +
              '<div class="flex items-center justify-between"><span class="font-bold">Configured Bins (1F · Main Area)</span><button type="button" id="st-add-bin" class="rounded-full bg-[#EEF5F0] text-[#14532D] px-3 py-1 font-semibold">+ Add Bin</button></div>' +
              '<div class="space-y-2">' + (binsHtml || '<p class="text-[#617067]">Add at least one bin.</p>') + '</div>' +
            '</div>' +
          '</div>' +
          '<div class="px-6 py-4 bg-white border-t border-[#E5E7EB] flex justify-end gap-2"><button type="button" id="st-modal-cancel" class="h-9 px-4 rounded-full border border-[#DCE5DC] text-xs font-semibold">Cancel</button><button type="submit" class="h-9 px-5 rounded-full bg-[#14532D] text-white text-xs font-semibold">Save Station</button></div>' +
        '</form>' +
      '</div>';
    modal.classList.remove('hidden');

    var closeFn = function() { state.stationModalMode = null; state.stationForm = null; renderStationModal(); };
    document.getElementById('st-modal-close').onclick = closeFn;
    document.getElementById('st-modal-cancel').onclick = closeFn;

    function syncFormDraft() {
      if (!state.stationForm) return;
      var codeEl = document.getElementById('st-f-code');
      var nameEl = document.getElementById('st-f-name');
      var locEl = document.getElementById('st-f-loc');
      var zoneEl = document.getElementById('st-f-zone');
      var latEl = document.getElementById('st-f-lat');
      var lngEl = document.getElementById('st-f-lng');
      var descEl = document.getElementById('st-f-desc');
      var actEl = document.getElementById('st-f-active');
      if (codeEl && state.stationModalMode === 'create') state.stationForm.station_code = codeEl.value;
      if (nameEl) state.stationForm.station_name = nameEl.value;
      if (locEl) state.stationForm.location_name = locEl.value;
      if (zoneEl) state.stationForm.campus_zone = zoneEl.value;
      if (latEl) state.stationForm.latitude = latEl.value;
      if (lngEl) state.stationForm.longitude = lngEl.value;
      if (descEl) state.stationForm.description = descEl.value;
      if (actEl) state.stationForm.is_active = actEl.checked;
    }

    document.getElementById('st-add-bin').onclick = function() {
      syncFormDraft();
      var defCat = (state.wasteCategories[0] && state.wasteCategories[0].category_id) || '';
      state.stationForm.bins.push({ bin_id: null, category_id: defCat, capacity_liters: 60, is_active: true });
      renderStationModal();
    };
    modal.querySelectorAll('[data-del-bin]').forEach(function(btn) {
      btn.onclick = function() {
        syncFormDraft();
        var i = parseInt(btn.getAttribute('data-del-bin'), 10);
        state.stationForm.bins.splice(i, 1);
        renderStationModal();
      };
    });
    modal.querySelectorAll('[data-bin-cat]').forEach(function(sel) {
      sel.onchange = function() {
        var i = parseInt(sel.getAttribute('data-bin-cat'), 10);
        state.stationForm.bins[i].category_id = sel.value;
      };
    });
    modal.querySelectorAll('[data-bin-cap]').forEach(function(inp) {
      inp.onchange = function() {
        var i = parseInt(inp.getAttribute('data-bin-cap'), 10);
        state.stationForm.bins[i].capacity_liters = parseFloat(inp.value) || 60;
      };
    });

    var photoInp = document.getElementById('st-f-photo');
    if (photoInp) {
      photoInp.onchange = async function() {
        syncFormDraft();
        var file = photoInp.files && photoInp.files[0];
        if (!file) return;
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
          renderStationModal();
        } catch (err) {
          showToast(err.message || 'Photo upload failed.', true);
        }
      };
    }

    document.getElementById('st-modal-form').onsubmit = async function(e) {
      e.preventDefault();
      var code = document.getElementById('st-f-code').value.trim();
      var name = document.getElementById('st-f-name').value.trim();
      var loc = document.getElementById('st-f-loc').value.trim();
      var zone = document.getElementById('st-f-zone').value;
      var latRaw = document.getElementById('st-f-lat').value.trim();
      var lngRaw = document.getElementById('st-f-lng').value.trim();
      var desc = document.getElementById('st-f-desc').value.trim() || null;
      var active = document.getElementById('st-f-active').checked;
      var lat = latRaw ? parseFloat(latRaw) : null;
      var lng = lngRaw ? parseFloat(lngRaw) : null;
      var binsPayload = (state.stationForm.bins || []).map(function(b) {
        return { bin_id: b.bin_id || null, category_id: b.category_id, capacity_liters: Number(b.capacity_liters) || 60, is_active: true };
      });
      var payload = {
        station_name: name,
        location_name: loc,
        campus_zone: zone,
        description: desc,
        image_url: state.stationForm.image_url || null,
        latitude: isFinite(lat) ? lat : null,
        longitude: isFinite(lng) ? lng : null,
        is_active: active,
        bins: binsPayload
      };
      if (state.stationModalMode === 'create') payload.station_code = code;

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
        showToast(state.stationModalMode === 'create' ? 'Created station ' + code : 'Updated station ' + state.editingCode);
        closeFn();
        await loadAdminStations();
        await fetchCoreData();
      } catch (err) {
        showToast(err.message || 'Could not save station.', true);
      }
    };
  }

  function renderDiagnostics() {
    var sh = state.sensorHealth;
    var fleet = (sh && sh.fleet) || null;
    var alerts = (sh && sh.alerts) || [];

    var simBins = [];
    (state.adminStations || []).forEach(function(st) {
      (st.bins || []).forEach(function(b) {
        if (b && b.bin_id && b.is_active !== false) {
          simBins.push({
            bin_id: b.bin_id,
            label: st.station_code + ' — ' + (b.category_name || b.category_slug || 'Bin') + ' (' + String(b.bin_id).slice(0, 8) + ')'
          });
        }
      });
    });
    if (!state.simBinId && simBins.length > 0) state.simBinId = simBins[0].bin_id;

    var kpiRow = fleet
      ? '<section class="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4">' +
          '<div class="bg-white rounded-2xl border border-[#E5EAE4] p-5 space-y-1.5"><span class="text-xs font-semibold text-[#5E6D64]">Fleet Sensor Health</span><div class="font-jakarta text-2xl font-extrabold text-[#14231B] tabular-nums">' + Number(fleet.health_score_pct || 0).toFixed(1) + '%</div><span class="text-[11px] text-[#617067]">' + (fleet.active_tof_bins || 0) + ' / ' + (fleet.total_configured_bins || 0) + ' active ToF sensors</span></div>' +
          '<div class="bg-white rounded-2xl border border-[#E5EAE4] p-5 space-y-1.5"><span class="text-xs font-semibold text-[#5E6D64]">Online Stations</span><div class="font-jakarta text-2xl font-extrabold text-[#14231B] tabular-nums">' + (fleet.online_stations || 0) + ' / ' + (fleet.total_stations || 0) + '</div><span class="text-[11px] text-[#617067]">' + (fleet.stale_stations || 0) + ' stale · ' + (fleet.offline_stations || 0) + ' offline</span></div>' +
          '<div class="bg-white rounded-2xl border border-[#E5EAE4] p-5 space-y-1.5"><span class="text-xs font-semibold text-[#5E6D64]">Hardware Error Bins</span><div class="font-jakarta text-2xl font-extrabold tabular-nums ' + ((fleet.error_bins || 0) > 0 ? 'text-[#B93832]' : 'text-[#14231B]') + '">' + (fleet.error_bins || 0) + '</div><span class="text-[11px] text-[#617067]">Reported SENSOR_ERROR status</span></div>' +
          '<div class="bg-white rounded-2xl border border-[#E5EAE4] p-5 space-y-1.5"><span class="text-xs font-semibold text-[#5E6D64]">Active Diagnostic Alerts</span><div class="font-jakarta text-2xl font-extrabold tabular-nums ' + (alerts.length > 0 ? 'text-[#9A6310]' : 'text-[#14532D]') + '">' + alerts.length + '</div><span class="text-[11px] text-[#617067]">Automated fleet checks</span></div>' +
        '</section>'
      : '<div class="bg-white rounded-2xl border border-[#E5EAE4] p-8 text-center text-xs text-[#617067]">Loading fleet sensor diagnostics...</div>';

    var alertsHtml = alerts.length === 0
      ? '<div class="rounded-xl bg-[#F3F8F4] border border-[#D8E8DD] p-4 text-xs text-[#14532D]">No active hardware diagnostic alerts. All reporting ToF sensors are nominal.</div>'
      : '<div class="space-y-2.5">' + alerts.map(function(al) {
          var sev = String(al.severity || 'warning').toLowerCase();
          var cls = sev === 'critical'
            ? 'border-[#FADAD7] bg-[#FFF8F7] text-[#B93832]'
            : 'border-[#FDE8BF] bg-[#FFFDF6] text-[#9A6310]';
          return '<div class="rounded-xl border p-3.5 flex flex-wrap items-center justify-between gap-2 ' + cls + '">' +
            '<div class="space-y-0.5"><div class="text-xs font-bold">' + esc(al.station_id || '') + ' — ' + esc(al.station_name || al.title || 'Sensor Alert') + '</div><div class="text-[11px] opacity-90">' + esc(al.message || al.detail || '') + '</div></div>' +
            '<span class="rounded-full px-2.5 py-0.5 text-[10px] font-bold uppercase bg-white/80 border border-current/20">' + esc(sev) + '</span>' +
          '</div>';
        }).join('') + '</div>';

    var simOpts = simBins.map(function(b) {
      return '<option value="' + esc(b.bin_id) + '"' + (b.bin_id === state.simBinId ? ' selected' : '') + '>' + esc(b.label) + '</option>';
    }).join('');

    var simPanel =
      '<section class="bg-white rounded-2xl border border-[#E5EAE4] p-5 space-y-4">' +
        '<div><h3 class="font-jakarta text-sm sm:text-base font-bold text-[#14231B]">ADMIN ToF Telemetry Simulator</h3><p class="text-xs text-[#617067] m-0">Inject simulated fill readings into bins without active physical sensors (never overwrites HARDWARE telemetry).</p></div>' +
        (simBins.length === 0
          ? '<p class="text-xs text-[#617067]">No active bins available to simulate yet.</p>'
          : '<form id="diag-sim-form" class="grid grid-cols-1 md:grid-cols-12 gap-3 items-end text-xs">' +
              '<div class="md:col-span-5"><label class="block font-semibold text-[#14231B] mb-1">Target Bin</label><select id="diag-sim-bin" class="w-full h-9 px-3 rounded-xl border border-[#DCE5DC] bg-white">' + simOpts + '</select></div>' +
              '<div class="md:col-span-3"><label class="block font-semibold text-[#14231B] mb-1">Operational Status</label><select id="diag-sim-status" class="w-full h-9 px-3 rounded-xl border border-[#DCE5DC] bg-white"><option value="NORMAL"' + (state.simStatus !== 'SENSOR_ERROR' ? ' selected' : '') + '>NORMAL</option><option value="SENSOR_ERROR"' + (state.simStatus === 'SENSOR_ERROR' ? ' selected' : '') + '>SENSOR_ERROR</option></select></div>' +
              '<div class="md:col-span-2"><label class="block font-semibold text-[#14231B] mb-1">Fill % (0–100)</label><input id="diag-sim-fill" type="number" min="0" max="100" step="1" value="' + esc(state.simFillPct) + '" class="w-full h-9 px-3 rounded-xl border border-[#DCE5DC] bg-white" /></div>' +
              '<div class="md:col-span-2"><button type="submit" id="diag-sim-submit" class="w-full h-9 px-4 rounded-full bg-[#14532D] hover:bg-[#0F3F22] text-white font-semibold">Apply</button></div>' +
            '</form>') +
      '</section>';

    return (
      '<div class="space-y-5">' +
        '<section class="bg-white rounded-2xl border border-[#E5EAE4] px-5 py-4 flex flex-wrap items-center justify-between gap-3">' +
          '<div><h2 class="font-jakarta text-base sm:text-lg font-extrabold text-[#14231B]">Hardware &amp; ToF Sensor Diagnostics</h2><p class="text-xs text-[#617067] m-0">Real-time ESP32-S3 heartbeat monitoring, sensor health scoring, and safe non-hardware bin simulation.</p></div>' +
          '<button type="button" id="diag-refresh-btn" class="h-9 px-3.5 rounded-full border border-[#DCE5DC] bg-white hover:bg-[#F3F7F4] text-xs font-semibold text-[#14532D]">Refresh Diagnostics</button>' +
        '</section>' +
        kpiRow +
        '<section class="bg-white rounded-2xl border border-[#E5EAE4] p-5 space-y-3"><h3 class="font-jakarta text-sm sm:text-base font-bold text-[#14231B]">Fleet Diagnostic Alerts</h3>' + alertsHtml + '</section>' +
        simPanel +
      '</div>'
    );
  }

  function renderMainView() {
    syncHeaderControls();
    var root = document.getElementById('dash-content-root');
    if (!root) return;
    if (state.tab === 'overview') root.innerHTML = renderOverview();
    else if (state.tab === 'priority') root.innerHTML = renderPriorityQueue();
    else if (state.tab === 'analytics' && isAdmin) root.innerHTML = renderAnalytics();
    else if (state.tab === 'staff-areas' && isAdmin) root.innerHTML = renderStaffAreas();
    else if (state.tab === 'stations' && isAdmin) root.innerHTML = renderStationManagement();
    else if (state.tab === 'diagnostics' && isAdmin) root.innerHTML = renderDiagnostics();
    else if (state.tab === 'disposal-history' && isAdmin) root.innerHTML = renderDisposalHistory();
    bindViewEvents();
  }

  function bindViewEvents() {
    var root = document.getElementById('dash-content-root');
    if (!root) return;

    root.querySelectorAll('[data-focus-station]').forEach(function(btn) {
      btn.onclick = function() {
        state.focusedStationId = btn.getAttribute('data-focus-station');
        renderMainView();
      };
    });

    var tgtSel = document.getElementById('ov-empty-target');
    if (tgtSel) tgtSel.onchange = function() { state.emptyTarget = tgtSel.value; };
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

    // Analytics events
    root.querySelectorAll('[data-beh-range]').forEach(function(btn) {
      btn.onclick = function() {
        state.behaviorRange = btn.getAttribute('data-beh-range');
        loadBehaviorAnalytics();
      };
    });
    root.querySelectorAll('[data-beh-evfilter]').forEach(function(btn) {
      btn.onclick = function() {
        state.behaviorEventFilter = btn.getAttribute('data-beh-evfilter');
        renderMainView();
      };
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
    root.querySelectorAll('[data-janitor-station]').forEach(function(cb) {
      cb.onchange = function() {
        var code = cb.getAttribute('data-janitor-station');
        if (cb.checked) {
          if (state.janitorDraftCodes.indexOf(code) === -1) state.janitorDraftCodes.push(code);
        } else {
          state.janitorDraftCodes = state.janitorDraftCodes.filter(function(c) { return c !== code; });
        }
        state.janitorDraftCodes.sort();
      };
    });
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

    // Station Management events
    var stRef = document.getElementById('st-refresh-btn');
    if (stRef) stRef.onclick = function() { loadAdminStations(); };
    var stNew = document.getElementById('st-new-btn');
    if (stNew) stNew.onclick = function() {
      var defCat = (state.wasteCategories[0] && state.wasteCategories[0].category_id) || '';
      state.stationModalMode = 'create';
      state.editingCode = null;
      state.stationForm = {
        station_code: '',
        station_name: '',
        location_name: '',
        campus_zone: 'ON_CAMPUS',
        latitude: '',
        longitude: '',
        description: '',
        image_url: null,
        is_active: true,
        bins: defCat ? [{ bin_id: null, category_id: defCat, capacity_liters: 60, is_active: true }] : []
      };
      renderStationModal();
    };
    root.querySelectorAll('[data-edit-station]').forEach(function(btn) {
      btn.onclick = function() {
        var code = btn.getAttribute('data-edit-station');
        var st = state.adminStations.find(function(x) { return x.station_code === code; });
        if (!st) return;
        state.stationModalMode = 'edit';
        state.editingCode = code;
        state.stationForm = {
          station_code: st.station_code,
          station_name: st.station_name,
          location_name: st.location_name || '',
          campus_zone: st.campus_zone === 'OFF_CAMPUS' ? 'OFF_CAMPUS' : 'ON_CAMPUS',
          latitude: st.latitude != null ? String(st.latitude) : '',
          longitude: st.longitude != null ? String(st.longitude) : '',
          description: st.description || '',
          image_url: st.image_url || null,
          is_active: Boolean(st.is_active),
          bins: (st.bins || []).map(function(b) {
            return { bin_id: b.bin_id, category_id: b.category_id, capacity_liters: b.capacity_liters || 60, is_active: b.is_active };
          })
        };
        renderStationModal();
      };
    });

    // Diagnostics & Simulator events
    var diagRef = document.getElementById('diag-refresh-btn');
    if (diagRef) diagRef.onclick = function() { loadDiagnostics(); };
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
          await Promise.all([fetchCoreData(), loadDiagnostics()]);
        } catch (err) {
          showToast(err.message || 'Telemetry simulation failed.', true);
        } finally {
          if (btn) { btn.disabled = false; btn.textContent = 'Apply'; }
        }
      };
    }
  }

  async function loadDiagnostics() {
    if (!isAdmin) return;
    try {
      var reqs = [apiFetch('/api/dashboard/sensor-health')];
      if (!state.adminStations.length) reqs.push(apiFetch('/api/admin/stations'));
      var results = await Promise.all(reqs);
      var shBody = await results[0].json().catch(function() { return {}; });
      if (!results[0].ok) throw new Error(shBody.detail || 'Failed to load sensor health');
      state.sensorHealth = shBody;
      if (results[1] && results[1].ok) {
        var stBody = await results[1].json().catch(function() { return {}; });
        state.adminStations = stBody.stations || [];
      }
      showAlert(null);
      renderMainView();
    } catch (err) {
      showAlert(err.message || 'Could not load hardware diagnostics.');
    }
  }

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
      state.wasteCategories = catBody.categories || [];
      showAlert(null);
      renderMainView();
    } catch (err) {
      showAlert(err.message || 'Failed to load station registry.');
    }
  }

  async function fetchCoreData() {
    if (state.fetching) return;
    state.fetching = true;
    try {
      var reqs = [apiFetch('/api/dashboard/staff-stations')];
      if (isAdmin) {
        reqs.push(apiFetch('/api/dashboard/analytics'));
        reqs.push(apiFetch('/api/dashboard/recent-events?limit=25'));
      }
      var results = await Promise.allSettled(reqs);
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
      }
      if (isAdmin && results[1] && results[1].status === 'fulfilled' && results[1].value.ok) {
        state.analytics = await results[1].value.json();
      }
      if (isAdmin && results[2] && results[2].status === 'fulfilled' && results[2].value.ok) {
        var evData = await results[2].value.json();
        state.recentEvents = evData.events || [];
      }
      state.lastUpdated = new Date();
      renderMainView();
    } catch (err) {
      if (err && err.message !== 'Session expired') {
        showAlert('Network error communicating with SortSense API.');
      }
    } finally {
      state.fetching = false;
    }
  }

  // Bind top header controls
  document.querySelectorAll('[data-dash-tab]').forEach(function(btn) {
    btn.addEventListener('click', function() {
      state.tab = btn.getAttribute('data-dash-tab') || 'overview';
      renderMainView();
      if (state.tab === 'analytics') loadBehaviorAnalytics();
      else if (state.tab === 'staff-areas') loadJanitors();
      else if (state.tab === 'stations') loadAdminStations();
      else if (state.tab === 'diagnostics') loadDiagnostics();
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
      fetchCoreData();
      if (state.tab === 'analytics') loadBehaviorAnalytics();
      else if (state.tab === 'staff-areas') loadJanitors();
      else if (state.tab === 'stations') loadAdminStations();
      else if (state.tab === 'diagnostics') loadDiagnostics();
    });
  }

  fetchCoreData();
  setInterval(function() {
    if (!document.hidden && (state.tab === 'overview' || state.tab === 'priority' || state.tab === 'disposal-history')) {
      fetchCoreData();
    }
  }, 5000);
})();
"""


def render_dashboard_access_denied_page(
    *,
    reason: str,
    current_user: Optional[Dict[str, Any]] = None,
) -> str:
    """Render the Access Denied screen for inactive or non-staff authenticated accounts."""
    content = main_el(
        div(
            div(
                icons.shield_alert(24),
                class_="w-12 h-12 rounded-full bg-[#FFF0EE] text-[#C84F49] flex items-center justify-center mx-auto",
            ),
            h2("Access Denied", class_="text-lg font-bold text-[#14231B] font-jakarta"),
            p(reason, class_="text-xs text-[#65736A] leading-relaxed"),
            form(
                input_el(type="hidden", name="next", value="/"),
                button(
                    icons.log_out(14),
                    span("Sign Out & Return Home"),
                    type="submit",
                    class_="px-4 py-2 text-xs font-semibold rounded-full bg-[#EFF2EF] text-[#14231B] hover:bg-[#E1E8E1] transition-colors inline-flex items-center gap-2",
                ),
                action="/ssr/auth/sign-out",
                method="post",
                class_="pt-2",
            ),
            class_="bg-white rounded-2xl border border-[#FADAD7] p-8 max-w-md w-full text-center space-y-4 shadow-sm",
        ),
        class_="flex-1 flex flex-col items-center justify-center p-6",
    )
    return render_page_shell(
        page_title="Access Denied — SortSense Operations Console",
        description="Staff role verification required.",
        active_path="/dashboard",
        content=content,
        current_user=current_user,
    )


def render_dashboard_page(
    *,
    current_user: Dict[str, Any],
) -> str:
    """Render the full SortSense Operations Console (/dashboard) in pure Python."""
    role = str(current_user.get("role") or "JANITOR").upper()
    is_admin = role == "ADMIN"
    full_name = str(current_user.get("full_name") or "Staff User")

    tabs = (
        [
            ("overview", "Overview"),
            ("priority", "Priority Queue"),
            ("stations", "Station Management"),
            ("diagnostics", "Hardware Diagnostics"),
            ("staff-areas", "Staff Areas"),
            ("analytics", "Analytics"),
            ("disposal-history", "Disposal History"),
        ]
        if is_admin
        else [
            ("overview", "Overview"),
            ("priority", "Priority Queue"),
        ]
    )

    tab_buttons = []
    for tab_id, label_txt in tabs:
        extra = (
            span(
                "0",
                id="tab-priority-badge",
                class_="hidden ml-0.5 rounded-full px-1.5 text-[10px] font-bold font-mono bg-[#FFF0EE] text-[#C84F49] border border-[#FAD6D2]",
            )
            if tab_id == "priority"
            else None
        )
        tab_buttons.append(
            button(
                span(label_txt),
                extra,
                type="button",
                role="tab",
                data_dash_tab=tab_id,
                aria_selected="true" if tab_id == "overview" else "false",
                class_=(
                    "inline-flex items-center gap-1.5 rounded-full min-h-[38px] px-3.5 py-1.5 text-xs font-semibold transition-colors "
                    + (
                        "bg-[#14532D] text-white shadow-xs"
                        if tab_id == "overview"
                        else "bg-transparent text-[#55655C] hover:bg-[#F2F6F2] hover:text-[#14532D]"
                    )
                ),
            )
        )

    boot_json = json.dumps(
        {"role": role, "fullName": full_name, "isAdmin": is_admin},
        ensure_ascii=False,
    ).replace("</", "<\\/")

    role_badge_cls = (
        "bg-[#E9F4EC] text-[#14532D] border-[#CBE4D3]"
        if is_admin
        else "bg-[#FFF6E4] text-[#9A6310] border-[#FDE8BF]"
    )

    content = main_el(
        div(id="dash-toast", role="status", class_="hidden"),
        div(
            id="dash-alert",
            role="alert",
            class_="hidden px-4 py-2.5 bg-[#FFF0EE] border border-[#FADAD7] rounded-2xl text-[#B93832] text-xs font-medium",
        ),
        section(
            div(
                div(
                    div(
                        h1(
                            "Operations Console",
                            class_="font-jakarta text-xl sm:text-2xl font-extrabold tracking-tight text-[#14231B]",
                        ),
                        span(
                            role,
                            class_=f"inline-flex items-center rounded-full px-2.5 py-0.5 text-[11px] font-bold uppercase tracking-wider border {role_badge_cls}",
                        ),
                        span(
                            span(class_="h-2 w-2 rounded-full bg-[#16A34A] animate-pulse"),
                            "Live Campus Telemetry",
                            class_="inline-flex items-center gap-1.5 rounded-full bg-[#F3F8F4] border border-[#D8E8DD] px-2.5 py-0.5 text-[11px] font-semibold text-[#14532D]",
                        ),
                        span(
                            id="dash-work-area-pill",
                            class_="hidden inline-flex items-center rounded-full bg-[#FFF6E4] border border-[#FDE8BF] px-2.5 py-0.5 text-[11px] font-semibold text-[#9A6310]",
                        ),
                        class_="flex flex-wrap items-center gap-2.5",
                    ),
                    p(
                        span("Welcome back, ", strong(full_name, class_="text-[#1A2620]")),
                        span(" · ", class_="text-[#D4DDD6]"),
                        span("Syncing live telemetry...", id="dash-sync-time", class_="font-mono text-[11px]"),
                        class_="text-xs text-[#617067] m-0",
                    ),
                    class_="space-y-1.5 min-w-0",
                ),
                div(
                    select(
                        option("All Stations (0)" if is_admin else "My Work Area (0)", value="all"),
                        id="dash-station-filter",
                        aria_label="Filter by station",
                        class_="w-full sm:w-auto max-w-full h-10 px-3.5 rounded-full border border-[#DCE5DC] bg-[#F8F9F6] hover:bg-white text-xs font-semibold text-[#1A2620] focus:outline-none focus:border-[#14532D]",
                    ),
                    button(
                        icons.refresh_cw(14),
                        span("Refresh"),
                        id="dash-refresh-btn",
                        type="button",
                        class_="inline-flex items-center justify-center gap-1.5 h-10 px-4 rounded-full border border-[#DCE5DC] bg-white hover:bg-[#F3F7F4] text-xs font-semibold text-[#14532D] transition-colors shrink-0",
                    ),
                    class_="flex flex-wrap items-center gap-2.5 w-full lg:w-auto lg:shrink-0",
                ),
                class_="flex flex-col lg:flex-row lg:items-center justify-between gap-4",
            ),
            div(
                *tab_buttons,
                role="tablist",
                aria_label="Operations Console sections",
                class_="flex flex-wrap items-center gap-1.5 pt-3 border-t border-[#EFF3EE]",
            ),
            class_="bg-white rounded-2xl border border-[#E5EAE4] px-5 py-4 shadow-[0_1px_3px_rgba(20,83,45,0.03)] space-y-4",
        ),
        div(
            div(
                "Loading Operations Console...",
                class_="bg-white rounded-2xl border border-[#E5EAE4] p-10 text-center text-xs text-[#617067] animate-pulse",
            ),
            id="dash-content-root",
        ),
        div(id="station-crud-modal", class_="hidden"),
        raw(f'<script id="dashboard-boot-data" type="application/json">{boot_json}</script>'),
        class_="flex-1 w-full max-w-[1360px] mx-auto px-4 sm:px-6 lg:px-10 py-6 space-y-5 overflow-x-clip",
    )

    return render_page_shell(
        page_title="Operations Console — SortSense",
        description="SortSense University Smart Waste Operations Console.",
        active_path="/dashboard",
        content=content,
        current_user=current_user,
        extra_scripts=_DASHBOARD_JS,
    )
