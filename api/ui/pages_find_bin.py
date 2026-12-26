"""
Pure-Python SSR Renderer for /find-bin (Campus Bin Locator & Interactive Leaflet Map).

Replaces app/find-bin/page.tsx + components/map/station-map.tsx completely in Python:
  - Server-side initial station hydration + 5s live refresh from /api/dashboard/live-status
  - Interactive Leaflet map with custom teardrop availability pins, user geolocation,
    popups, and smooth flyTo focus
  - Category filter pills, search, Available-only toggle, and Best/Nearest/Availability sort
  - Google Maps Directions in driving mode (validated lat/lng + name/address fallback +
    optional destination_place_id, opened in a new tab with rel="noopener noreferrer")
"""

from __future__ import annotations

import json
from typing import Any, Dict, List, Optional

from api.services.categories import CATEGORY_CATALOG
from api.services.locator import normalize_station_for_locator
from api.ui import icons
from api.ui.html import (
    button,
    div,
    h1,
    input_el,
    main_el,
    option,
    p,
    raw,
    section,
    select,
    span,
)
from api.ui.layout import render_page_shell

_FIND_BIN_JS = r"""
(function() {
  var dataEl = document.getElementById('locator-initial-data');
  var initial = { stations: [], initialCategory: 'all', initialQuery: '', error: null };
  try {
    if (dataEl) initial = JSON.parse(dataEl.textContent || '{}');
  } catch (e) {}

  var state = {
    stations: Array.isArray(initial.stations) ? initial.stations : [],
    category: initial.initialCategory || 'all',
    query: initial.initialQuery || '',
    onlyAvailable: false,
    sortBy: 'recommended',
    selectedId: null,
    mobileView: 'map',
    mobilePinPreviewId: null,
    userLocation: null,
    error: initial.error || null
  };

  var CAT_COLORS = {
    plastic: '#38A6A0',
    paper: '#D49A3A',
    metal: '#71849A',
    general: '#776F68'
  };
  var STATUS_LABELS = {
    'available': 'Available',
    'nearly-full': 'Nearly full',
    'full': 'Full',
    'unknown': 'Status unavailable'
  };
  var STATUS_RANK = { 'available': 0, 'nearly-full': 1, 'unknown': 2, 'full': 3 };

  function esc(str) {
    return String(str == null ? '' : str)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;');
  }

  function hasValidLatLng(lat, lng) {
    return (
      typeof lat === 'number' &&
      typeof lng === 'number' &&
      isFinite(lat) &&
      isFinite(lng) &&
      lat >= -90 && lat <= 90 &&
      lng >= -180 && lng <= 180 &&
      (lat !== 0 || lng !== 0)
    );
  }

  function buildGoogleMapsDirectionsUrl(st) {
    var dest = null;
    if (st.has_valid_coordinates && Array.isArray(st.coordinates) && hasValidLatLng(st.coordinates[0], st.coordinates[1])) {
      dest = st.coordinates[0] + ',' + st.coordinates[1];
    } else {
      var parts = [];
      if (st.name && String(st.name).trim()) parts.push(String(st.name).trim());
      if (st.landmark && String(st.landmark).trim() && parts.indexOf(String(st.landmark).trim()) === -1) {
        parts.push(String(st.landmark).trim());
      }
      if (parts.length > 0) dest = encodeURIComponent(parts.join(', '));
    }
    if (!dest) return null;
    var placeId = (st.destination_place_id || st.google_place_id || st.place_id || '').trim();
    var placeParam = placeId ? '&destination_place_id=' + encodeURIComponent(placeId) : '';
    return 'https://www.google.com/maps/dir/?api=1&destination=' + dest + '&travelmode=driving' + placeParam;
  }

  function haversineMeters(a, b) {
    var R = 6371000;
    var toRad = function(d) { return d * Math.PI / 180; };
    var dLat = toRad(b[0] - a[0]);
    var dLon = toRad(b[1] - a[1]);
    var lat1 = toRad(a[0]);
    var lat2 = toRad(b[0]);
    var h = Math.sin(dLat / 2) * Math.sin(dLat / 2) +
            Math.cos(lat1) * Math.cos(lat2) * Math.sin(dLon / 2) * Math.sin(dLon / 2);
    return Math.round(2 * R * Math.atan2(Math.sqrt(h), Math.sqrt(Math.max(0, 1 - h))));
  }

  function computeBinStatus(fill, isOnline, opStatus) {
    var op = String(opStatus || '').toUpperCase();
    if (op === 'SENSOR_ERROR' || op === 'OFFLINE' || !isOnline || typeof fill !== 'number' || !isFinite(fill)) {
      return 'unknown';
    }
    if (fill >= 85) return 'full';
    if (fill >= 60) return 'nearly-full';
    return 'available';
  }

  function normalizeLiveStation(raw) {
    var valid = hasValidLatLng(raw.latitude, raw.longitude);
    var coords = valid ? [raw.latitude, raw.longitude] : null;
    var bins = [];
    var floors = Array.isArray(raw.floors) ? raw.floors : [];
    if (floors.length > 0) {
      floors.forEach(function(fl) {
        (fl.disposal_areas || []).forEach(function(area) {
          (area.bins || []).forEach(function(b) {
            var slug = b.category_slug || 'general';
            var op = String(b.operational_status || '').toUpperCase();
            var hasErr = op === 'SENSOR_ERROR' || op === 'OFFLINE';
            var fill = (!hasErr && typeof b.fill_percentage === 'number' && isFinite(b.fill_percentage)) ? b.fill_percentage : null;
            bins.push({
              id: b.bin_id,
              category: slug,
              label: b.category_name || slug,
              floor_name: fl.floor_name || '',
              area_name: area.area_name || '',
              fill: fill,
              status: computeBinStatus(fill, Boolean(raw.is_online), op)
            });
          });
        });
      });
    } else {
      ['plastic', 'paper', 'metal', 'general'].forEach(function(slug) {
        var errList = raw.sensor_error_categories || [];
        var hasErr = errList.indexOf(slug) !== -1;
        var fill = (!hasErr && raw.fill_levels && typeof raw.fill_levels[slug] === 'number') ? raw.fill_levels[slug] : null;
        bins.push({
          id: raw.station_id + '-' + slug,
          category: slug,
          label: slug === 'general' ? 'General waste' : (slug.charAt(0).toUpperCase() + slug.slice(1)),
          floor_name: '',
          area_name: '',
          fill: fill,
          status: computeBinStatus(fill, Boolean(raw.is_online), hasErr ? 'SENSOR_ERROR' : 'NORMAL')
        });
      });
    }
    var avail = bins.filter(function(b) { return b.status === 'available'; }).length;
    return {
      station_id: raw.station_id,
      name: raw.name || raw.station_id,
      landmark: raw.location_name || '',
      description: raw.description || '',
      coordinates: coords,
      has_valid_coordinates: valid,
      destination_place_id: raw.destination_place_id || raw.google_place_id || raw.place_id || null,
      is_online: Boolean(raw.is_online),
      available_bins: avail,
      total_bins: bins.length,
      bins: bins
    };
  }

  function statusBadgeHtml(status) {
    if (status === 'available') {
      return '<span class="inline-flex items-center gap-1 rounded-full bg-[#E9F4EC] text-[#14532D] border border-[#CBE4D3] px-2 py-0.5 text-[10px] font-bold">Available</span>';
    }
    if (status === 'nearly-full') {
      return '<span class="inline-flex items-center gap-1 rounded-full bg-[#FFF6E4] text-[#9A6310] border border-[#FDE8BF] px-2 py-0.5 text-[10px] font-bold">Nearly full</span>';
    }
    if (status === 'full') {
      return '<span class="inline-flex items-center gap-1 rounded-full bg-[#FFF0EE] text-[#B93832] border border-[#FAD6D2] px-2 py-0.5 text-[10px] font-bold">Full</span>';
    }
    return '<span class="inline-flex items-center gap-1 rounded-full bg-[#F3F6F3] text-[#65736A] border border-[#E1E8E1] px-2 py-0.5 text-[10px] font-semibold">Unavailable</span>';
  }

  function bestCategoryStatus(st, cat) {
    var list = cat === 'all' ? (st.bins || []) : (st.bins || []).filter(function(b) { return b.category === cat; });
    if (!list.length) return 'unknown';
    var best = 'full';
    list.forEach(function(b) {
      if ((STATUS_RANK[b.status] ?? 9) < (STATUS_RANK[best] ?? 9)) best = b.status;
    });
    return best;
  }

  function getFilteredStations() {
    var q = state.query.trim().toLowerCase();
    var list = state.stations.map(function(st) {
      var dist = null;
      var walk = null;
      if (state.userLocation && st.has_valid_coordinates && st.coordinates) {
        dist = haversineMeters(state.userLocation, st.coordinates);
        walk = Math.max(1, Math.round(dist / 80));
      }
      return Object.assign({}, st, { distance_meters: dist, walk_minutes: walk });
    });

    list = list.filter(function(st) {
      if (state.category !== 'all') {
        var hasCat = (st.bins || []).some(function(b) { return b.category === state.category; });
        if (!hasCat) return false;
      }
      if (state.onlyAvailable) {
        var catBins = state.category === 'all' ? (st.bins || []) : (st.bins || []).filter(function(b) { return b.category === state.category; });
        if (!catBins.some(function(b) { return b.status === 'available'; })) return false;
      }
      if (q) {
        var hay = (st.name + ' ' + (st.landmark || '') + ' ' + st.station_id + ' ' + (st.description || '')).toLowerCase();
        if (hay.indexOf(q) === -1) return false;
      }
      return true;
    });

    list.sort(function(a, b) {
      if (state.sortBy === 'distance') {
        var da = a.distance_meters != null ? a.distance_meters : 1e9;
        var db = b.distance_meters != null ? b.distance_meters : 1e9;
        if (da !== db) return da - db;
      } else if (state.sortBy === 'availability') {
        if ((b.available_bins || 0) !== (a.available_bins || 0)) return (b.available_bins || 0) - (a.available_bins || 0);
      } else {
        var ra = STATUS_RANK[bestCategoryStatus(a, state.category)] ?? 9;
        var rb = STATUS_RANK[bestCategoryStatus(b, state.category)] ?? 9;
        if (ra !== rb) return ra - rb;
        var da2 = a.distance_meters != null ? a.distance_meters : 1e9;
        var db2 = b.distance_meters != null ? b.distance_meters : 1e9;
        if (da2 !== db2) return da2 - db2;
      }
      return (a.name || '').localeCompare(b.name || '');
    });
    return list;
  }

  // Initialize Leaflet Map
  var map = null;
  var markersLayer = null;
  var userLayer = null;
  var mapEl = document.getElementById('campus-locator-map');
  if (mapEl && window.L) {
    map = L.map(mapEl, { zoomControl: true, scrollWheelZoom: true }).setView([24.7956, 120.9923], 16);
    L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
      maxZoom: 19,
      attribution: '&copy; OpenStreetMap contributors'
    }).addTo(map);
    markersLayer = L.layerGroup().addTo(map);
    userLayer = L.layerGroup().addTo(map);
    setTimeout(function() { map.invalidateSize(); }, 200);
  }

  function createPinIcon(color, isSelected) {
    var w = isSelected ? 40 : 32;
    var h = isSelected ? 48 : 40;
    var halo = isSelected
      ? '<span style="position:absolute;top:2px;left:50%;transform:translateX(-50%);width:36px;height:36px;border-radius:9999px;background:' + color + ';opacity:0.22;pointer-events:none;"></span>'
      : '';
    var html = '<div style="position:relative;width:' + w + 'px;height:' + h + 'px;display:flex;align-items:center;justify-content:center;filter:drop-shadow(0 4px 10px rgba(15,40,28,0.28));">' +
      halo +
      '<svg width="' + w + '" height="' + h + '" viewBox="0 0 36 44" fill="none" xmlns="http://www.w3.org/2000/svg">' +
      '<path d="M18 2C9.71573 2 3 8.71573 3 17C3 27.625 18 41.5 18 41.5C18 41.5 33 27.625 33 17C33 8.71573 26.2843 2 18 2Z" fill="' + color + '" stroke="#FFFFFF" stroke-width="2.5"/>' +
      '<circle cx="18" cy="16.5" r="5.5" fill="#FFFFFF"/>' +
      '<circle cx="18" cy="16.5" r="2.4" fill="' + color + '"/>' +
      '</svg></div>';
    return L.divIcon({
      html: html,
      className: '',
      iconSize: [w, h],
      iconAnchor: [w / 2, h],
      popupAnchor: [0, -(h - 4)]
    });
  }

  function renderMap(filtered) {
    if (!map || !markersLayer) return;
    markersLayer.clearLayers();
    userLayer.clearLayers();

    if (state.userLocation) {
      L.circle(state.userLocation, { radius: 90, color: '#4388d6', fillOpacity: 0.06, weight: 1 }).addTo(userLayer);
      L.circleMarker(state.userLocation, { radius: 7, color: '#ffffff', fillColor: '#4388d6', fillOpacity: 1, weight: 3 })
        .bindTooltip('Your current location', { direction: 'top' })
        .addTo(userLayer);
    }

    var calibrated = filtered.filter(function(st) { return st.has_valid_coordinates && st.coordinates; });
    calibrated.forEach(function(st) {
      var status = bestCategoryStatus(st, state.category);
      var color = status === 'available' ? '#14532D' : (status === 'nearly-full' ? '#C48419' : (status === 'full' ? '#C84F49' : '#7D8881'));
      var isSel = st.station_id === state.selectedId;
      var marker = L.marker(st.coordinates, {
        icon: createPinIcon(color, isSel),
        zIndexOffset: isSel ? 500 : 100
      });
      marker.bindTooltip(esc(st.name), { direction: 'top', offset: [0, isSel ? -44 : -36] });
      var dirUrl = buildGoogleMapsDirectionsUrl(st);
      var dirHtml = dirUrl
        ? ' · <a href="' + esc(dirUrl) + '" target="_blank" rel="noopener noreferrer" style="color:#14532D;font-weight:700;">Directions</a>'
        : '';
      marker.bindPopup(
        '<div style="font-family:Inter,sans-serif;min-width:170px;">' +
          '<strong style="display:block;font-size:13px;color:#14231B;">' + esc(st.name) + (st.landmark ? ' — ' + esc(st.landmark) : '') + '</strong>' +
          '<p style="margin:4px 0;font-size:11px;color:#55655C;">' + (st.available_bins || 0) + ' of ' + (st.total_bins || 0) + ' bins available</p>' +
          '<div style="font-size:11px;margin-top:6px;">' +
            '<a href="/stations/' + encodeURIComponent(st.station_id) + '" style="color:#14532D;font-weight:700;">View details</a>' +
            dirHtml +
          '</div>' +
        '</div>'
      );
      marker.on('click', function() {
        state.selectedId = st.station_id;
        if (window.innerWidth < 1024) {
          state.mobilePinPreviewId = st.station_id;
          marker.closePopup();
        }
        renderAll(false);
      });
      marker.addTo(markersLayer);
    });
  }

  function renderMobilePinSheet(filtered) {
    var sheet = document.getElementById('locator-mobile-pin-sheet');
    if (!sheet) return;
    if (state.mobileView !== 'map' || !state.mobilePinPreviewId) {
      sheet.classList.add('hidden');
      sheet.innerHTML = '';
      return;
    }
    var st = filtered.find(function(x) { return x.station_id === state.mobilePinPreviewId; });
    if (!st) {
      state.mobilePinPreviewId = null;
      sheet.classList.add('hidden');
      sheet.innerHTML = '';
      return;
    }

    var bins = (st.bins || []).filter(function(b) {
      return state.category === 'all' || b.category === state.category;
    });
    var binChips = bins.slice(0, 4).map(function(b) {
      return (
        '<span class="inline-flex items-center gap-1.5 rounded-full bg-[#F6F8F6] border border-[#E5EAE4] px-2.5 py-1 text-[11px] font-medium text-[#2F3F36]">' +
          '<span class="h-2 w-2 rounded-full shrink-0" style="background-color:' + (CAT_COLORS[b.category] || '#776F68') + '"></span>' +
          '<span>' + esc(b.label) + '</span>' +
          statusBadgeHtml(b.status) +
        '</span>'
      );
    }).join('');

    var distHtml = st.distance_meters != null
      ? '<span class="inline-flex text-[11px] font-semibold text-[#14532D] bg-[#EEF5F0] px-2.5 py-0.5 rounded-full">' + st.distance_meters + 'm · ' + st.walk_minutes + ' min walk</span>'
      : '';

    var dirUrl = buildGoogleMapsDirectionsUrl(st);
    var dirBtn = dirUrl
      ? '<a href="' + esc(dirUrl) + '" target="_blank" rel="noopener noreferrer" class="flex-1 inline-flex items-center justify-center gap-1.5 h-10 rounded-full border border-[#DCE5DC] bg-white hover:bg-[#F5F8F5] text-[#2F3F36] px-4 text-xs font-semibold transition-colors whitespace-nowrap">Directions</a>'
      : '<span class="flex-1 inline-flex items-center justify-center h-10 rounded-full border border-[#E6ECE6] bg-[#F8FAF8] px-4 text-xs font-semibold text-[#8A9890] cursor-not-allowed whitespace-nowrap">Directions unavailable</span>';

    sheet.innerHTML =
      '<div class="rounded-2xl border border-[#14532D]/30 bg-white p-4 shadow-lg space-y-3 text-left">' +
        '<div class="flex items-start justify-between gap-2">' +
          '<div class="min-w-0 flex-1">' +
            '<div class="flex flex-wrap items-center gap-1.5">' +
              '<h3 class="font-jakarta text-sm font-bold text-[#14231B] truncate">' + esc(st.name) + '</h3>' +
              '<span class="font-mono text-[10px] px-1.5 py-0.5 rounded bg-[#F2F5F2] text-[#617067]">' + esc(st.station_id) + '</span>' +
            '</div>' +
            (st.landmark ? '<p class="text-[11px] text-[#617067] mt-0.5 truncate m-0">' + esc(st.landmark) + '</p>' : '') +
          '</div>' +
          '<div class="flex items-center gap-1.5 shrink-0">' +
            '<span class="text-[11px] font-bold px-2 py-0.5 rounded-full ' +
              (st.available_bins > 0 ? 'bg-[#E9F4EC] text-[#14532D]' : 'bg-[#F3F6F3] text-[#65736A]') + '">' +
              (st.available_bins || 0) + '/' + (st.total_bins || 0) + ' open</span>' +
            '<button type="button" id="locator-pin-sheet-close" aria-label="Close station summary" class="h-7 w-7 rounded-full border border-[#E5EAE4] bg-[#F8FAF8] text-[#55655C] hover:text-[#14231B] grid place-items-center text-xs">✕</button>' +
          '</div>' +
        '</div>' +
        (distHtml ? '<div>' + distHtml + '</div>' : '') +
        (binChips ? '<div class="flex flex-wrap items-center gap-1.5">' + binChips + '</div>' : '') +
        '<div class="pt-2.5 border-t border-[#EDF1ED] flex items-center gap-2">' +
          '<a href="/stations/' + encodeURIComponent(st.station_id) + '" class="flex-1 inline-flex items-center justify-center gap-1 h-10 rounded-full bg-[#14532D] hover:bg-[#0F3F22] text-white px-4 text-xs font-bold transition-colors whitespace-nowrap">View details →</a>' +
          dirBtn +
        '</div>' +
      '</div>';
    sheet.classList.remove('hidden');

    var closeBtn = document.getElementById('locator-pin-sheet-close');
    if (closeBtn) {
      closeBtn.addEventListener('click', function() {
        state.mobilePinPreviewId = null;
        renderMobilePinSheet(filtered);
      });
    }
  }

  function syncMobileViewPanels() {
    var mapPanel = document.getElementById('locator-map-panel');
    var listPanel = document.getElementById('locator-list-panel');
    var isMap = state.mobileView !== 'list';

    if (mapPanel) {
      mapPanel.classList.toggle('hidden', !isMap);
      mapPanel.classList.toggle('block', isMap);
    }
    if (listPanel) {
      listPanel.classList.toggle('hidden', isMap);
      listPanel.classList.toggle('flex', !isMap);
    }

    document.querySelectorAll('[data-mobile-view]').forEach(function(btn) {
      var mode = btn.getAttribute('data-mobile-view');
      var active = mode === (isMap ? 'map' : 'list');
      btn.setAttribute('aria-pressed', active ? 'true' : 'false');
      btn.className = 'flex-1 inline-flex items-center justify-center gap-1.5 h-9 rounded-full text-xs font-semibold transition-colors whitespace-nowrap ' +
        (active ? 'bg-[#14532D] text-white shadow-sm' : 'text-[#55655C] hover:text-[#14532D]');
    });

    if (isMap && map) {
      setTimeout(function() { if (map) map.invalidateSize(); }, 60);
    }
  }

  function focusStationOnMap(st) {
    if (!map || !st || !st.has_valid_coordinates || !st.coordinates) return;
    map.flyTo(st.coordinates, 17, { duration: 0.6 });
  }

  function renderList(filtered) {
    var countEl = document.getElementById('locator-count');
    var listEl = document.getElementById('locator-station-list');
    var errEl = document.getElementById('locator-error');
    if (errEl) {
      if (state.error) {
        errEl.classList.remove('hidden');
        errEl.textContent = state.error;
      } else {
        errEl.classList.add('hidden');
      }
    }
    if (countEl) {
      countEl.textContent = filtered.length + ' ' + (filtered.length === 1 ? 'station' : 'stations');
    }
    var mobListCountEl = document.getElementById('locator-mobile-list-count');
    if (mobListCountEl) {
      mobListCountEl.textContent = String(filtered.length);
    }
    if (!listEl) return;

    if (!filtered.length) {
      listEl.innerHTML =
        '<div class="flex flex-col items-center justify-center text-center py-10 px-4 rounded-xl bg-white border border-[#E1E8E1]">' +
          '<h2 class="font-jakarta text-sm font-bold text-[#1A2620]">No stations found in this area.</h2>' +
          '<p class="mt-1 text-xs text-[#65736A]">Clear your search or choose another category.</p>' +
          '<button type="button" id="locator-reset-filters" class="mt-3 rounded-full bg-[#14532D] text-white px-4 py-1.5 text-xs font-semibold">Reset filters</button>' +
        '</div>';
      var resetBtn = document.getElementById('locator-reset-filters');
      if (resetBtn) {
        resetBtn.addEventListener('click', function() {
          state.category = 'all';
          state.query = '';
          state.onlyAvailable = false;
          var sIn = document.getElementById('locator-search');
          var avIn = document.getElementById('locator-available-only');
          if (sIn) sIn.value = '';
          if (avIn) avIn.checked = false;
          syncCategoryPills();
          renderAll(true);
        });
      }
      return;
    }

    listEl.innerHTML = filtered.map(function(st) {
      var isSel = st.station_id === state.selectedId;
      var bins = (st.bins || []).filter(function(b) {
        return state.category === 'all' || b.category === state.category;
      });
      var binRows = bins.slice(0, 6).map(function(b) {
        var meta = [b.floor_name, b.area_name].filter(Boolean).join(' · ');
        return (
          '<div class="flex items-center justify-between gap-2 text-xs py-1">' +
            '<div class="flex items-center gap-1.5 min-w-0">' +
              '<span class="h-2 w-2 rounded-full shrink-0" style="background-color:' + (CAT_COLORS[b.category] || '#776F68') + '"></span>' +
              '<span class="text-[11px] font-medium text-[#36453D] truncate">' + esc(b.label) + '</span>' +
              (meta ? '<span class="text-[10px] text-[#7D8C83] truncate">' + esc(meta) + '</span>' : '') +
            '</div>' +
            statusBadgeHtml(b.status) +
          '</div>'
        );
      }).join('');

      var distHtml = st.distance_meters != null
        ? '<span class="text-[11px] font-semibold text-[#14532D] bg-[#EEF5F0] px-2 py-0.5 rounded-full">' + st.distance_meters + 'm · ' + st.walk_minutes + ' min walk</span>'
        : '';

      var dirUrl = buildGoogleMapsDirectionsUrl(st);
      var dirBtn = dirUrl
        ? '<a href="' + esc(dirUrl) + '" target="_blank" rel="noopener noreferrer" onclick="event.stopPropagation()" class="inline-flex items-center justify-center gap-1 rounded-full border border-[#DCE5DC] bg-white hover:bg-[#F5F8F5] text-[#2F3F36] py-1.5 px-3 text-xs font-semibold transition-colors">Directions</a>'
        : '<span class="inline-flex items-center gap-1 rounded-full border border-[#E6ECE6] bg-[#F8FAF8] py-1.5 px-3 text-xs font-semibold text-[#8A9890] cursor-not-allowed" title="Directions unavailable">Directions unavailable</span>';

      return (
        '<article data-station-card="' + esc(st.station_id) + '" class="rounded-2xl border p-4 bg-white transition-all cursor-pointer ' +
          (isSel ? 'border-[#14532D] ring-1 ring-[#14532D]/15 shadow-md' : 'border-[#E1E8E1] hover:border-[#B5CEBE] shadow-2xs') + '">' +
          '<div class="flex items-start justify-between gap-2">' +
            '<div class="min-w-0">' +
              '<div class="flex flex-wrap items-center gap-1.5">' +
                '<h3 class="font-jakarta text-sm font-bold text-[#14231B] truncate">' + esc(st.name) + '</h3>' +
                '<span class="font-mono text-[10px] px-1.5 py-0.5 rounded bg-[#F2F5F2] text-[#617067]">' + esc(st.station_id) + '</span>' +
              '</div>' +
              (st.landmark ? '<p class="text-[11px] text-[#617067] mt-0.5 truncate">' + esc(st.landmark) + '</p>' : '') +
            '</div>' +
            '<span class="shrink-0 text-[11px] font-bold px-2 py-0.5 rounded-full ' +
              (st.available_bins > 0 ? 'bg-[#E9F4EC] text-[#14532D]' : 'bg-[#F3F6F3] text-[#65736A]') + '">' +
              (st.available_bins || 0) + '/' + (st.total_bins || 0) + ' open</span>' +
          '</div>' +
          (distHtml ? '<div class="mt-2">' + distHtml + '</div>' : '') +
          '<div class="mt-2.5 divide-y divide-[#F1F4F1]">' + binRows + '</div>' +
          '<div class="mt-2.5 pt-2.5 border-t border-[#EDF1ED] flex flex-wrap items-center gap-2">' +
            '<a href="/stations/' + encodeURIComponent(st.station_id) + '" onclick="event.stopPropagation()" class="inline-flex items-center justify-center gap-1 rounded-full bg-[#EAF3ED] hover:bg-[#DCECE1] text-[#14532D] py-1.5 px-3 text-xs font-bold transition-colors">View details →</a>' +
            dirBtn +
          '</div>' +
        '</article>'
      );
    }).join('');

    listEl.querySelectorAll('[data-station-card]').forEach(function(card) {
      card.addEventListener('click', function() {
        var sid = card.getAttribute('data-station-card');
        state.selectedId = sid;
        var found = filtered.find(function(x) { return x.station_id === sid; });
        if (window.innerWidth < 1024 && found && found.has_valid_coordinates) {
          state.mobileView = 'map';
          state.mobilePinPreviewId = sid;
          syncMobileViewPanels();
        }
        renderAll(false);
        if (found) focusStationOnMap(found);
      });
    });
  }

  function syncCategoryPills() {
    document.querySelectorAll('[data-cat-pill]').forEach(function(btn) {
      var slug = btn.getAttribute('data-cat-pill');
      var active = slug === state.category;
      btn.className = 'inline-flex items-center justify-center rounded-full h-9 px-3.5 text-xs font-semibold transition-colors border whitespace-nowrap shrink-0 ' +
        (active
          ? 'bg-[#14532D] text-white border-[#14532D] shadow-sm'
          : 'bg-white text-[#48574E] border-[#DCE5DC] hover:bg-[#F2F7F3] hover:text-[#14532D]');
    });
  }

  function renderAll(recenter) {
    var filtered = getFilteredStations();
    if (!state.selectedId || !filtered.some(function(s) { return s.station_id === state.selectedId; })) {
      var firstCal = filtered.find(function(s) { return s.has_valid_coordinates; });
      state.selectedId = (firstCal || filtered[0] || {}).station_id || null;
    }
    renderList(filtered);
    renderMap(filtered);
    renderMobilePinSheet(filtered);
    if (recenter && map) {
      var target = filtered.find(function(s) { return s.station_id === state.selectedId && s.has_valid_coordinates; });
      if (target) map.setView(target.coordinates, 16);
    }
  }

  async function refreshLiveStations() {
    try {
      var res = await fetch('/api/dashboard/live-status', { cache: 'no-store' });
      if (!res.ok) throw new Error('Telemetry returned HTTP ' + res.status);
      var body = await res.json();
      state.stations = (body.stations || []).map(normalizeLiveStation);
      state.error = null;
      renderAll(false);
    } catch (e) {
      state.error = e.message || 'Unable to refresh live station telemetry.';
      renderAll(false);
    }
  }

  // Wire controls
  var searchEl = document.getElementById('locator-search');
  if (searchEl) {
    searchEl.value = state.query;
    searchEl.addEventListener('input', function() {
      state.query = searchEl.value || '';
      renderAll(false);
    });
  }

  document.querySelectorAll('[data-cat-pill]').forEach(function(btn) {
    btn.addEventListener('click', function() {
      state.category = btn.getAttribute('data-cat-pill') || 'all';
      syncCategoryPills();
      renderAll(false);
    });
  });

  var availEl = document.getElementById('locator-available-only');
  if (availEl) {
    availEl.addEventListener('change', function() {
      state.onlyAvailable = Boolean(availEl.checked);
      renderAll(false);
    });
  }

  var sortEl = document.getElementById('locator-sort');
  if (sortEl) {
    sortEl.addEventListener('change', function() {
      state.sortBy = sortEl.value || 'recommended';
      renderAll(false);
    });
  }

  var geoBtn = document.getElementById('locator-geo-btn');
  if (geoBtn) {
    geoBtn.addEventListener('click', function() {
      if (!navigator.geolocation) {
        state.error = 'Geolocation is not supported by your browser.';
        renderAll(false);
        return;
      }
      geoBtn.textContent = 'Locating...';
      navigator.geolocation.getCurrentPosition(
        function(pos) {
          state.userLocation = [pos.coords.latitude, pos.coords.longitude];
          state.sortBy = 'distance';
          if (sortEl) sortEl.value = 'distance';
          geoBtn.textContent = 'Near me ✓';
          renderAll(true);
        },
        function() {
          geoBtn.textContent = 'Use my location';
          state.error = 'Location permission denied. Showing all campus stations.';
          renderAll(false);
        },
        { enableHighAccuracy: true, timeout: 8000 }
      );
    });
  }

  var refreshBtn = document.getElementById('locator-refresh-btn');
  if (refreshBtn) {
    refreshBtn.addEventListener('click', function() { refreshLiveStations(); });
  }

  document.querySelectorAll('[data-mobile-view]').forEach(function(btn) {
    btn.addEventListener('click', function() {
      var nextMode = btn.getAttribute('data-mobile-view') || 'map';
      state.mobileView = nextMode;
      syncMobileViewPanels();
      renderMobilePinSheet(getFilteredStations());
    });
  });

  if (map) {
    map.on('click', function() {
      if (state.mobilePinPreviewId) {
        state.mobilePinPreviewId = null;
        renderMobilePinSheet(getFilteredStations());
      }
    });
  }

  syncCategoryPills();
  syncMobileViewPanels();
  renderAll(true);
  setInterval(function() {
    if (!document.hidden) refreshLiveStations();
  }, 5000);
})();
"""


