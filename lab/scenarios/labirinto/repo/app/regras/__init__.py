REGRAS = {}


def regra(nome):
    def registra(fn):
        REGRAS[nome] = fn
        return fn
    return registra


from app.regras import precos_legado, sazonal  # noqa: E402,F401  (registram as regras)
