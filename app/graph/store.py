import networkx as nx


class GraphStore:
    def __init__(self) -> None:
        self._graph: nx.MultiDiGraph | None = None

    def set(self, graph: nx.MultiDiGraph) -> None:
        self._graph = graph

    def get(self) -> nx.MultiDiGraph:
        if self._graph is None:
            raise RuntimeError("Graph not initialized — call rebuild() on startup")
        return self._graph

    def is_ready(self) -> bool:
        return self._graph is not None


graph_store = GraphStore()