def render_find_bin_page(
    *,
    stations: List[Dict[str, Any]],
    initial_category: Optional[str] = None,
    initial_query: str = "",
    error_message: Optional[str] = None,
    current_user: Optional[Dict[str, Any]] = None,
) -> str:
    """Render the complete /find-bin Campus Locator page in pure Python SSR + Leaflet."""
    normalized = [normalize_station_for_locator(st) for st in stations]
    valid_cats = {"plastic", "paper", "metal", "general"}
    init_cat = (initial_category or "all").strip().lower()
    if init_cat not in valid_cats:
        init_cat = "all"

    payload_json = json.dumps(
        {
            "stations": normalized,
            "initialCategory": init_cat,
            "initialQuery": initial_query or "",
            "error": error_message,
        },
        ensure_ascii=False,
    ).replace("</", "<\\/")

    cat_pills = [
        button(
            "All streams",
            type="button",
            data_cat_pill="all",
            class_="inline-flex items-center justify-center rounded-full h-9 px-3.5 text-xs font-semibold transition-colors border whitespace-nowrap shrink-0 bg-[#14532D] text-white border-[#14532D] shadow-sm",
        )
    ] + [
        button(
            cat["name"],
            type="button",
            data_cat_pill=cat["slug"],
            class_="inline-flex items-center justify-center rounded-full h-9 px-3.5 text-xs font-semibold transition-colors border whitespace-nowrap shrink-0 bg-white text-[#48574E] border-[#DCE5DC] hover:bg-[#F2F7F3] hover:text-[#14532D]",
        )
        for cat in CATEGORY_CATALOG
    ]

    content = main_el(
        # Top Header & Two-Row Balanced Filter Toolbar
        section(
            div(
                div(
                    span(
                        "Live Campus Locator",
                        class_="text-[11px] font-bold uppercase tracking-wider text-[#14532D]",
                    ),
                    h1(
                        "Find an available bin nearby",
                        class_="font-jakarta text-2xl sm:text-3xl font-extrabold tracking-tight text-[#14231B] mt-0.5",
                    ),
                    p(
                        "Filter by waste stream, check real-time compartment availability, and open driving directions in Google Maps.",
                        class_="text-xs sm:text-sm text-[#617067] mt-1 m-0",
                    ),
                    class_="min-w-0",
                ),
                div(
                    button(
                        icons.locate_fixed(13),
                        span("Use my location"),
                        id="locator-geo-btn",
                        type="button",
                        class_="inline-flex items-center justify-center gap-1.5 h-10 px-4 rounded-full border border-[#DCE5DC] bg-white hover:bg-[#F2F7F3] text-xs font-semibold text-[#14532D] transition-colors whitespace-nowrap",
                    ),
                    button(
                        icons.refresh_cw(13),
                        span("Refresh"),
                        id="locator-refresh-btn",
                        type="button",
                        class_="inline-flex items-center justify-center gap-1.5 h-10 px-4 rounded-full border border-[#DCE5DC] bg-white hover:bg-[#F2F7F3] text-xs font-semibold text-[#14532D] transition-colors whitespace-nowrap",
                    ),
                    class_="flex flex-wrap items-center gap-2 shrink-0",
                ),
                class_="flex flex-col md:flex-row md:items-end justify-between gap-3",
            ),
            # Row 1: Wide Search Bar (left) + Available only, Best match dropdown, station count (right)
            div(
                div(
                    icons.search(
                        15,
                        "pointer-events-none absolute left-3.5 top-1/2 -translate-y-1/2 text-[#6B7A71]",
                    ),
                    input_el(
                        id="locator-search",
                        type="search",
                        value=initial_query,
                        placeholder="Search building, station code, or landmark...",
                        aria_label="Search building, station code, or landmark",
                        class_="w-full h-10 pl-10 pr-4 rounded-full border border-[#DCE5DC] bg-[#F8FAF8] focus:bg-white text-xs text-[#202A25] placeholder:text-[#7D8C83] focus:outline-none focus:ring-2 focus:ring-[#14532D]/15 focus:border-[#14532D] transition-colors",
                    ),
                    class_="relative w-full lg:flex-1 lg:max-w-md min-w-0",
                ),
                div(
                    raw(
                        '<label class="inline-flex items-center gap-2 h-10 px-3 rounded-full border border-[#E5EAE4] bg-[#FAFBF9] hover:bg-[#F2F7F3] text-xs font-semibold text-[#36453D] cursor-pointer whitespace-nowrap transition-colors">'
                        '<input id="locator-available-only" type="checkbox" class="h-4 w-4 rounded border-[#CBD5CD] accent-[#14532D]">'
                        "<span>Available only</span></label>"
                    ),
                    div(
                        select(
                            option("Best match", value="recommended"),
                            option("Nearest", value="distance"),
                            option("Most available", value="availability"),
                            id="locator-sort",
                            aria_label="Sort stations",
                            class_="ss-select appearance-none h-10 pl-4 pr-10 rounded-full border border-[#DCE5DC] bg-white hover:bg-[#F8FAF8] text-xs font-semibold text-[#202A25] focus:outline-none focus:ring-2 focus:ring-[#14532D]/15 focus:border-[#14532D] cursor-pointer transition-colors",
                        ),
                        icons.chevron_down(
                            15,
                            "pointer-events-none absolute right-3.5 top-1/2 -translate-y-1/2 text-[#5E6D64] w-4 h-4",
                        ),
                        class_="relative shrink-0",
                    ),
                    span(
                        f"{len(normalized)} stations",
                        id="locator-count",
                        class_="inline-flex items-center h-10 px-3.5 rounded-full bg-[#F4F7F4] border border-[#E5EAE4] text-xs font-semibold text-[#4B5B52] tabular-nums whitespace-nowrap",
                    ),
                    class_="flex flex-wrap items-center gap-2.5 shrink-0",
                ),
                id="locator-filter-row-1",
                class_="mt-4 pt-4 border-t border-[#EDF1EC] flex flex-col lg:flex-row lg:items-center justify-between gap-3",
            ),
            # Row 2: Waste-Stream Filter Pills (single-row horizontal scroll on mobile, wrapped on sm+)
            div(
                span(
                    "Waste stream:",
                    class_="text-[11px] font-bold uppercase tracking-wider text-[#6B7A71] sm:mr-1 whitespace-nowrap shrink-0",
                ),
                div(
                    *cat_pills,
                    class_="mobile-h-scroll flex flex-nowrap sm:flex-wrap items-center justify-start gap-2 pb-1 -mx-1 px-1 overflow-x-auto scrollbar-none min-w-0 max-w-full",
                ),
                id="locator-filter-row-2",
                class_="mt-3 pt-3 border-t border-[#F1F5F1] flex flex-col sm:flex-row sm:items-center gap-2 min-w-0 scroll-mt-24",
            ),
            # Mobile Map / List View Toggle (< lg only)
            div(
                div(
                    button(
                        icons.map_pin(13),
                        span("Map"),
                        type="button",
                        data_mobile_view="map",
                        aria_pressed="true",
                        class_="flex-1 inline-flex items-center justify-center gap-1.5 h-9 rounded-full text-xs font-semibold transition-colors whitespace-nowrap bg-[#14532D] text-white shadow-sm",
                    ),
                    button(
                        icons.list_icon(13) if hasattr(icons, "list_icon") else raw(
                            '<svg xmlns="http://www.w3.org/2000/svg" width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><line x1="8" x2="21" y1="6" y2="6"/><line x1="8" x2="21" y1="12" y2="12"/><line x1="8" x2="21" y1="18" y2="18"/><line x1="3" x2="3.01" y1="6" y2="6"/><line x1="3" x2="3.01" y1="12" y2="12"/><line x1="3" x2="3.01" y1="18" y2="18"/></svg>'
                        ),
                        span("List (", span(str(len(normalized)), id="locator-mobile-list-count"), ")"),
                        type="button",
                        data_mobile_view="list",
                        aria_pressed="false",
                        class_="flex-1 inline-flex items-center justify-center gap-1.5 h-9 rounded-full text-xs font-semibold transition-colors whitespace-nowrap text-[#55655C] hover:text-[#14532D]",
                    ),
                    class_="w-full flex items-center gap-1 rounded-full bg-[#F4F7F4] border border-[#E2EAE2] p-1",
                ),
                id="locator-mobile-toggle",
                class_="mt-3 pt-3 border-t border-[#F1F5F1] flex lg:hidden items-center",
            ),
            div(
                id="locator-error",
                role="alert",
                class_="hidden mt-3 px-3.5 py-2.5 rounded-xl bg-[#FFF0EE] border border-[#FADAD7] text-xs font-medium text-[#B93832]",
            ),
            id="locator-filter-bar",
            class_="relative z-10 w-full min-w-0 max-w-full bg-white rounded-2xl border border-[#E5EAE4] p-4 sm:p-5 shadow-[0_1px_3px_rgba(20,83,45,0.03)] scroll-mt-24",
        ),
        # Mobile Map/List Toggle View (< lg) + Desktop Split Map & Scrollable Cards Grid (lg+)
        section(
            div(
                div(
                    id="campus-locator-map",
                    class_="w-full h-[65vh] min-h-[380px] max-h-[620px] lg:h-[calc(100vh-285px)] lg:min-h-[500px] lg:max-h-[680px] rounded-2xl border border-[#DCE5DC] overflow-hidden bg-[#E9F0EA] relative z-0 isolate",
                ),
                div(
                    id="locator-mobile-pin-sheet",
                    class_="lg:hidden mt-3 hidden",
                ),
                id="locator-map-panel",
                class_="block lg:block lg:col-span-7 min-w-0",
            ),
            div(
                div(
                    aria_hidden="true",
                    class_="hidden lg:block pointer-events-none absolute top-0 left-0 right-2 h-4 bg-gradient-to-b from-[#F7F8F4] to-transparent z-10 rounded-t-xl",
                ),
                div(
                    id="locator-station-list",
                    class_="min-h-screen lg:min-h-0 h-auto overflow-visible pt-1 pb-8 px-0 space-y-3 lg:flex-1 lg:overflow-y-auto lg:pt-3 lg:pb-7 lg:px-2 lg:scroll-pt-3 lg:scroll-pb-7 lg:scrollbar-none",
                ),
                div(
                    aria_hidden="true",
                    class_="hidden lg:block pointer-events-none absolute bottom-0 left-0 right-2 h-6 bg-gradient-to-t from-[#F7F8F4] to-transparent z-10 rounded-b-xl",
                ),
                id="locator-list-panel",
                class_="hidden lg:flex lg:col-span-5 relative flex-col min-w-0 h-auto overflow-visible lg:min-h-0 lg:h-[calc(100vh-285px)] lg:min-h-[500px] lg:max-h-[680px]",
            ),
            class_="grid grid-cols-1 lg:grid-cols-12 gap-5 items-stretch min-h-0",
        ),
        raw(f'<script id="locator-initial-data" type="application/json">{payload_json}</script>'),
        class_="flex-1 w-full min-w-0 max-w-6xl mx-auto px-4 sm:px-6 lg:px-12 pt-8 sm:pt-10 pb-10 space-y-5 min-h-screen lg:min-h-0 overflow-x-clip",
    )

    return render_page_shell(
        page_title="Find a Bin — SortSense Campus Locator",
        description="Locate nearby campus recycling stations with live compartment fill levels and Google Maps directions.",
        active_path="/find-bin",
        content=content,
        current_user=current_user,
        include_leaflet=True,
        extra_scripts=_FIND_BIN_JS,
    )
