#!/usr/bin/env python3
"""
Generate publication-grade cartographic SVG maps and conceptual diagrams
for the F3 Geography Revision Hub (Units 5.5 & 5.6 Living with Natural Hazards).

Uses real Natural Earth 1:50m coastlines/borders and Peter Bird (2002)
tectonic plate boundary vector data cached under /tmp/f3_geo_cache/.
"""

import json
import math
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path
from xml.sax.saxutils import escape

REPO_ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = REPO_ROOT / "figures"
CACHE_DIR = Path("/tmp/f3_geo_cache")

NE_COUNTRIES_URL = "https://raw.githubusercontent.com/nvkelso/natural-earth-vector/master/geojson/ne_50m_admin_0_countries.geojson"
NE_STATES_URL = "https://raw.githubusercontent.com/nvkelso/natural-earth-vector/master/geojson/ne_50m_admin_1_states_provinces_lines.geojson"
PB_BOUNDARIES_URL = "https://raw.githubusercontent.com/fraxen/tectonicplates/master/GeoJSON/PB2002_boundaries.json"

FONT = "-apple-system, BlinkMacSystemFont, 'Segoe UI', Inter, 'Noto Sans', Arial, sans-serif"

# Map Peter Bird microplates onto major F3/HKDSE curriculum plates so
# confusing intra-continental micro-seams are excluded while major margins stay intact.
MAJOR_PLATE = {
    "EU": "EUR", "AM": "EUR", "OK": "EUR", "ON": "EUR", "YA": "EUR", "SU": "EUR", "MO": "EUR", "TI": "EUR",
    "PS": "PHI", "MA": "PHI",
    "PA": "PAC", "EA": "PAC", "GP": "PAC", "JZ": "PAC", "RI": "COC",
    "NA": "NAM",
    "CO": "COC", "PM": "CAR", "CA": "CAR",
    "NZ": "NAZ",
    "SA": "SAM", "ND": "SAM", "AP": "NAZ",
    "AN": "ANT", "SC": "SCO",
    "AF": "AFR", "SO": "AFR",
    "IN": "IND", "AU": "AUS",
    "JF": "JDF",
}


