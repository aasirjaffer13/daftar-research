"""NetworkX analytics over the evidence-backed knowledge graph."""

from __future__ import annotations

from collections import Counter
from typing import Any

import networkx as nx
from sqlalchemy.orm import Session

from app.db.models import GraphEdge, Paper

CONCEPT_TYPES = {"author", "topic", "method", "dataset", "limitation"}


def load_full_graph(db: Session, papers: list[Paper] | None = None) -> nx.MultiDiGraph:
    g = nx.MultiDiGraph()
    papers = papers if papers is not None else db.query(Paper).all()
    paper_meta = {p.id: p for p in papers}
    for p in papers:
        nid = f"paper:{p.id}"
        g.add_node(nid, type="paper", label=p.title, paper_id=p.id, year=p.year, venue=p.venue)
    rows = db.query(GraphEdge).all()
    for row in rows:
        if row.source_id not in g:
            g.add_node(row.source_id, type=row.source_type, label=row.source_label)
        if row.target_id not in g:
            g.add_node(row.target_id, type=row.target_type, label=row.target_label)
        # only include paper-owned edges whose paper still exists
        if row.paper_id not in paper_meta:
            continue
        g.add_edge(
            row.source_id,
            row.target_id,
            key=str(row.id),
            id=row.id,
            relation=row.relation,
            paper_id=row.paper_id,
            evidence_quote=row.evidence_quote,
            section_title=row.section_title,
            page=row.page,
            confidence=row.confidence,
            method=row.method,
        )
    return g


def filter_graph(
    g: nx.MultiDiGraph,
    *,
    concept_types: list[str] | None = None,
    relations: list[str] | None = None,
    paper_ids: set[int] | None = None,
    search: str | None = None,
) -> nx.MultiDiGraph:
    """Return an edge-induced subgraph according to UI filters.

    ``concept_types`` keeps paper nodes plus concept nodes of the given types
    (edges touching at least one kept concept). Paper-only edges are kept when
    no concept type filter is active or when paper is included.
    """
    out = nx.MultiDiGraph()
    keep_nodes: set[str] = set()
    kept_edges: list[tuple[str, str, dict]] = []

    for u, v, data in g.edges(data=True):
        if relations and data["relation"] not in relations:
            continue
        if paper_ids is not None and data.get("paper_id") not in paper_ids:
            continue
        u_type = g.nodes[u].get("type")
        v_type = g.nodes[v].get("type")
        if concept_types:
            allowed = set(concept_types) | {"paper"}
            if u_type not in allowed or v_type not in allowed:
                continue
        kept_edges.append((u, v, data))
        keep_nodes.update([u, v])

    for u, v, data in kept_edges:
        for n in (u, v):
            if n not in out:
                out.add_node(n, **g.nodes[n])
        out.add_edge(u, v, **data)

    if search:
        q = search.lower().strip()
        matched = {n for n, d in out.nodes(data=True) if q in str(d.get("label", "")).lower()}
        # include paper neighbours of matched concept nodes
        expanded = set(matched)
        for n in matched:
            if out.nodes[n].get("type") != "paper":
                expanded.update(out.predecessors(n))
                expanded.update(out.successors(n))
        sub = out.subgraph(expanded).copy()
        out = sub  # type: ignore[assignment]

    return out


def graph_to_payload(g: nx.MultiDiGraph, *, max_nodes: int = 400, max_edges: int = 1200) -> tuple[list[dict], list[dict]]:
    degree = dict(g.degree())
    # cap nodes by degree so the browser stays responsive
    node_ids = sorted(g.nodes, key=lambda n: (-degree.get(n, 0), str(g.nodes[n].get("label", ""))))[:max_nodes]
    allow = set(node_ids)
    nodes = []
    for n in node_ids:
        d = g.nodes[n]
        meta = {k: v for k, v in d.items() if k not in {"type", "label", "paper_id"}}
        nodes.append(
            {
                "id": n,
                "type": d.get("type", "concept"),
                "label": str(d.get("label", n)),
                "paper_id": d.get("paper_id"),
                "degree": degree.get(n, 0),
                "meta": meta,
            }
        )
    edges = []
    for u, v, data in g.edges(data=True):
        if u not in allow or v not in allow:
            continue
        edges.append(
            {
                "id": f"e{data.get('id', len(edges))}",
                "source": u,
                "target": v,
                "relation": data["relation"],
                "paper_id": data.get("paper_id"),
                "evidence_quote": data.get("evidence_quote"),
                "section_title": data.get("section_title"),
                "page": data.get("page"),
                "confidence": float(data.get("confidence", 0.5)),
                "method": data.get("method", "cue"),
            }
        )
        if len(edges) >= max_edges:
            break
    return nodes, edges


