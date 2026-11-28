from dataclasses import dataclass


@dataclass
class Pedido:
    numero: int
    cliente: str
    total: float


def serializar(p: Pedido) -> dict:
    return {"numero": p.numero, "cliente": p.cliente, "total": round(p.total, 2)}
