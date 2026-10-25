from __future__ import annotations

import argparse
import csv
import hashlib
import json
import random
from itertools import combinations
from pathlib import Path
from statistics import mean

import matplotlib.pyplot as plt
import networkx as nx
import numpy as np
import osmnx as ox
from sklearn.cluster import KMeans


# ============================================================
# CARPETAS
# ============================================================

DATA_DIR = Path("data")
OUTPUT_DIR = Path("outputs")
CACHE_DIR = Path("cache/osmnx")


# ============================================================
# CONFIGURACIÓN
# ============================================================

def configure_osmnx() -> None:
    DATA_DIR.mkdir(exist_ok=True)
    OUTPUT_DIR.mkdir(exist_ok=True)
    CACHE_DIR.mkdir(parents=True, exist_ok=True)

    ox.settings.use_cache = True
    ox.settings.cache_folder = str(CACHE_DIR)
    ox.settings.log_console = True
    ox.settings.requests_timeout = 300

    # Servidor Overpass alternativo.
    # Si este servidor no responde, se puede volver al predeterminado:
    # https://overpass-api.de/api
    ox.settings.overpass_url = "https://overpass.private.coffee/api"


# ============================================================
# CACHE DEL MAPA
# ============================================================

def cache_path(args) -> Path:
    if args.mode == "city":
        return DATA_DIR / "valparaiso_comuna_drive.graphml"

    address_id = hashlib.sha1(
        args.olt_address.encode("utf-8")
    ).hexdigest()[:8]

    return DATA_DIR / f"demo_{args.radius}m_{address_id}_drive.graphml"


# ============================================================
# OPENSTREETMAP
# ============================================================

def load_or_download_graph(args):
    path = cache_path(args)

    if args.graphml:
        custom = Path(args.graphml)

        if not custom.exists():
            raise FileNotFoundError(
                f"No existe el GraphML indicado: {custom}"
            )

        print(f"\n[1/8] Cargando GraphML indicado: {custom}")
        G = ox.load_graphml(custom)

        print(
            f"      {len(G.nodes):,} nodos | "
            f"{len(G.edges):,} aristas"
        )
        return G

    if path.exists() and not args.refresh:
        print(f"\n[1/8] Cargando grafo guardado: {path}")

        G = ox.load_graphml(path)

        print(
            f"      {len(G.nodes):,} nodos | "
            f"{len(G.edges):,} aristas"
        )

        return G

    print("\n[1/8] Descargando red vial desde OpenStreetMap...")
    print("      La primera descarga requiere Internet.")

    if args.mode == "demo":
        print(f"      Centro: {args.olt_address}")
        print(f"      Radio:  {args.radius} m")

        G = ox.graph.graph_from_address(
            args.olt_address,
            dist=args.radius,
            network_type="drive",
            simplify=True,
            retain_all=False,
        )

    else:
        print("      Usando límite administrativo de la comuna de Valparaíso.")
        print("      OSM relation: R110808")

        boundary = ox.geocoder.geocode_to_gdf(
            "R110808",
            by_osmid=True,
        )

        if boundary.empty:
            raise RuntimeError(
                "No fue posible obtener el límite administrativo "
                "de Valparaíso."
            )

        polygon = boundary.geometry.iloc[0]

        G = ox.graph.graph_from_polygon(
            polygon,
            network_type="drive",
            simplify=True,
            retain_all=False,
        )

    ox.save_graphml(G, path)

    print(f"      Grafo guardado en: {path}")
    print(
        f"      {len(G.nodes):,} nodos | "
        f"{len(G.edges):,} aristas"
    )

    return G


# ============================================================
# OLT
# ============================================================

def get_olt_node(G, address: str):
    print(f"\n[2/8] Ubicando OLT de prueba:")
    print(f"      {address}")

    lat, lon = ox.geocoder.geocode(address)

    node = ox.distance.nearest_nodes(
        G,
        X=lon,
        Y=lat,
    )

    print(f"      Coordenadas: ({lat:.6f}, {lon:.6f})")
    print(f"      Nodo OSM: {node}")

    return node


