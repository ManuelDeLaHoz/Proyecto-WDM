from __future__ import annotations

import csv
import hashlib
import json
import math
import os
import random
import threading
import traceback
import unicodedata
from itertools import combinations
from pathlib import Path
from statistics import mean
from tkinter import filedialog, messagebox, ttk
import tkinter as tk

import matplotlib.pyplot as plt
import networkx as nx
import numpy as np
import osmnx as ox
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from matplotlib.figure import Figure
from sklearn.cluster import KMeans


# ============================================================
# CONFIGURACIÓN GENERAL
# ============================================================

APP_TITLE = "Diseño preliminar de red PON sobre OpenStreetMap"

DATA_DIR = Path("data")
OUTPUT_DIR = Path("outputs")
CACHE_DIR = Path("cache/osmnx")

# Centros urbanos de referencia.
# Son puntos iniciales editables para definir el radio de estudio.
# NO representan ubicaciones de OLT reales de operadores.
CITY_PRESETS = {
    "Valparaíso": (-33.0472, -71.6127),
    "Santiago": (-33.4489, -70.6693),
    "Concepción": (-36.8201, -73.0444),
    "La Serena": (-29.9027, -71.2519),
    "Temuco": (-38.7359, -72.5904),
    "Puerto Montt": (-41.4693, -72.9424),
    "San Felipe": (-32.7502, -70.7257),
    "Río Bueno": (-40.3345, -72.9558),
}

DEFAULT_CITY = "Valparaíso"
DEFAULT_RADIUS_KM = 3.0

# Parámetros ópticos preliminares/configurables.
DEFAULT_SPLIT_RATIO = 32
DEFAULT_PON_RATE_GBPS = 9.95328
DEFAULT_OPTICAL_BUDGET_DB = 29.0
DEFAULT_FIBER_LOSS_DB_KM = 0.35
DEFAULT_FIXED_LOSSES_DB = 1.5
DEFAULT_ENGINEERING_MARGIN_DB = 3.0
DEFAULT_MAX_DISTANCE_KM = 20.0


# ============================================================
# UTILIDADES
# ============================================================

def ensure_directories() -> None:
    DATA_DIR.mkdir(exist_ok=True)
    OUTPUT_DIR.mkdir(exist_ok=True)
    CACHE_DIR.mkdir(parents=True, exist_ok=True)


def configure_osmnx() -> None:
    ensure_directories()

    ox.settings.use_cache = True
    ox.settings.cache_folder = str(CACHE_DIR)
    ox.settings.log_console = False
    # Evitamos que OSMnx consulte /status antes de descargar.
    # Esa consulta era la que podía dejar la aplicación esperando
    # durante mucho tiempo cuando un servidor estaba saturado.
    ox.settings.overpass_rate_limit = False

    # Si un servidor no responde, queremos pasar al siguiente
    # en un tiempo razonable y no congelar la demo varios minutos.
    ox.settings.requests_timeout = 60

    # El endpoint concreto se selecciona automáticamente al descargar.
    ox.settings.overpass_url = "https://maps.mail.ru/osm/tools/overpass/api"


def safe_int(value: str, field: str) -> int:
    try:
        return int(value)
    except ValueError as exc:
        raise ValueError(f"{field} debe ser un entero.") from exc


def safe_float(value: str, field: str) -> float:
    try:
        return float(value)
    except ValueError as exc:
        raise ValueError(f"{field} debe ser numérico.") from exc


def slugify(text: str) -> str:
    text = unicodedata.normalize("NFKD", text)
    text = "".join(c for c in text if not unicodedata.combining(c))
    text = text.lower().strip()
    return "".join(c if c.isalnum() else "_" for c in text).strip("_")


def edge_length_m(G, u: int, v: int) -> float:
    data = G.get_edge_data(u, v)

    if data is None:
        raise KeyError(f"No existe arista entre {u} y {v}")

    if G.is_multigraph():
        lengths = [
            float(attrs.get("length", 0.0))
            for attrs in data.values()
            if attrs.get("length") is not None
        ]
        return min(lengths) if lengths else 0.0

    return float(data.get("length", 0.0))


def route_length_m(G, route: list[int]) -> float:
    return sum(
        edge_length_m(G, u, v)
        for u, v in zip(route[:-1], route[1:])
    )


def shortest_route(G, source: int, target: int):
    route = nx.shortest_path(G, source, target, weight="length")
    return route, route_length_m(G, route)


def add_route_edges(edge_set: set, route: list[int]) -> None:
    for u, v in zip(route[:-1], route[1:]):
        edge_set.add(tuple(sorted((int(u), int(v)))))


def unique_fiber_length_m(G, edge_set: set) -> float:
    total = 0.0

    for u, v in edge_set:
        try:
            total += edge_length_m(G, u, v)
        except KeyError:
            pass

    return total


def splitter_loss_db(split_ratio: int) -> float:
    # Valores aproximados para la demo académica.
    values = {
        2: 3.7,
        4: 7.2,
        8: 10.5,
        16: 13.7,
        32: 17.0,
        64: 20.5,
    }
    return values[split_ratio]


# ============================================================
# MAPAS: OSM, GRAPHML Y FALLBACK
# ============================================================

def graph_cache_path(city_name: str, radius_m: int) -> Path:
    return DATA_DIR / f"{slugify(city_name)}_{radius_m}m_drive.graphml"


def download_graph_from_point(
    center: tuple[float, float],
    radius_m: int,
    log,
):
    """
    Descarga la red vial intentando varios servidores Overpass.

    Importante:
    - OSMnx tiene overpass_rate_limit=False para evitar quedar
      detenido consultando el endpoint /status.
    - Cada intento tiene timeout de 60 s.
    - Se prueba primero VK Maps, luego Private.coffee y finalmente
      el servidor principal de Overpass.
    """
    servers = [
        (
            "VK Maps",
            "https://maps.mail.ru/osm/tools/overpass/api",
        ),
        (
            "Private.coffee",
            "https://overpass.private.coffee/api",
        ),
        (
            "Overpass principal",
            "https://overpass-api.de/api",
        ),
    ]

    errors = []

    for name, server in servers:
        try:
            ox.settings.overpass_url = server
            ox.settings.requests_timeout = 60
            ox.settings.overpass_rate_limit = False

            log(
                f"Descargando desde {name} "
                f"(máximo ~60 s por intento)..."
            )

            G = ox.graph.graph_from_point(
                center,
                dist=radius_m,
                network_type="drive",
                simplify=True,
                retain_all=False,
            )

            if len(G.nodes) == 0:
                raise RuntimeError(
                    "El servidor respondió, pero el grafo llegó vacío."
                )

            log(
                f"✓ {name} respondió: "
                f"{len(G.nodes):,} nodos, "
                f"{len(G.edges):,} aristas."
            )

            return G

        except Exception as exc:
            message = f"{name}: {type(exc).__name__}: {exc}"
            errors.append(message)

            log(
                f"✗ {name} no respondió correctamente. "
                "Probando el siguiente servidor..."
            )

    raise RuntimeError(
        "Los tres servidores Overpass fallaron.\n\n"
        "Esto no es un error del algoritmo PON. "
        "Puedes usar un GraphML local o activar el fallback sintético.\n\n"
        + "\n".join(errors)
    )


def create_emergency_grid(
    center: tuple[float, float],
    radius_m: int,
    log,
):
    """
    Fallback totalmente offline.

    Sirve únicamente para demostrar K-Means, splitters, MST y métricas
    si los servidores OSM fallan. La interfaz lo etiqueta como SINTÉTICO.
    """
    log(
        "ADVERTENCIA: se generará un grafo sintético de emergencia. "
        "No debe presentarse como datos de OpenStreetMap."
    )

    lat0, lon0 = center

    # Conversión aproximada metros -> grados para un área local.
    dlat = radius_m / 111_320.0
    dlon = radius_m / (111_320.0 * max(math.cos(math.radians(lat0)), 0.2))

    n = 18
    lats = np.linspace(lat0 - dlat, lat0 + dlat, n)
    lons = np.linspace(lon0 - dlon, lon0 + dlon, n)

    G = nx.MultiGraph()
    G.graph["crs"] = "EPSG:4326"
    G.graph["source"] = "synthetic_fallback"

    def node_id(i, j):
        return i * n + j + 1

    for i, lat in enumerate(lats):
        for j, lon in enumerate(lons):
            nid = node_id(i, j)
            G.add_node(
                nid,
                x=float(lon),
                y=float(lat),
            )

    def approx_distance(lat1, lon1, lat2, lon2):
        dy = (lat2 - lat1) * 111_320.0
        dx = (
            (lon2 - lon1)
            * 111_320.0
            * math.cos(math.radians((lat1 + lat2) / 2))
        )
        return math.sqrt(dx * dx + dy * dy)

    for i in range(n):
        for j in range(n):
            u = node_id(i, j)

            if i + 1 < n:
                v = node_id(i + 1, j)
                length = approx_distance(
                    G.nodes[u]["y"], G.nodes[u]["x"],
                    G.nodes[v]["y"], G.nodes[v]["x"]
                )
                G.add_edge(u, v, length=length)

            if j + 1 < n:
                v = node_id(i, j + 1)
                length = approx_distance(
                    G.nodes[u]["y"], G.nodes[u]["x"],
                    G.nodes[v]["y"], G.nodes[v]["x"]
                )
                G.add_edge(u, v, length=length)

    return G


