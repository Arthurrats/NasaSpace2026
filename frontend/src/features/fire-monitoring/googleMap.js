import { queueTile, TILE_SIZE, tileUrl } from './data/mapTiles.js';

let loading;
const MAX_CACHED_TILES = 128;

function cachedTilePreviews(cache, mode, query, zoom, x, y) {
  const children = [];
  if (zoom < 22) {
    for (let row = 0; row < 2; row++) {
      for (let column = 0; column < 2; column++) {
        const blob = cache.get(tileUrl(mode, zoom + 1, x * 2 + column, y * 2 + row, query));
        if (blob) children.push({ blob, left: column * TILE_SIZE / 2, top: row * TILE_SIZE / 2, size: TILE_SIZE / 2 });
      }
    }
  }
  if (children.length === 4) return children;

  for (let level = zoom - 1; level >= Math.max(0, zoom - 4); level--) {
    const scale = 2 ** (zoom - level);
    const parentX = Math.floor(x / scale);
    const parentY = Math.floor(y / scale);
    const blob = cache.get(tileUrl(mode, level, parentX, parentY, query));
    if (blob) {
      return [{ blob, left: (parentX * scale - x) * TILE_SIZE, top: (parentY * scale - y) * TILE_SIZE, size: TILE_SIZE * scale }];
    }
  }
  return children;
}

function tileImage(container, left, top, size) {
  const image = container.ownerDocument.createElement('img');
  image.alt = '';
  image.draggable = false;
  Object.assign(image.style, {
    position: 'absolute',
    left: left + 'px',
    top: top + 'px',
    width: size + 'px',
    height: size + 'px',
    maxWidth: 'none',
  });
  container.append(image);
  return image;
}

function loadGoogle(key) {
  if (window.google?.maps?.importLibrary) return Promise.resolve(window.google.maps);
  loading ??= new Promise((resolve, reject) => {
    const script = document.createElement('script');
    const callback = 'previaGoogleMapsReady';
    const params = new URLSearchParams({ key, callback, loading: 'async' });
    const timeout = setTimeout(fail, 12000);
    function fail() {
      clearTimeout(timeout);
      delete window[callback];
      script.remove();
      reject(new Error('Google Maps unavailable'));
    }
    window[callback] = () => {
      clearTimeout(timeout);
      delete window[callback];
      resolve(window.google.maps);
    };
    script.onerror = fail;
    script.src = 'https://maps.googleapis.com/maps/api/js?' + params;
    document.head.append(script);
  }).catch(error => {
    loading = undefined;
    throw error;
  });
  return loading;
}

