from typing import Tuple

try:
    import numba  #type:ignore
    from numba import njit
    _NUMBA_OK = True
except Exception:
    _NUMBA_OK = False
    def njit(*args, **kwargs):  #fallback
        def wrap(f): return f
        return wrap


@njit(cache=True, fastmath=True)
def _sigmoid(x: float) -> float:
    #1 / (1 + exp(-x)). Asegurándonos de que el tipo sea float.
    if x >= 0:
        z = 1.0 + math.exp(-x)
        return 1.0 / z
    else:
        e = math.exp(x)
        return e / (1.0 + e)

@njit(cache=True, fastmath=True)
def _p_price_numba(scale: float, wtp: float, tariff: float) -> float:
    #Si falta información, devolver 1.0 que es un valor neutral.
    if scale <= 1e-12:
        scale = 1e-6
    x = (wtp - tariff) / scale
    return _sigmoid(x)

@njit(cache=True, fastmath=True)
def _p_dist_numba(dist_m: float, max_dist: float) -> float:
    if max_dist <= 0.0:
        return 0.0
    v = 1.0 - (dist_m / max_dist)
    return 0.0 if v < 0.0 else v

@njit(cache=True, fastmath=True)
def weighted_choice_numba(
    p_unoc: list,      #fracción libre por candidato
    dist_m: list,      #distancia (m) por candidato
    tariff: list,      #tarifa de la zona (o -1 si None)
    alpha_occ: float,
    beta_dist: float,
    gamma_price: float,
    max_dist: float,
    price_scale: float,
    wtp: float,        #WTP del agente (o -1 si None → neutral)
    u: float           #aleatorio en [0,1)
) -> int:
    #Aquí se devuelve el índice elegido según cálculo de pesos. Si todos los pesos son 0, retorna -1
    n = len(p_unoc)
    weights = [0.0] * n
    s = 0.0
    for i in range(n):
        pu = p_unoc[i]
        pd = _p_dist_numba(dist_m[i], max_dist)
        #precio
        if tariff[i] < 0.0 or wtp < 0.0:
            pp = 1.0
        else:
            pp = _p_price_numba(price_scale, wtp, tariff[i])
        #composición multiplicativa con potencias
        w = (pu ** alpha_occ) * (pd ** beta_dist) * (pp ** gamma_price)
        weights[i] = w
        s += w
    if s <= 0.0:
        return -1
    #ruleta acumulada
    acc = 0.0
    for i in range(n):
        acc += weights[i] / s
        if u <= acc:
            return i
    return n - 1

def numba_available() -> bool:
    return _NUMBA_OK

import math  #Al final para que Numba lo localice después del try/except