def load_graph(config: dict, log):
    source_mode = config["source_mode"]

    # --------------------------------------------------------
    # GRAPHML LOCAL
    # --------------------------------------------------------
    if source_mode == "local":
        path = Path(config["graphml_path"])

        if not path.exists():
            raise FileNotFoundError(
                f"No existe el archivo GraphML:\n{path}"
            )

        log(f"Cargando GraphML local: {path}")
        G = ox.load_graphml(path)

        return ox.convert.to_undirected(G), "OpenStreetMap / GraphML local"

    # --------------------------------------------------------
    # CIUDAD + RADIO
    # --------------------------------------------------------
    city_name = config["city_name"]
    radius_m = config["radius_m"]
    center = config["city_center"]

    cache = graph_cache_path(city_name, radius_m)

    if cache.exists() and not config["refresh"]:
        log(f"Usando mapa guardado: {cache}")
        G = ox.load_graphml(cache)
        return ox.convert.to_undirected(G), "OpenStreetMap / caché local"

    try:
        log(
            f"Descargando {city_name}: radio de "
            f"{radius_m / 1000:.1f} km."
        )

        G = download_graph_from_point(
            center,
            radius_m,
            log,
        )

        ox.save_graphml(G, cache)
        log(f"Mapa guardado para próximas ejecuciones: {cache}")

        return ox.convert.to_undirected(G), "OpenStreetMap"

    except Exception as exc:
        if not config["allow_synthetic_fallback"]:
            raise

        log(f"OSM no estuvo disponible: {exc}")
        log(
            "Se activará el fallback sintético para que la demo "
            "pueda continuar. La interfaz lo marcará explícitamente."
        )

        G = create_emergency_grid(
            center,
            radius_m,
            log,
        )

        return G, "GRAFO SINTÉTICO DE EMERGENCIA"


# ============================================================
# OLT / ONU
# ============================================================

def find_nearest_node(G, lat: float, lon: float) -> int:
    return int(
        ox.distance.nearest_nodes(
            G,
            X=lon,
            Y=lat,
        )
    )


def generate_onus(
    G,
    olt_node: int,
    count: int,
    seed: int,
):
    rng = random.Random(seed)

    candidates = [
        int(node)
        for node in G.nodes
        if int(node) != int(olt_node)
    ]

    count = min(count, len(candidates))

    return rng.sample(
        candidates,
        count,
    )


# ============================================================
# ESCENARIO DIRECTO
# ============================================================

def calculate_direct_baseline(
    G,
    olt_node: int,
    onu_nodes: list[int],
):
    routes = {}
    edges = set()

    for onu in onu_nodes:
        route, distance = shortest_route(
            G,
            olt_node,
            onu,
        )

        routes[onu] = {
            "route": route,
            "distance_m": distance,
        }

        add_route_edges(edges, route)

    return {
        "routes": routes,
        "edges": edges,
        "unique_fiber_m": unique_fiber_length_m(G, edges),
    }


# ============================================================
# K-MEANS
# ============================================================

def cluster_onus(
    G,
    onu_nodes: list[int],
    k: int,
    seed: int,
):
    if k < 1:
        raise ValueError("Debe existir al menos 1 cluster.")

    if k > len(onu_nodes):
        raise ValueError(
            "La cantidad de clusters no puede superar las ONU."
        )

    G_proj = ox.projection.project_graph(G)

    coords = np.array(
        [
            [
                float(G_proj.nodes[node]["x"]),
                float(G_proj.nodes[node]["y"]),
            ]
            for node in onu_nodes
        ],
        dtype=float,
    )

    model = KMeans(
        n_clusters=k,
        random_state=seed,
        n_init=10,
    )

    labels = model.fit_predict(coords)

    clusters = {
        cluster_id: []
        for cluster_id in range(k)
    }

    for node, label in zip(
        onu_nodes,
        labels,
    ):
        clusters[int(label)].append(int(node))

    return G_proj, clusters, model.cluster_centers_


# ============================================================
# SPLITTERS
# ============================================================

def select_splitter_nodes(
    G_proj,
    centers,
    olt_node: int,
):
    all_nodes = list(G_proj.nodes)

    xs = np.array(
        [float(G_proj.nodes[n]["x"]) for n in all_nodes]
    )
    ys = np.array(
        [float(G_proj.nodes[n]["y"]) for n in all_nodes]
    )

    used = {int(olt_node)}
    splitters = {}

    for cluster_id, center in enumerate(centers):
        cx, cy = float(center[0]), float(center[1])

        distances = (
            (xs - cx) ** 2
            +
            (ys - cy) ** 2
        )

        order = np.argsort(distances)

        selected = None

        for index in order:
            candidate = int(all_nodes[int(index)])

            if candidate not in used:
                selected = candidate
                break

        if selected is None:
            raise RuntimeError(
                "No se pudo asignar un splitter candidato."
            )

        splitters[cluster_id] = selected
        used.add(selected)

    return splitters


# ============================================================
# MST / PRIM
# ============================================================

def build_mst_backbone(
    G,
    olt_node: int,
    splitters: dict,
):
    terminals = {
        "OLT": int(olt_node)
    }

    for cluster_id, node in splitters.items():
        terminals[f"S{cluster_id + 1}"] = int(node)

    metric_graph = nx.Graph()
    route_cache = {}

    for name, node in terminals.items():
        metric_graph.add_node(
            name,
            road_node=node,
        )

    for a, b in combinations(terminals.keys(), 2):
        route, distance = shortest_route(
            G,
            terminals[a],
            terminals[b],
        )

        metric_graph.add_edge(
            a,
            b,
            weight=distance,
        )

        route_cache[
            frozenset((a, b))
        ] = route

    mst = nx.minimum_spanning_tree(
        metric_graph,
        weight="weight",
        algorithm="prim",
    )

    edges = set()
    routes = []

    for a, b, data in mst.edges(data=True):
        route = route_cache[
            frozenset((a, b))
        ]

        add_route_edges(edges, route)

        routes.append(
            {
                "from": a,
                "to": b,
                "route": route,
                "distance_m": float(data["weight"]),
            }
        )

    return {
        "terminals": terminals,
        "mst": mst,
        "routes": routes,
        "edges": edges,
    }


# ============================================================
# SPLITTER -> ONU
# ============================================================

def build_access_paths(
    G,
    clusters: dict,
    splitters: dict,
):
    edges = set()
    onu_info = {}

    for cluster_id, onu_list in clusters.items():
        splitter = splitters[cluster_id]

        for onu in onu_list:
            route, distance = shortest_route(
                G,
                splitter,
                onu,
            )

            add_route_edges(edges, route)

            onu_info[onu] = {
                "cluster_id": cluster_id,
                "splitter": splitter,
                "route": route,
                "distance_m": distance,
            }

    return {
        "edges": edges,
        "onu_info": onu_info,
    }


# ============================================================
# MÉTRICAS
# ============================================================