# ============================================================
# ONU SINTÉTICAS
# ============================================================

def select_onu_nodes(
    G,
    olt_node: int,
    count: int,
    seed: int,
) -> list[int]:

    rng = random.Random(seed)

    candidates = [
        node
        for node in G.nodes
        if node != olt_node
    ]

    if not candidates:
        raise RuntimeError(
            "No existen nodos disponibles para generar ONU."
        )

    count = min(count, len(candidates))

    onu_nodes = rng.sample(
        candidates,
        count,
    )

    print(
        f"      ONU sintéticas seleccionadas: "
        f"{len(onu_nodes)}"
    )

    return onu_nodes


# ============================================================
# HELPERS DE RUTAS
# ============================================================

def edge_length_m(G, u: int, v: int) -> float:
    data = G.get_edge_data(u, v)

    if data is None:
        raise KeyError(
            f"No existe una arista entre {u} y {v}"
        )

    if G.is_multigraph():
        lengths = [
            float(attrs["length"])
            for attrs in data.values()
            if attrs.get("length") is not None
        ]

        return min(lengths) if lengths else 0.0

    return float(
        data.get("length", 0.0)
    )


def route_length_m(
    G,
    route: list[int],
) -> float:

    if len(route) <= 1:
        return 0.0

    return sum(
        edge_length_m(G, u, v)
        for u, v in zip(
            route[:-1],
            route[1:],
        )
    )


def shortest_route(
    G,
    source: int,
    target: int,
):
    route = nx.shortest_path(
        G,
        source,
        target,
        weight="length",
    )

    length = route_length_m(
        G,
        route,
    )

    return route, length


def add_route_edges(
    edge_set: set,
    route: list[int],
) -> None:

    for u, v in zip(
        route[:-1],
        route[1:],
    ):
        edge_set.add(
            tuple(
                sorted(
                    (
                        int(u),
                        int(v),
                    )
                )
            )
        )


def unique_fiber_length_m(
    G,
    edge_set: set,
) -> float:

    total = 0.0

    for u, v in edge_set:
        try:
            total += edge_length_m(
                G,
                u,
                v,
            )
        except KeyError:
            pass

    return total


# ============================================================
# BASELINE: OLT -> ONU DIRECTO
# ============================================================

def calculate_direct_baseline(
    G,
    olt_node: int,
    onu_nodes: list[int],
):
    """
    Escenario de referencia.

    Cada ONU utiliza su camino más corto directamente hacia la OLT.
    Los tramos compartidos se cuentan una sola vez para aproximar
    la cantidad de corredor físico utilizado.
    """

    print("\n[3/8] Calculando escenario directo OLT -> ONU...")

    routes = {}
    used_edges = set()

    for onu in onu_nodes:
        route, length = shortest_route(
            G,
            olt_node,
            onu,
        )

        routes[onu] = {
            "route": route,
            "length_m": length,
        }

        add_route_edges(
            used_edges,
            route,
        )

    unique_m = unique_fiber_length_m(
        G,
        used_edges,
    )

    sum_routes_m = sum(
        item["length_m"]
        for item in routes.values()
    )

    print(
        f"      Fibra única aproximada: "
        f"{unique_m / 1000:.2f} km"
    )

    return {
        "routes": routes,
        "edges": used_edges,
        "unique_fiber_m": unique_m,
        "sum_routes_m": sum_routes_m,
    }


# ============================================================
# K-MEANS
# ============================================================