def graph_stats(g: nx.MultiDiGraph) -> dict[str, Any]:
    by_type = Counter(d.get("type", "unknown") for _, d in g.nodes(data=True))
    by_relation = Counter(d.get("relation", "unknown") for _, _, d in g.edges(data=True))
    paper_nodes = [n for n, d in g.nodes(data=True) if d.get("type") == "paper"]
    return {
        "nodes": g.number_of_nodes(),
        "edges": g.number_of_edges(),
        "papers": len(paper_nodes),
        "by_type": dict(by_type),
        "by_relation": dict(by_relation),
    }


def research_clusters(g: nx.MultiDiGraph, *, top_n: int = 8) -> list[dict[str, Any]]:
    """Cluster papers by shared concepts (methods/datasets/topics/authors excluded)."""
    paper_concepts: dict[str, set[str]] = {}
    for u, v, data in g.edges(data=True):
        su, sv = g.nodes[u].get("type"), g.nodes[v].get("type")
        if su == "paper" and sv in {"method", "dataset", "topic", "limitation"}:
            paper_concepts.setdefault(u, set()).add(v)
        elif sv == "paper" and su in {"method", "dataset", "topic", "limitation"}:
            paper_concepts.setdefault(v, set()).add(u)
    papers = sorted(paper_concepts)
    if len(papers) < 2:
        return []

    proj = nx.Graph()
    proj.add_nodes_from(papers)
    for i in range(len(papers)):
        for j in range(i + 1, len(papers)):
            a, b = papers[i], papers[j]
            shared = paper_concepts[a] & paper_concepts[b]
            if shared:
                proj.add_edge(a, b, weight=len(shared))
    if proj.number_of_edges() == 0:
        return []

    try:
        communities = list(nx.community.greedy_modularity_communities(proj, weight="weight"))
    except Exception:
        communities = list(nx.connected_components(proj))

    clusters: list[dict[str, Any]] = []
    for idx, comm in enumerate(communities):
        if len(comm) < 2:
            continue
        counter: Counter[str] = Counter()
        for pnode in comm:
            counter.update(paper_concepts.get(pnode, set()))
        top_concepts = counter.most_common(4)
        paper_ids = sorted(g.nodes[p].get("paper_id") for p in comm if g.nodes[p].get("paper_id") is not None)
        clusters.append(
            {
                "id": f"cluster-{idx}",
                "size": len(paper_ids),
                "label": g.nodes[top_concepts[0][0]].get("label") if top_concepts else f"Cluster {idx}",
                "top_concepts": [{"id": c, "label": g.nodes[c].get("label"), "type": g.nodes[c].get("type"), "papers": n} for c, n in top_concepts],
                "paper_ids": paper_ids,
                "paper_titles": [g.nodes[p].get("label") for p in comm if g.nodes[p].get("paper_id") is not None],
            }
        )
    clusters.sort(key=lambda c: (-c["size"], c["label"]))
    return clusters[:top_n]


def central_nodes(g: nx.MultiDiGraph, *, top_n: int = 10) -> list[dict[str, Any]]:
    if g.number_of_nodes() == 0:
        return []
    degree = dict(g.degree())
    scores: dict[str, float] = {n: float(degree.get(n, 0)) for n in g.nodes}
    # citation PageRank over paper→paper edges when available
    paper_graph = nx.DiGraph()
    for n, d in g.nodes(data=True):
        if d.get("type") == "paper":
            paper_graph.add_node(n)
    for u, v, data in g.edges(data=True):
        if data.get("relation") in {"CITES", "EXTENDS", "IMPROVES", "CONTRADICTS"} and u in paper_graph and v in paper_graph:
            paper_graph.add_edge(u, v)
    if paper_graph.number_of_edges() > 0:
        try:
            pr = nx.pagerank(paper_graph, alpha=0.85, max_iter=200)
            for n, val in pr.items():
                scores[n] = round(float(val) * 100 + degree.get(n, 0) * 0.1, 4)
        except Exception:
            pass
    ranked = sorted(scores.items(), key=lambda t: -t[1])[:top_n]
    return [
        {
            "id": n,
            "label": g.nodes[n].get("label"),
            "type": g.nodes[n].get("type"),
            "paper_id": g.nodes[n].get("paper_id"),
            "degree": degree.get(n, 0),
            "score": round(float(s), 4),
        }
        for n, s in ranked
    ]


def ego_graph(g: nx.MultiDiGraph, node_id: str, depth: int = 1) -> nx.MultiDiGraph:
    if node_id not in g:
        return nx.MultiDiGraph()
    undirected = nx.Graph()
    undirected.add_nodes_from(g.nodes)
    for u, v in g.edges():
        undirected.add_edge(u, v)
    nodes = nx.single_source_shortest_path_length(undirected, node_id, cutoff=max(1, min(depth, 3)))
    sub = g.subgraph(set(nodes)).copy()
    return sub
