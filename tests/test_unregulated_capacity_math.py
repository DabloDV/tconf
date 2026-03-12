import math
import pytest

from inout.unregulated_capacity import capacity_from_car_equiv

def test_no_negative_caps():
    caps = capacity_from_car_equiv(-5.0)
    #ningún tipo puede ser negativo
    assert all(v >= 0 for v in caps.values())

@pytest.mark.parametrize("car_equiv,expected_motos", [ #Correr esta función varias veces con distintos argumentos
    (0.20, 0),  #menos de 0.25 carro => 0 motos
    (0.25, 1),  #exactamente 0.25 carro => 1 moto
    (1.00, 4),  #un carro => 4 motos
    (2.40, math.floor(2.40 * 4.0)), #caso general
])
def test_motorbike_policy(car_equiv, expected_motos):
    caps = capacity_from_car_equiv(car_equiv)
    assert caps["Motorbike"] == expected_motos

def test_bus_and_truck_scaling():
    #car_equiv grande para ver escalamiento razonable
    caps_low  = capacity_from_car_equiv(5.0)
    caps_high = capacity_from_car_equiv(10.0)

    #Confirma que la capacidad no sea inversamente proporcional a la cantidad de vehículos (monotonicidad)
    assert caps_high["Bus"]   >= caps_low["Bus"]
    assert caps_high["Truck"] >= caps_low["Truck"]

def test_exact_values_simple():
    caps = capacity_from_car_equiv(10.0)
    #Car = floor(10.0) = 10
    #Motorbike = floor(10.0 * 4.0) = 40
    #Bus = floor(10.0 / 3.0) = 3
    #Truck = floor(10.0 / 3.5) = 2
    assert caps["Car"] == 10
    assert caps["Motorbike"] == 40
    assert caps["Bus"] == 3
    assert caps["Truck"] == 2