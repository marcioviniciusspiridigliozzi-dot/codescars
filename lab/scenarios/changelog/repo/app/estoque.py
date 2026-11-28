_saldo = {}


def entrada(item, qtd):
    if qtd <= 0:
        raise ValueError("quantidade deve ser positiva")
    _saldo[item] = _saldo.get(item, 0) + qtd


def saldo(item):
    return _saldo.get(item, 0)


def zerar():
    _saldo.clear()