def calculate_metrics(
    G,
    clusters,
    splitters,
    backbone,
    access,
    baseline,
    config,
):
    pon_edges = set(backbone["edges"])
    pon_edges.update(access["edges"])

    pon_fiber_m = unique_fiber_length_m(
        G,
        pon_edges,
    )

    direct_fiber_m = baseline["unique_fiber_m"]

    reduction_pct = (
        (direct_fiber_m - pon_fiber_m)
        / direct_fiber_m
        * 100
        if direct_fiber_m > 0
        else 0.0
    )

    splitter_feeder_distance = {}

    for cluster_id in clusters:
        splitter_name = f"S{cluster_id + 1}"

        splitter_feeder_distance[
            cluster_id
        ] = float(
            nx.shortest_path_length(
                backbone["mst"],
                source="OLT",
                target=splitter_name,
                weight="weight",
            )
        )

    loss_splitter = splitter_loss_db(
        config["split_ratio"]
    )

    onu_rows = []

    for cluster_id, onu_list in clusters.items():
        users = len(onu_list)

        capacity_per_user = (
            config["pon_rate_gbps"] / users
            if users
            else 0.0
        )

        capacity_ok = (
            users <= config["split_ratio"]
        )

        for onu in onu_list:
            access_data = access["onu_info"][onu]

            distance_m = (
                splitter_feeder_distance[cluster_id]
                +
                access_data["distance_m"]
            )

            distance_km = distance_m / 1000.0

            latency_us = (
                distance_m
                /
                2e8
                *
                1e6
            )

            optical_loss = (
                distance_km
                *
                config["fiber_loss_db_km"]
                +
                loss_splitter
                +
                config["fixed_losses_db"]
                +
                config["engineering_margin_db"]
            )

            distance_ok = (
                distance_km
                <=
                config["max_distance_km"]
            )

            optical_ok = (
                optical_loss
                <=
                config["optical_budget_db"]
            )

            feasible = (
                distance_ok
                and
                optical_ok
                and
                capacity_ok
            )

            onu_rows.append(
                {
                    "onu_node": int(onu),
                    "cluster": cluster_id + 1,
                    "splitter_node": int(
                        splitters[cluster_id]
                    ),
                    "cluster_users": users,
                    "distance_km": distance_km,
                    "latency_us": latency_us,
                    "capacity_gbps": capacity_per_user,
                    "optical_loss_db": optical_loss,
                    "feasible": feasible,
                }
            )

    cluster_rows = []

    for cluster_id, onu_list in clusters.items():
        rows = [
            row
            for row in onu_rows
            if row["cluster"] == cluster_id + 1
        ]

        cluster_rows.append(
            {
                "cluster": cluster_id + 1,
                "users": len(onu_list),
                "splitter_node": int(
                    splitters[cluster_id]
                ),
                "max_distance_km": max(
                    row["distance_km"]
                    for row in rows
                ),
                "max_loss_db": max(
                    row["optical_loss_db"]
                    for row in rows
                ),
                "capacity_gbps": (
                    config["pon_rate_gbps"]
                    /
                    len(onu_list)
                ),
                "feasible_users": sum(
                    1
                    for row in rows
                    if row["feasible"]
                ),
            }
        )

    summary = {
        "direct_fiber_km": direct_fiber_m / 1000,
        "pon_fiber_km": pon_fiber_m / 1000,
        "fiber_reduction_pct": reduction_pct,
        "mean_distance_km": mean(
            row["distance_km"]
            for row in onu_rows
        ),
        "max_distance_km": max(
            row["distance_km"]
            for row in onu_rows
        ),
        "max_loss_db": max(
            row["optical_loss_db"]
            for row in onu_rows
        ),
        "feasible_onus": sum(
            1
            for row in onu_rows
            if row["feasible"]
        ),
        "total_onus": len(onu_rows),
    }

    return {
        "summary": summary,
        "onu_rows": onu_rows,
        "cluster_rows": cluster_rows,
        "pon_edges": pon_edges,
    }


# ============================================================
# SOLUCIÓN PARA UN k
# ============================================================

def solve_design(
    G,
    olt_node,
    onu_nodes,
    baseline,
    config,
    k,
):
    G_proj, clusters, centers = cluster_onus(
        G,
        onu_nodes,
        k,
        config["seed"],
    )

    splitters = select_splitter_nodes(
        G_proj,
        centers,
        olt_node,
    )

    backbone = build_mst_backbone(
        G,
        olt_node,
        splitters,
    )

    access = build_access_paths(
        G,
        clusters,
        splitters,
    )

    metrics = calculate_metrics(
        G,
        clusters,
        splitters,
        backbone,
        access,
        baseline,
        config,
    )

    return {
        "k": k,
        "clusters": clusters,
        "splitters": splitters,
        "backbone": backbone,
        "access": access,
        "metrics": metrics,
    }


def compare_k(
    G,
    olt_node,
    onu_nodes,
    baseline,
    config,
):
    rows = []

    min_k = 2
    max_k = min(6, len(onu_nodes))

    if max_k < min_k:
        return [], None

    for k in range(min_k, max_k + 1):
        try:
            solution = solve_design(
                G,
                olt_node,
                onu_nodes,
                baseline,
                config,
                k,
            )

            summary = solution["metrics"]["summary"]

            rows.append(
                {
                    "k": k,
                    "fiber_km": summary["pon_fiber_km"],
                    "reduction_pct": summary["fiber_reduction_pct"],
                    "max_loss_db": summary["max_loss_db"],
                    "feasible_onus": summary["feasible_onus"],
                    "total_onus": summary["total_onus"],
                }
            )
        except Exception as exc:
            rows.append(
                {
                    "k": k,
                    "fiber_km": None,
                    "reduction_pct": None,
                    "max_loss_db": None,
                    "feasible_onus": 0,
                    "total_onus": len(onu_nodes),
                    "error": str(exc),
                }
            )

    valid = [
        row
        for row in rows
        if row["fiber_km"] is not None
    ]

    fully_feasible = [
        row
        for row in valid
        if row["feasible_onus"] == row["total_onus"]
    ]

    candidates = (
        fully_feasible
        if fully_feasible
        else valid
    )

    best_k = (
        min(candidates, key=lambda row: row["fiber_km"])["k"]
        if candidates
        else None
    )

    return rows, best_k


# ============================================================
# GUARDAR RESULTADOS
# ============================================================