def cluster_onus(
    G,
    onu_nodes: list[int],
    n_clusters: int,
    seed: int,
):
    print(
        f"\n[4/8] Aplicando K-Means: "
        f"{n_clusters} clusters..."
    )

    if n_clusters < 1:
        raise ValueError(
            "--clusters debe ser al menos 1."
        )

    if n_clusters > len(onu_nodes):
        raise ValueError(
            "No puede haber más clusters que ONU."
        )

    # Para K-Means conviene usar coordenadas métricas.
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
        n_clusters=n_clusters,
        random_state=seed,
        n_init=10,
    )

    labels = model.fit_predict(
        coords
    )

    centers = model.cluster_centers_

    clusters = {
        idx: []
        for idx in range(n_clusters)
    }

    for node, label in zip(
        onu_nodes,
        labels,
    ):
        clusters[
            int(label)
        ].append(
            int(node)
        )

    for cluster_id in range(n_clusters):
        print(
            f"      Cluster {cluster_id + 1}: "
            f"{len(clusters[cluster_id])} ONU"
        )

    return (
        G_proj,
        clusters,
        centers,
    )


# ============================================================
# SPLITTERS
# ============================================================

def choose_splitter_nodes(
    G_proj,
    centers,
    olt_node: int,
):
    """
    El splitter de cada cluster se ubica en el nodo vial
    más cercano al centroide de K-Means.

    Se evita reutilizar el mismo nodo para dos splitters.
    """

    print("\n[5/8] Seleccionando splitters candidatos...")

    all_nodes = list(
        G_proj.nodes
    )

    xs = np.array(
        [
            float(G_proj.nodes[n]["x"])
            for n in all_nodes
        ]
    )

    ys = np.array(
        [
            float(G_proj.nodes[n]["y"])
            for n in all_nodes
        ]
    )

    used = {
        int(olt_node)
    }

    splitters = {}

    for cluster_id, center in enumerate(
        centers
    ):
        cx = float(center[0])
        cy = float(center[1])

        d2 = (
            (xs - cx) ** 2
            +
            (ys - cy) ** 2
        )

        ordered = np.argsort(
            d2
        )

        selected = None

        for idx in ordered:
            candidate = int(
                all_nodes[
                    int(idx)
                ]
            )

            if candidate not in used:
                selected = candidate
                break

        if selected is None:
            raise RuntimeError(
                "No fue posible seleccionar "
                "un nodo diferente para el splitter."
            )

        used.add(
            selected
        )

        splitters[
            cluster_id
        ] = selected

        print(
            f"      Splitter {cluster_id + 1}: "
            f"nodo {selected}"
        )

    return splitters


# ============================================================
# MST / PRIM DEL BACKBONE
# ============================================================

def build_backbone_mst(
    G,
    olt_node: int,
    splitters: dict,
):
    """
    Construye un grafo completo entre:
      OLT + splitters.

    El peso de cada enlace es la distancia mínima por las
    calles de OpenStreetMap.

    Sobre ese grafo se calcula un MST utilizando Prim.
    """

    print("\n[6/8] Construyendo backbone con MST / Prim...")

    terminal_nodes = {
        "OLT": int(
            olt_node
        )
    }

    for cluster_id, node in splitters.items():
        terminal_nodes[
            f"S{cluster_id}"
        ] = int(node)

    metric_graph = nx.Graph()

    for name, road_node in terminal_nodes.items():
        metric_graph.add_node(
            name,
            road_node=road_node,
        )

    route_cache = {}

    for a, b in combinations(
        terminal_nodes.keys(),
        2,
    ):
        node_a = terminal_nodes[a]
        node_b = terminal_nodes[b]

        route, distance = shortest_route(
            G,
            node_a,
            node_b,
        )

        metric_graph.add_edge(
            a,
            b,
            weight=distance,
        )

        route_cache[
            frozenset(
                (a, b)
            )
        ] = route

    mst = nx.minimum_spanning_tree(
        metric_graph,
        weight="weight",
        algorithm="prim",
    )

    backbone_edges = set()
    backbone_routes = []

    print("      Enlaces seleccionados por Prim:")

    for a, b, data in mst.edges(
        data=True
    ):
        route = route_cache[
            frozenset(
                (a, b)
            )
        ]

        add_route_edges(
            backbone_edges,
            route,
        )

        backbone_routes.append(
            {
                "from": a,
                "to": b,
                "length_m": float(
                    data["weight"]
                ),
                "route": route,
            }
        )

        print(
            f"        {a} -> {b}: "
            f"{data['weight'] / 1000:.2f} km"
        )

    return {
        "metric_graph": metric_graph,
        "mst": mst,
        "terminal_nodes": terminal_nodes,
        "routes": backbone_routes,
        "edges": backbone_edges,
    }


