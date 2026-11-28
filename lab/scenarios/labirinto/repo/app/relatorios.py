from app.desconto import DESCONTO_PADRAO


def simulacao(total):
    """Simula o desconto padrão para o relatório comercial."""
    return {"total": total, "com_desconto": round(total * (1 - DESCONTO_PADRAO), 2)}
