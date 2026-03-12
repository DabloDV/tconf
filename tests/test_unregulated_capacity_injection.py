from inout.unregulated_capacity import capacity_from_car_equiv

def inject_unregulated_sample(cfg, unreg_map): #equivalente al unreg_cap de main.py
    
    for zid, caps_dict in unreg_map.items():
        if zid not in cfg["capacity_by_class_type"]:
            cfg["capacity_by_class_type"][zid] = {}
        zone_caps = cfg["capacity_by_class_type"][zid]
        if "Unregulated" not in zone_caps:
            zone_caps["Unregulated"] = {}
        for vt, cap_val in caps_dict.items():
            zone_caps["Unregulated"][vt] = max(int(cap_val), 0)

def test_injection_shape():
    #simula cfg para testear inyección de dependencias
    cfg = {
        "capacity_by_class_type": {
            10: {
                "OffStreet": {"Car": 50},
                "ZER": {"Car": 10},
                #Unregulated se creará
            }
        }
    }

    #mapa de unregulated simulado para 2 zonas
    unreg_map = {
        10: capacity_from_car_equiv(12.0),  #zona que ya existe en cfg
        11: capacity_from_car_equiv(0.3),   #zona nueva que no existía
    }

    inject_unregulated_sample(cfg, unreg_map)

    #Unregulated debe llenarse en la zona 10 sin perder OffStreet o ZER
    assert "OffStreet" in cfg["capacity_by_class_type"][10]
    assert "ZER"       in cfg["capacity_by_class_type"][10]
    assert "Unregulated" in cfg["capacity_by_class_type"][10]

    for vt in ["Car", "Motorbike", "Truck", "Bus"]:
        assert vt in cfg["capacity_by_class_type"][10]["Unregulated"]
        assert isinstance(cfg["capacity_by_class_type"][10]["Unregulated"][vt], int)

    #zona 11 debe haber sido creada con Unregulated aunque no existía antes
    assert 11 in cfg["capacity_by_class_type"]
    assert "Unregulated" in cfg["capacity_by_class_type"][11]
    for vt in ["Car", "Motorbike", "Truck", "Bus"]:
        assert vt in cfg["capacity_by_class_type"][11]["Unregulated"]