# ============================================================
# CONEXIONES SPLITTER -> ONU
# ============================================================

def build_access_network(
    G,
    clusters: dict,
    splitters: dict,
):
    print(
        "\n[7/8] Calculando conexiones "
        "splitter -> ONU..."
    )

    access_edges = set()
    onu_results = {}

    for cluster_id, onu_list in clusters.items():
        splitter = splitters[
            cluster_id
        ]

        for onu in onu_list:
            route, distance = shortest_route(
                G,
                splitter,
                onu,
            )

            add_route_edges(
                access_edges,
                route,
            )

            onu_results[
                onu
            ] = {
                "cluster": cluster_id,
                "splitter_node": splitter,
                "access_route": route,
                "access_distance_m": distance,
            }

    return {
        "edges": access_edges,
        "onus": onu_results,
    }


# ============================================================
# MÉTRICAS PON
# ============================================================

def splitter_loss_db(
    split_ratio: int,
) -> float:
    """
    Pérdidas aproximadas para una demo académica.

    Los valores son configurables y NO sustituyen una hoja
    técnica real del splitter.
    """

    table = {
        2: 3.7,
        4: 7.2,
        8: 10.5,
        16: 13.7,
        32: 17.0,
        64: 20.5,
    }

    return table.get(
        split_ratio,
        17.0,
    )


def calculate_pon_metrics(
    G,
    olt_node: int,
    clusters: dict,
    splitters: dict,
    backbone: dict,
    access: dict,
    baseline: dict,
    args,
):
    # --------------------------------------------------------
    # Fibra única PON
    # --------------------------------------------------------

    all_pon_edges = set(
        backbone["edges"]
    )

    all_pon_edges.update(
        access["edges"]
    )

    pon_unique_m = unique_fiber_length_m(
        G,
        all_pon_edges,
    )

    direct_unique_m = baseline[
        "unique_fiber_m"
    ]

    reduction_pct = (
        (
            direct_unique_m
            -
            pon_unique_m
        )
        /
        direct_unique_m
        *
        100
        if direct_unique_m > 0
        else 0.0
    )

    # --------------------------------------------------------
    # Distancia lógica del backbone:
    # OLT -> splitter siguiendo el MST.
    # --------------------------------------------------------

    mst = backbone[
        "mst"
    ]

    splitter_backbone_distance = {}

    for cluster_id in clusters:
        terminal = f"S{cluster_id}"

        distance = nx.shortest_path_length(
            mst,
            source="OLT",
            target=terminal,
            weight="weight",
        )

        splitter_backbone_distance[
            cluster_id
        ] = float(
            distance
        )

    # --------------------------------------------------------
    # Métricas por ONU.
    # --------------------------------------------------------

    onu_metrics = []

    loss_splitter = splitter_loss_db(
        args.split_ratio
    )

    for cluster_id, onu_list in clusters.items():
        users_in_cluster = len(
            onu_list
        )

        estimated_capacity_gbps = (
            args.pon_rate_gbps
            /
            users_in_cluster
            if users_in_cluster > 0
            else 0.0
        )

        cluster_capacity_ok = (
            users_in_cluster
            <=
            args.split_ratio
        )

        for onu in onu_list:
            access_info = access[
                "onus"
            ][
                onu
            ]

            total_distance_m = (
                splitter_backbone_distance[
                    cluster_id
                ]
                +
                access_info[
                    "access_distance_m"
                ]
            )

            total_distance_km = (
                total_distance_m
                /
                1000
            )

            propagation_us = (
                total_distance_m
                /
                2e8
                *
                1e6
            )

            # Modelo óptico simplificado.
            optical_loss_db = (
                total_distance_km
                *
                args.fiber_loss_db_km
                +
                loss_splitter
                +
                args.fixed_losses_db
                +
                args.engineering_margin_db
            )

            optical_ok = (
                optical_loss_db
                <=
                args.optical_budget_db
            )

            distance_ok = (
                total_distance_km
                <=
                args.max_distance_km
            )

            feasible = (
                optical_ok
                and
                distance_ok
                and
                cluster_capacity_ok
            )

            onu_metrics.append(
                {
                    "onu_node": int(onu),
                    "cluster": cluster_id + 1,
                    "splitter_node": int(
                        splitters[
                            cluster_id
                        ]
                    ),
                    "cluster_users": users_in_cluster,
                    "backbone_distance_km":
                        splitter_backbone_distance[
                            cluster_id
                        ]
                        / 1000,
                    "access_distance_km":
                        access_info[
                            "access_distance_m"
                        ]
                        / 1000,
                    "total_distance_km":
                        total_distance_km,
                    "propagation_latency_us":
                        propagation_us,
                    "estimated_capacity_gbps":
                        estimated_capacity_gbps,
                    "optical_loss_db":
                        optical_loss_db,
                    "capacity_ok":
                        cluster_capacity_ok,
                    "distance_ok":
                        distance_ok,
                    "optical_ok":
                        optical_ok,
                    "feasible":
                        feasible,
                }
            )

    return {
        "pon_edges": all_pon_edges,
        "pon_unique_fiber_m": pon_unique_m,
        "direct_unique_fiber_m": direct_unique_m,
        "reduction_pct": reduction_pct,
        "onus": onu_metrics,
    }


