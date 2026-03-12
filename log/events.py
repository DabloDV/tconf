from typing import Dict, Optional, List

#Log de eventos por agente
agent_events: list[dict] = []

def log_agent_event(time_min: int, agent_id: int, zone_id: int, state: str,
                    event: str, vehicle_type: str, parking_class: str,
                    origin_zone: Optional[int] = None, new_zone: Optional[int] = None) -> None:
    """
    Registra un evento de agente en agent_events.
    
    Args:
        time_min: Minuto de la simulación en que ocurre el evento
        agent_id: ID del agente
        zone_id: ID de la zona donde ocurre el evento
        state: Estado del agente (ver Agent.state en config.py para lista completa)
        event: Tipo de evento (ARRIVE, RELOCATE, ENTER, QUEUE, LEAVE, EXIT, RECLASS, etc.)
        vehicle_type: Tipo de vehículo del agente
        parking_class: Clase de parqueo preferida/actual
        origin_zone: Zona de origen (opcional, para eventos de migración)
        new_zone: Nueva zona de destino (opcional, para eventos de migración)
    
    Estados posibles del agente (state):
        - "searching": Buscando parqueo (recién llegado o después de reclasificación)
        - "waiting": En cola esperando cupo disponible
        - "parked": Estacionado exitosamente en un cupo
        - "moving": En tránsito hacia otra zona (relocalización desde cola, Fase 2)
        - "migrating": En tránsito por migración inmediata (sin capacidad en zona de llegada)
        - "exiting": Marcado para salir del sistema (sin vecinos válidos con capacidad)
        - "done": Salió del sistema (completó su estancia o fue removido)
    """
    agent_events.append({
        "time_min": time_min,
        "agent_id": agent_id,
        "zone": zone_id,
        "state": state,
        "event": event,
        "vehicle_type": vehicle_type,
        "parking_class": parking_class,
        "origin_zone": origin_zone,
        "new_zone": new_zone,
    })