"""Estado del grafo. Se guarda solo lo necesario para decidir y para reanudar."""
from typing import Annotated, TypedDict

from langgraph.graph.message import add_messages


class State(TypedDict, total=False):
    messages: Annotated[list, add_messages]  # conversación (memoria de corto plazo, la persiste el checkpointer)
    selection: str          # texto que el lector seleccionó en el libro
    selection_kind: str     # word | phrase | sentence | paragraph
    blocked: bool           # la entrada fue bloqueada por el guardrail
    steps: int              # pasos del agente en este turno (condición de paro)
    approved: bool          # decisión del lector ante una acción sensible (interrupt)