# ============================================================
# GUARDAR RESULTADOS
# ============================================================

def output_tag(args) -> str:
    if args.mode == "city":
        return (
            f"city_n{args.onus}"
            f"_k{args.clusters}"
            f"_s{args.seed}"
        )

    return (
        f"demo_r{args.radius}"
        f"_n{args.onus}"
        f"_k{args.clusters}"
        f"_s{args.seed}"
    )


def save_results(
    clusters,
    splitters,
    baseline,
    pon_metrics,
    args,
):
    tag = output_tag(
        args
    )

    # --------------------------------------------------------
    # CSV por ONU
    # --------------------------------------------------------

    csv_path = (
        OUTPUT_DIR
        /
        f"onus_{tag}.csv"
    )

    rows = pon_metrics[
        "onus"
    ]

    fieldnames = list(
        rows[0].keys()
    )

    with csv_path.open(
        "w",
        newline="",
        encoding="utf-8",
    ) as file:
        writer = csv.DictWriter(
            file,
            fieldnames=fieldnames,
        )

        writer.writeheader()
        writer.writerows(
            rows
        )

    # --------------------------------------------------------
    # JSON resumen
    # --------------------------------------------------------

    feasible_count = sum(
        1
        for row in rows
        if row["feasible"]
    )

    distances = [
        row["total_distance_km"]
        for row in rows
    ]

    optical_losses = [
        row["optical_loss_db"]
        for row in rows
    ]

    summary = {
        "mode": args.mode,
        "onu_count": args.onus,
        "clusters": args.clusters,
        "split_ratio": args.split_ratio,

        "direct_unique_fiber_km":
            baseline[
                "unique_fiber_m"
            ]
            / 1000,

        "pon_unique_fiber_km":
            pon_metrics[
                "pon_unique_fiber_m"
            ]
            / 1000,

        "fiber_reduction_pct":
            pon_metrics[
                "reduction_pct"
            ],

        "mean_olt_onu_distance_km":
            mean(
                distances
            ),

        "max_olt_onu_distance_km":
            max(
                distances
            ),

        "max_optical_loss_db":
            max(
                optical_losses
            ),

        "feasible_onus":
            feasible_count,

        "total_onus":
            len(
                rows
            ),

        "cluster_sizes": {
            str(
                cluster_id + 1
            ):
            len(
                onu_list
            )
            for cluster_id, onu_list
            in clusters.items()
        },

        "splitter_nodes": {
            str(
                cluster_id + 1
            ):
            int(
                node
            )
            for cluster_id, node
            in splitters.items()
        },

        "notes": [
            (
                "Las ONU son sintéticas y se seleccionan "
                "entre nodos del grafo vial."
            ),
            (
                "K-Means usa coordenadas proyectadas "
                "en metros."
            ),
            (
                "El backbone entre OLT y splitters "
                "se construye mediante MST/Prim."
            ),
            (
                "Las rutas físicas siguen caminos "
                "mínimos sobre OpenStreetMap."
            ),
            (
                "El presupuesto óptico es un modelo "
                "simplificado y configurable."
            ),
        ],
    }

    json_path = (
        OUTPUT_DIR
        /
        f"resumen_{tag}.json"
    )

    json_path.write_text(
        json.dumps(
            summary,
            indent=2,
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    print(f"      CSV:  {csv_path}")
    print(f"      JSON: {json_path}")

    return summary


# ============================================================
# MAPA
# ============================================================

def plot_solution(
    G,
    olt_node,
    clusters,
    splitters,
    backbone,
    access,
    args,
):
    print("\n[8/8] Generando mapa final...")

    fig, ax = ox.plot_graph(
        G,
        bgcolor="white",
        node_size=0,
        edge_color="#C8CED6",
        edge_linewidth=0.45,
        show=False,
        close=False,
    )

    colors = plt.cm.tab10(
        np.linspace(
            0,
            1,
            args.clusters,
        )
    )

    # --------------------------------------------------------
    # Conexiones splitter -> ONU.
    # --------------------------------------------------------

    for cluster_id, onu_list in clusters.items():
        color = colors[
            cluster_id
        ]

        splitter = splitters[
            cluster_id
        ]

        for onu in onu_list:
            route = access[
                "onus"
            ][
                onu
            ][
                "access_route"
            ]

            xs = [
                G.nodes[n]["x"]
                for n in route
            ]

            ys = [
                G.nodes[n]["y"]
                for n in route
            ]

            ax.plot(
                xs,
                ys,
                color=color,
                linewidth=1.25,
                alpha=0.70,
                zorder=3,
            )

        # ONU
        xs_onu = [
            G.nodes[n]["x"]
            for n in onu_list
        ]

        ys_onu = [
            G.nodes[n]["y"]
            for n in onu_list
        ]

        ax.scatter(
            xs_onu,
            ys_onu,
            color=color,
            s=25,
            edgecolors="white",
            linewidths=0.4,
            zorder=5,
            label=(
                f"ONU cluster "
                f"{cluster_id + 1}"
            ),
        )

        # Splitter
        ax.scatter(
            [
                G.nodes[
                    splitter
                ][
                    "x"
                ]
            ],
            [
                G.nodes[
                    splitter
                ][
                    "y"
                ]
            ],
            color=color,
            marker="D",
            s=90,
            edgecolors="black",
            linewidths=0.8,
            zorder=7,
        )

    # --------------------------------------------------------
    # Backbone MST.
    # --------------------------------------------------------

    for item in backbone[
        "routes"
    ]:
        route = item[
            "route"
        ]

        xs = [
            G.nodes[n]["x"]
            for n in route
        ]

        ys = [
            G.nodes[n]["y"]
            for n in route
        ]

        ax.plot(
            xs,
            ys,
            color="black",
            linewidth=2.6,
            alpha=0.85,
            zorder=4,
        )

    # --------------------------------------------------------
    # OLT
    # --------------------------------------------------------

    ax.scatter(
        [
            G.nodes[
                olt_node
            ][
                "x"
            ]
        ],
        [
            G.nodes[
                olt_node
            ][
                "y"
            ]
        ],
        marker="*",
        s=180,
        color="red",
        edgecolors="white",
        linewidths=1,
        zorder=8,
        label="OLT",
    )

    title = (
        "Red PON propuesta\n"
        f"K-Means ({args.clusters} clusters) "
        "+ MST/Prim + OpenStreetMap"
    )

    ax.set_title(
        title,
        fontsize=12,
    )

    ax.legend(
        loc="upper right",
        fontsize=7,
    )

    output = (
        OUTPUT_DIR
        /
        f"red_pon_{output_tag(args)}.png"
    )

    try:
        fig.savefig(
            output,
            dpi=200,
            bbox_inches="tight",
        )

    except OSError:
        output = (
            OUTPUT_DIR
            /
            f"red_pon_{output_tag(args)}_nuevo.png"
        )

        fig.savefig(
            output,
            dpi=200,
            bbox_inches="tight",
        )

    plt.close(
        fig
    )

    print(f"      Mapa: {output}")


# ============================================================
# RESUMEN EN CONSOLA
# ============================================================

def print_summary(
    summary,
):
    print("\n")
    print("=" * 68)
    print(" RESULTADO - DISEÑO PRELIMINAR DE RED PON")
    print("=" * 68)

    print(
        f" ONU:                         "
        f"{summary['onu_count']}"
    )

    print(
        f" Clusters / splitters:        "
        f"{summary['clusters']}"
    )

    print(
        f" Split ratio configurado:     "
        f"1:{summary['split_ratio']}"
    )

    print("-" * 68)

    print(
        f" Fibra escenario directo:     "
        f"{summary['direct_unique_fiber_km']:.2f} km"
    )

    print(
        f" Fibra propuesta PON:         "
        f"{summary['pon_unique_fiber_km']:.2f} km"
    )

    reduction = summary[
        "fiber_reduction_pct"
    ]

    if reduction >= 0:
        print(
            f" Reducción aproximada:        "
            f"{reduction:.2f} %"
        )
    else:
        print(
            f" Cambio de fibra:             "
            f"+{abs(reduction):.2f} %"
        )

    print("-" * 68)

    print(
        f" Distancia media OLT-ONU:     "
        f"{summary['mean_olt_onu_distance_km']:.2f} km"
    )

    print(
        f" Distancia máxima OLT-ONU:    "
        f"{summary['max_olt_onu_distance_km']:.2f} km"
    )

    print(
        f" Pérdida óptica máxima:       "
        f"{summary['max_optical_loss_db']:.2f} dB"
    )

    print(
        f" ONU factibles:               "
        f"{summary['feasible_onus']}"
        f"/"
        f"{summary['total_onus']}"
    )

    print("-" * 68)
    print(" Usuarios por cluster:")

    for cluster, size in summary[
        "cluster_sizes"
    ].items():
        print(
            f"   Cluster {cluster}: "
            f"{size} ONU"
        )

    print("=" * 68)
    print(
        " NOTA: los usuarios actuales son sintéticos. "
        "La validación óptica es simplificada."
    )
    print("=" * 68)


# ============================================================
# ARGUMENTOS
# ============================================================

def parse_args():
    parser = argparse.ArgumentParser(
        description=(
            "Implementación preliminar de diseño PON "
            "con OpenStreetMap, K-Means y MST/Prim."
        )
    )

    parser.add_argument(
        "--mode",
        choices=[
            "demo",
            "city",
        ],
        default="demo",
    )

    parser.add_argument(
        "--olt-address",
        default=(
            "Universidad Técnica Federico Santa María, "
            "Valparaíso, Chile"
        ),
    )

    parser.add_argument(
        "--radius",
        type=int,
        default=1500,
    )

    parser.add_argument(
        "--onus",
        type=int,
        default=30,
    )

    parser.add_argument(
        "--clusters",
        type=int,
        default=3,
    )

    parser.add_argument(
        "--seed",
        type=int,
        default=42,
    )

    parser.add_argument(
        "--refresh",
        action="store_true",
    )

    parser.add_argument(
        "--graphml",
        default="",
        help=(
            "Permite cargar directamente un GraphML local "
            "y evitar una descarga de OpenStreetMap."
        ),
    )

    # --------------------------------------------------------
    # Parámetros PON simplificados/configurables
    # --------------------------------------------------------

    parser.add_argument(
        "--split-ratio",
        type=int,
        default=32,
        choices=[
            2,
            4,
            8,
            16,
            32,
            64,
        ],
    )

    parser.add_argument(
        "--pon-rate-gbps",
        type=float,
        default=9.95328,
    )

    parser.add_argument(
        "--max-distance-km",
        type=float,
        default=20.0,
    )

    parser.add_argument(
        "--fiber-loss-db-km",
        type=float,
        default=0.35,
    )

    parser.add_argument(
        "--fixed-losses-db",
        type=float,
        default=1.5,
        help=(
            "Pérdidas simplificadas por conectores "
            "y empalmes."
        ),
    )

    parser.add_argument(
        "--engineering-margin-db",
        type=float,
        default=3.0,
    )

    parser.add_argument(
        "--optical-budget-db",
        type=float,
        default=29.0,
    )

    return parser.parse_args()


# ============================================================
# MAIN
# ============================================================

def main():
    args = parse_args()

    configure_osmnx()

    print("\n")
    print("=" * 68)
    print(" DISEÑO PRELIMINAR DE RED DE ACCESO PON")
    print("=" * 68)
    print(f" Modo:                 {args.mode}")
    print(f" ONU:                  {args.onus}")
    print(f" Clusters:             {args.clusters}")
    print(f" Semilla:              {args.seed}")
    print(f" Split ratio:          1:{args.split_ratio}")

    if args.mode == "demo":
        print(
            f" Radio:                "
            f"{args.radius} m"
        )

    print(
        f" OLT:                  "
        f"{args.olt_address}"
    )
    print("=" * 68)

    # --------------------------------------------------------
    # 1. Mapa
    # --------------------------------------------------------

    G_directed = load_or_download_graph(
        args
    )

    # Para fibra usamos la red vial como corredor físico:
    # ignoramos el sentido vehicular.
    G = ox.convert.to_undirected(
        G_directed
    )

    # --------------------------------------------------------
    # 2. OLT + ONU
    # --------------------------------------------------------

    olt_node = get_olt_node(
        G,
        args.olt_address,
    )

    onu_nodes = select_onu_nodes(
        G,
        olt_node,
        args.onus,
        args.seed,
    )

    # --------------------------------------------------------
    # 3. Escenario directo de referencia
    # --------------------------------------------------------

    baseline = calculate_direct_baseline(
        G,
        olt_node,
        onu_nodes,
    )

    # --------------------------------------------------------
    # 4. K-Means
    # --------------------------------------------------------

    (
        G_proj,
        clusters,
        centers,
    ) = cluster_onus(
        G,
        onu_nodes,
        args.clusters,
        args.seed,
    )

    # --------------------------------------------------------
    # 5. Splitters
    # --------------------------------------------------------

    splitters = choose_splitter_nodes(
        G_proj,
        centers,
        olt_node,
    )

    # --------------------------------------------------------
    # 6. MST / Prim del backbone
    # --------------------------------------------------------

    backbone = build_backbone_mst(
        G,
        olt_node,
        splitters,
    )

    # --------------------------------------------------------
    # 7. Splitters -> ONU
    # --------------------------------------------------------

    access = build_access_network(
        G,
        clusters,
        splitters,
    )

    # --------------------------------------------------------
    # Métricas
    # --------------------------------------------------------

    pon_metrics = calculate_pon_metrics(
        G,
        olt_node,
        clusters,
        splitters,
        backbone,
        access,
        baseline,
        args,
    )

    summary = save_results(
        clusters,
        splitters,
        baseline,
        pon_metrics,
        args,
    )

    # --------------------------------------------------------
    # 8. Mapa
    # --------------------------------------------------------

    plot_solution(
        G,
        olt_node,
        clusters,
        splitters,
        backbone,
        access,
        args,
    )

    print_summary(
        summary
    )


if __name__ == "__main__":
    main()