def ensure_file(url: str, path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists() or path.stat().st_size < 1000:
        urllib.request.urlretrieve(url, path)
    return path


def load_geo_data():
    ne_c = json.loads(ensure_file(NE_COUNTRIES_URL, CACHE_DIR / "ne_50m_admin_0_countries.geojson").read_text("utf-8"))
    ne_s = json.loads(ensure_file(NE_STATES_URL, CACHE_DIR / "ne_50m_states_lines.geojson").read_text("utf-8"))
    pb = json.loads(ensure_file(PB_BOUNDARIES_URL, CACHE_DIR / "PB2002_boundaries.json").read_text("utf-8"))
    return ne_c, ne_s, pb


def halo_text(x, y, txt, size=13, weight="700", fill="#14223b", anchor="middle", halo="#ffffff", halo_w=4, extra=""):
    return (
        f'<text x="{x:.1f}" y="{y:.1f}" text-anchor="{anchor}" '
        f'font-family="{escape(FONT)}" font-size="{size}" font-weight="{weight}" '
        f'stroke="{halo}" stroke-width="{halo_w}" stroke-linejoin="round" paint-order="stroke" '
        f'fill="{fill}" {extra}>{escape(txt)}</text>'
    )


def arrow_def(id_name, color):
    return (
        f'<marker id="{id_name}" viewBox="0 0 10 10" refX="7.5" refY="5" '
        f'markerWidth="6.5" markerHeight="6.5" orient="auto-start-reverse">'
        f'<path d="M 1 1.5 L 8.5 5 L 1 8.5 z" fill="{color}"/></marker>'
    )


def project_box(lon_min, lon_max, lat_min, lat_max, x0, y0, w, h, cos_lat=None, wrap_360=False):
    if cos_lat is None:
        cos_lat = math.cos(math.radians(0.5 * (lat_min + lat_max)))
    dx = (lon_max - lon_min) * cos_lat
    dy = (lat_max - lat_min)
    scale = min(w / dx, h / dy)
    pw = dx * scale
    ph = dy * scale
    ox = x0 + (w - pw) / 2.0
    oy = y0 + (h - ph) / 2.0

    def fn(lon, lat):
        if wrap_360 and lon < 0:
            lon = lon + 360.0
        px = ox + (lon - lon_min) * cos_lat * scale
        py = oy + (lat_max - lat) * scale
        return px, py

    return fn, (ox, oy, ox + pw, oy + ph), scale


def bbox_overlaps(pts, lon_min, lon_max, lat_min, lat_max, wrap_360=False):
    xs = [p[0] + 360.0 if (wrap_360 and p[0] < 0) else p[0] for p in pts]
    ys = [p[1] for p in pts]
    if max(xs) < lon_min - 5 or min(xs) > lon_max + 5:
        return False
    if max(ys) < lat_min - 5 or min(ys) > lat_max + 5:
        return False
    return True


def ring_to_svg(ring, proj, step=1, wrap_360=False, max_jump_deg=35.0):
    if not ring:
        return ""
    pts = ring[::step]
    if pts[-1] != ring[-1]:
        pts.append(ring[-1])
    cmds = []
    prev_lon = None
    first = True
    for lon, lat in pts:
        wlon = lon + 360.0 if (wrap_360 and lon < 0) else lon
        x, y = proj(lon, lat)
        if prev_lon is not None and abs(wlon - prev_lon) > max_jump_deg:
            cmds.append(f"M {x:.1f} {y:.1f}")
        elif first:
            cmds.append(f"M {x:.1f} {y:.1f}")
            first = False
        else:
            cmds.append(f"L {x:.1f} {y:.1f}")
        prev_lon = wlon
    return " ".join(cmds)


def draw_polygons(ne_c, proj, lon_min, lon_max, lat_min, lat_max, wrap_360=False, highlight_names=None, step=1):
    highlight_names = set(highlight_names or [])
    normal_paths = []
    hi_paths = []
    for feat in ne_c["features"]:
        props = feat["properties"]
        name = props.get("ADMIN") or props.get("NAME") or ""
        geom = feat["geometry"]
        polys = [geom["coordinates"]] if geom["type"] == "Polygon" else geom["coordinates"]
        target = hi_paths if name in highlight_names else normal_paths
        for poly in polys:
            outer = poly[0]
            if not bbox_overlaps(outer, lon_min, lon_max, lat_min, lat_max, wrap_360=wrap_360):
                continue
            d = ring_to_svg(outer, proj, step=step, wrap_360=wrap_360)
            if d:
                target.append(d + " Z")
    return normal_paths, hi_paths


def draw_boundaries(pb, proj, lon_min, lon_max, lat_min, lat_max, wrap_360=False, include_subduction=True, include_other=True):
    sub_paths = []
    oth_paths = []
    for feat in pb["features"]:
        p = feat["properties"]
        pa = MAJOR_PLATE.get(p.get("PlateA", ""), p.get("PlateA", ""))
        pb_code = MAJOR_PLATE.get(p.get("PlateB", ""), p.get("PlateB", ""))
        if pa == pb_code:
            continue
        is_sub = (p.get("Type") == "subduction")
        if is_sub and not include_subduction:
            continue
        if (not is_sub) and not include_other:
            continue
        geom = feat["geometry"]
        lines = [geom["coordinates"]] if geom["type"] == "LineString" else geom["coordinates"]
        for line in lines:
            if not bbox_overlaps(line, lon_min, lon_max, lat_min, lat_max, wrap_360=wrap_360):
                continue
            d = ring_to_svg(line, proj, step=1, wrap_360=wrap_360, max_jump_deg=30.0)
            if not d:
                continue
            if is_sub:
                sub_paths.append((d, line))
            else:
                oth_paths.append(d)
    return sub_paths, oth_paths


def teeth_along_line(line, proj, spacing_px=34, side=1, color="#b91c1c"):
    """Draw triangular convergent subduction teeth along projected coordinates."""
    pts = [proj(lon, lat) for lon, lat in line]
    tris = []
    acc = spacing_px * 0.5
    for i in range(len(pts) - 1):
        x1, y1 = pts[i]
        x2, y2 = pts[i + 1]
        seg = math.hypot(x2 - x1, y2 - y1)
        if seg < 1e-3 or seg > 200:
            continue
        ux, uy = (x2 - x1) / seg, (y2 - y1) / seg
        nx, ny = -uy * side, ux * side
        pos = acc
        while pos + spacing_px <= seg:
            pos += spacing_px
            cx = x1 + ux * pos
            cy = y1 + uy * pos
            b1x, b1y = cx - ux * 4.5, cy - uy * 4.5
            b2x, b2y = cx + ux * 4.5, cy + uy * 4.5
            tx, ty = cx + nx * 8.0, cy + ny * 8.0
            tris.append(f'<polygon points="{b1x:.1f},{b1y:.1f} {b2x:.1f},{b2y:.1f} {tx:.1f},{ty:.1f}" fill="{color}"/>')
        acc = (acc + seg) % spacing_px
    return "\n".join(tris)


def north_arrow(x, y):
    return f"""
    <g transform="translate({x:.1f},{y:.1f})">
      <circle cx="0" cy="0" r="18" fill="rgba(255,255,255,0.92)" stroke="#94a3b8" stroke-width="1.2"/>
      <polygon points="0,-13 5,4 0,0 -5,4" fill="#14223b"/>
      <text x="0" y="14" text-anchor="middle" font-family="{escape(FONT)}" font-size="9.5" font-weight="800" fill="#14223b">N</text>
    </g>"""


def star_pin(x, y, fill="#dc2626", r_outer=10, r_inner=4.5):
    pts = []
    for i in range(10):
        ang = -math.pi / 2 + i * math.pi / 5
        r = r_outer if i % 2 == 0 else r_inner
        pts.append(f"{x + r * math.cos(ang):.1f},{y + r * math.sin(ang):.1f}")
    return f'<polygon points="{" ".join(pts)}" fill="{fill}" stroke="#ffffff" stroke-width="2"/>'


# ------------------------------------------------------------------
# 1. Figure 1a — Tectonic Setting of Place X (Kumamoto, SW Japan)
# ------------------------------------------------------------------
def build_fig1a(ne_c, pb) -> str:
    W, H = 800, 540
    lon0, lon1, lat0, lat1 = 121.0, 148.5, 23.0, 45.2
    proj, (ox, oy, ox2, oy2), scale = project_box(lon0, lon1, lat0, lat1, 56, 52, 718, 434)

    norm_p, hi_p = draw_polygons(ne_c, proj, lon0, lon1, lat0, lat1, highlight_names={"Japan"}, step=1)
    sub_lines, oth_lines = draw_boundaries(pb, proj, lon0, lon1, lat0, lat1)

    # Graticule
    grat = []
    for lon in [125, 130, 135, 140, 145]:
        x, _ = proj(lon, lat0)
        grat.append(f'<line x1="{x:.1f}" y1="{oy:.1f}" x2="{x:.1f}" y2="{oy2:.1f}" stroke="#93c5fd" stroke-width="0.7" stroke-dasharray="3,4" opacity="0.65"/>')
        grat.append(f'<text x="{x:.1f}" y="{oy2 + 15:.1f}" text-anchor="middle" font-family="{escape(FONT)}" font-size="10.5" fill="#475569">{lon}°E</text>')
    for lat in [25, 30, 35, 40, 45]:
        _, y = proj(lon0, lat)
        grat.append(f'<line x1="{ox:.1f}" y1="{y:.1f}" x2="{ox2:.1f}" y2="{y:.1f}" stroke="#93c5fd" stroke-width="0.7" stroke-dasharray="3,4" opacity="0.65"/>')
        grat.append(f'<text x="{ox - 7:.1f}" y="{y + 3.5:.1f}" text-anchor="end" font-family="{escape(FONT)}" font-size="10.5" fill="#475569">{lat}°N</text>')

    # Subduction arcs & teeth
    sub_svg = []
    for d, line in sub_lines:
        sub_svg.append(f'<path d="{d}" fill="none" stroke="#b91c1c" stroke-width="3.2" stroke-linecap="round"/>')
        sub_svg.append(teeth_along_line(line, proj, spacing_px=34, side=-1, color="#b91c1c"))
    oth_svg = [f'<path d="{d}" fill="none" stroke="#1e3a8a" stroke-width="2.2" stroke-dasharray="6,4"/>' for d in oth_lines]

    # Key coordinates
    kx, ky = proj(130.7, 32.8)    # Kumamoto (Place X)
    tx, ty = proj(139.7, 35.7)    # Tokyo
    sx, sy = proj(126.98, 37.56)  # Seoul
    # Plate label positions
    eu_x, eu_y = proj(127.5, 40.5)
    sea_x, sea_y = proj(134.8, 38.6)
    ph_x, ph_y = proj(137.4, 30.2)
    pa_x, pa_y = proj(148.0, 32.0)

    # Movement arrows
    # Philippine arrow NW toward Kyushu/Honshu
    pa1 = proj(135.2, 27.6); pa2 = proj(133.2, 29.6)
    # Eurasian arrow SE toward Japan Trench
    ea1 = proj(131.5, 39.2); ea2 = proj(133.8, 36.8)
    # Pacific arrow WNW toward Japan Trench
    pc1 = proj(146.5, 36.8); pc2 = proj(143.6, 37.6)

    # Scale bar ~500 km at 34N: 500 / (111.3 * cos(34)) = 5.42 deg lon
    sb_x1, sb_y = proj(122.4, 24.5)
    sb_x2, _ = proj(122.4 + 5.42, 24.5)

    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" role="img" aria-label="Figure 1a: Tectonic setting of Place X (Kumamoto, SW Japan)">
  <defs>
    <clipPath id="mapClip1a"><rect x="{ox:.1f}" y="{oy:.1f}" width="{ox2-ox:.1f}" height="{oy2-oy:.1f}"/></clipPath>
    <linearGradient id="ocean1a" x1="0" y1="0" x2="1" y2="1"><stop offset="0%" stop-color="#e3f1fc"/><stop offset="100%" stop-color="#c9e2f8"/></linearGradient>
    {arrow_def("arrRed", "#991b1b")}
    {arrow_def("arrDark", "#1e293b")}
  </defs>
  <rect width="{W}" height="{H}" fill="#ffffff" rx="12"/>
  <text x="{ox:.1f}" y="27" font-family="{escape(FONT)}" font-size="16" font-weight="800" fill="#14223b">Figure 1a — Tectonic Setting of Place X (Kumamoto, SW Japan)</text>
  <text x="{ox:.1f}" y="43" font-family="{escape(FONT)}" font-size="11.5" fill="#475569">Plate boundaries &amp; movement direction in East Asia (Test 5.5 / Exam)</text>

  <rect x="{ox:.1f}" y="{oy:.1f}" width="{ox2-ox:.1f}" height="{oy2-oy:.1f}" fill="url(#ocean1a)"/>
  <g clip-path="url(#mapClip1a)">
    {''.join(grat)}
    <path d="{' '.join(norm_p)}" fill="#ebe6d6" stroke="#9b8f74" stroke-width="0.9"/>
    <path d="{' '.join(hi_p)}" fill="#dfd3b2" stroke="#6f6142" stroke-width="1.25"/>
    {''.join(oth_svg)}
    {''.join(sub_svg)}

    <!-- Plate movement arrows -->
    <line x1="{pa1[0]:.1f}" y1="{pa1[1]:.1f}" x2="{pa2[0]:.1f}" y2="{pa2[1]:.1f}" stroke="#1e293b" stroke-width="3" marker-end="url(#arrDark)"/>
    <line x1="{ea1[0]:.1f}" y1="{ea1[1]:.1f}" x2="{ea2[0]:.1f}" y2="{ea2[1]:.1f}" stroke="#1e293b" stroke-width="3" marker-end="url(#arrDark)"/>
    <line x1="{pc1[0]:.1f}" y1="{pc1[1]:.1f}" x2="{pc2[0]:.1f}" y2="{pc2[1]:.1f}" stroke="#1e293b" stroke-width="3" marker-end="url(#arrDark)"/>

    <!-- Labels -->
    {halo_text(eu_x, eu_y, "EURASIAN PLATE", size=14.5, weight="800", fill="#1e293b")}
    {halo_text(sea_x, sea_y, "Sea of Japan", size=11, weight="600", fill="#2563eb")}
    {halo_text(ph_x, ph_y, "PHILIPPINE PLATE", size=13.5, weight="800", fill="#1e293b")}
    {halo_text(ox2 - 12, pa_y, "PACIFIC PLATE", size=13.5, weight="800", fill="#1e293b", anchor="end")}
    {halo_text(*proj(124.2, 32.0), "China", size=11.5, weight="600", fill="#64748b")}
    {halo_text(sx + 8, sy - 6, "S. Korea", size=10.5, weight="600", fill="#64748b")}
    {halo_text(tx - 24, ty + 14, "Honshu", size=10.5, weight="700", fill="#574c35")}

    <!-- Place X Kumamoto callout -->
    <line x1="{kx:.1f}" y1="{ky:.1f}" x2="{kx - 66:.1f}" y2="{ky - 54:.1f}" stroke="#dc2626" stroke-width="2"/>
    <rect x="{kx - 162:.1f}" y="{ky - 88:.1f}" width="152" height="40" rx="8" fill="#fef2f2" stroke="#dc2626" stroke-width="1.8"/>
    <text x="{kx - 86:.1f}" y="{ky - 70:.1f}" text-anchor="middle" font-family="{escape(FONT)}" font-size="12.5" font-weight="800" fill="#991b1b">Place X (Kumamoto)</text>
    <text x="{kx - 86:.1f}" y="{ky - 55:.1f}" text-anchor="middle" font-family="{escape(FONT)}" font-size="10.5" font-weight="600" fill="#b91c1c">SW Japan · Kyushu</text>
    <circle cx="{kx:.1f}" cy="{ky:.1f}" r="14" fill="rgba(220,38,38,0.18)" stroke="#dc2626" stroke-width="1.5"/>
    {star_pin(kx, ky)}

    {north_arrow(ox + 34, oy + 34)}

    <!-- Scale bar -->
    <g transform="translate({sb_x1:.1f},{sb_y:.1f})">
      <rect x="-8" y="-16" width="{sb_x2 - sb_x1 + 36:.1f}" height="28" rx="6" fill="rgba(255,255,255,0.9)" stroke="#cbd5e1"/>
      <line x1="0" y1="2" x2="{sb_x2 - sb_x1:.1f}" y2="2" stroke="#14223b" stroke-width="2.5"/>
      <line x1="0" y1="-3" x2="0" y2="5" stroke="#14223b" stroke-width="2"/>
      <line x1="{sb_x2 - sb_x1:.1f}" y1="-3" x2="{sb_x2 - sb_x1:.1f}" y2="5" stroke="#14223b" stroke-width="2"/>
      <text x="{(sb_x2 - sb_x1)/2:.1f}" y="-4" text-anchor="middle" font-family="{escape(FONT)}" font-size="10.5" font-weight="700" fill="#14223b">0 — 500 km</text>
    </g>

    <!-- Legend -->
    <g transform="translate({ox2 - 216:.1f},{oy2 - 96:.1f})">
      <rect width="206" height="86" rx="10" fill="rgba(255,255,255,0.95)" stroke="#cbd5e1" stroke-width="1.2"/>
      <text x="12" y="18" font-family="{escape(FONT)}" font-size="11" font-weight="800" fill="#14223b">LEGEND</text>
      <line x1="12" y1="33" x2="40" y2="33" stroke="#b91c1c" stroke-width="3.2"/>
      <polygon points="22,33 30,33 26,26" fill="#b91c1c"/>
      <text x="48" y="37" font-family="{escape(FONT)}" font-size="11" fill="#334155">Convergent plate boundary</text>
      <line x1="12" y1="53" x2="40" y2="53" stroke="#1e293b" stroke-width="2.5" marker-end="url(#arrDark)"/>
      <text x="48" y="57" font-family="{escape(FONT)}" font-size="11" fill="#334155">Plate movement direction</text>
      <circle cx="26" cy="72" r="5" fill="#dc2626" stroke="#fff" stroke-width="1.5"/>
      <text x="48" y="76" font-family="{escape(FONT)}" font-size="11" fill="#334155">2016 Quake Epicentre (Place X)</text>
    </g>
  </g>

  <rect x="{ox:.1f}" y="{oy:.1f}" width="{ox2-ox:.1f}" height="{oy2-oy:.1f}" fill="none" stroke="#475569" stroke-width="1.6"/>
  <text x="{ox2:.1f}" y="{H - 12}" text-anchor="end" font-family="{escape(FONT)}" font-size="10" fill="#64748b">Coastlines: Natural Earth 1:50m · Plate boundaries: Bird (2002)</text>
</svg>"""


# ------------------------------------------------------------------
# 2. Figure 2b — Americas Earthquake Belts & San Simeon, CA
# ------------------------------------------------------------------
def sample_quake_dots(proj, seeds):
    """Deterministic coastal belt dots strictly locked to real seismic arcs."""
    arcs = [
        # Alaska - Aleutians
        [(-166, 53.5), (-158, 55.5), (-150, 59.5), (-142, 60.0)],
        # Cascadia + California San Andreas + Gulf of CA
        [(-126.5, 49.0), (-125.0, 44.5), (-124.2, 40.3), (-122.3, 37.6), (-120.8, 35.5), (-118.4, 34.0), (-115.6, 32.5), (-111.0, 27.0)],
        # Mexico - Central America Trench
        [(-105.5, 20.0), (-101.0, 17.5), (-96.5, 15.6), (-91.5, 14.0), (-87.0, 11.8), (-83.5, 9.2)],
        # Caribbean rim
        [(-78.0, 18.2), (-70.0, 18.8), (-61.5, 15.5)],
        # Andes Subduction Zone (Colombia -> Ecuador -> Peru -> Chile)
        [(-78.2, 4.5), (-79.8, 0.2), (-80.8, -4.5), (-78.5, -10.0), (-75.0, -14.8), (-71.2, -18.5), (-70.6, -24.0), (-71.6, -31.5), (-73.2, -37.8), (-74.6, -44.0)],
    ]
    dots = []
    # 7 deterministic clustered points around each arc segment
    for ai, arc in enumerate(arcs):
        for si in range(len(arc) - 1):
            lon1, lat1 = arc[si]
            lon2, lat2 = arc[si + 1]
            for k in range(5):
                t = (k + 0.3) / 5.0
                jitter_lon = math.sin(ai * 13 + si * 7 + k * 3.1) * 1.1
                jitter_lat = math.cos(ai * 11 + si * 5 + k * 2.7) * 0.9
                lon = lon1 + (lon2 - lon1) * t + jitter_lon
                lat = lat1 + (lat2 - lat1) * t + jitter_lat
                x, y = proj(lon, lat)
                r = 2.6 + (k % 2) * 0.9
                dots.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{r:.1f}" fill="#ef4444" fill-opacity="0.72" stroke="#991b1b" stroke-width="0.5"/>')
    # Very few isolated interior quakes so "few in interiors" contrast is accurate
    for ilon, ilat in [(-90.0, 36.5), (-100.0, 52.0), (-58.0, -14.0), (-64.0, -32.0)]:
        x, y = proj(ilon, ilat)
        dots.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="2.3" fill="#f97316" fill-opacity="0.65"/>')
    return "\n".join(dots)


def build_fig2b(ne_c, pb) -> str:
    W, H = 800, 600
    lon0, lon1, lat0, lat1 = -168.0, -34.0, -56.0, 68.0
    proj, (ox, oy, ox2, oy2), _ = project_box(lon0, lon1, lat0, lat1, 56, 50, 720, 496, cos_lat=0.82)

    norm_p, _ = draw_polygons(ne_c, proj, lon0, lon1, lat0, lat1, step=2)
    sub_lines, oth_lines = draw_boundaries(pb, proj, lon0, lon1, lat0, lat1)

    grat = []
    for lon in [-150, -120, -90, -60]:
        x, _ = proj(lon, lat0)
        grat.append(f'<line x1="{x:.1f}" y1="{oy:.1f}" x2="{x:.1f}" y2="{oy2:.1f}" stroke="#93c5fd" stroke-width="0.7" stroke-dasharray="3,4" opacity="0.6"/>')
        grat.append(f'<text x="{x:.1f}" y="{oy2 + 15:.1f}" text-anchor="middle" font-family="{escape(FONT)}" font-size="10.5" fill="#475569">{abs(lon)}°W</text>')
    for lat in [-40, -20, 0, 20, 40, 60]:
        _, y = proj(lon0, lat)
        dash = "7,4" if lat == 0 else "3,4"
        col = "#64748b" if lat == 0 else "#93c5fd"
        grat.append(f'<line x1="{ox:.1f}" y1="{y:.1f}" x2="{ox2:.1f}" y2="{y:.1f}" stroke="{col}" stroke-width="{1.0 if lat==0 else 0.7}" stroke-dasharray="{dash}" opacity="0.7"/>')
        lbl = "0° Eq" if lat == 0 else (f"{lat}°N" if lat > 0 else f"{abs(lat)}°S")
        grat.append(f'<text x="{ox - 7:.1f}" y="{y + 3.5:.1f}" text-anchor="end" font-family="{escape(FONT)}" font-size="10.5" fill="#475569">{lbl}</text>')

    sub_svg = [f'<path d="{d}" fill="none" stroke="#991b1b" stroke-width="2.4"/>' for d, _ in sub_lines]
    oth_svg = [f'<path d="{d}" fill="none" stroke="#1e3a8a" stroke-width="1.8" stroke-dasharray="5,3"/>' for d in oth_lines]
    q_dots = sample_quake_dots(proj, 1)

    sx, sy = proj(-121.2, 35.6)  # San Simeon
    # California transform arrows
    t_p1 = proj(-125.0, 31.5); t_p2 = proj(-128.5, 36.2)
    t_n1 = proj(-116.5, 37.0); t_n2 = proj(-113.5, 33.0)

    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" role="img" aria-label="Figure 2b: Earthquake distribution and plate boundaries in North and South America">
  <defs>
    <clipPath id="mapClip2b"><rect x="{ox:.1f}" y="{oy:.1f}" width="{ox2-ox:.1f}" height="{oy2-oy:.1f}"/></clipPath>
    <linearGradient id="ocean2b" x1="0" y1="0" x2="1" y2="1"><stop offset="0%" stop-color="#e3f1fc"/><stop offset="100%" stop-color="#c9e2f8"/></linearGradient>
    {arrow_def("arr2b", "#1e293b")}
  </defs>
  <rect width="{W}" height="{H}" fill="#ffffff" rx="12"/>
  <text x="{ox:.1f}" y="26" font-family="{escape(FONT)}" font-size="15.5" font-weight="800" fill="#14223b">Figure 2b — Earthquake Belts &amp; Plate Boundaries in North &amp; South America</text>
  <text x="{ox:.1f}" y="42" font-family="{escape(FONT)}" font-size="11.5" fill="#475569">Major plate boundaries, seismic belts &amp; San Simeon, California (Exam Reference)</text>

  <rect x="{ox:.1f}" y="{oy:.1f}" width="{ox2-ox:.1f}" height="{oy2-oy:.1f}" fill="url(#ocean2b)"/>
  <g clip-path="url(#mapClip2b)">
    {''.join(grat)}
    <path d="{' '.join(norm_p)}" fill="#e9e4d3" stroke="#8c7f64" stroke-width="0.8"/>
    {''.join(oth_svg)}
    {''.join(sub_svg)}
    {q_dots}

    <!-- California Transform opposite arrows -->
    <line x1="{t_p1[0]:.1f}" y1="{t_p1[1]:.1f}" x2="{t_p2[0]:.1f}" y2="{t_p2[1]:.1f}" stroke="#1e293b" stroke-width="2.4" marker-end="url(#arr2b)"/>
    <line x1="{t_n1[0]:.1f}" y1="{t_n1[1]:.1f}" x2="{t_n2[0]:.1f}" y2="{t_n2[1]:.1f}" stroke="#1e293b" stroke-width="2.4" marker-end="url(#arr2b)"/>

    <!-- Plate names -->
    {halo_text(*proj(-88, 47), "NORTH AMERICAN PLATE", size=12.5, weight="800", fill="#1e293b")}
    {halo_text(*proj(-145, 22), "PACIFIC PLATE", size=12.5, weight="800", fill="#1e293b")}
    {halo_text(*proj(-99, 8), "COCOS PLATE", size=11, weight="800", fill="#1e293b")}
    {halo_text(*proj(-93, -21), "NAZCA PLATE", size=12, weight="800", fill="#1e293b")}
    {halo_text(*proj(-59, -15), "SOUTH AMERICAN PLATE", size=12, weight="800", fill="#1e293b")}

    <!-- San Simeon callout -->
    <line x1="{sx:.1f}" y1="{sy:.1f}" x2="{ox + 128:.1f}" y2="{sy - 26:.1f}" stroke="#1d4ed8" stroke-width="2"/>
    <rect x="{ox + 12:.1f}" y="{sy - 60:.1f}" width="150" height="36" rx="7" fill="#eff6ff" stroke="#1d4ed8" stroke-width="1.6"/>
    <text x="{ox + 87:.1f}" y="{sy - 43:.1f}" text-anchor="middle" font-family="{escape(FONT)}" font-size="11.5" font-weight="800" fill="#1e3a8a">San Simeon (CA, USA)</text>
    <text x="{ox + 87:.1f}" y="{sy - 29:.1f}" text-anchor="middle" font-family="{escape(FONT)}" font-size="10" font-weight="600" fill="#2563eb">Transform Boundary (2003)</text>
    {star_pin(sx, sy, fill="#2563eb", r_outer=9, r_inner=4)}

    {north_arrow(ox2 - 30, oy + 32)}

    <!-- Legend -->
    <g transform="translate({ox + 12:.1f},{oy2 - 96:.1f})">
      <rect width="234" height="86" rx="9" fill="rgba(255,255,255,0.95)" stroke="#cbd5e1" stroke-width="1.2"/>
      <text x="11" y="18" font-family="{escape(FONT)}" font-size="11" font-weight="800" fill="#14223b">LEGEND</text>
      <line x1="11" y1="33" x2="36" y2="33" stroke="#991b1b" stroke-width="2.6"/>
      <text x="44" y="37" font-family="{escape(FONT)}" font-size="10.5" fill="#334155">Convergent plate boundary</text>
      <line x1="11" y1="52" x2="36" y2="52" stroke="#1e3a8a" stroke-width="2" stroke-dasharray="5,3"/>
      <text x="44" y="56" font-family="{escape(FONT)}" font-size="10.5" fill="#334155">Transform / Divergent boundary</text>
      <circle cx="23" cy="72" r="4" fill="#ef4444" stroke="#991b1b" stroke-width="0.6"/>
      <text x="44" y="76" font-family="{escape(FONT)}" font-size="10.5" fill="#334155">Major earthquake epicentres</text>
    </g>
  </g>

  <rect x="{ox:.1f}" y="{oy:.1f}" width="{ox2-ox:.1f}" height="{oy2-oy:.1f}" fill="none" stroke="#475569" stroke-width="1.6"/>
  <text x="{ox2:.1f}" y="{H - 12}" text-anchor="end" font-family="{escape(FONT)}" font-size="10" fill="#64748b">Coastlines: Natural Earth 1:50m · Plate boundaries: Bird (2002)</text>
</svg>"""


# ------------------------------------------------------------------
# 3. Figure 1b — Pacific Ring of Fire: Place X (Japan) vs Place Y (Ecuador)
# ------------------------------------------------------------------
def build_fig1b(ne_c, pb) -> str:
    W, H = 840, 460
    lon0, lon1, lat0, lat1 = 108.0, 295.0, -40.0, 58.0  # Pacific-centered (295 = 65W)
    proj, (ox, oy, ox2, oy2), _ = project_box(lon0, lon1, lat0, lat1, 52, 48, 764, 370, cos_lat=0.90, wrap_360=True)

    norm_p, hi_p = draw_polygons(ne_c, proj, lon0, lon1, lat0, lat1, wrap_360=True, highlight_names={"Japan", "Ecuador"}, step=2)
    sub_lines, oth_lines = draw_boundaries(pb, proj, lon0, lon1, lat0, lat1, wrap_360=True)

    grat = []
    for lon360 in [120, 150, 180, 210, 240, 270]:
        x, _ = proj(lon360, lat0)
        lbl = "180°" if lon360 == 180 else (f"{lon360}°E" if lon360 < 180 else f"{360-lon360}°W")
        grat.append(f'<line x1="{x:.1f}" y1="{oy:.1f}" x2="{x:.1f}" y2="{oy2:.1f}" stroke="#93c5fd" stroke-width="0.7" stroke-dasharray="3,4" opacity="0.6"/>')
        grat.append(f'<text x="{x:.1f}" y="{oy2 + 15:.1f}" text-anchor="middle" font-family="{escape(FONT)}" font-size="10.5" fill="#475569">{lbl}</text>')
    for lat in [-30, 0, 30, 50]:
        _, y = proj(lon0, lat)
        grat.append(f'<line x1="{ox:.1f}" y1="{y:.1f}" x2="{ox2:.1f}" y2="{y:.1f}" stroke="{"#64748b" if lat==0 else "#93c5fd"}" stroke-width="{1.0 if lat==0 else 0.7}" stroke-dasharray="{"7,4" if lat==0 else "3,4"}" opacity="0.65"/>')
        lbl = "0° Eq" if lat == 0 else (f"{lat}°N" if lat > 0 else f"{abs(lat)}°S")
        grat.append(f'<text x="{ox - 7:.1f}" y="{y + 3.5:.1f}" text-anchor="end" font-family="{escape(FONT)}" font-size="10.5" fill="#475569">{lbl}</text>')

    sub_svg = [f'<path d="{d}" fill="none" stroke="#b91c1c" stroke-width="2.6"/>' for d, _ in sub_lines]
    oth_svg = [f'<path d="{d}" fill="none" stroke="#1e3a8a" stroke-width="1.7" stroke-dasharray="5,3"/>' for d in oth_lines]

    jx, jy = proj(130.7, 32.8)
    ex, ey = proj(-79.9, 0.4)

    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" role="img" aria-label="Figure 1b: Pacific Ring of Fire showing Place X Japan and Place Y Ecuador">
  <defs>
    <clipPath id="mapClip1b"><rect x="{ox:.1f}" y="{oy:.1f}" width="{ox2-ox:.1f}" height="{oy2-oy:.1f}"/></clipPath>
    <linearGradient id="ocean1b" x1="0" y1="0" x2="1" y2="1"><stop offset="0%" stop-color="#e3f1fc"/><stop offset="100%" stop-color="#c9e2f8"/></linearGradient>
  </defs>
  <rect width="{W}" height="{H}" fill="#ffffff" rx="12"/>
  <text x="{ox:.1f}" y="25" font-family="{escape(FONT)}" font-size="15.5" font-weight="800" fill="#14223b">Figure 1b — Pacific Ring of Fire: Place X (Japan 2016) vs. Place Y (Ecuador 2016)</text>
  <text x="{ox:.1f}" y="41" font-family="{escape(FONT)}" font-size="11.5" fill="#475569">Convergent plate boundaries around the Pacific rim comparing an MDC and an LDC event</text>

  <rect x="{ox:.1f}" y="{oy:.1f}" width="{ox2-ox:.1f}" height="{oy2-oy:.1f}" fill="url(#ocean1b)"/>
  <g clip-path="url(#mapClip1b)">
    {''.join(grat)}
    <path d="{' '.join(norm_p)}" fill="#e9e4d3" stroke="#8c7f64" stroke-width="0.8"/>
    <path d="{' '.join(hi_p)}" fill="#fde68a" stroke="#92400e" stroke-width="1.2"/>
    {''.join(oth_svg)}
    {''.join(sub_svg)}

    <!-- Plate Labels -->
    {halo_text(ox + 14, proj(114, 38)[1], "EURASIAN PLATE", size=11.5, weight="800", fill="#1e293b", anchor="start")}
    {halo_text(*proj(131, 16), "PHILIPPINE PLATE", size=10.5, weight="800", fill="#1e293b")}
    {halo_text(*proj(174, 8), "PACIFIC PLATE", size=14, weight="800", fill="#1e293b")}
    {halo_text(*proj(-104, 44), "N. AMERICAN PLATE", size=11.5, weight="800", fill="#1e293b")}
    {halo_text(*proj(-104, -18), "NAZCA PLATE", size=11.5, weight="800", fill="#1e293b")}
    {halo_text(ox2 - 10, proj(-66, -24)[1], "S. AM. PLATE", size=10.5, weight="800", fill="#1e293b", anchor="end")}

    <!-- Place X Japan Box -->
    <line x1="{jx:.1f}" y1="{jy:.1f}" x2="{jx + 60:.1f}" y2="{jy - 28:.1f}" stroke="#1d4ed8" stroke-width="2"/>
    <rect x="{jx + 56:.1f}" y="{jy - 72:.1f}" width="212" height="46" rx="8" fill="#eff6ff" stroke="#1d4ed8" stroke-width="1.7"/>
    <text x="{jx + 162:.1f}" y="{jy - 53:.1f}" text-anchor="middle" font-family="{escape(FONT)}" font-size="12" font-weight="800" fill="#1e3a8a">Place X: Japan (MDC · 2016)</text>
    <text x="{jx + 162:.1f}" y="{jy - 36:.1f}" text-anchor="middle" font-family="{escape(FONT)}" font-size="10.5" font-weight="600" fill="#1d4ed8">Eurasian + Philippine · M7.0 · 49 deaths</text>
    {star_pin(jx, jy, fill="#1d4ed8", r_outer=9.5, r_inner=4.2)}

    <!-- Place Y Ecuador Box -->
    <line x1="{ex:.1f}" y1="{ey:.1f}" x2="{ex - 44:.1f}" y2="{ey - 30:.1f}" stroke="#dc2626" stroke-width="2"/>
    <rect x="{ex - 252:.1f}" y="{ey - 76:.1f}" width="218" height="46" rx="8" fill="#fef2f2" stroke="#dc2626" stroke-width="1.7"/>
    <text x="{ex - 143:.1f}" y="{ey - 57:.1f}" text-anchor="middle" font-family="{escape(FONT)}" font-size="12" font-weight="800" fill="#991b1b">Place Y: Ecuador (LDC · 2016)</text>
    <text x="{ex - 143:.1f}" y="{ey - 40:.1f}" text-anchor="middle" font-family="{escape(FONT)}" font-size="10.5" font-weight="600" fill="#b91c1c">Nazca + S. American · M7.8 · 661 deaths</text>
    {star_pin(ex, ey, fill="#dc2626", r_outer=9.5, r_inner=4.2)}

    {north_arrow(ox + 28, oy + 28)}

    <g transform="translate({ox + 12:.1f},{oy2 - 58:.1f})">
      <rect width="332" height="48" rx="8" fill="rgba(255,255,255,0.94)" stroke="#cbd5e1"/>
      <line x1="12" y1="18" x2="36" y2="18" stroke="#b91c1c" stroke-width="2.6"/>
      <text x="44" y="22" font-family="{escape(FONT)}" font-size="10.5" fill="#334155">Convergent subduction</text>
      <line x1="176" y1="18" x2="200" y2="18" stroke="#1e3a8a" stroke-width="1.8" stroke-dasharray="5,3"/>
      <text x="208" y="22" font-family="{escape(FONT)}" font-size="10.5" fill="#334155">Divergent / Transform</text>
      <text x="12" y="39" font-family="{escape(FONT)}" font-size="10" fill="#64748b">★ Case study epicentres highlighted with shaded countries</text>
    </g>
  </g>

  <rect x="{ox:.1f}" y="{oy:.1f}" width="{ox2-ox:.1f}" height="{oy2-oy:.1f}" fill="none" stroke="#475569" stroke-width="1.6"/>
  <text x="{ox2:.1f}" y="{H - 10}" text-anchor="end" font-family="{escape(FONT)}" font-size="10" fill="#64748b">Coastlines: Natural Earth 1:50m · Plate boundaries: Bird (2002)</text>
</svg>"""


# ------------------------------------------------------------------
# 4. Figure 2c — San Simeon Earthquake (2003): Location & Distance Map
# ------------------------------------------------------------------
def build_fig2c(ne_c, ne_s, pb) -> str:
    W, H = 800, 520
    lon0, lon1, lat0, lat1 = -124.8, -115.6, 32.3, 39.2
    proj, (ox, oy, ox2, oy2), _ = project_box(lon0, lon1, lat0, lat1, 56, 52, 718, 418)

    norm_p, _ = draw_polygons(ne_c, proj, lon0, lon1, lat0, lat1, step=1)
    # State boundary lines
    st_paths = []
    for feat in ne_s["features"]:
        geom = feat["geometry"]
        lines = [geom["coordinates"]] if geom["type"] == "LineString" else geom["coordinates"]
        for line in lines:
            if bbox_overlaps(line, lon0, lon1, lat0, lat1):
                d = ring_to_svg(line, proj, step=1)
                if d:
                    st_paths.append(f'<path d="{d}" fill="none" stroke="#94a3b8" stroke-width="1.1" stroke-dasharray="4,3"/>')

    # Real San Andreas NA-PA line
    _, oth_lines = draw_boundaries(pb, proj, lon0, lon1, lat0, lat1, include_subduction=False, include_other=True)
    fault_svg = [f'<path d="{d}" fill="none" stroke="#b91c1c" stroke-width="3.2"/>' for d in oth_lines]

    grat = []
    for lon in [-124, -122, -120, -118, -116]:
        x, _ = proj(lon, lat0)
        grat.append(f'<line x1="{x:.1f}" y1="{oy:.1f}" x2="{x:.1f}" y2="{oy2:.1f}" stroke="#93c5fd" stroke-width="0.7" stroke-dasharray="3,4" opacity="0.6"/>')
        grat.append(f'<text x="{x:.1f}" y="{oy2 + 15:.1f}" text-anchor="middle" font-family="{escape(FONT)}" font-size="10.5" fill="#475569">{abs(lon)}°W</text>')
    for lat in [33, 35, 37, 39]:
        _, y = proj(lon0, lat)
        grat.append(f'<line x1="{ox:.1f}" y1="{y:.1f}" x2="{ox2:.1f}" y2="{y:.1f}" stroke="#93c5fd" stroke-width="0.7" stroke-dasharray="3,4" opacity="0.6"/>')
        grat.append(f'<text x="{ox - 7:.1f}" y="{y + 3.5:.1f}" text-anchor="end" font-family="{escape(FONT)}" font-size="10.5" fill="#475569">{lat}°N</text>')

    epi_x, epi_y = proj(-121.10, 35.71)
    ss_x, ss_y = proj(-121.19, 35.64)
    sf_x, sf_y = proj(-122.42, 37.77)
    la_x, la_y = proj(-118.24, 34.05)

    # Distance midpoints
    msf_x, msf_y = (epi_x + sf_x) / 2, (epi_y + sf_y) / 2
    mla_x, mla_y = (epi_x + la_x) / 2, (epi_y + la_y) / 2

    # Transform opposing plate movement arrows along San Andreas
    a1s, a1e = proj(-122.7, 35.3), proj(-123.5, 36.6)
    a2s, a2e = proj(-119.1, 36.2), proj(-118.3, 35.0)

    # Scale bar ~200 km at 35.6N (~2.21 deg lon)
    sb1, sby = proj(-124.2, 33.1)
    sb2, _ = proj(-124.2 + 2.21, 33.1)

    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" role="img" aria-label="Figure 2c: San Simeon 2003 Earthquake Location and Distance Map">
  <defs>
    <clipPath id="mapClip2c"><rect x="{ox:.1f}" y="{oy:.1f}" width="{ox2-ox:.1f}" height="{oy2-oy:.1f}"/></clipPath>
    <linearGradient id="ocean2c" x1="0" y1="0" x2="1" y2="1"><stop offset="0%" stop-color="#e3f1fc"/><stop offset="100%" stop-color="#c9e2f8"/></linearGradient>
    {arrow_def("arr2c", "#1e293b")}
  </defs>
  <rect width="{W}" height="{H}" fill="#ffffff" rx="12"/>
  <text x="{ox:.1f}" y="27" font-family="{escape(FONT)}" font-size="16" font-weight="800" fill="#14223b">Figure 2c — San Simeon Earthquake (22 Dec 2003): Location &amp; Distance</text>
  <text x="{ox:.1f}" y="43" font-family="{escape(FONT)}" font-size="11.5" fill="#475569">M6.5 at 11:15 a.m. · Transform plate boundary · Epicentre &gt;320 km from major cities</text>

  <rect x="{ox:.1f}" y="{oy:.1f}" width="{ox2-ox:.1f}" height="{oy2-oy:.1f}" fill="url(#ocean2c)"/>
  <g clip-path="url(#mapClip2c)">
    {''.join(grat)}
    <path d="{' '.join(norm_p)}" fill="#ebe6d6" stroke="#8c7f64" stroke-width="1.1"/>
    {''.join(st_paths)}
    {''.join(fault_svg)}

    <!-- Distance dashed links to SF and LA -->
    <line x1="{epi_x:.1f}" y1="{epi_y:.1f}" x2="{sf_x:.1f}" y2="{sf_y:.1f}" stroke="#1d4ed8" stroke-width="2" stroke-dasharray="6,4"/>
    <line x1="{epi_x:.1f}" y1="{epi_y:.1f}" x2="{la_x:.1f}" y2="{la_y:.1f}" stroke="#1d4ed8" stroke-width="2" stroke-dasharray="6,4"/>
    {halo_text(msf_x + 36, msf_y + 4, "> 320 km", size=11.5, weight="800", fill="#1d4ed8")}
    {halo_text(mla_x - 36, mla_y + 14, "> 320 km", size=11.5, weight="800", fill="#1d4ed8")}

    <!-- Seismic rings around epicentre -->
    <circle cx="{epi_x:.1f}" cy="{epi_y:.1f}" r="36" fill="rgba(220,38,38,0.12)" stroke="#dc2626" stroke-width="1.2" stroke-dasharray="3,3"/>
    <circle cx="{epi_x:.1f}" cy="{epi_y:.1f}" r="20" fill="rgba(220,38,38,0.18)" stroke="#dc2626" stroke-width="1.4"/>

    <!-- San Andreas Transform Arrows -->
    <line x1="{a1s[0]:.1f}" y1="{a1s[1]:.1f}" x2="{a1e[0]:.1f}" y2="{a1e[1]:.1f}" stroke="#1e293b" stroke-width="2.6" marker-end="url(#arr2c)"/>
    <line x1="{a2s[0]:.1f}" y1="{a2s[1]:.1f}" x2="{a2e[0]:.1f}" y2="{a2e[1]:.1f}" stroke="#1e293b" stroke-width="2.6" marker-end="url(#arr2c)"/>
    {halo_text(*proj(-123.5, 34.4), "PACIFIC PLATE", size=12.5, weight="800", fill="#1e293b")}
    {halo_text(ox2 - 14, proj(-118.2, 38.0)[1], "NORTH AMERICAN PLATE", size=12, weight="800", fill="#1e293b", anchor="end")}
    {halo_text(ox2 - 14, proj(-118.0, 35.35)[1], "San Andreas Fault Zone", size=10.5, weight="700", fill="#991b1b", anchor="end")}

    <!-- Cities -->
    <circle cx="{sf_x:.1f}" cy="{sf_y:.1f}" r="6.5" fill="#1e293b" stroke="#fff" stroke-width="1.8"/>
    {halo_text(sf_x + 12, sf_y - 10, "San Francisco", size=12.5, weight="800", fill="#0f172a", anchor="start")}

    <circle cx="{la_x:.1f}" cy="{la_y:.1f}" r="6.5" fill="#1e293b" stroke="#fff" stroke-width="1.8"/>
    {halo_text(la_x - 10, la_y + 18, "Los Angeles", size=12.5, weight="800", fill="#0f172a")}

    <!-- San Simeon & Epicentre callout -->
    <line x1="{epi_x:.1f}" y1="{epi_y:.1f}" x2="{epi_x + 56:.1f}" y2="{epi_y - 36:.1f}" stroke="#dc2626" stroke-width="2"/>
    <rect x="{epi_x + 50:.1f}" y="{epi_y - 68:.1f}" width="184" height="44" rx="8" fill="#fef2f2" stroke="#dc2626" stroke-width="1.7"/>
    <text x="{epi_x + 142:.1f}" y="{epi_y - 49:.1f}" text-anchor="middle" font-family="{escape(FONT)}" font-size="11.5" font-weight="800" fill="#991b1b">2003 Epicentre (M6.5)</text>
    <text x="{epi_x + 142:.1f}" y="{epi_y - 33:.1f}" text-anchor="middle" font-family="{escape(FONT)}" font-size="10" font-weight="600" fill="#b91c1c">9.7 km NE of San Simeon (Pop. 445)</text>
    <circle cx="{ss_x:.1f}" cy="{ss_y:.1f}" r="4.5" fill="#0f172a" stroke="#fff" stroke-width="1.4"/>
    {star_pin(epi_x, epi_y, fill="#dc2626", r_outer=9.5, r_inner=4.2)}

    {north_arrow(ox2 - 30, oy + 32)}

    <!-- Scale bar -->
    <g transform="translate({ox + 18:.1f},{oy2 - 102:.1f})">
      <rect x="-8" y="-16" width="{sb2 - sb1 + 28:.1f}" height="28" rx="6" fill="rgba(255,255,255,0.92)" stroke="#cbd5e1"/>
      <line x1="0" y1="2" x2="{sb2 - sb1:.1f}" y2="2" stroke="#14223b" stroke-width="2.5"/>
      <line x1="0" y1="-3" x2="0" y2="5" stroke="#14223b" stroke-width="2"/>
      <line x1="{sb2 - sb1:.1f}" y1="-3" x2="{sb2 - sb1:.1f}" y2="5" stroke="#14223b" stroke-width="2"/>
      <text x="{(sb2 - sb1)/2:.1f}" y="-4" text-anchor="middle" font-family="{escape(FONT)}" font-size="10.5" font-weight="700" fill="#14223b">0 — 200 km</text>
    </g>

    <!-- Legend -->
    <g transform="translate({ox + 12:.1f},{oy2 - 82:.1f})">
      <rect width="234" height="72" rx="9" fill="rgba(255,255,255,0.95)" stroke="#cbd5e1" stroke-width="1.2"/>
      <line x1="12" y1="20" x2="36" y2="20" stroke="#b91c1c" stroke-width="3"/>
      <text x="44" y="24" font-family="{escape(FONT)}" font-size="10.5" fill="#334155">Transform fault (PA ↔ NA)</text>
      <line x1="12" y1="40" x2="36" y2="40" stroke="#1d4ed8" stroke-width="2" stroke-dasharray="5,3"/>
      <text x="44" y="44" font-family="{escape(FONT)}" font-size="10.5" fill="#334155">Distance to major cities (&gt;320 km)</text>
      <circle cx="24" cy="58" r="4.5" fill="#dc2626" stroke="#fff" stroke-width="1.4"/>
      <text x="44" y="62" font-family="{escape(FONT)}" font-size="10.5" fill="#334155">Epicentre (9.7 km NE of San Simeon)</text>
    </g>
  </g>

  <rect x="{ox:.1f}" y="{oy:.1f}" width="{ox2-ox:.1f}" height="{oy2-oy:.1f}" fill="none" stroke="#475569" stroke-width="1.6"/>
  <text x="{ox2:.1f}" y="{H - 12}" text-anchor="end" font-family="{escape(FONT)}" font-size="10" fill="#64748b">Coastlines: Natural Earth 1:50m · Plate boundary: Bird (2002)</text>
</svg>"""


# ------------------------------------------------------------------
# 5. Figure 3a — Mitigation Framework (Preventive / Protective / Remedial)
# ------------------------------------------------------------------
def build_fig3a() -> str:
    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 840 340" width="840" height="340" role="img" aria-label="Figure 3a: Earthquake Mitigation Stages and LDC Constraints">
  <defs>
    {arrow_def("arr3a", "#64748b")}
  </defs>
  <rect width="840" height="340" fill="#ffffff" rx="12"/>
  <text x="24" y="30" font-family="{escape(FONT)}" font-size="16" font-weight="800" fill="#14223b">Figure 3a — Three Stages of Earthquake Mitigation &amp; Evaluation Framework</text>
  <text x="24" y="48" font-family="{escape(FONT)}" font-size="11.5" fill="#475569">No single measure is enough — combine preventive, protective &amp; remedial measures</text>

  <!-- Card 1 Preventive -->
  <rect x="24" y="64" width="246" height="170" rx="12" fill="#eff6ff" stroke="#2563eb" stroke-width="1.8"/>
  <rect x="24" y="64" width="246" height="34" rx="12" fill="#1d4ed8"/>
  <rect x="24" y="84" width="246" height="14" fill="#1d4ed8"/>
  <text x="147" y="86" text-anchor="middle" font-family="{escape(FONT)}" font-size="13" font-weight="800" fill="#ffffff">1. PREVENTIVE (Before Quake)</text>
  <text x="38" y="118" font-family="{escape(FONT)}" font-size="12" font-weight="700" fill="#1e3a8a">&#8226; Land-use zoning</text>
  <text x="48" y="134" font-family="{escape(FONT)}" font-size="11" fill="#334155">Avoid faults &amp; liquefaction zones</text>
  <text x="38" y="155" font-family="{escape(FONT)}" font-size="12" font-weight="700" fill="#1e3a8a">&#8226; Strict building codes</text>
  <text x="38" y="176" font-family="{escape(FONT)}" font-size="12" font-weight="700" fill="#1e3a8a">&#8226; Seismographs &amp; GPS monitoring</text>
  <text x="38" y="197" font-family="{escape(FONT)}" font-size="12" font-weight="700" fill="#1e3a8a">&#8226; Regular drills &amp; education</text>
  <text x="147" y="222" text-anchor="middle" font-family="{escape(FONT)}" font-size="10.5" font-weight="700" fill="#b91c1c">Limit: Cannot predict or stop quakes</text>

  <line x1="274" y1="149" x2="292" y2="149" stroke="#64748b" stroke-width="2.5" marker-end="url(#arr3a)"/>

  <!-- Card 2 Protective -->
  <rect x="297" y="64" width="246" height="170" rx="12" fill="#f0fdfa" stroke="#0f766e" stroke-width="1.8"/>
  <rect x="297" y="64" width="246" height="34" rx="12" fill="#0f766e"/>
  <rect x="297" y="84" width="246" height="14" fill="#0f766e"/>
  <text x="420" y="86" text-anchor="middle" font-family="{escape(FONT)}" font-size="13" font-weight="800" fill="#ffffff">2. PROTECTIVE (During Quake)</text>
  <text x="311" y="118" font-family="{escape(FONT)}" font-size="12" font-weight="700" fill="#134e4a">&#8226; Earthquake-proof design:</text>
  <text x="321" y="135" font-family="{escape(FONT)}" font-size="11" fill="#334155">Steel frames, dampers, base isolators</text>
  <text x="311" y="156" font-family="{escape(FONT)}" font-size="12" font-weight="700" fill="#134e4a">&#8226; Retrofitting old buildings</text>
  <text x="311" y="177" font-family="{escape(FONT)}" font-size="12" font-weight="700" fill="#134e4a">&#8226; Clear evacuation routes</text>
  <text x="321" y="194" font-family="{escape(FONT)}" font-size="11" fill="#334155">Signed roads to open parks</text>
  <text x="420" y="222" text-anchor="middle" font-family="{escape(FONT)}" font-size="10.5" font-weight="700" fill="#b91c1c">Limit: High cost + suddenness</text>

  <line x1="547" y1="149" x2="565" y2="149" stroke="#64748b" stroke-width="2.5" marker-end="url(#arr3a)"/>

  <!-- Card 3 Remedial -->
  <rect x="570" y="64" width="246" height="170" rx="12" fill="#fffbeb" stroke="#d97706" stroke-width="1.8"/>
  <rect x="570" y="64" width="246" height="34" rx="12" fill="#b45309"/>
  <rect x="570" y="84" width="246" height="14" fill="#b45309"/>
  <text x="693" y="86" text-anchor="middle" font-family="{escape(FONT)}" font-size="13" font-weight="800" fill="#ffffff">3. REMEDIAL (After Quake)</text>
  <text x="584" y="118" font-family="{escape(FONT)}" font-size="12" font-weight="700" fill="#78350f">&#8226; Search &amp; rescue teams</text>
  <text x="594" y="135" font-family="{escape(FONT)}" font-size="11" fill="#334155">Thermal cameras, lifting gear, dogs</text>
  <text x="584" y="156" font-family="{escape(FONT)}" font-size="12" font-weight="700" fill="#78350f">&#8226; Emergency relief &amp; shelters</text>
  <text x="584" y="177" font-family="{escape(FONT)}" font-size="12" font-weight="700" fill="#78350f">&#8226; Foreign aid &amp; insurance</text>
  <text x="594" y="194" font-family="{escape(FONT)}" font-size="11" fill="#334155">Rebuilding funds (slow recovery in LDCs)</text>
  <text x="693" y="222" text-anchor="middle" font-family="{escape(FONT)}" font-size="10.5" font-weight="700" fill="#b91c1c">Limit: Blocked roads delay rescue</text>

  <!-- Evaluation Footer Box -->
  <rect x="24" y="250" width="792" height="72" rx="10" fill="#fef2f2" stroke="#fca5a5" stroke-width="1.5"/>
  <text x="40" y="273" font-family="{escape(FONT)}" font-size="12.5" font-weight="800" fill="#991b1b">LDC EVALUATION CONSTRAINTS (e.g. Place Y · Ecuador, GDP/capita US$6,248):</text>
  <text x="40" y="294" font-family="{escape(FONT)}" font-size="11.5" fill="#334155">1. Lack of capital &amp; engineers to retrofit all ~7,000+ weak buildings &#160;|&#160; 2. Weak enforcement of building codes</text>
  <text x="40" y="311" font-family="{escape(FONT)}" font-size="11.5" fill="#334155">3. Earthquakes strike suddenly (seconds of warning) → must pair buildings with warning, drills, evacuation routes &amp; foreign aid</text>
</svg>"""


# ------------------------------------------------------------------
# 6 & 7. Figure 3b — Hospital Upgrades (Exam unspoiled vs Labeled)
# ------------------------------------------------------------------
def build_fig3b(labeled: bool) -> str:
    if labeled:
        title = "Earthquake-Proof Building Designs — 3 Core Protective Principles"
        sub = "Reference synthesis diagram: compare frame flexibility, vibration damping, and base isolation"
        h1, c1 = "1. SEISMIC RESISTANCE", "Frame bends rather than snapping"
        h2, c2 = "2. SEISMIC DAMPING", "Absorbs vibration → less sway"
        h3, c3 = "3. SEISMIC ISOLATION", "Ground slides beneath steady frame"
        hdr_col = ["#0f766e", "#1d4ed8", "#7c3aed"]
    else:
        title = "Figure 3b — Proposed Hospital Structural Upgrades (Identify Each Principle)"
        sub = "Examine Upgrades A, B & C carefully before writing your geographical answer"
        h1, c1 = "UPGRADE A: Steel Cross-Bracing", "Flexible frame + diagonal X-braces"
        h2, c2 = "UPGRADE B: Internal Dampers", "Pistons / weights inside frame bays"
        h3, c3 = "UPGRADE C: Rubber Base Isolators", "Layered rubber pads under base slab"
        hdr_col = ["#1b365d", "#1b365d", "#1b365d"]

    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 840 340" width="840" height="340" role="img" aria-label="{escape(title)}">
  <defs>
    {arrow_def("arrShear", "#dc2626")}
    {arrow_def("arrDamp", "#2563eb")}
  </defs>
  <rect width="840" height="340" fill="#ffffff" rx="12"/>
  <text x="24" y="30" font-family="{escape(FONT)}" font-size="15.5" font-weight="800" fill="#14223b">{escape(title)}</text>
  <text x="24" y="48" font-family="{escape(FONT)}" font-size="11.5" fill="#475569">{escape(sub)}</text>

  <!-- PANEL A: Steel Cross-Bracing -->
  <rect x="24" y="64" width="248" height="258" rx="12" fill="#f8fafc" stroke="#cbd5e1" stroke-width="1.6"/>
  <rect x="24" y="64" width="248" height="34" rx="12" fill="{hdr_col[0]}"/>
  <rect x="24" y="84" width="248" height="14" fill="{hdr_col[0]}"/>
  <text x="148" y="86" text-anchor="middle" font-family="{escape(FONT)}" font-size="12" font-weight="800" fill="#ffffff">{escape(h1)}</text>

  <!-- Ground -->
  <rect x="52" y="254" width="192" height="12" rx="3" fill="#94a3b8"/>
  <!-- Building Frame with slight flex + X braces -->
  <g stroke="#1e3a8a" stroke-width="4" fill="none">
    <rect x="86" y="122" width="124" height="132"/>
    <line x1="86" y1="166" x2="210" y2="166"/>
    <line x1="86" y1="210" x2="210" y2="210"/>
    <line x1="148" y1="122" x2="148" y2="254"/>
  </g>
  <!-- Diagonal X-bracing highlighted in amber/orange -->
  <g stroke="#d97706" stroke-width="3">
    <line x1="88" y1="124" x2="146" y2="164"/><line x1="146" y1="124" x2="88" y2="164"/>
    <line x1="150" y1="168" x2="208" y2="208"/><line x1="208" y1="168" x2="150" y2="208"/>
    <line x1="88" y1="212" x2="146" y2="252"/><line x1="146" y1="212" x2="88" y2="252"/>
  </g>
  <line x1="48" y1="148" x2="78" y2="148" stroke="#dc2626" stroke-width="3" marker-end="url(#arrShear)"/>
  <line x1="248" y1="194" x2="218" y2="194" stroke="#dc2626" stroke-width="3" marker-end="url(#arrShear)"/>
  <text x="148" y="286" text-anchor="middle" font-family="{escape(FONT)}" font-size="11.5" font-weight="700" fill="#1e293b">{escape(c1)}</text>
  <text x="148" y="305" text-anchor="middle" font-family="{escape(FONT)}" font-size="10.5" fill="#475569">Strong flexible frame holds together</text>

  <!-- PANEL B: Internal Dampers -->
  <rect x="296" y="64" width="248" height="258" rx="12" fill="#f8fafc" stroke="#cbd5e1" stroke-width="1.6"/>
  <rect x="296" y="64" width="248" height="34" rx="12" fill="{hdr_col[1]}"/>
  <rect x="296" y="84" width="248" height="14" fill="{hdr_col[1]}"/>
  <text x="420" y="86" text-anchor="middle" font-family="{escape(FONT)}" font-size="12" font-weight="800" fill="#ffffff">{escape(h2)}</text>

  <rect x="324" y="254" width="192" height="12" rx="3" fill="#94a3b8"/>
  <g stroke="#334155" stroke-width="3.5" fill="none">
    <rect x="358" y="122" width="124" height="132"/>
    <line x1="358" y1="166" x2="482" y2="166"/>
    <line x1="358" y1="210" x2="482" y2="210"/>
  </g>
  <!-- Viscous damper piston cylinders inside bays -->
  <g>
    <line x1="364" y1="162" x2="476" y2="128" stroke="#0284c7" stroke-width="4"/>
    <rect x="404" y="138" width="32" height="14" rx="3" transform="rotate(-17 420 145)" fill="#0369a1" stroke="#fff" stroke-width="1.2"/>
    <line x1="364" y1="206" x2="476" y2="172" stroke="#0284c7" stroke-width="4"/>
    <rect x="404" y="182" width="32" height="14" rx="3" transform="rotate(-17 420 189)" fill="#0369a1" stroke="#fff" stroke-width="1.2"/>
    <!-- Sway waves shrinking -->
    <path d="M 326 150 Q 332 138 338 150 T 350 150" fill="none" stroke="#dc2626" stroke-width="2.2"/>
    <path d="M 490 150 Q 494 146 498 150 T 506 150" fill="none" stroke="#15803d" stroke-width="2"/>
  </g>
  <text x="420" y="286" text-anchor="middle" font-family="{escape(FONT)}" font-size="11.5" font-weight="700" fill="#1e293b">{escape(c2)}</text>
  <text x="420" y="305" text-anchor="middle" font-family="{escape(FONT)}" font-size="10.5" fill="#475569">Converts shaking into harmless heat</text>

  <!-- PANEL C: Rubber Base Isolators -->
  <rect x="568" y="64" width="248" height="258" rx="12" fill="#f8fafc" stroke="#cbd5e1" stroke-width="1.6"/>
  <rect x="568" y="64" width="248" height="34" rx="12" fill="{hdr_col[2]}"/>
  <rect x="568" y="84" width="248" height="14" fill="{hdr_col[2]}"/>
  <text x="692" y="86" text-anchor="middle" font-family="{escape(FONT)}" font-size="12" font-weight="800" fill="#ffffff">{escape(h3)}</text>

  <!-- Steady building sitting ABOVE isolator bearings -->
  <g stroke="#334155" stroke-width="3.5" fill="#e2e8f0">
    <rect x="630" y="116" width="124" height="106"/>
    <line x1="630" y1="152" x2="754" y2="152"/>
    <line x1="630" y1="188" x2="754" y2="188"/>
    <line x1="692" y1="116" x2="692" y2="222"/>
  </g>
  <!-- Rubber + steel base isolators -->
  <g>
    <rect x="640" y="224" width="26" height="22" rx="4" fill="#1e293b" stroke="#7c3aed" stroke-width="2"/>
    <line x1="642" y1="231" x2="664" y2="231" stroke="#cbd5e1" stroke-width="2"/>
    <line x1="642" y1="239" x2="664" y2="239" stroke="#cbd5e1" stroke-width="2"/>
    <rect x="718" y="224" width="26" height="22" rx="4" fill="#1e293b" stroke="#7c3aed" stroke-width="2"/>
    <line x1="720" y1="231" x2="742" y2="231" stroke="#cbd5e1" stroke-width="2"/>
    <line x1="720" y1="239" x2="742" y2="239" stroke="#cbd5e1" stroke-width="2"/>
  </g>
  <!-- Shifting ground slab with opposing arrows -->
  <rect x="598" y="248" width="188" height="16" rx="4" fill="#94a3b8"/>
  <line x1="628" y1="256" x2="604" y2="256" stroke="#dc2626" stroke-width="2.5" marker-end="url(#arrShear)"/>
  <line x1="756" y1="256" x2="780" y2="256" stroke="#dc2626" stroke-width="2.5" marker-end="url(#arrShear)"/>
  <text x="692" y="286" text-anchor="middle" font-family="{escape(FONT)}" font-size="11.5" font-weight="700" fill="#1e293b">{escape(c3)}</text>
  <text x="692" y="305" text-anchor="middle" font-family="{escape(FONT)}" font-size="10.5" fill="#475569">Upper hospital stays upright &amp; steady</text>
</svg>"""


# ------------------------------------------------------------------
# 8. Figure 0 — Crust Subduction + Focus vs. Epicentre Diagram
# ------------------------------------------------------------------
def build_fig0a() -> str:
    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 840 340" width="840" height="340" role="img" aria-label="Figure 0: Oceanic vs Continental Subduction and Earthquake Focus vs Epicentre">
  <defs>
    {arrow_def("arr0", "#1e293b")}
    {arrow_def("arrMag", "#dc2626")}
  </defs>
  <rect width="840" height="340" fill="#ffffff" rx="12"/>
  <text x="24" y="28" font-family="{escape(FONT)}" font-size="15.5" font-weight="800" fill="#14223b">Plate Boundaries (Convergent Subduction) &amp; Focus vs. Epicentre</text>

  <!-- LEFT PANEL: Ocean-Continent Subduction -->
  <rect x="24" y="42" width="388" height="282" rx="12" fill="#f8fafc" stroke="#cbd5e1" stroke-width="1.5"/>
  <text x="218" y="64" text-anchor="middle" font-family="{escape(FONT)}" font-size="13" font-weight="800" fill="#991b1b">A. Oceanic vs. Continental Crust (Convergent)</text>

  <!-- Ocean water -->
  <path d="M 38 112 L 198 112 L 178 134 L 38 134 Z" fill="#bae6fd"/>
  <!-- Asthenosphere / Mantle -->
  <rect x="38" y="160" width="360" height="106" rx="6" fill="#fed7aa"/>
  <text x="126" y="232" text-anchor="middle" font-family="{escape(FONT)}" font-size="11.5" font-weight="700" fill="#9a3412">Mantle (convection currents)</text>

  <!-- Subducting Oceanic Crust (thin, dense) -->
  <path d="M 38 134 L 180 134 L 280 245 L 266 258 L 168 150 L 38 150 Z" fill="#334155"/>
  <text x="98" y="128" text-anchor="middle" font-family="{escape(FONT)}" font-size="10.5" font-weight="800" fill="#0f172a">Oceanic Crust</text>
  <text x="98" y="146" text-anchor="middle" font-family="{escape(FONT)}" font-size="9.5" font-weight="700" fill="#f8fafc">Thin (5–10 km) · DENSER</text>

  <!-- Continental Crust (thick, less dense) -->
  <path d="M 180 134 L 222 104 L 284 94 L 398 94 L 398 168 L 210 168 Z" fill="#d6d3c4" stroke="#78716c" stroke-width="1.2"/>
  <text x="308" y="124" text-anchor="middle" font-family="{escape(FONT)}" font-size="11" font-weight="800" fill="#1e293b">Continental Crust</text>
  <text x="308" y="140" text-anchor="middle" font-family="{escape(FONT)}" font-size="9.5" fill="#475569">Thick (30–70 km) · Less dense</text>

  <!-- Opposing plate arrows + subducting arrow -->
  <line x1="70" y1="100" x2="124" y2="100" stroke="#1e293b" stroke-width="2.5" marker-end="url(#arr0)"/>
  <line x1="364" y1="84" x2="310" y2="84" stroke="#1e293b" stroke-width="2.5" marker-end="url(#arr0)"/>
  <line x1="196" y1="168" x2="246" y2="220" stroke="#dc2626" stroke-width="2.5" marker-end="url(#arrMag)"/>
  {halo_text(170, 178, "Subducts!", size=10.5, weight="800", fill="#b91c1c")}

  <!-- Mini Divergent & Transform strip -->
  <rect x="38" y="276" width="174" height="38" rx="7" fill="#eff6ff" stroke="#93c5fd"/>
  <text x="125" y="292" text-anchor="middle" font-family="{escape(FONT)}" font-size="10.5" font-weight="800" fill="#1e3a8a">Divergent: ← | → Tension</text>
  <text x="125" y="306" text-anchor="middle" font-family="{escape(FONT)}" font-size="9.5" fill="#334155">e.g. Mid-Atlantic Ridge</text>

  <rect x="224" y="276" width="174" height="38" rx="7" fill="#fef3c7" stroke="#fcd34d"/>
  <text x="311" y="292" text-anchor="middle" font-family="{escape(FONT)}" font-size="10.5" font-weight="800" fill="#92400e">Transform: ↑ | ↓ Slide Past</text>
  <text x="311" y="306" text-anchor="middle" font-family="{escape(FONT)}" font-size="9.5" fill="#334155">e.g. San Simeon / California</text>

  <!-- RIGHT PANEL: Focus vs Epicentre -->
  <rect x="428" y="42" width="388" height="282" rx="12" fill="#f8fafc" stroke="#cbd5e1" stroke-width="1.5"/>
  <text x="622" y="64" text-anchor="middle" font-family="{escape(FONT)}" font-size="13" font-weight="800" fill="#1d4ed8">B. Focus, Epicentre &amp; Seismic Waves</text>

  <!-- Earth cross section block -->
  <rect x="444" y="138" width="356" height="130" rx="6" fill="#e7e2d3" stroke="#94a3b8"/>
  <rect x="444" y="132" width="356" height="10" fill="#86efac" stroke="#16a34a" stroke-width="1"/>
  <!-- Fault line -->
  <line x1="654" y1="126" x2="544" y2="268" stroke="#991b1b" stroke-width="3" stroke-dasharray="6,4"/>
  <!-- Focus & Waves -->
  <circle cx="585" cy="215" r="24" fill="none" stroke="#dc2626" stroke-width="1.4" opacity="0.8"/>
  <circle cx="585" cy="215" r="44" fill="none" stroke="#dc2626" stroke-width="1.2" stroke-dasharray="4,3" opacity="0.65"/>
  <circle cx="585" cy="215" r="66" fill="none" stroke="#ef4444" stroke-width="1" stroke-dasharray="3,4" opacity="0.5"/>
  {star_pin(585, 215, fill="#dc2626", r_outer=9, r_inner=4)}

  <!-- Vertical dashed line up to Epicentre -->
  <line x1="585" y1="132" x2="585" y2="204" stroke="#1d4ed8" stroke-width="1.8" stroke-dasharray="3,3"/>
  <polygon points="585,120 577,133 593,133" fill="#1d4ed8" stroke="#ffffff" stroke-width="1.5"/>

  <!-- Labels -->
  <rect x="462" y="84" width="234" height="36" rx="7" fill="#eff6ff" stroke="#2563eb"/>
  <text x="579" y="100" text-anchor="middle" font-family="{escape(FONT)}" font-size="11.5" font-weight="800" fill="#1e3a8a">EPICENTRE (Earth's surface)</text>
  <text x="579" y="114" text-anchor="middle" font-family="{escape(FONT)}" font-size="10" fill="#1d4ed8">Directly above focus → strongest shaking</text>

  {halo_text(704, 210, "FOCUS (underground)", size=11, weight="800", fill="#991b1b")}
  {halo_text(704, 225, "Rock breaks & seismic", size=10, weight="600", fill="#7f1d1d")}
  {halo_text(704, 238, "waves are released here", size=10, weight="600", fill="#7f1d1d")}

  <rect x="444" y="278" width="356" height="36" rx="7" fill="#fef2f2" stroke="#fca5a5"/>
  <text x="622" y="294" text-anchor="middle" font-family="{escape(FONT)}" font-size="10.5" font-weight="800" fill="#991b1b">Shallow Focus (&lt;70 km) = MORE Destructive</text>
  <text x="622" y="308" text-anchor="middle" font-family="{escape(FONT)}" font-size="10" fill="#334155">Seismic waves travel shorter distance → less energy lost before surface</text>
</svg>"""


# ------------------------------------------------------------------
# 9. Figure 4a — Mount Agung & East Bali Coast (LDC) Topographic Map
# ------------------------------------------------------------------
DEM_Z = 11
DEM_TILE_URL = "https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{x}/{y}.png"


def _load_bali_dem():
    from PIL import Image

    dem_dir = CACHE_DIR / "dem"
    dem_dir.mkdir(parents=True, exist_ok=True)
    tiles = {}
    for x in range(1680, 1683):
        for y in range(1070, 1073):
            fp = dem_dir / f"z{DEM_Z}_{x}_{y}.png"
            if not fp.exists() or fp.stat().st_size < 100:
                ensure_file(DEM_TILE_URL.format(z=DEM_Z, x=x, y=y), fp)
            tiles[(x, y)] = Image.open(fp).convert("RGB")

    def elev_at(lat, lon):
        n = 2 ** DEM_Z
        fx = (lon + 180.0) / 360.0 * n
        fy = (1.0 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2.0 * n
        tx, ty = int(fx), int(fy)
        px = max(0, min(255, int((fx - tx) * 256)))
        py = max(0, min(255, int((fy - ty) * 256)))
        r, g, b = tiles[(tx, ty)].getpixel((px, py))
        return (r * 256.0 + g + b / 256.0) - 32768.0

    return elev_at


def _marching_segments(grid, level):
    """Extract oriented iso-contour segments (x, y in grid indices) via Marching Squares."""
    ny = len(grid)
    nx = len(grid[0])
    segs = []

    def interp(v1, v2):
        dv = v2 - v1
        if abs(dv) < 1e-9:
            return 0.5
        t = (level - v1) / dv
        return max(0.02, min(0.98, t))

    for iy in range(ny - 1):
        row0 = grid[iy]
        row1 = grid[iy + 1]
        for ix in range(nx - 1):
            # Corners: v00=TL(ix,iy), v10=TR(ix+1,iy), v11=BR(ix+1,iy+1), v01=BL(ix,iy+1)
            v00 = row0[ix]
            v10 = row0[ix + 1]
            v11 = row1[ix + 1]
            v01 = row1[ix]
            b0 = 1 if v00 >= level else 0
            b1 = 2 if v10 >= level else 0
            b2 = 4 if v11 >= level else 0
            b3 = 8 if v01 >= level else 0
            code = b0 | b1 | b2 | b3
            if code == 0 or code == 15:
                continue

            # Edge points: 0=Top(00-10), 1=Right(10-11), 2=Bottom(01-11), 3=Left(00-01)
            def e_pt(edge):
                if edge == 0:
                    return (ix + interp(v00, v10), float(iy))
                if edge == 1:
                    return (float(ix + 1), iy + interp(v10, v11))
                if edge == 2:
                    return (ix + interp(v01, v11), float(iy + 1))
                return (float(ix), iy + interp(v00, v01))

            pairs = []
            if code in (1, 14):
                pairs = [(3, 0)]
            elif code in (2, 13):
                pairs = [(0, 1)]
            elif code in (4, 11):
                pairs = [(1, 2)]
            elif code in (8, 7):
                pairs = [(2, 3)]
            elif code in (3, 12):
                pairs = [(3, 1)]
            elif code in (6, 9):
                pairs = [(0, 2)]
            elif code == 5:
                center = 0.25 * (v00 + v10 + v11 + v01)
                pairs = [(3, 0), (1, 2)] if center >= level else [(0, 1), (2, 3)]
            elif code == 10:
                center = 0.25 * (v00 + v10 + v11 + v01)
                pairs = [(0, 1), (2, 3)] if center >= level else [(3, 0), (1, 2)]

            for ea, eb in pairs:
                segs.append((e_pt(ea), e_pt(eb)))
    return segs


def _stitch_polylines(segs):
    """Chain unordered Marching Squares segments into continuous polylines."""
    def q(pt):
        return (round(pt[0], 3), round(pt[1], 3))

    adj = {}
    edges = []
    for idx, (a, b) in enumerate(segs):
        qa, qb = q(a), q(b)
        if qa == qb:
            continue
        edges.append((qa, qb))
        ei = len(edges) - 1
        adj.setdefault(qa, []).append((ei, qb))
        adj.setdefault(qb, []).append((ei, qa))

    used = [False] * len(edges)
    lines = []

    # First trace open chains starting from degree-1 endpoints
    for start_pt, nbrs in list(adj.items()):
        active = [x for x in nbrs if not used[x[0]]]
        if len(active) != 1:
            continue
        chain = [start_pt]
        cur = start_pt
        while True:
            nxt = None
            for ei, nb in adj.get(cur, ()):
                if not used[ei]:
                    nxt = (ei, nb)
                    break
            if nxt is None:
                break
            used[nxt[0]] = True
            cur = nxt[1]
            chain.append(cur)
        if len(chain) >= 2:
            lines.append(chain)

    # Trace remaining closed rings
    for ei, (qa, qb) in enumerate(edges):
        if used[ei]:
            continue
        used[ei] = True
        chain = [qa, qb]
        cur = qb
        while cur != qa:
            nxt = None
            for nei, nb in adj.get(cur, ()):
                if not used[nei]:
                    nxt = (nei, nb)
                    break
            if nxt is None:
                break
            used[nxt[0]] = True
            cur = nxt[1]
            chain.append(cur)
        if len(chain) >= 3:
            lines.append(chain)

    return lines


def _grid_lines_to_svg(lines, proj, lon0, dlon, lat1, dlat, offset=0.0, close=False, step=1):
    paths = []
    for pts in lines:
        if close and len(pts) < 4:
            continue
        sampled = pts[::step]
        if pts[-1] != sampled[-1]:
            sampled.append(pts[-1])
        cmds = []
        for idx, (gx, gy) in enumerate(sampled):
            lon = lon0 + (gx - offset) * dlon
            lat = lat1 - (gy - offset) * dlat
            px, py = proj(lon, lat)
            cmds.append(f"{'M' if idx == 0 else 'L'} {px:.1f} {py:.1f}")
        if close:
            cmds.append("Z")
        paths.append(" ".join(cmds))
    return " ".join(paths)


def build_fig4a() -> str:
    W, H = 840, 620
    lon0, lon1 = 115.35, 115.75
    lat0, lat1 = -8.55, -8.21
    proj, (ox, oy, ox2, oy2), _ = project_box(lon0, lon1, lat0, lat1, 64, 52, 742, 504)

    elev_at = _load_bali_dem()
    nx, ny = 148, 130
    dlon = (lon1 - lon0) / (nx - 1)
    dlat = (lat1 - lat0) / (ny - 1)

    raw_grid = []
    for iy in range(ny):
        lat = lat1 - iy * dlat
        row = []
        for ix in range(nx):
            lon = lon0 + ix * dlon
            row.append(elev_at(lat, lon))
        raw_grid.append(row)

    # Smooth land interior gently to remove 1-px DEM noise on contours
    smooth = [r[:] for r in raw_grid]
    for iy in range(1, ny - 1):
        for ix in range(1, nx - 1):
            if raw_grid[iy][ix] > 15.0:
                smooth[iy][ix] = (
                    4.0 * raw_grid[iy][ix]
                    + raw_grid[iy - 1][ix] + raw_grid[iy + 1][ix]
                    + raw_grid[iy][ix - 1] + raw_grid[iy][ix + 1]
                ) / 8.0

    # Padded grids for closed land / hypsometric polygons
    def make_padded(src):
        pad = [[-120.0] * (nx + 2) for _ in range(ny + 2)]
        for iy in range(ny):
            for ix in range(nx):
                pad[iy + 1][ix + 1] = src[iy][ix]
        return pad

    pad_raw = make_padded(raw_grid)
    pad_sm = make_padded(smooth)
    land_d = _grid_lines_to_svg(_stitch_polylines(_marching_segments(pad_raw, 0.5)), proj, lon0, dlon, lat1, dlat, offset=1.0, close=True, step=1)
    band1000_d = _grid_lines_to_svg(_stitch_polylines(_marching_segments(pad_sm, 1000.0)), proj, lon0, dlon, lat1, dlat, offset=1.0, close=True, step=1)
    band2000_d = _grid_lines_to_svg(_stitch_polylines(_marching_segments(pad_sm, 2000.0)), proj, lon0, dlon, lat1, dlat, offset=1.0, close=True, step=1)

    minor_levels = [200, 400, 600, 800, 1200, 1400, 1600, 1800, 2200, 2400, 2600, 2800]
    major_levels = [1000, 2000]
    minor_paths = []
    for lv in minor_levels:
        d = _grid_lines_to_svg(_stitch_polylines(_marching_segments(smooth, float(lv))), proj, lon0, dlon, lat1, dlat, step=2)
        if d:
            minor_paths.append(d)
    major_paths = []
    for lv in major_levels:
        d = _grid_lines_to_svg(_stitch_polylines(_marching_segments(smooth, float(lv))), proj, lon0, dlon, lat1, dlat, step=2)
        if d:
            major_paths.append(d)

    # Radial rivers from Mount Agung upper cone (including channels near Selat/E, Manggis/C, and N/E flanks)
    river_seeds = [
        (-8.365, 115.485), (-8.382, 115.478), (-8.395, 115.468),
        (-8.388, 115.498), (-8.386, 115.515), (-8.374, 115.534),
        (-8.352, 115.545), (-8.332, 115.546), (-8.308, 115.536),
        (-8.292, 115.514), (-8.296, 115.486), (-8.318, 115.465),
    ]
    river_paths = []
    for slat, slon in river_seeds:
        ix = max(1, min(nx - 2, round((slon - lon0) / dlon)))
        iy = max(1, min(ny - 2, round((lat1 - slat) / dlat)))
        pts = [(ix, iy)]
        seen = {(ix, iy)}
        cur_e = smooth[iy][ix]
        for _ in range(120):
            best = None
            best_score = 0.0
            for dy in (-1, 0, 1):
                for dx in (-1, 0, 1):
                    if dx == 0 and dy == 0:
                        continue
                    nx_i, ny_i = ix + dx, iy + dy
                    if nx_i <= 0 or nx_i >= nx - 1 or ny_i <= 0 or ny_i >= ny - 1:
                        continue
                    if (nx_i, ny_i) in seen:
                        continue
                    drop = (cur_e - smooth[ny_i][nx_i]) / math.hypot(dx, dy)
                    if drop > best_score:
                        best_score = drop
                        best = (nx_i, ny_i)
            if best is None or best_score < 0.8:
                break
            ix, iy = best
            pts.append((ix, iy))
            seen.add((ix, iy))
            cur_e = smooth[iy][ix]
            if cur_e <= 1.0:
                break
        if len(pts) >= 6:
            cmds = []
            for k, (gx, gy) in enumerate(pts):
                px, py = proj(lon0 + gx * dlon, lat1 - gy * dlat)
                cmds.append(f"{'M' if k == 0 else 'L'} {px:.1f} {py:.1f}")
            river_paths.append(" ".join(cmds))

    # Graticule every 0.1 deg lon and 0.08 deg lat
    grat = []
    for lon_x in (115.40, 115.50, 115.60, 115.70):
        px, _ = proj(lon_x, lat0)
        grat.append(f'<line x1="{px:.1f}" y1="{oy:.1f}" x2="{px:.1f}" y2="{oy2:.1f}" stroke="#94a3b8" stroke-width="0.65" stroke-dasharray="3,4" opacity="0.65"/>')
        grat.append(f'<text x="{px:.1f}" y="{oy2 + 15:.1f}" text-anchor="middle" font-family="{escape(FONT)}" font-size="10.5" fill="#475569">{lon_x:.2f}°E</text>')
    for lat_y in (-8.50, -8.40, -8.30):
        _, py = proj(lon0, lat_y)
        grat.append(f'<line x1="{ox:.1f}" y1="{py:.1f}" x2="{ox2:.1f}" y2="{py:.1f}" stroke="#94a3b8" stroke-width="0.65" stroke-dasharray="3,4" opacity="0.65"/>')
        grat.append(f'<text x="{ox - 7:.1f}" y="{py + 3.5:.1f}" text-anchor="end" font-family="{escape(FONT)}" font-size="10.5" fill="#475569">{abs(lat_y):.2f}°S</text>')

    # Cross-section P-Q across Mount Agung summit (lat=-8.340, lon 115.420 -> 115.635)
    p_x, p_y = proj(115.420, -8.340)
    q_x, q_y = proj(115.635, -8.340)
    sum_x, sum_y = proj(115.498, -8.340)

    # Exact E-flank crossings along P-Q at 600 m (115.568E) and 2600 m (115.517E)
    def find_lon_cross(target):
        for i in range(600):
            lon_c = 115.635 - i * (115.635 - 115.498) / 600.0
            if elev_at(-8.340, lon_c) >= target:
                return lon_c
        return None

    lon_600 = find_lon_cross(600.0) or 115.568
    lon_2600 = find_lon_cross(2600.0) or 115.516
    c600_x, c600_y = proj(lon_600, -8.340)
    c2600_x, c2600_y = proj(lon_2600, -8.340)

    # Candidate towns A-E (strictly neutral facts-only symbols & labels)
    towns = [
        ("A", "Padangbai (6 m)", -8.532, 115.507, -12, 4, "end"),
        ("B", "Candidasa (14 m)", -8.508, 115.567, -12, -10, "end"),
        ("C", "Manggis (37 m)", -8.485, 115.525, -14, -10, "end"),
        ("D", "Amlapura (92 m)", -8.447, 115.612, 14, -8, "start"),
        ("E", "Selat (523 m)", -8.436, 115.474, -14, 14, "end"),
    ]
    town_svg = []
    for code, lbl, tlat, tlon, dx, dy, anc in towns:
        tx, ty = proj(tlon, tlat)
        town_svg.append(
            f'<circle cx="{tx:.1f}" cy="{ty:.1f}" r="9" fill="#ffffff" stroke="#0f172a" stroke-width="2.2"/>'
            f'<text x="{tx:.1f}" y="{ty + 3.8:.1f}" text-anchor="middle" font-family="{escape(FONT)}" font-size="10.5" font-weight="800" fill="#0f172a">{code}</text>'
            + halo_text(tx + dx, ty + dy, f"{code} · {lbl}", size=10.8, weight="800", fill="#0f172a", anchor=anc, halo_w=4.5)
        )

    # Scale bar 0 — 5 — 10 km at 8.38S (~0.0908 deg lon = 10 km)
    sb_x1, sb_y = proj(115.62, -8.255)
    sb_xmid, _ = proj(115.62 + 0.0454, -8.255)
    sb_x2, _ = proj(115.62 + 0.0908, -8.255)

    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" role="img" aria-label="Figure 4a: Topographic map of Mount Agung and East Bali Coast, Indonesia">
  <defs>
    <clipPath id="mapClip4a"><rect x="{ox:.1f}" y="{oy:.1f}" width="{ox2-ox:.1f}" height="{oy2-oy:.1f}"/></clipPath>
    <linearGradient id="ocean4a" x1="0" y1="0" x2="1" y2="1"><stop offset="0%" stop-color="#dfeffc"/><stop offset="100%" stop-color="#c3dff6"/></linearGradient>
  </defs>
  <rect width="{W}" height="{H}" fill="#ffffff" rx="12"/>
  <text x="{ox:.1f}" y="26" font-family="{escape(FONT)}" font-size="16" font-weight="800" fill="#14223b">Figure 4a — Mount Agung Volcano &amp; East Bali Coast, Indonesia (LDC)</text>
  <text x="{ox:.1f}" y="42" font-family="{escape(FONT)}" font-size="11.5" fill="#475569">Contours: 200 m vertical interval (bold every 1 000 m) · Candidate towns A–E with spot heights (m)</text>

  <rect x="{ox:.1f}" y="{oy:.1f}" width="{ox2-ox:.1f}" height="{oy2-oy:.1f}" fill="url(#ocean4a)"/>
  <g clip-path="url(#mapClip4a)">
    <path d="{land_d}" fill="#efe9d8" stroke="none"/>
    <path d="{band1000_d}" fill="#e4d6b7" stroke="none"/>
    <path d="{band2000_d}" fill="#d6be92" stroke="none"/>
    <path d="{' '.join(minor_paths)}" fill="none" stroke="#9c744c" stroke-width="0.9" opacity="0.82"/>
    <path d="{' '.join(major_paths)}" fill="none" stroke="#6b4423" stroke-width="1.65" opacity="0.95"/>
    <path d="{' '.join(river_paths)}" fill="none" stroke="#2563eb" stroke-width="1.35" stroke-linecap="round" opacity="0.88"/>
    <path d="{land_d}" fill="none" stroke="#1e3a5f" stroke-width="1.6"/>
    {''.join(grat)}

    <!-- Sea labels -->
    {halo_text(*proj(115.69, -8.32), "LOMBOK STRAIT", size=11, weight="700", fill="#1d4ed8", halo="#dfeffc")}
    {halo_text(*proj(115.548, -8.540), "BADUNG STRAIT", size=10.2, weight="700", fill="#1d4ed8", halo="#dfeffc")}

    <!-- Cross-section line P-Q -->
    <line x1="{p_x:.1f}" y1="{p_y:.1f}" x2="{q_x:.1f}" y2="{q_y:.1f}" stroke="#0f172a" stroke-width="2.2" stroke-dasharray="8,5"/>
    <circle cx="{p_x:.1f}" cy="{p_y:.1f}" r="4.8" fill="#0f172a" stroke="#ffffff" stroke-width="1.4"/>
    <circle cx="{q_x:.1f}" cy="{q_y:.1f}" r="4.8" fill="#0f172a" stroke="#ffffff" stroke-width="1.4"/>
    <rect x="{p_x - 24:.1f}" y="{p_y - 11:.1f}" width="20" height="20" rx="4" fill="#ffffff" stroke="#0f172a" stroke-width="1.5"/>
    <text x="{p_x - 14:.1f}" y="{p_y + 3:.1f}" text-anchor="middle" font-family="{escape(FONT)}" font-size="11.5" font-weight="800" fill="#0f172a">P</text>
    <rect x="{q_x + 5:.1f}" y="{q_y - 11:.1f}" width="20" height="20" rx="4" fill="#ffffff" stroke="#0f172a" stroke-width="1.5"/>
    <text x="{q_x + 15:.1f}" y="{q_y + 3:.1f}" text-anchor="middle" font-family="{escape(FONT)}" font-size="11.5" font-weight="800" fill="#0f172a">Q</text>

    <!-- Gradient reference contour marks along P-Q (east flank 2600 m & 600 m) -->
    <circle cx="{c2600_x:.1f}" cy="{c2600_y:.1f}" r="3.2" fill="#991b1b" stroke="#ffffff" stroke-width="1"/>
    {halo_text(c2600_x + 4, c2600_y + 13, "2 600 m", size=9.5, weight="800", fill="#991b1b", anchor="start")}
    <circle cx="{c600_x:.1f}" cy="{c600_y:.1f}" r="3.2" fill="#991b1b" stroke="#ffffff" stroke-width="1"/>
    {halo_text(c600_x + 4, c600_y - 8, "600 m", size=9.5, weight="800", fill="#991b1b", anchor="start")}

    <!-- Index contour labels -->
    {halo_text(*proj(115.535, -8.374), "1 000", size=9.5, weight="800", fill="#6b4423")}
    {halo_text(*proj(115.498, -8.362), "2 000", size=9.5, weight="800", fill="#6b4423")}

    <!-- Summit marker & label -->
    <polygon points="{sum_x:.1f},{sum_y - 9:.1f} {sum_x - 8:.1f},{sum_y + 6:.1f} {sum_x + 8:.1f},{sum_y + 6:.1f}" fill="#b91c1c" stroke="#ffffff" stroke-width="1.6"/>
    {halo_text(sum_x, sum_y - 16, "Mount Agung (3 031 m)", size=12, weight="800", fill="#991b1b", halo_w=5)}

    <!-- Candidate towns A-E -->
    {''.join(town_svg)}

    <!-- North arrow & Scale bar (open NE Bali Sea / Lombok Strait) -->
    {north_arrow(ox2 - 28, oy + 28)}
    <g transform="translate({sb_x1:.1f},{sb_y:.1f})">
      <rect x="-10" y="-18" width="{sb_x2 - sb_x1 + 36:.1f}" height="30" rx="6" fill="rgba(255,255,255,0.93)" stroke="#cbd5e1"/>
      <rect x="0" y="0" width="{sb_xmid - sb_x1:.1f}" height="5" fill="#14223b"/>
      <rect x="{sb_xmid - sb_x1:.1f}" y="0" width="{sb_x2 - sb_xmid:.1f}" height="5" fill="#ffffff" stroke="#14223b" stroke-width="1"/>
      <text x="0" y="-4" text-anchor="middle" font-family="{escape(FONT)}" font-size="9.5" font-weight="700" fill="#14223b">0</text>
      <text x="{sb_xmid - sb_x1:.1f}" y="-4" text-anchor="middle" font-family="{escape(FONT)}" font-size="9.5" font-weight="700" fill="#14223b">5</text>
      <text x="{sb_x2 - sb_x1:.1f}" y="-4" text-anchor="middle" font-family="{escape(FONT)}" font-size="9.5" font-weight="700" fill="#14223b">10 km</text>
    </g>

    <!-- KEY box in SE open ocean -->
    <g transform="translate({ox2 - 218:.1f},{oy2 - 122:.1f})">
      <rect width="208" height="112" rx="9" fill="rgba(255,255,255,0.95)" stroke="#cbd5e1" stroke-width="1.2"/>
      <text x="11" y="17" font-family="{escape(FONT)}" font-size="11" font-weight="800" fill="#14223b">KEY</text>
      <polygon points="22,25 16,35 28,35" fill="#b91c1c"/>
      <text x="38" y="34" font-family="{escape(FONT)}" font-size="10.2" fill="#334155">Mount Agung summit (3 031 m)</text>
      <line x1="12" y1="47" x2="32" y2="47" stroke="#0f172a" stroke-width="2" stroke-dasharray="5,3"/>
      <text x="38" y="51" font-family="{escape(FONT)}" font-size="10.2" fill="#334155">Cross-section line P–Q</text>
      <circle cx="22" cy="64" r="5.5" fill="#ffffff" stroke="#0f172a" stroke-width="1.8"/>
      <text x="38" y="68" font-family="{escape(FONT)}" font-size="10.2" fill="#334155">Town A–E (spot height m)</text>
      <line x1="12" y1="81" x2="32" y2="81" stroke="#6b4423" stroke-width="1.7"/>
      <text x="38" y="85" font-family="{escape(FONT)}" font-size="10.2" fill="#334155">Contours (200 m / bold 1 000 m)</text>
      <line x1="12" y1="98" x2="32" y2="98" stroke="#2563eb" stroke-width="1.5"/>
      <text x="38" y="102" font-family="{escape(FONT)}" font-size="10.2" fill="#334155">Radial rivers</text>
    </g>
  </g>

  <rect x="{ox:.1f}" y="{oy:.1f}" width="{ox2-ox:.1f}" height="{oy2-oy:.1f}" fill="none" stroke="#475569" stroke-width="1.6"/>
  <text x="{ox2:.1f}" y="{H - 12}" text-anchor="end" font-family="{escape(FONT)}" font-size="10" fill="#64748b">Relief: SRTM / AWS Terrarium DEM · Summit: 3 031 m (BIG / Smithsonian GVP)</text>
</svg>"""


# ------------------------------------------------------------------
# 10. Figure 4b — Tectonic Setting of Bali & Sunda Trench (Indonesia)
# ------------------------------------------------------------------
def build_fig4b(ne_c, pb) -> str:
    W, H = 800, 520
    lon0, lon1, lat0, lat1 = 105.0, 123.0, -13.0, -4.5
    proj, (ox, oy, ox2, oy2), _ = project_box(lon0, lon1, lat0, lat1, 56, 54, 718, 412)

    norm_p, _ = draw_polygons(ne_c, proj, lon0, lon1, lat0, lat1, step=1)
    # Highlight Bali island polygon separately
    bali_paths = []
    for feat in ne_c["features"]:
        if (feat["properties"].get("ADMIN") or "") != "Indonesia":
            continue
        geom = feat["geometry"]
        polys = [geom["coordinates"]] if geom["type"] == "Polygon" else geom["coordinates"]
        for poly in polys:
            ring = poly[0]
            lons = [p[0] for p in ring]; lats = [p[1] for p in ring]
            if min(lons) > 114.2 and max(lons) < 115.85 and min(lats) > -9.0 and max(lats) < -7.9:
                d = ring_to_svg(ring, proj, step=1)
                if d:
                    bali_paths.append(d + " Z")

    # Draw only the Eurasian/Sunda/Timor vs Indo-Australian convergent margin
    sub_svg = []
    for feat in pb["features"]:
        props = feat["properties"]
        pa = props.get("PlateA", "")
        pb_c = props.get("PlateB", "")
        if not ({pa, pb_c} <= {"SU", "TI", "AU"} and "AU" in (pa, pb_c)):
            continue
        geom = feat["geometry"]
        lines = [geom["coordinates"]] if geom["type"] == "LineString" else geom["coordinates"]
        for line in lines:
            if not bbox_overlaps(line, lon0, lon1, lat0, lat1):
                continue
            d = ring_to_svg(line, proj, step=1)
            if not d:
                continue
            sub_svg.append(f'<path d="{d}" fill="none" stroke="#b91c1c" stroke-width="3.2"/>')
            pts = [proj(lon, lat) for lon, lat in line]
            acc = 18.0
            for idx_p in range(len(pts) - 1):
                x1, y1 = pts[idx_p]
                x2, y2 = pts[idx_p + 1]
                seg = math.hypot(x2 - x1, y2 - y1)
                if seg < 1e-3:
                    continue
                ux, uy = (x2 - x1) / seg, (y2 - y1) / seg
                nx_t, ny_t = uy, -ux  # point N/NNE toward overriding Eurasian plate
                d_pos = acc
                while d_pos <= seg:
                    cx, cy = x1 + ux * d_pos, y1 + uy * d_pos
                    b1x, b1y = cx - ux * 4.5, cy - uy * 4.5
                    b2x, b2y = cx + ux * 4.5, cy + uy * 4.5
                    tx_t, ty_t = cx + nx_t * 8.5, cy + ny_t * 8.5
                    sub_svg.append(f'<polygon points="{b1x:.1f},{b1y:.1f} {b2x:.1f},{b2y:.1f} {tx_t:.1f},{ty_t:.1f}" fill="#b91c1c"/>')
                    d_pos += 32.0
                acc = d_pos - seg

    grat = []
    for lon_x in range(106, 124, 4):
        px, _ = proj(lon_x, lat0)
        grat.append(f'<line x1="{px:.1f}" y1="{oy:.1f}" x2="{px:.1f}" y2="{oy2:.1f}" stroke="#94a3b8" stroke-width="0.65" stroke-dasharray="3,4" opacity="0.65"/>')
        grat.append(f'<text x="{px:.1f}" y="{oy2 + 15:.1f}" text-anchor="middle" font-family="{escape(FONT)}" font-size="10.5" fill="#475569">{lon_x}°E</text>')
    for lat_y in (-12, -10, -8, -6):
        _, py = proj(lon0, lat_y)
        grat.append(f'<line x1="{ox:.1f}" y1="{py:.1f}" x2="{ox2:.1f}" y2="{py:.1f}" stroke="#94a3b8" stroke-width="0.65" stroke-dasharray="3,4" opacity="0.65"/>')
        grat.append(f'<text x="{ox - 7:.1f}" y="{py + 3.5:.1f}" text-anchor="end" font-family="{escape(FONT)}" font-size="10.5" fill="#475569">{abs(lat_y)}°S</text>')

    # Indo-Australian plate NNE movement arrows
    a1s, a1e = proj(110.2, -12.1), proj(111.3, -10.5)
    a2s, a2e = proj(115.6, -12.4), proj(116.7, -10.8)

    sx, sy = proj(115.50, -8.34)
    # Scale bar ~500 km at 9S (~4.55 deg lon)
    sb1, sby = proj(106.0, -12.35)
    sb2, _ = proj(106.0 + 4.55, -12.35)

    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" role="img" aria-label="Figure 4b: Tectonic setting of Bali and the Sunda Trench, Indonesia">
  <defs>
    <clipPath id="mapClip4b"><rect x="{ox:.1f}" y="{oy:.1f}" width="{ox2-ox:.1f}" height="{oy2-oy:.1f}"/></clipPath>
    <linearGradient id="ocean4b" x1="0" y1="0" x2="1" y2="1"><stop offset="0%" stop-color="#e3f1fc"/><stop offset="100%" stop-color="#c9e2f8"/></linearGradient>
    {arrow_def("arr4b", "#1e293b")}
  </defs>
  <rect width="{W}" height="{H}" fill="#ffffff" rx="12"/>
  <text x="{ox:.1f}" y="27" font-family="{escape(FONT)}" font-size="16" font-weight="800" fill="#14223b">Figure 4b — Tectonic Setting of Mount Agung &amp; Bali (Indonesia · LDC)</text>
  <text x="{ox:.1f}" y="43" font-family="{escape(FONT)}" font-size="11.5" fill="#475569">Indo-Australian Plate subducting northward under Eurasian Plate along the Sunda / Java Trench</text>

  <rect x="{ox:.1f}" y="{oy:.1f}" width="{ox2-ox:.1f}" height="{oy2-oy:.1f}" fill="url(#ocean4b)"/>
  <g clip-path="url(#mapClip4b)">
    {''.join(grat)}
    <path d="{' '.join(norm_p)}" fill="#ebe6d6" stroke="#8c7f64" stroke-width="0.9"/>
    <path d="{' '.join(bali_paths)}" fill="#f5c26b" stroke="#9a3412" stroke-width="1.3"/>
    {''.join(sub_svg)}

    <!-- Plate movement arrows (NNE) -->
    <line x1="{a1s[0]:.1f}" y1="{a1s[1]:.1f}" x2="{a1e[0]:.1f}" y2="{a1e[1]:.1f}" stroke="#1e293b" stroke-width="3" marker-end="url(#arr4b)"/>
    <line x1="{a2s[0]:.1f}" y1="{a2s[1]:.1f}" x2="{a2e[0]:.1f}" y2="{a2e[1]:.1f}" stroke="#1e293b" stroke-width="3" marker-end="url(#arr4b)"/>

    <!-- Labels -->
    {halo_text(*proj(113.5, -5.7), "EURASIAN PLATE", size=14, weight="800", fill="#1e293b")}
    {halo_text(*proj(110.2, -7.3), "Java", size=11, weight="700", fill="#574c35")}
    {halo_text(*proj(114.6, -7.85), "Bali", size=10.5, weight="800", fill="#9a3412")}
    {halo_text(*proj(116.4, -8.15), "Lombok", size=10, weight="600", fill="#574c35")}
    {halo_text(*proj(118.2, -8.1), "Sumbawa", size=10, weight="600", fill="#574c35")}
    {halo_text(*proj(108.1, -10.95), "Sunda / Java Trench", size=11.5, weight="800", fill="#991b1b")}
    {halo_text(*proj(113.4, -12.0), "INDO-AUSTRALIAN PLATE", size=13, weight="800", fill="#1e293b")}
    {halo_text(*proj(119.6, -11.9), "INDIAN OCEAN", size=10.5, weight="700", fill="#2563eb")}

    <!-- Study area box + callout -->
    <rect x="{sx - 8:.1f}" y="{sy - 8:.1f}" width="16" height="16" fill="none" stroke="#dc2626" stroke-width="2.4"/>
    <line x1="{sx + 8:.1f}" y1="{sy - 4:.1f}" x2="{sx + 48:.1f}" y2="{sy - 34:.1f}" stroke="#dc2626" stroke-width="2"/>
    <rect x="{sx + 44:.1f}" y="{sy - 64:.1f}" width="188" height="40" rx="8" fill="#fef2f2" stroke="#dc2626" stroke-width="1.7"/>
    <text x="{sx + 138:.1f}" y="{sy - 47:.1f}" text-anchor="middle" font-family="{escape(FONT)}" font-size="11.5" font-weight="800" fill="#991b1b">Study Area: East Bali (Fig. 4a)</text>
    <text x="{sx + 138:.1f}" y="{sy - 32:.1f}" text-anchor="middle" font-family="{escape(FONT)}" font-size="10" font-weight="600" fill="#b91c1c">Mount Agung (3 031 m) · Subduction</text>

    {north_arrow(ox + 32, oy + 32)}

    <!-- Scale bar -->
    <g transform="translate({sb1:.1f},{sby:.1f})">
      <rect x="-8" y="-16" width="{sb2 - sb1 + 28:.1f}" height="28" rx="6" fill="rgba(255,255,255,0.92)" stroke="#cbd5e1"/>
      <line x1="0" y1="2" x2="{sb2 - sb1:.1f}" y2="2" stroke="#14223b" stroke-width="2.5"/>
      <line x1="0" y1="-3" x2="0" y2="5" stroke="#14223b" stroke-width="2"/>
      <line x1="{sb2 - sb1:.1f}" y1="-3" x2="{sb2 - sb1:.1f}" y2="5" stroke="#14223b" stroke-width="2"/>
      <text x="{(sb2 - sb1)/2:.1f}" y="-4" text-anchor="middle" font-family="{escape(FONT)}" font-size="10.5" font-weight="700" fill="#14223b">0 — 500 km</text>
    </g>

    <!-- Legend -->
    <g transform="translate({ox2 - 224:.1f},{oy2 - 86:.1f})">
      <rect width="214" height="76" rx="9" fill="rgba(255,255,255,0.95)" stroke="#cbd5e1" stroke-width="1.2"/>
      <text x="11" y="17" font-family="{escape(FONT)}" font-size="11" font-weight="800" fill="#14223b">LEGEND</text>
      <line x1="12" y1="32" x2="38" y2="32" stroke="#b91c1c" stroke-width="3"/>
      <polygon points="21,32 29,32 25,25" fill="#b91c1c"/>
      <text x="46" y="36" font-family="{escape(FONT)}" font-size="10.5" fill="#334155">Convergent subduction trench</text>
      <line x1="12" y1="51" x2="38" y2="51" stroke="#1e293b" stroke-width="2.4" marker-end="url(#arr4b)"/>
      <text x="46" y="55" font-family="{escape(FONT)}" font-size="10.5" fill="#334155">Plate movement direction</text>
      <rect x="20" y="61" width="11" height="11" fill="none" stroke="#dc2626" stroke-width="2"/>
      <text x="46" y="70" font-family="{escape(FONT)}" font-size="10.5" fill="#334155">Study area shown in Figure 4a</text>
    </g>
  </g>

  <rect x="{ox:.1f}" y="{oy:.1f}" width="{ox2-ox:.1f}" height="{oy2-oy:.1f}" fill="none" stroke="#475569" stroke-width="1.6"/>
  <text x="{ox2:.1f}" y="{H - 10}" text-anchor="end" font-family="{escape(FONT)}" font-size="10" fill="#64748b">Coastlines: Natural Earth 1:50m · Plate boundaries: Bird (2002)</text>
</svg>"""


# ------------------------------------------------------------------
# 11. Figure 4c — Subduction Volcano & Tsunami Mechanism + LDC vs MDC
# ------------------------------------------------------------------
def build_fig4c() -> str:
    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 840 340" width="840" height="340" role="img" aria-label="Figure 4c: Subduction Volcano and Tsunami Mechanism and LDC vs MDC Toll Comparison">
  <defs>
    {arrow_def("arr4cDark", "#1e293b")}
    {arrow_def("arr4cRed", "#dc2626")}
    {arrow_def("arr4cBlue", "#1d4ed8")}
  </defs>
  <rect width="840" height="340" fill="#ffffff" rx="12"/>
  <text x="20" y="25" font-family="{escape(FONT)}" font-size="15.5" font-weight="800" fill="#14223b">Figure 4c — Subduction Volcanoes &amp; Tsunamis: Mechanism and Human Vulnerability</text>

  <!-- LEFT PANEL: Subduction -> Volcano + Tsunami -->
  <rect x="16" y="40" width="424" height="286" rx="12" fill="#f8fafc" stroke="#cbd5e1" stroke-width="1.5"/>
  <text x="228" y="61" text-anchor="middle" font-family="{escape(FONT)}" font-size="12.5" font-weight="800" fill="#991b1b">A. Convergent Subduction → Volcano &amp; Tsunami</text>

  <!-- Ocean & Tsunami wave -->
  <path d="M 28 140 Q 66 140 86 121 Q 106 140 152 140 L 204 140 L 204 172 L 28 172 Z" fill="#93c5fd"/>
  <text x="138" y="159" text-anchor="middle" font-family="{escape(FONT)}" font-size="9.5" font-weight="700" fill="#1e3a8a">Seabed uplifts</text>
  <line x1="82" y1="166" x2="82" y2="129" stroke="#ffffff" stroke-width="2.5" marker-end="url(#arr4cBlue)"/>
  <path d="M 108 128 L 166 128" stroke="#1d4ed8" stroke-width="2" marker-end="url(#arr4cBlue)"/>
  <text x="137" y="119" text-anchor="middle" font-family="{escape(FONT)}" font-size="9.5" font-weight="800" fill="#1d4ed8">Tsunami</text>

  <!-- Overriding Eurasian Plate + Composite Volcano cone -->
  <path d="M 192 148 L 222 142 L 270 138 L 314 96 L 326 96 L 368 138 L 426 142 L 426 186 L 192 186 Z" fill="#d6d3c9" stroke="#64748b"/>
  <!-- Mantle -->
  <rect x="28" y="186" width="398" height="90" rx="6" fill="#fed7aa"/>
  <text x="118" y="260" text-anchor="middle" font-family="{escape(FONT)}" font-size="10.5" font-weight="700" fill="#9a3412">Mantle (hot &amp; partial melting)</text>

  <!-- Subducting Indo-Australian Oceanic Crust -->
  <path d="M 28 171 L 154 171 L 266 266 L 252 276 L 142 190 L 28 190 Z" fill="#334155"/>
  <text x="92" y="184" text-anchor="middle" font-family="{escape(FONT)}" font-size="9" font-weight="700" fill="#ffffff">Indo-Australian Plate</text>
  <line x1="56" y1="205" x2="112" y2="205" stroke="#1e293b" stroke-width="2.2" marker-end="url(#arr4cDark)"/>
  <line x1="176" y1="196" x2="232" y2="242" stroke="#ef4444" stroke-width="2.4" marker-end="url(#arr4cRed)"/>

  <!-- Magma rising into composite volcano -->
  <path d="M 314 236 C 306 210 315 166 320 100" fill="none" stroke="#dc2626" stroke-width="4" stroke-dasharray="5,3"/>
  <ellipse cx="320" cy="240" rx="22" ry="11" fill="#dc2626"/>
  <text x="320" y="264" text-anchor="middle" font-family="{escape(FONT)}" font-size="9.5" font-weight="700" fill="#991b1b">Magma rises</text>
  <!-- Ash cloud & cone labels -->
  <ellipse cx="320" cy="80" rx="26" ry="10" fill="#94a3b8" opacity="0.75"/>
  <text x="320" y="83" text-anchor="middle" font-family="{escape(FONT)}" font-size="9" font-weight="800" fill="#ffffff">Ash &amp; Gas</text>
  <text x="378" y="114" font-family="{escape(FONT)}" font-size="10" font-weight="800" fill="#991b1b">Composite</text>
  <text x="378" y="126" font-family="{escape(FONT)}" font-size="10" font-weight="800" fill="#991b1b">Volcano</text>
  <text x="378" y="160" font-family="{escape(FONT)}" font-size="9.5" font-weight="600" fill="#334155">Eurasian</text>
  <text x="378" y="172" font-family="{escape(FONT)}" font-size="9.5" font-weight="600" fill="#334155">Plate</text>

  <!-- Summary note left -->
  <rect x="28" y="284" width="398" height="32" rx="6" fill="#fef2f2" stroke="#fca5a5"/>
  <text x="227" y="304" text-anchor="middle" font-family="{escape(FONT)}" font-size="9.2" font-weight="700" fill="#991b1b">Primary hazards: pyroclastic flows &amp; lahars (valleys) · Tsunami inundation (low coasts)</text>

  <!-- RIGHT PANEL: Same Cause, Different Toll -->
  <rect x="452" y="40" width="372" height="286" rx="12" fill="#f8fafc" stroke="#cbd5e1" stroke-width="1.5"/>
  <text x="638" y="61" text-anchor="middle" font-family="{escape(FONT)}" font-size="12.5" font-weight="800" fill="#1d4ed8">B. Same Tsunami Cause — Very Different Toll</text>

  <!-- 2004 LDC Card -->
  <rect x="468" y="74" width="340" height="100" rx="8" fill="#fef2f2" stroke="#fca5a5" stroke-width="1.4"/>
  <text x="480" y="92" font-family="{escape(FONT)}" font-size="11.5" font-weight="800" fill="#991b1b">2004 Indian Ocean Tsunami (LDCs · Indonesia worst)</text>
  <text x="480" y="114" font-family="{escape(FONT)}" font-size="17" font-weight="800" fill="#b91c1c">227,898</text>
  <text x="556" y="113" font-family="{escape(FONT)}" font-size="10.5" font-weight="600" fill="#7f1d1d">killed or missing (14 countries)</text>
  <rect x="480" y="122" width="314" height="10" rx="3" fill="#e2e8f0"/>
  <rect x="480" y="122" width="314" height="10" rx="3" fill="#b91c1c"/>
  <text x="480" y="147" font-family="{escape(FONT)}" font-size="9.5" fill="#334155">✗ No regional tsunami warning system in 2004</text>
  <text x="480" y="162" font-family="{escape(FONT)}" font-size="9.5" fill="#334155">✗ Low public awareness; weak coastal timber/brick housing</text>

  <!-- 2011 MDC Card -->
  <rect x="468" y="182" width="340" height="96" rx="8" fill="#eff6ff" stroke="#93c5fd" stroke-width="1.4"/>
  <text x="480" y="200" font-family="{escape(FONT)}" font-size="11.5" font-weight="800" fill="#1e3a8a">2011 Japan (Tōhoku) Tsunami (MDC)</text>
  <text x="480" y="222" font-family="{escape(FONT)}" font-size="17" font-weight="800" fill="#1d4ed8">15,894</text>
  <text x="546" y="221" font-family="{escape(FONT)}" font-size="10.5" font-weight="600" fill="#1e40af">deaths (~1/14 of 2004 toll)</text>
  <rect x="480" y="230" width="314" height="10" rx="3" fill="#dbeafe"/>
  <rect x="480" y="230" width="22" height="10" rx="3" fill="#1d4ed8"/>
  <text x="480" y="254" font-family="{escape(FONT)}" font-size="9.5" fill="#334155">✓ Rapid tsunami alerts + regular evacuation drills</text>
  <text x="480" y="269" font-family="{escape(FONT)}" font-size="9.5" fill="#334155">✓ Marked high-ground routes, seawalls &amp; vertical escape</text>

  <!-- Source note -->
  <rect x="468" y="284" width="340" height="32" rx="6" fill="#fffbeb" stroke="#fcd34d"/>
  <text x="638" y="304" text-anchor="middle" font-family="{escape(FONT)}" font-size="10" font-weight="700" fill="#92400e">Safe siting requires BOTH high ground AND distance inland</text>
</svg>"""


def main():
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    ne_c, ne_s, pb = load_geo_data()

    outputs = {
        "fig1a-japan-plates.svg": build_fig1a(ne_c, pb),
        "fig2b-americas-belts.svg": build_fig2b(ne_c, pb),
        "fig1b-pacific-ring-cases.svg": build_fig1b(ne_c, pb),
        "fig2c-san-simeon-map.svg": build_fig2c(ne_c, ne_s, pb),
        "fig3a-mitigation-framework.svg": build_fig3a(),
        "fig3b-hospital-upgrades.svg": build_fig3b(labeled=False),
        "fig3b-earthquake-proof-labeled.svg": build_fig3b(labeled=True),
        "fig0a-plate-boundaries-focus.svg": build_fig0a(),
        "fig4a-agung-topo-map.svg": build_fig4a(),
        "fig4b-indonesia-tectonic.svg": build_fig4b(ne_c, pb),
        "fig4c-volcano-tsunami-mech.svg": build_fig4c(),
    }

    for name, svg_text in outputs.items():
        ET.fromstring(svg_text)
        out_path = OUT_DIR / name
        out_path.write_text(svg_text, encoding="utf-8")
        print(f"Wrote {out_path} ({out_path.stat().st_size // 1024} KB)")


if __name__ == "__main__":
    main()
