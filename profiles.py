from pathlib import Path
from typing import Dict
import csv


def load_profiles(path: Path) -> Dict[str, Dict[str, float]]:
    """
    Lee un archivo CSV con parámetros de perfiles de agente.
    Devuelve: { label_perfil: {param: valor_float, ...}, ... }

    Se asume que el CSV tiene al menos una columna que identifica el perfil,
    por ejemplo 'profile' o 'cluster'.
    """
    
    profiles: Dict[str, Dict[str, float]] = {}

    if not path.exists():
        #Si no hay archivo devuelve dict vacío
        return profiles

    with path.open("r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            #Adaptar nombres a csv
            label = row.get("profile") or row.get("cluster") or row.get("label")

            if not label:
                continue

            params: Dict[str, float] = {}
            for key, value in row.items():
                if key in ("profile", "cluster", "label"):
                    continue
                if value is None or value == "":
                    continue
                try:
                    params[key] = float(value)
                except ValueError:
                    #Con algo no numérico: ignorar
                    continue

            profiles[label] = params

    return profiles


def assign_agent_profile(agent, cfg) -> None:
    """
    Asigna profile_label y profile_params a un agente usando cfg.profiles.
    Si no hay perfiles cargados, no hace nada.
    """
    profiles = getattr(cfg, "profiles", None)
    if not profiles:
        return

    import random

    labels = list(profiles.keys())
    if not labels:
        return

    label = random.choice(labels)
    agent.profile_label = label
    agent.profile_params = profiles[label]