export async function createGoogleMap(element, key, onViewport, onError, onTileError, onTilePending) {
  const previousAuthFailure = window.gm_authFailure;
  const authFailure = () => { previousAuthFailure?.(); onError(); };
  window.gm_authFailure = authFailure;
  const restoreAuthFailure = () => {
    if (window.gm_authFailure === authFailure) window.gm_authFailure = previousAuthFailure;
  };
  try {
    const google = await loadGoogle(key);
    const [{ Map: GoogleMap, Polyline }, { Size }, { AdvancedMarkerElement }] = await Promise.all([
      google.importLibrary('maps'), google.importLibrary('core'), google.importLibrary('marker'),
    ]);
    const map = new GoogleMap(element, {
      mapId: import.meta.env.VITE_GOOGLE_MAP_ID || 'DEMO_MAP_ID',
      center: { lat: -15, lng: -57 }, zoom: 3, minZoom: 2, maxZoom: 22, streetViewControl: false,
      mapTypeControl: false, fullscreenControl: false, rotateControl: false, gestureHandling: 'greedy',
    });
    let tileKey;
    let clearTiles;
    let territoryLines = [];
    let marker;
    let pickListener;
    function showLocation(position, title) {
      if (marker) marker.map = null;
      marker = undefined;
      if (!position) return;
      const [lng, lat] = position;
      const icon = document.createElement('img');
      icon.src = '/previa-icon.png';
      icon.alt = '';
      icon.style.cssText = 'width:34px;height:34px;padding:5px;box-sizing:border-box;background:#101b19;border:2px solid #ffee78;border-radius:50%;';
      marker = new AdvancedMarkerElement({ map, position: { lat, lng }, title, anchorTop: '-50%' });
      marker.append(icon);
    }
    function setLocationPicker(pick) {
      pickListener?.remove();
      pickListener = undefined;
      map.setOptions({ draggableCursor: pick ? 'crosshair' : null });
      if (pick) {
        pickListener = map.addListener('click', event => {
          if (event.latLng) pick([event.latLng.lng(), event.latLng.lat()]);
        });
      }
    }
    function drawTerritory(outline) {
      for (const line of territoryLines) line.setMap(null);
      territoryLines = (outline?.coordinates ?? []).map(ring => new Polyline({
        map,
        path: ring.map(([lng, lat]) => ({ lng, lat })),
        clickable: false,
        strokeColor: '#101b19',
        strokeWeight: 4,
        strokeOpacity: 0.85,
        icons: [{
          icon: { path: 'M 0,-1 0,1', strokeColor: '#ffee78', strokeOpacity: 1, strokeWeight: 2.5, scale: 3 },
          offset: '0',
          repeat: '10px',
        }],
      }));
    }
    function updateTiles(query, displayMode) {
      const signature = query ? displayMode + '?' + query : undefined;
      if (signature === tileKey) return;
      if (tileKey) {
        map.overlayMapTypes.removeAt(0);
        clearTiles();
      }
      tileKey = signature;
      if (!query) return;
      const releases = new Map();
      const cache = new Map();
      clearTiles = () => {
        for (const release of releases.values()) release();
        releases.clear();
        cache.clear();
      };
      map.overlayMapTypes.insertAt(0, {
        tileSize: new Size(TILE_SIZE, TILE_SIZE),
        maxZoom: 22,
        getTile({ x, y }, zoom, ownerDocument) {
          const tile = ownerDocument.createElement('div');
          tile.style.cssText = `position:relative;width:${TILE_SIZE}px;height:${TILE_SIZE}px;overflow:hidden;pointer-events:none;`;
          const url = tileUrl(displayMode, zoom, x, y, query);
          if (!url) return tile;
          const cached = cache.get(url);
          if (cached) {
            cache.delete(url);
            cache.set(url, cached);
            const source = URL.createObjectURL(cached);
            tileImage(tile, 0, 0, TILE_SIZE).src = source;
            releases.set(tile, () => URL.revokeObjectURL(source));
            return tile;
          }

          const previews = cachedTilePreviews(cache, displayMode, query, zoom, x, y).map(({ blob, left, top, size }) => {
            const image = tileImage(tile, left, top, size);
            const source = URL.createObjectURL(blob);
            image.src = source;
            return () => {
              image.remove();
              URL.revokeObjectURL(source);
            };
          });
          const clearPreviews = () => {
            for (const release of previews.splice(0)) release();
          };
          const image = tileImage(tile, 0, 0, TILE_SIZE);
          image.addEventListener('load', clearPreviews, { once: true });
          const cancel = queueTile(url, (source, blob) => {
            cache.delete(url);
            cache.set(url, blob);
            if (cache.size > MAX_CACHED_TILES) cache.delete(cache.keys().next().value);
            image.src = source;
          }, onTileError, onTilePending);
          releases.set(tile, () => {
            cancel();
            clearPreviews();
          });
          return tile;
        },
        releaseTile(tile) {
          releases.get(tile)?.();
          releases.delete(tile);
        },
      });
    }
    function viewport() {
      const bounds = map.getBounds()?.toJSON();
      if (bounds) return [[bounds.west, bounds.south], [bounds.east, bounds.north]];
    }
    const idle = map.addListener('idle', () => {
      const bounds = viewport();
      if (bounds) onViewport(bounds);
    });
    return {
      show(points, mode) {
        updateTiles(points.tileQuery, mode);
      },
      viewport,
      drawTerritory,
      showLocation,
      setLocationPicker,
      fit(bounds, close = false) {
        if (!bounds) {
          map.setCenter({ lat: 0, lng: 0 });
          map.setZoom(2);
          return;
        }
        const [[west, south], [east, north]] = bounds;
        map.fitBounds({ west, south, east, north }, close ? 10 : undefined);
      },
      destroy() {
        restoreAuthFailure();
        idle.remove();
        updateTiles();
        drawTerritory();
        showLocation();
        setLocationPicker();
        element.replaceChildren();
      },
    };
  } catch (error) {
    restoreAuthFailure();
    throw error;
  }
}