def save_results(
    config,
    source_label,
    solution,
    comparisons,
):
    tag = (
        f"{slugify(config['city_name'])}"
        f"_r{config['radius_m']}"
        f"_n{len(solution['metrics']['onu_rows'])}"
        f"_k{solution['k']}"
        f"_s{config['seed']}"
    )

    csv_path = OUTPUT_DIR / f"onus_{tag}.csv"
    rows = solution["metrics"]["onu_rows"]

    with csv_path.open(
        "w",
        newline="",
        encoding="utf-8",
    ) as file:
        writer = csv.DictWriter(
            file,
            fieldnames=list(rows[0].keys()),
        )
        writer.writeheader()
        writer.writerows(rows)

    json_path = OUTPUT_DIR / f"resumen_{tag}.json"

    result = {
        "city": config["city_name"],
        "source": source_label,
        "radius_m": config["radius_m"],
        "parameters": {
            "seed": config["seed"],
            "clusters": solution["k"],
            "split_ratio": config["split_ratio"],
            "pon_rate_gbps": config["pon_rate_gbps"],
            "optical_budget_db": config["optical_budget_db"],
            "fiber_loss_db_km": config["fiber_loss_db_km"],
        },
        "summary": solution["metrics"]["summary"],
        "clusters": solution["metrics"]["cluster_rows"],
        "comparison_k": comparisons,
    }

    json_path.write_text(
        json.dumps(
            result,
            indent=2,
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    return csv_path, json_path


# ============================================================
# INTERFAZ
# ============================================================

class PONApp(tk.Tk):
    def __init__(self):
        super().__init__()

        configure_osmnx()

        self.title(APP_TITLE)
        self.geometry("1550x900")
        self.minsize(1120, 720)

        try:
            self.state("zoomed")
        except tk.TclError:
            pass

        self.configure(bg="#eef2f7")

        self.G = None
        self.source_label = ""
        self.olt_node = None
        self.onu_nodes = []
        self.manual_onus = False
        self.solution = None
        self.comparisons = []
        self.best_k = None

        self.edit_mode = None
        self.move_target = None
        self.map_click_cid = None

        self._build_styles()
        self._build_ui()

    # --------------------------------------------------------
    # ESTILO
    # --------------------------------------------------------

    def _build_styles(self):
        style = ttk.Style(self)

        try:
            style.theme_use("clam")
        except tk.TclError:
            pass

        style.configure(
            "Run.TButton",
            font=("Segoe UI", 11, "bold"),
            padding=9,
        )

    # --------------------------------------------------------
    # UI
    # --------------------------------------------------------

    def _build_ui(self):
        header = tk.Frame(
            self,
            bg="#0f2747",
            height=78,
        )
        header.pack(fill="x")
        header.pack_propagate(False)

        tk.Label(
            header,
            text="Diseño preliminar de red de acceso PON",
            bg="#0f2747",
            fg="white",
            font=("Segoe UI", 20, "bold"),
        ).pack(anchor="w", padx=20, pady=(11, 0))

        tk.Label(
            header,
            text=(
                "Ciudad + radio → OSM → ONU → K-Means → "
                "splitters → MST/Prim → métricas"
            ),
            bg="#0f2747",
            fg="#cbd8e8",
            font=("Segoe UI", 10),
        ).pack(anchor="w", padx=20)

        body = tk.Frame(
            self,
            bg="#eef2f7",
        )
        body.pack(
            fill="both",
            expand=True,
            padx=10,
            pady=10,
        )

        self.left = tk.Frame(
            body,
            bg="white",
            width=370,
            bd=1,
            relief="solid",
        )
        self.left.pack(
            side="left",
            fill="y",
            padx=(0, 8),
        )
        self.left.pack_propagate(False)

        self.right = tk.Frame(
            body,
            bg="#eef2f7",
        )
        self.right.pack(
            side="left",
            fill="both",
            expand=True,
        )

        self._build_left_panel()
        self._build_tabs()

        self.status_var = tk.StringVar(
            value="Selecciona una ciudad o un GraphML y carga el mapa."
        )

        tk.Label(
            self,
            textvariable=self.status_var,
            bg="#dfe7f0",
            fg="#334155",
            anchor="w",
            padx=12,
            pady=4,
        ).pack(
            side="bottom",
            fill="x",
        )

    # --------------------------------------------------------
    # PANEL IZQUIERDO CON SCROLL + BOTONES FIJOS
    # --------------------------------------------------------

    def _build_left_panel(self):
        footer = tk.Frame(
            self.left,
            bg="white",
        )
        footer.pack(
            side="bottom",
            fill="x",
            padx=12,
            pady=10,
        )

        self.load_button = ttk.Button(
            footer,
            text="1. Cargar mapa",
            style="Run.TButton",
            command=self.load_map,
        )
        self.load_button.pack(
            fill="x",
            pady=(0, 4),
        )

        self.run_button = ttk.Button(
            footer,
            text="2. Ejecutar / recalcular diseño",
            style="Run.TButton",
            command=self.run_design,
        )
        self.run_button.pack(
            fill="x",
            pady=4,
        )

        ttk.Button(
            footer,
            text="Abrir carpeta outputs",
            command=self.open_outputs,
        ).pack(
            fill="x",
            pady=(4, 0),
        )

        scroll_holder = tk.Frame(
            self.left,
            bg="white",
        )
        scroll_holder.pack(
            fill="both",
            expand=True,
        )

        canvas = tk.Canvas(
            scroll_holder,
            bg="white",
            highlightthickness=0,
        )

        scrollbar = ttk.Scrollbar(
            scroll_holder,
            orient="vertical",
            command=canvas.yview,
        )

        canvas.configure(
            yscrollcommand=scrollbar.set,
        )

        scrollbar.pack(
            side="right",
            fill="y",
        )
        canvas.pack(
            side="left",
            fill="both",
            expand=True,
        )

        content = tk.Frame(
            canvas,
            bg="white",
        )

        window = canvas.create_window(
            (0, 0),
            window=content,
            anchor="nw",
        )

        def update_scroll(_event=None):
            canvas.configure(
                scrollregion=canvas.bbox("all")
            )

        def resize(event):
            canvas.itemconfigure(
                window,
                width=event.width,
            )

        def wheel(event):
            canvas.yview_scroll(
                int(-1 * event.delta / 120),
                "units",
            )

        content.bind(
            "<Configure>",
            update_scroll,
        )
        canvas.bind(
            "<Configure>",
            resize,
        )
        canvas.bind(
            "<Enter>",
            lambda _e: canvas.bind_all(
                "<MouseWheel>",
                wheel,
            ),
        )
        canvas.bind(
            "<Leave>",
            lambda _e: canvas.unbind_all(
                "<MouseWheel>"
            ),
        )

        form = tk.Frame(
            content,
            bg="white",
        )
        form.pack(
            fill="both",
            expand=True,
            padx=14,
            pady=12,
        )

        self._section_title(
            form,
            "Zona de estudio",
        )

        self.source_mode = tk.StringVar(
            value="city"
        )

        tk.Radiobutton(
            form,
            text="Ciudad + radio",
            variable=self.source_mode,
            value="city",
            bg="white",
            command=self._update_source_mode,
        ).pack(anchor="w")

        tk.Radiobutton(
            form,
            text="GraphML local",
            variable=self.source_mode,
            value="local",
            bg="white",
            command=self._update_source_mode,
        ).pack(anchor="w")

        self._field_label(
            form,
            "Ciudad",
        )

        self.city_var = tk.StringVar(
            value=DEFAULT_CITY
        )

        self.city_combo = ttk.Combobox(
            form,
            textvariable=self.city_var,
            values=list(CITY_PRESETS.keys()) + ["Otra ciudad..."],
            state="readonly",
        )
        self.city_combo.pack(
            fill="x",
        )
        self.city_combo.bind(
            "<<ComboboxSelected>>",
            self._city_selected,
        )

        self.custom_city_var = tk.StringVar(
            value=""
        )

        self.custom_city_entry = tk.Entry(
            form,
            textvariable=self.custom_city_var,
        )

        self._field_label(
            form,
            "Centro de referencia (editable)",
        )

        coords = tk.Frame(
            form,
            bg="white",
        )
        coords.pack(fill="x")

        self.city_lat_var = tk.StringVar()
        self.city_lon_var = tk.StringVar()

        self._two_entry(
            coords,
            "Latitud",
            self.city_lat_var,
            "Longitud",
            self.city_lon_var,
        )

        self._field_label(
            form,
            "Radio de estudio (km)",
        )

        self.radius_var = tk.StringVar(
            value=str(DEFAULT_RADIUS_KM)
        )
        tk.Entry(
            form,
            textvariable=self.radius_var,
        ).pack(fill="x")

        self._field_label(
            form,
            "GraphML local",
        )

        graph_row = tk.Frame(
            form,
            bg="white",
        )
        graph_row.pack(fill="x")

        self.graphml_var = tk.StringVar(
            value="data\\demo_valparaiso_drive.graphml"
        )

        self.graphml_entry = tk.Entry(
            graph_row,
            textvariable=self.graphml_var,
        )
        self.graphml_entry.pack(
            side="left",
            fill="x",
            expand=True,
        )

        tk.Button(
            graph_row,
            text="...",
            width=3,
            command=self.browse_graphml,
        ).pack(
            side="left",
            padx=(4, 0),
        )

        self.refresh_var = tk.BooleanVar(
            value=False
        )

        tk.Checkbutton(
            form,
            text="Forzar descarga nueva",
            variable=self.refresh_var,
            bg="white",
        ).pack(
            anchor="w",
            pady=(5, 0),
        )

        self.fallback_var = tk.BooleanVar(
            value=True
        )

        tk.Checkbutton(
            form,
            text="Fallback sintético si OSM falla",
            variable=self.fallback_var,
            bg="white",
        ).pack(anchor="w")

        self._separator(form)
        self._section_title(
            form,
            "Usuarios y algoritmo",
        )

        grid = tk.Frame(
            form,
            bg="white",
        )
        grid.pack(fill="x")

        self.onus_var = tk.StringVar(
            value="30"
        )
        self.clusters_var = tk.StringVar(
            value="3"
        )
        self.seed_var = tk.StringVar(
            value="42"
        )

        self._grid_field(
            grid,
            "ONU sintéticas",
            self.onus_var,
            0,
            0,
        )
        self._grid_field(
            grid,
            "Clusters k",
            self.clusters_var,
            0,
            1,
        )
        self._grid_field(
            grid,
            "Seed",
            self.seed_var,
            1,
            0,
        )

        self.compare_var = tk.BooleanVar(
            value=True
        )
        tk.Checkbutton(
            form,
            text="Comparar automáticamente k=2..6",
            variable=self.compare_var,
            bg="white",
        ).pack(
            anchor="w",
            pady=(4, 0),
        )

        self._separator(form)
        self._section_title(
            form,
            "Perfil PON preliminar",
        )

        profile = tk.Frame(
            form,
            bg="white",
        )
        profile.pack(fill="x")

        self.split_ratio_var = tk.StringVar(
            value=str(DEFAULT_SPLIT_RATIO)
        )
        self.rate_var = tk.StringVar(
            value=str(DEFAULT_PON_RATE_GBPS)
        )
        self.budget_var = tk.StringVar(
            value=str(DEFAULT_OPTICAL_BUDGET_DB)
        )
        self.max_distance_var = tk.StringVar(
            value=str(DEFAULT_MAX_DISTANCE_KM)
        )
        self.fiber_loss_var = tk.StringVar(
            value=str(DEFAULT_FIBER_LOSS_DB_KM)
        )
        self.fixed_losses_var = tk.StringVar(
            value=str(DEFAULT_FIXED_LOSSES_DB)
        )
        self.margin_var = tk.StringVar(
            value=str(DEFAULT_ENGINEERING_MARGIN_DB)
        )

        self._grid_field(
            profile,
            "Split 1:N",
            self.split_ratio_var,
            0,
            0,
        )
        self._grid_field(
            profile,
            "Tasa Gb/s",
            self.rate_var,
            0,
            1,
        )
        self._grid_field(
            profile,
            "Budget dB",
            self.budget_var,
            1,
            0,
        )
        self._grid_field(
            profile,
            "Máx. km",
            self.max_distance_var,
            1,
            1,
        )
        self._grid_field(
            profile,
            "Fibra dB/km",
            self.fiber_loss_var,
            2,
            0,
        )
        self._grid_field(
            profile,
            "Pérdidas fijas",
            self.fixed_losses_var,
            2,
            1,
        )
        self._grid_field(
            profile,
            "Margen dB",
            self.margin_var,
            3,
            0,
        )

        self._city_selected()
        self._update_source_mode()

    def _section_title(self, parent, text):
        tk.Label(
            parent,
            text=text,
            bg="white",
            fg="#0f2747",
            font=("Segoe UI", 12, "bold"),
        ).pack(
            anchor="w",
            pady=(3, 6),
        )

    def _field_label(self, parent, text):
        tk.Label(
            parent,
            text=text,
            bg="white",
            fg="#64748b",
            font=("Segoe UI", 8, "bold"),
        ).pack(
            anchor="w",
            pady=(7, 2),
        )

    def _separator(self, parent):
        tk.Frame(
            parent,
            bg="#dbe3ec",
            height=1,
        ).pack(
            fill="x",
            pady=10,
        )

    def _two_entry(
        self,
        parent,
        label1,
        var1,
        label2,
        var2,
    ):
        for i, (label, var) in enumerate(
            [
                (label1, var1),
                (label2, var2),
            ]
        ):
            frame = tk.Frame(
                parent,
                bg="white",
            )
            frame.grid(
                row=0,
                column=i,
                sticky="ew",
                padx=(0, 4) if i == 0 else (4, 0),
            )
            parent.grid_columnconfigure(i, weight=1)

            tk.Label(
                frame,
                text=label,
                bg="white",
                fg="#64748b",
                font=("Segoe UI", 8),
            ).pack(anchor="w")

            tk.Entry(
                frame,
                textvariable=var,
            ).pack(fill="x")

    def _grid_field(
        self,
        parent,
        label,
        variable,
        row,
        column,
    ):
        frame = tk.Frame(
            parent,
            bg="white",
        )
        frame.grid(
            row=row,
            column=column,
            sticky="ew",
            padx=4,
            pady=3,
        )
        parent.grid_columnconfigure(column, weight=1)

        tk.Label(
            frame,
            text=label,
            bg="white",
            fg="#64748b",
            font=("Segoe UI", 8),
        ).pack(anchor="w")

        tk.Entry(
            frame,
            textvariable=variable,
        ).pack(fill="x")

    # --------------------------------------------------------
    # TABS
    # --------------------------------------------------------

    def _build_tabs(self):
        self.notebook = ttk.Notebook(
            self.right
        )
        self.notebook.pack(
            fill="both",
            expand=True,
        )

        self.summary_tab = tk.Frame(
            self.notebook,
            bg="#eef2f7",
        )
        self.map_tab = tk.Frame(
            self.notebook,
            bg="white",
        )
        self.onu_tab = tk.Frame(
            self.notebook,
            bg="white",
        )
        self.help_tab = tk.Frame(
            self.notebook,
            bg="white",
        )
        self.log_tab = tk.Frame(
            self.notebook,
            bg="white",
        )

        self.notebook.add(
            self.summary_tab,
            text="Resumen",
        )
        self.notebook.add(
            self.map_tab,
            text="Mapa / edición",
        )
        self.notebook.add(
            self.onu_tab,
            text="ONU / métricas",
        )
        self.notebook.add(
            self.help_tab,
            text="Cómo funciona",
        )
        self.notebook.add(
            self.log_tab,
            text="Proceso",
        )

        self._build_summary()
        self._build_map_tab()
        self._build_onu_tab()
        self._build_help_tab()
        self._build_log_tab()

    # --------------------------------------------------------
    # RESUMEN
    # --------------------------------------------------------

    def _build_summary(self):
        top = tk.Frame(
            self.summary_tab,
            bg="#eef2f7",
        )
        top.pack(
            fill="x",
            padx=10,
            pady=10,
        )

        self.kpi_vars = {}

        items = [
            ("direct", "Fibra directa"),
            ("pon", "Fibra PON"),
            ("reduction", "Cambio"),
            ("distance", "Distancia máx."),
            ("loss", "Pérdida máx."),
            ("feasible", "ONU factibles"),
        ]

        for col, (key, label) in enumerate(items):
            card = tk.Frame(
                top,
                bg="white",
                bd=1,
                relief="solid",
            )
            card.grid(
                row=0,
                column=col,
                sticky="nsew",
                padx=4,
            )
            top.grid_columnconfigure(col, weight=1)

            var = tk.StringVar(value="-")
            self.kpi_vars[key] = var

            tk.Label(
                card,
                textvariable=var,
                bg="white",
                fg="#1665a8",
                font=("Segoe UI", 16, "bold"),
            ).pack(pady=(10, 1))

            tk.Label(
                card,
                text=label,
                bg="white",
                fg="#64748b",
                font=("Segoe UI", 8),
            ).pack(pady=(0, 9))

        middle = tk.Frame(
            self.summary_tab,
            bg="#eef2f7",
        )
        middle.pack(
            fill="both",
            expand=True,
            padx=10,
        )

        left_box = tk.LabelFrame(
            middle,
            text="Clusters / splitters",
            bg="white",
        )
        left_box.pack(
            side="left",
            fill="both",
            expand=True,
            padx=(0, 5),
        )

        self.cluster_tree = ttk.Treeview(
            left_box,
            columns=(
                "cluster",
                "users",
                "splitter",
                "distance",
                "loss",
                "capacity",
                "feasible",
            ),
            show="headings",
            height=11,
        )

        for col, title in {
            "cluster": "Cluster",
            "users": "ONU",
            "splitter": "Splitter",
            "distance": "Dist. máx km",
            "loss": "Pérdida dB",
            "capacity": "Gb/s usuario",
            "feasible": "Factibles",
        }.items():
            self.cluster_tree.heading(col, text=title)
            self.cluster_tree.column(
                col,
                width=90,
                anchor="center",
            )

        self.cluster_tree.pack(
            fill="both",
            expand=True,
            padx=5,
            pady=5,
        )

        right_box = tk.LabelFrame(
            middle,
            text="Comparación de k",
            bg="white",
        )
        right_box.pack(
            side="left",
            fill="both",
            expand=True,
            padx=(5, 0),
        )

        self.compare_tree = ttk.Treeview(
            right_box,
            columns=(
                "k",
                "fiber",
                "reduction",
                "loss",
                "feasible",
            ),
            show="headings",
            height=11,
        )

        for col, title in {
            "k": "k",
            "fiber": "Fibra km",
            "reduction": "Cambio %",
            "loss": "Pérdida dB",
            "feasible": "Factibles",
        }.items():
            self.compare_tree.heading(col, text=title)
            self.compare_tree.column(
                col,
                width=100,
                anchor="center",
            )

        self.compare_tree.tag_configure(
            "best",
            background="#dcfce7",
        )

        self.compare_tree.pack(
            fill="both",
            expand=True,
            padx=5,
            pady=5,
        )

        expl_box = tk.LabelFrame(
            self.summary_tab,
            text="Explicación automática del resultado",
            bg="white",
        )
        expl_box.pack(
            fill="x",
            padx=10,
            pady=10,
        )

        self.explanation_var = tk.StringVar(
            value=(
                "Carga un mapa y ejecuta el diseño. "
                "Aquí aparecerá una explicación lista para defender."
            )
        )

        tk.Label(
            expl_box,
            textvariable=self.explanation_var,
            bg="white",
            fg="#334155",
            justify="left",
            anchor="w",
            wraplength=1100,
            padx=10,
            pady=9,
        ).pack(fill="x")

    # --------------------------------------------------------
    # MAPA
    # --------------------------------------------------------

    def _build_map_tab(self):
        toolbar = tk.Frame(
            self.map_tab,
            bg="#f8fafc",
        )
        toolbar.pack(
            fill="x",
            padx=6,
            pady=6,
        )

        tk.Button(
            toolbar,
            text="★ Elegir OLT",
            command=lambda: self.set_edit_mode("olt"),
        ).pack(side="left", padx=2)

        tk.Button(
            toolbar,
            text="+ Agregar ONU",
            command=lambda: self.set_edit_mode("add_onu"),
        ).pack(side="left", padx=2)

        tk.Button(
            toolbar,
            text="↔ Mover ONU",
            command=lambda: self.set_edit_mode("move_onu"),
        ).pack(side="left", padx=2)

        tk.Button(
            toolbar,
            text="− Eliminar ONU",
            command=lambda: self.set_edit_mode("delete_onu"),
        ).pack(side="left", padx=2)

        tk.Button(
            toolbar,
            text="ONU sintéticas",
            command=self.use_synthetic_onus,
        ).pack(side="left", padx=8)

        self.edit_status_var = tk.StringVar(
            value="Carga un mapa para comenzar."
        )

        tk.Label(
            toolbar,
            textvariable=self.edit_status_var,
            bg="#f8fafc",
            fg="#475569",
        ).pack(
            side="left",
            padx=10,
        )

        self.figure = Figure(
            figsize=(10, 7),
            dpi=100,
        )
        self.ax = self.figure.add_subplot(111)
        self.ax.set_title(
            "Carga un mapa."
        )
        self.ax.axis("off")

        self.canvas = FigureCanvasTkAgg(
            self.figure,
            master=self.map_tab,
        )
        self.canvas.draw()
        self.canvas.get_tk_widget().pack(
            fill="both",
            expand=True,
        )

        self.map_click_cid = self.canvas.mpl_connect(
            "button_press_event",
            self.on_map_click,
        )

    # --------------------------------------------------------
    # ONU TAB
    # --------------------------------------------------------

    def _build_onu_tab(self):
        holder = tk.Frame(
            self.onu_tab,
            bg="white",
        )
        holder.pack(
            fill="both",
            expand=True,
            padx=8,
            pady=8,
        )

        self.onu_tree = ttk.Treeview(
            holder,
            columns=(
                "onu",
                "cluster",
                "distance",
                "latency",
                "capacity",
                "loss",
                "feasible",
            ),
            show="headings",
        )

        for col, title in {
            "onu": "Nodo ONU",
            "cluster": "Cluster",
            "distance": "Distancia km",
            "latency": "Propagación µs",
            "capacity": "Capacidad Gb/s",
            "loss": "Pérdida dB",
            "feasible": "Estado",
        }.items():
            self.onu_tree.heading(col, text=title)
            self.onu_tree.column(
                col,
                width=120,
                anchor="center",
            )

        scrollbar = ttk.Scrollbar(
            holder,
            orient="vertical",
            command=self.onu_tree.yview,
        )
        self.onu_tree.configure(
            yscrollcommand=scrollbar.set
        )

        self.onu_tree.tag_configure(
            "ok",
            background="#ecfdf5",
        )
        self.onu_tree.tag_configure(
            "fail",
            background="#fef2f2",
        )

        self.onu_tree.pack(
            side="left",
            fill="both",
            expand=True,
        )
        scrollbar.pack(
            side="right",
            fill="y",
        )

    # --------------------------------------------------------
    # HELP
    # --------------------------------------------------------

    def _build_help_tab(self):
        text = tk.Text(
            self.help_tab,
            wrap="word",
            bg="white",
            fg="#263445",
            font=("Segoe UI", 10),
            padx=18,
            pady=14,
        )
        text.pack(
            fill="both",
            expand=True,
        )

        content = """
QUÉ ES REAL Y QUÉ ES SUPUESTO

• Las calles vienen de OpenStreetMap cuando la fuente lo indica.
• El centro de cada ciudad es solo un punto de referencia editable.
• La OLT es una ubicación candidata; no se afirma que exista una OLT real allí.
• Las ONU son sintéticas salvo que las agregues manualmente.
• Los splitters son ubicaciones candidatas calculadas por el algoritmo.

FLUJO DEL ALGORITMO

1. Se carga la red vial de una ciudad dentro de un radio.
2. Se selecciona una OLT candidata.
3. Se generan o agregan ONU.
4. K-Means agrupa ONU cercanas.
5. El centroide de cada cluster se ajusta al nodo vial más cercano: splitter candidato.
6. Prim construye un MST entre OLT y splitters usando distancias reales por calles.
7. Cada ONU se conecta a su splitter mediante shortest path.
8. Se calculan fibra, distancia, propagación, capacidad y pérdida óptica.

FÓRMULAS PRINCIPALES

Propagación:
    t = d / (2×10^8 m/s)

Capacidad comparativa:
    R_usuario ≈ R_PON / usuarios_del_cluster

Pérdida óptica preliminar:
    L = distancia_km × pérdida_fibra
        + pérdida_splitter
        + pérdidas_fijas
        + margen

Factibilidad:
    distancia <= límite
    pérdida <= budget
    usuarios_cluster <= split ratio

CÓMO DEMOSTRAR LOS OBJETIVOS

Minimizar recursos:
    comparar “Fibra directa” vs “Fibra PON”.

Ubicación estratégica:
    K-Means + nodo vial más cercano al centroide.

Aplicación real:
    las rutas siguen calles importadas desde OpenStreetMap.

Evaluación:
    tabla por ONU con distancia, propagación, capacidad,
    pérdida óptica y factibilidad.

IMPORTANTE

La comparación k=2..6 identifica la mejor alternativa DENTRO
DE LAS CONFIGURACIONES PROBADAS. No demuestra un óptimo global.
"""
        text.insert("1.0", content.strip())
        text.configure(state="disabled")

    # --------------------------------------------------------
    # LOG
    # --------------------------------------------------------

    def _build_log_tab(self):
        self.log_text = tk.Text(
            self.log_tab,
            bg="#101827",
            fg="#d7e1ec",
            insertbackground="white",
            font=("Consolas", 10),
        )
        self.log_text.pack(
            fill="both",
            expand=True,
            padx=6,
            pady=6,
        )

    # --------------------------------------------------------
    # CONFIG UI
    # --------------------------------------------------------

    def _city_selected(self, _event=None):
        city = self.city_var.get()

        if city == "Otra ciudad...":
            self.custom_city_entry.pack(
                fill="x",
                pady=(2, 4),
                after=self.city_combo,
            )
            self.city_lat_var.set("")
            self.city_lon_var.set("")
        else:
            if self.custom_city_entry.winfo_manager():
                self.custom_city_entry.pack_forget()

            lat, lon = CITY_PRESETS[city]
            self.city_lat_var.set(str(lat))
            self.city_lon_var.set(str(lon))

    def _update_source_mode(self):
        mode = self.source_mode.get()

        if mode == "local":
            self.graphml_entry.configure(
                state="normal"
            )
            self.city_combo.configure(
                state="disabled"
            )
        else:
            self.graphml_entry.configure(
                state="disabled"
            )
            self.city_combo.configure(
                state="readonly"
            )

    def browse_graphml(self):
        filename = filedialog.askopenfilename(
            title="Seleccionar GraphML",
            filetypes=[
                ("GraphML", "*.graphml"),
                ("Todos", "*.*"),
            ],
        )

        if filename:
            self.graphml_var.set(filename)

    def open_outputs(self):
        ensure_directories()

        try:
            os.startfile(
                OUTPUT_DIR.resolve()
            )
        except Exception:
            messagebox.showinfo(
                "Outputs",
                str(OUTPUT_DIR.resolve()),
            )

    # --------------------------------------------------------
    # LOG
    # --------------------------------------------------------

    def log(self, message: str):
        self.after(
            0,
            self._append_log,
            message,
        )

    def _append_log(self, message):
        self.log_text.insert(
            "end",
            message + "\n",
        )
        self.log_text.see("end")
        self.status_var.set(message)

    # --------------------------------------------------------
    # LEER CONFIG
    # --------------------------------------------------------

    def read_config(self):
        source_mode = self.source_mode.get()
        city_selected = self.city_var.get()

        if city_selected == "Otra ciudad...":
            city_name = (
                self.custom_city_var.get().strip()
                or "Ciudad personalizada"
            )
        else:
            city_name = city_selected

        lat_text = self.city_lat_var.get().strip()
        lon_text = self.city_lon_var.get().strip()

        if source_mode == "city":
            if not lat_text or not lon_text:
                # Para ciudad personalizada intentamos geocodificar.
                query = city_name

                if "chile" not in query.lower():
                    query += ", Chile"

                try:
                    lat, lon = ox.geocoder.geocode(query)
                    self.city_lat_var.set(str(lat))
                    self.city_lon_var.set(str(lon))
                except Exception as exc:
                    raise ValueError(
                        "No fue posible obtener el centro de la ciudad. "
                        "Ingresa latitud y longitud manualmente."
                    ) from exc
            else:
                lat = safe_float(lat_text, "Latitud")
                lon = safe_float(lon_text, "Longitud")
        else:
            # Solo se usa para colocar la OLT inicial.
            if lat_text and lon_text:
                lat = safe_float(lat_text, "Latitud")
                lon = safe_float(lon_text, "Longitud")
            else:
                lat, lon = CITY_PRESETS[DEFAULT_CITY]

        radius_km = safe_float(
            self.radius_var.get(),
            "Radio",
        )

        if radius_km <= 0:
            raise ValueError(
                "El radio debe ser mayor a 0."
            )

        onus = safe_int(
            self.onus_var.get(),
            "ONU",
        )
        clusters = safe_int(
            self.clusters_var.get(),
            "Clusters",
        )
        seed = safe_int(
            self.seed_var.get(),
            "Seed",
        )

        if onus < 2:
            raise ValueError(
                "Usa al menos 2 ONU."
            )

        if clusters < 1:
            raise ValueError(
                "Usa al menos 1 cluster."
            )

        split_ratio = safe_int(
            self.split_ratio_var.get(),
            "Split ratio",
        )

        if split_ratio not in {
            2, 4, 8, 16, 32, 64
        }:
            raise ValueError(
                "Split ratio válido: 2,4,8,16,32,64."
            )

        return {
            "source_mode": source_mode,
            "city_name": city_name,
            "city_center": (lat, lon),
            "radius_m": int(radius_km * 1000),
            "graphml_path": self.graphml_var.get(),
            "refresh": self.refresh_var.get(),
            "allow_synthetic_fallback": self.fallback_var.get(),
            "onus": onus,
            "clusters": clusters,
            "seed": seed,
            "compare_k": self.compare_var.get(),
            "split_ratio": split_ratio,
            "pon_rate_gbps": safe_float(
                self.rate_var.get(),
                "Tasa PON",
            ),
            "optical_budget_db": safe_float(
                self.budget_var.get(),
                "Budget",
            ),
            "max_distance_km": safe_float(
                self.max_distance_var.get(),
                "Distancia máxima",
            ),
            "fiber_loss_db_km": safe_float(
                self.fiber_loss_var.get(),
                "Pérdida fibra",
            ),
            "fixed_losses_db": safe_float(
                self.fixed_losses_var.get(),
                "Pérdidas fijas",
            ),
            "engineering_margin_db": safe_float(
                self.margin_var.get(),
                "Margen",
            ),
        }

    # --------------------------------------------------------
    # CARGA DE MAPA
    # --------------------------------------------------------

    def load_map(self):
        try:
            config = self.read_config()
        except Exception as exc:
            messagebox.showerror(
                "Configuración",
                str(exc),
            )
            return

        self.load_button.configure(
            state="disabled"
        )

        thread = threading.Thread(
            target=self._load_map_worker,
            args=(config,),
            daemon=True,
        )
        thread.start()

    def _load_map_worker(self, config):
        try:
            self.log("=" * 60)
            self.log(
                f"Cargando zona: {config['city_name']}"
            )

            G, source_label = load_graph(
                config,
                self.log,
            )

            center_lat, center_lon = config["city_center"]

            olt_node = find_nearest_node(
                G,
                center_lat,
                center_lon,
            )

            self.after(
                0,
                self._map_loaded,
                G,
                source_label,
                olt_node,
                config,
            )

        except Exception as exc:
            self.log(
                traceback.format_exc()
            )
            self.after(
                0,
                messagebox.showerror,
                "Error cargando mapa",
                str(exc),
            )
        finally:
            self.after(
                0,
                lambda:
                    self.load_button.configure(
                        state="normal"
                    ),
            )

    def _map_loaded(
        self,
        G,
        source_label,
        olt_node,
        config,
    ):
        self.G = G
        self.source_label = source_label
        self.olt_node = olt_node
        self.onu_nodes = []
        self.manual_onus = False
        self.solution = None

        self.draw_map_base()

        self.edit_status_var.set(
            "Mapa listo. Puedes elegir OLT/ONU o ejecutar."
        )

        self.status_var.set(
            f"{config['city_name']} cargada desde {source_label}."
        )

        self.notebook.select(
            self.map_tab
        )

    # --------------------------------------------------------
    # EJECUCIÓN
    # --------------------------------------------------------

    def run_design(self):
        if self.G is None:
            messagebox.showinfo(
                "Mapa",
                "Primero presiona '1. Cargar mapa'.",
            )
            return

        try:
            config = self.read_config()
        except Exception as exc:
            messagebox.showerror(
                "Configuración",
                str(exc),
            )
            return

        self.run_button.configure(
            state="disabled"
        )

        thread = threading.Thread(
            target=self._run_worker,
            args=(config,),
            daemon=True,
        )
        thread.start()

    def _run_worker(self, config):
        try:
            self.log("-" * 60)
            self.log("INICIANDO DISEÑO")

            if self.olt_node is None:
                lat, lon = config["city_center"]
                self.olt_node = find_nearest_node(
                    self.G,
                    lat,
                    lon,
                )

            if not self.manual_onus or len(self.onu_nodes) < 2:
                onu_nodes = generate_onus(
                    self.G,
                    self.olt_node,
                    config["onus"],
                    config["seed"],
                )
                manual_label = (
                    f"{len(onu_nodes)} ONU sintéticas, "
                    f"seed={config['seed']}"
                )
            else:
                onu_nodes = list(
                    dict.fromkeys(
                        self.onu_nodes
                    )
                )
                manual_label = (
                    f"{len(onu_nodes)} ONU definidas manualmente"
                )

            if config["clusters"] > len(onu_nodes):
                raise ValueError(
                    "Hay más clusters que ONU disponibles."
                )

            baseline = calculate_direct_baseline(
                self.G,
                self.olt_node,
                onu_nodes,
            )

            self.log(
                f"Ejecutando K-Means con k={config['clusters']}..."
            )

            solution = solve_design(
                self.G,
                self.olt_node,
                onu_nodes,
                baseline,
                config,
                config["clusters"],
            )

            comparisons = []
            best_k = None

            if config["compare_k"]:
                self.log("Comparando k=2..6...")
                comparisons, best_k = compare_k(
                    self.G,
                    self.olt_node,
                    onu_nodes,
                    baseline,
                    config,
                )

            csv_path, json_path = save_results(
                config,
                self.source_label,
                solution,
                comparisons,
            )

            self.log(f"CSV: {csv_path}")
            self.log(f"JSON: {json_path}")
            self.log("Diseño completado.")

            result = {
                "config": config,
                "solution": solution,
                "comparisons": comparisons,
                "best_k": best_k,
                "onu_nodes": onu_nodes,
                "manual_label": manual_label,
            }

            self.after(
                0,
                self.display_results,
                result,
            )

        except Exception as exc:
            self.log(traceback.format_exc())
            self.after(
                0,
                messagebox.showerror,
                "Error en el diseño",
                str(exc),
            )
        finally:
            self.after(
                0,
                lambda:
                    self.run_button.configure(
                        state="normal"
                    ),
            )

    # --------------------------------------------------------
    # RESULTADOS
    # --------------------------------------------------------

    def display_results(self, result):
        self.solution = result["solution"]
        self.comparisons = result["comparisons"]
        self.best_k = result["best_k"]
        self.onu_nodes = result["onu_nodes"]

        summary = self.solution["metrics"]["summary"]

        self.kpi_vars["direct"].set(
            f"{summary['direct_fiber_km']:.2f} km"
        )
        self.kpi_vars["pon"].set(
            f"{summary['pon_fiber_km']:.2f} km"
        )
        self.kpi_vars["reduction"].set(
            f"{summary['fiber_reduction_pct']:+.1f} %"
        )
        self.kpi_vars["distance"].set(
            f"{summary['max_distance_km']:.2f} km"
        )
        self.kpi_vars["loss"].set(
            f"{summary['max_loss_db']:.1f} dB"
        )
        self.kpi_vars["feasible"].set(
            f"{summary['feasible_onus']}/"
            f"{summary['total_onus']}"
        )

        # Clusters
        for item in self.cluster_tree.get_children():
            self.cluster_tree.delete(item)

        for row in self.solution["metrics"]["cluster_rows"]:
            self.cluster_tree.insert(
                "",
                "end",
                values=(
                    row["cluster"],
                    row["users"],
                    row["splitter_node"],
                    f"{row['max_distance_km']:.2f}",
                    f"{row['max_loss_db']:.2f}",
                    f"{row['capacity_gbps']:.3f}",
                    f"{row['feasible_users']}/{row['users']}",
                ),
            )

        # Comparaciones
        for item in self.compare_tree.get_children():
            self.compare_tree.delete(item)

        for row in self.comparisons:
            if row["fiber_km"] is None:
                values = (
                    row["k"],
                    "ERROR",
                    "-",
                    "-",
                    "0",
                )
            else:
                values = (
                    row["k"],
                    f"{row['fiber_km']:.2f}",
                    f"{row['reduction_pct']:+.1f}",
                    f"{row['max_loss_db']:.1f}",
                    f"{row['feasible_onus']}/{row['total_onus']}",
                )

            tags = (
                ("best",)
                if row["k"] == self.best_k
                else ()
            )

            self.compare_tree.insert(
                "",
                "end",
                values=values,
                tags=tags,
            )

        # ONU table
        for item in self.onu_tree.get_children():
            self.onu_tree.delete(item)

        for row in self.solution["metrics"]["onu_rows"]:
            tag = (
                "ok"
                if row["feasible"]
                else "fail"
            )

            self.onu_tree.insert(
                "",
                "end",
                values=(
                    row["onu_node"],
                    row["cluster"],
                    f"{row['distance_km']:.3f}",
                    f"{row['latency_us']:.2f}",
                    f"{row['capacity_gbps']:.3f}",
                    f"{row['optical_loss_db']:.2f}",
                    (
                        "FACTIBLE"
                        if row["feasible"]
                        else "NO FACTIBLE"
                    ),
                ),
                tags=(tag,),
            )

        self.draw_solution()

        best_text = (
            f" En la comparación automática, k={self.best_k} "
            "obtuvo la menor fibra entre las alternativas factibles probadas."
            if self.best_k is not None
            else ""
        )

        source_warning = (
            " ATENCIÓN: esta ejecución usó el grafo sintético de emergencia; "
            "sirve para demostrar el algoritmo, no para afirmar que las calles son reales."
            if "SINTÉTICO" in self.source_label
            else ""
        )

        self.explanation_var.set(
            f"Zona: {result['config']['city_name']} ({self.source_label}). "
            f"La OLT es una ubicación candidata ajustada al nodo vial {self.olt_node}. "
            f"Se usaron {result['manual_label']}. "
            f"K-Means generó {self.solution['k']} grupos y cada centroide se convirtió "
            "en un splitter candidato sobre el nodo vial más cercano. "
            "Prim conectó la OLT y los splitters mediante un MST; después cada ONU "
            "se conectó a su splitter por shortest path. "
            f"La fibra pasó de {summary['direct_fiber_km']:.2f} km en el escenario "
            f"directo a {summary['pon_fiber_km']:.2f} km en la propuesta "
            f"({summary['fiber_reduction_pct']:+.1f}%). "
            f"Resultaron factibles {summary['feasible_onus']}/{summary['total_onus']} ONU."
            + best_text
            + source_warning
        )

        self.status_var.set(
            "Diseño completado."
        )

        self.notebook.select(
            self.summary_tab
        )

    # --------------------------------------------------------
    # DIBUJADO
    # --------------------------------------------------------

    def draw_map_base(self):
        if self.G is None:
            return

        self.ax.clear()

        self._draw_streets()

        if self.olt_node is not None:
            self._draw_olt()

        if self.onu_nodes:
            self._draw_manual_onus()

        self.ax.set_title(
            f"Zona cargada | {self.source_label}\n"
            "Selecciona OLT/ONU o ejecuta el diseño.",
            fontsize=11,
        )
        self.ax.axis("off")

        self.figure.tight_layout()
        self.canvas.draw()

    def _draw_streets(self):
        edges = ox.graph_to_gdfs(
            self.G,
            nodes=False,
            fill_edge_geometry=True,
        )

        edges.plot(
            ax=self.ax,
            color="#cbd5e1",
            linewidth=0.5,
            alpha=0.85,
        )

    def _draw_olt(self):
        self.ax.scatter(
            [self.G.nodes[self.olt_node]["x"]],
            [self.G.nodes[self.olt_node]["y"]],
            marker="*",
            s=190,
            color="red",
            edgecolors="white",
            linewidths=1,
            zorder=10,
            label="OLT candidata",
        )

    def _draw_manual_onus(self):
        xs = [
            self.G.nodes[n]["x"]
            for n in self.onu_nodes
            if n in self.G
        ]
        ys = [
            self.G.nodes[n]["y"]
            for n in self.onu_nodes
            if n in self.G
        ]

        if xs:
            self.ax.scatter(
                xs,
                ys,
                s=35,
                color="#10b981",
                edgecolors="white",
                linewidths=0.5,
                zorder=8,
                label="ONU",
            )

    def draw_solution(self):
        self.ax.clear()
        self._draw_streets()

        clusters = self.solution["clusters"]
        splitters = self.solution["splitters"]
        access = self.solution["access"]
        backbone = self.solution["backbone"]

        colors = plt.cm.tab10(
            np.linspace(
                0,
                1,
                len(clusters),
            )
        )

        for cluster_id, onu_list in clusters.items():
            color = colors[cluster_id]
            splitter = splitters[cluster_id]

            for onu in onu_list:
                route = access["onu_info"][onu]["route"]

                self.ax.plot(
                    [self.G.nodes[n]["x"] for n in route],
                    [self.G.nodes[n]["y"] for n in route],
                    color=color,
                    linewidth=1.2,
                    alpha=0.72,
                    zorder=3,
                )

            self.ax.scatter(
                [self.G.nodes[n]["x"] for n in onu_list],
                [self.G.nodes[n]["y"] for n in onu_list],
                s=27,
                color=color,
                edgecolors="white",
                linewidths=0.4,
                zorder=6,
                label=f"ONU cluster {cluster_id + 1}",
            )

            self.ax.scatter(
                [self.G.nodes[splitter]["x"]],
                [self.G.nodes[splitter]["y"]],
                marker="D",
                s=95,
                color=color,
                edgecolors="black",
                linewidths=0.8,
                zorder=8,
            )

        for item in backbone["routes"]:
            route = item["route"]

            self.ax.plot(
                [self.G.nodes[n]["x"] for n in route],
                [self.G.nodes[n]["y"] for n in route],
                color="black",
                linewidth=2.6,
                alpha=0.85,
                zorder=4,
            )

        self._draw_olt()

        summary = self.solution["metrics"]["summary"]

        self.ax.set_title(
            f"{self.city_var.get()} | k={self.solution['k']} | "
            f"{self.source_label}\n"
            f"Fibra directa {summary['direct_fiber_km']:.2f} km → "
            f"PON {summary['pon_fiber_km']:.2f} km "
            f"({summary['fiber_reduction_pct']:+.1f}%)",
            fontsize=11,
        )

        self.ax.axis("off")
        self.ax.legend(
            loc="upper right",
            fontsize=7,
        )

        self.figure.tight_layout()
        self.canvas.draw()

        image_path = OUTPUT_DIR / "ultima_red_pon.png"

        try:
            self.figure.savefig(
                image_path,
                dpi=180,
                bbox_inches="tight",
            )
        except Exception:
            pass

    # --------------------------------------------------------
    # EDICIÓN DEL MAPA
    # --------------------------------------------------------

    def set_edit_mode(self, mode):
        if self.G is None:
            messagebox.showinfo(
                "Mapa",
                "Primero carga un mapa.",
            )
            return

        self.edit_mode = mode
        self.move_target = None

        messages = {
            "olt": "Haz clic en el mapa para ubicar la OLT candidata.",
            "add_onu": "Haz clic para agregar una ONU.",
            "move_onu": "Primero haz clic cerca de una ONU; luego en su nueva posición.",
            "delete_onu": "Haz clic cerca de la ONU que quieras eliminar.",
        }

        self.edit_status_var.set(
            messages[mode]
        )

    def nearest_existing_onu(self, x, y):
        if not self.onu_nodes:
            return None

        return min(
            self.onu_nodes,
            key=lambda n:
                (
                    (
                        float(self.G.nodes[n]["x"]) - x
                    ) ** 2
                    +
                    (
                        float(self.G.nodes[n]["y"]) - y
                    ) ** 2
                ),
        )

    def on_map_click(self, event):
        if (
            self.G is None
            or
            event.inaxes != self.ax
            or
            event.xdata is None
            or
            event.ydata is None
            or
            self.edit_mode is None
        ):
            return

        node = int(
            ox.distance.nearest_nodes(
                self.G,
                X=event.xdata,
                Y=event.ydata,
            )
        )

        if self.edit_mode == "olt":
            self.olt_node = node
            self.edit_status_var.set(
                f"OLT candidata movida al nodo {node}. Recalcula el diseño."
            )
            self.edit_mode = None

        elif self.edit_mode == "add_onu":
            if node != self.olt_node and node not in self.onu_nodes:
                self.onu_nodes.append(node)
                self.manual_onus = True
            self.edit_status_var.set(
                f"ONU agregada. Total manual: {len(self.onu_nodes)}."
            )

        elif self.edit_mode == "delete_onu":
            target = self.nearest_existing_onu(
                event.xdata,
                event.ydata,
            )

            if target is not None:
                self.onu_nodes.remove(target)
                self.manual_onus = True

            self.edit_status_var.set(
                f"ONU eliminada. Total manual: {len(self.onu_nodes)}."
            )
            self.edit_mode = None

        elif self.edit_mode == "move_onu":
            if self.move_target is None:
                self.move_target = self.nearest_existing_onu(
                    event.xdata,
                    event.ydata,
                )

                if self.move_target is not None:
                    self.edit_status_var.set(
                        "Ahora haz clic en la nueva ubicación."
                    )
            else:
                old = self.move_target

                if old in self.onu_nodes:
                    idx = self.onu_nodes.index(old)

                    if (
                        node != self.olt_node
                        and
                        node not in self.onu_nodes
                    ):
                        self.onu_nodes[idx] = node

                self.manual_onus = True
                self.move_target = None
                self.edit_mode = None
                self.edit_status_var.set(
                    "ONU movida. Recalcula el diseño."
                )

        self.solution = None
        self.draw_map_base()

    def use_synthetic_onus(self):
        self.manual_onus = False
        self.onu_nodes = []
        self.solution = None
        self.edit_status_var.set(
            "Se usarán ONU sintéticas al ejecutar."
        )
        self.draw_map_base()


# ============================================================
# MAIN
# ============================================================

def main():
    app = PONApp()
    app.mainloop()


if __name__ == "__main__":
    main()
