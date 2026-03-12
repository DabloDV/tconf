#!/usr/bin/env python3
"""
Validadores automáticos para casos de prueba del simulador de estacionamiento.
Solo lectura: estos validadores leen resultados de simulación, no modifican código de producción.
"""

import pickle
import os
from pathlib import Path
from typing import Dict, List, Optional, Tuple, Any
from dataclasses import dataclass

@dataclass
class ValidationResult:
    """Resultado de una validación individual"""
    passed: bool
    message: str
    details: Optional[Dict[str, Any]] = None

@dataclass
class CaseValidationResult:
    """Resultado completo de validación para un caso"""
    case_name: str
    overall_passed: bool
    validations: List[ValidationResult]
    agent_events_summary: List[Dict]
    errors: List[str]

class TestValidator:
    """Validador de resultados de pruebas. Solo lectura."""
    
    def __init__(self, test_results_path: str = "test_results_temp.pkl"):
        """
        Inicializa el validador cargando resultados de simulación.
        
        Args:
            test_results_path: Ruta al archivo pickle con resultados de simulación
        """
        self.results_path = Path(test_results_path)
        self.results = self._load_results()
    
    def _load_results(self) -> Dict:
        """Carga resultados de simulación. Solo lectura."""
        if not self.results_path.exists():
            return {}
        
        try:
            with open(self.results_path, "rb") as f:
                return pickle.load(f)
        except Exception as e:
            print(f"⚠️ Error cargando resultados: {e}")
            return {}
    
    def get_agent_events(self) -> List[Dict]:
        """Obtiene lista de eventos de agentes"""
        return self.results.get("agent_events", [])
    
    def get_agents_final(self) -> Dict[int, Dict]:
        """Obtiene estados finales de agentes"""
        return self.results.get("agents_final", {})
    
    def get_scheduled_relocs(self) -> Dict[int, List[Tuple[int, int, int]]]:
        """Obtiene migraciones programadas"""
        return self.results.get("scheduled_relocs", {})
    
    def get_departures_at(self) -> Dict[int, List[Tuple[int, int]]]:
        """Obtiene salidas programadas"""
        return self.results.get("departures_at", {})
    
    def get_zones_final(self) -> Dict[int, Dict]:
        """Obtiene estados finales de zonas"""
        return self.results.get("zones_final", {})
    
    def get_agent_events_sorted(self) -> List[Dict]:
        """
        Obtiene lista de eventos de agentes ordenada para garantizar reproducibilidad.
        Orden: (time_min, agent_id, event)
        """
        agent_events = self.get_agent_events()
        return sorted(agent_events, key=lambda e: (
            e.get("time_min", 0),
            e.get("agent_id", 0),
            e.get("event", "")
        ))
    
    # ============================================================================
    # VALIDADORES POR CASO
    # ============================================================================
    
    def validate_case1_migracion_inmediata(self) -> CaseValidationResult:
        """
        Valida Caso 1: Migración Inmediata
        - Agente llega a zona sin capacidad (9999)
        - Debe migrar inmediatamente a zona vecina (9994)
        """
        case_name = "caso1_migracion_inmediata"
        validations = []
        errors = []
        
        # IMPORTANTE: Usar eventos ordenados para garantizar reproducibilidad
        agent_events = self.get_agent_events_sorted()
        scheduled_relocs = self.get_scheduled_relocs()
        agents_final = self.get_agents_final()
        
        # Buscar agente en zona 9999 (primer agente que llegue)
        agent_9999_events = [e for e in agent_events if e.get("zone") == 9999]
        
        if not agent_9999_events:
            errors.append("No se encontraron eventos para agente en zona 9999")
            return CaseValidationResult(
                case_name=case_name,
                overall_passed=False,
                validations=[],
                agent_events_summary=[],
                errors=errors
            )
        
        # Obtener ID del agente
        agent_id = agent_9999_events[0].get("agent_id")
        all_agent_events = [e for e in agent_events if e.get("agent_id") == agent_id]
        
        # Validación 1: Agente migró inmediatamente en el tick de llegada
        # Nota: No hay evento ARRIVE explícito, el primer evento del agente es su llegada
        if all_agent_events:
            first_event = min(all_agent_events, key=lambda e: e.get("time_min", float('inf')))
            arrive_tick = first_event.get("time_min")
            
            # Buscar evento MIGRATE_IMMEDIATE en el mismo tick
            migrate_immediate = next(
                (e for e in all_agent_events 
                 if e.get("event") == "MIGRATE_IMMEDIATE" and e.get("time_min") == arrive_tick),
                None
            )
            
            if migrate_immediate:
                validations.append(ValidationResult(
                    passed=True,
                    message=f"Agente migró inmediatamente en tick {arrive_tick}",
                    details={"tick": arrive_tick, "event": "MIGRATE_IMMEDIATE", "first_event": first_event}
                ))
            else:
                validations.append(ValidationResult(
                    passed=False,
                    message=f"Agente NO migró inmediatamente en tick de llegada {arrive_tick}",
                    details={"tick": arrive_tick, "first_event": first_event, "events_found": [e.get("event") for e in all_agent_events if e.get("time_min") == arrive_tick]}
                ))
        else:
            validations.append(ValidationResult(
                passed=False,
                message="No se encontraron eventos para el agente",
                details={}
            ))
        
        # Validación 2: Evento MIGRATE_IMMEDIATE registrado
        migrate_events = [e for e in all_agent_events if e.get("event") == "MIGRATE_IMMEDIATE"]
        if migrate_events:
            validations.append(ValidationResult(
                passed=True,
                message=f"Evento MIGRATE_IMMEDIATE registrado ({len(migrate_events)} vez/veces)",
                details={"events": migrate_events}
            ))
        else:
            validations.append(ValidationResult(
                passed=False,
                message="Evento MIGRATE_IMMEDIATE NO registrado",
                details={"events_found": [e.get("event") for e in all_agent_events]}
            ))
        
        # Validación 3: Verificar que la migración fue a zona 9994
        # Nota: scheduled_relocs puede estar vacío al final porque las migraciones ya se procesaron
        # Verificamos en los eventos MIGRATE_IMMEDIATE y RELOCATE ARRIVAL
        found_migration_to_9994 = False
        
        # Primero verificar en scheduled_relocs (por si aún hay migraciones pendientes)
        # IMPORTANTE: Ordenar por tick para garantizar reproducibilidad
        for tick in sorted(scheduled_relocs.keys()):
            relocs = scheduled_relocs[tick]
            for reloc_tuple in relocs:
                # scheduled_relocs guarda (aid, dest_zid, origin_zid)
                if len(reloc_tuple) == 3:
                    aid, dest_zid, origin_zid = reloc_tuple
                    if aid == agent_id and dest_zid == 9994:
                        found_migration_to_9994 = True
                        validations.append(ValidationResult(
                            passed=True,
                            message=f"Migración programada a zona 9994 en tick {tick}",
                            details={"tick": tick, "origin": origin_zid, "dest": dest_zid}
                        ))
                        break
        
        # Si no está en scheduled_relocs, verificar en eventos (migración ya procesada)
        if not found_migration_to_9994:
            # Verificar que MIGRATE_IMMEDIATE tiene new_zone == 9994
            migrate_to_9994 = any(
                e.get("event") == "MIGRATE_IMMEDIATE" and e.get("new_zone") == 9994
                for e in all_agent_events
            )
            # O verificar que llegó a zona 9994 (RELOCATE ARRIVAL)
            arrived_at_9994 = any(
                e.get("event") == "RELOCATE ARRIVAL" and e.get("zone") == 9994
                for e in all_agent_events
            )
            
            if migrate_to_9994 or arrived_at_9994:
                found_migration_to_9994 = True
                validations.append(ValidationResult(
                    passed=True,
                    message="Migración a zona 9994 confirmada en eventos (ya procesada)",
                    details={
                        "migrate_event": migrate_to_9994,
                        "arrival_event": arrived_at_9994,
                        "note": "scheduled_relocs está vacío porque la migración ya se procesó"
                    }
                ))
        
        if not found_migration_to_9994:
            validations.append(ValidationResult(
                passed=False,
                message="NO se encontró migración a zona 9994 (ni en scheduled_relocs ni en eventos)",
                details={"scheduled_relocs": scheduled_relocs, "agent_id": agent_id, "events": all_agent_events}
            ))
        
        # Validación 4: NO hay eventos QUEUE o ENTER antes de MIGRATE_IMMEDIATE
        if migrate_events:
            first_migrate_tick = min(e.get("time_min") for e in migrate_events)
            forbidden_events = [
                e for e in all_agent_events 
                if e.get("time_min") < first_migrate_tick 
                and e.get("event") in ["QUEUE", "ENTER"]
            ]
            
            if not forbidden_events:
                validations.append(ValidationResult(
                    passed=True,
                    message="NO hay eventos QUEUE o ENTER antes de MIGRATE_IMMEDIATE",
                    details={}
                ))
            else:
                validations.append(ValidationResult(
                    passed=False,
                    message=f"Se encontraron eventos prohibidos antes de migración: {[e.get('event') for e in forbidden_events]}",
                    details={"forbidden_events": forbidden_events}
                ))
        
        overall_passed = all(v.passed for v in validations)
        
        return CaseValidationResult(
            case_name=case_name,
            overall_passed=overall_passed,
            validations=validations,
            agent_events_summary=all_agent_events,
            errors=errors
        )
    
    def validate_case2_salida_sistema(self) -> CaseValidationResult:
        """
        Valida Caso 2: Salida del Sistema
        - Agente llega a zona sin capacidad y aislada (9998)
        - Debe salir del sistema
        """
        case_name = "caso2_salida_sistema"
        validations = []
        errors = []
        
        # IMPORTANTE: Usar eventos ordenados para garantizar reproducibilidad
        agent_events = self.get_agent_events_sorted()
        agents_final = self.get_agents_final()
        departures_at = self.get_departures_at()
        
        # Buscar agente en zona 9998
        agent_9998_events = [e for e in agent_events if e.get("zone") == 9998]
        
        if not agent_9998_events:
            errors.append("No se encontraron eventos para agente en zona 9998")
            return CaseValidationResult(
                case_name=case_name,
                overall_passed=False,
                validations=[],
                agent_events_summary=[],
                errors=errors
            )
        
        agent_id = agent_9998_events[0].get("agent_id")
        all_agent_events = [e for e in agent_events if e.get("agent_id") == agent_id]
        
        # Validación 1: Agente tiene state == "exiting"
        exit_events = [e for e in all_agent_events if e.get("state") == "exiting"]
        if exit_events:
            validations.append(ValidationResult(
                passed=True,
                message="Agente tiene state == 'exiting'",
                details={"events": exit_events}
            ))
        else:
            validations.append(ValidationResult(
                passed=False,
                message="Agente NO tiene state == 'exiting'",
                details={"states_found": [e.get("state") for e in all_agent_events]}
            ))
        
        # Validación 2: exit_reason == "no_valid_neighbors_with_capacity"
        agent_final = agents_final.get(agent_id, {})
        exit_reason = agent_final.get("exit_reason")
        if exit_reason == "no_valid_neighbors_with_capacity":
            validations.append(ValidationResult(
                passed=True,
                message=f"exit_reason correcto: {exit_reason}",
                details={}
            ))
        else:
            validations.append(ValidationResult(
                passed=False,
                message=f"exit_reason incorrecto: {exit_reason} (esperado: 'no_valid_neighbors_with_capacity')",
                details={"exit_reason": exit_reason}
            ))
        
        # Validación 3: Evento EXIT registrado
        exit_event = next((e for e in all_agent_events if e.get("event") == "EXIT"), None)
        if exit_event:
            validations.append(ValidationResult(
                passed=True,
                message="Evento EXIT registrado",
                details={"event": exit_event}
            ))
        else:
            validations.append(ValidationResult(
                passed=False,
                message="Evento EXIT NO registrado",
                details={"events_found": [e.get("event") for e in all_agent_events]}
            ))
        
        # Validación 4: Agente programado en departures_at
        found_departure = False
        for tick, departures in departures_at.items():
            for aid, zid in departures:
                if aid == agent_id:
                    found_departure = True
                    validations.append(ValidationResult(
                        passed=True,
                        message=f"Agente programado para salir en tick {tick}",
                        details={"tick": tick, "zone": zid}
                    ))
                    break
        
        if not found_departure:
            validations.append(ValidationResult(
                passed=False,
                message="Agente NO está programado en departures_at",
                details={"departures_at": departures_at}
            ))
        
        overall_passed = all(v.passed for v in validations)
        
        return CaseValidationResult(
            case_name=case_name,
            overall_passed=overall_passed,
            validations=validations,
            agent_events_summary=all_agent_events,
            errors=errors
        )
    
    def validate_case3_parqueo_directo(self) -> CaseValidationResult:
        """
        Valida Caso 3: Parqueo Directo
        - Agente llega a zona con capacidad (9997)
        - Debe parquear directamente sin entrar en cola
        """
        case_name = "caso3_parqueo_directo"
        validations = []
        errors = []
        
        # IMPORTANTE: Usar eventos ordenados para garantizar reproducibilidad
        agent_events = self.get_agent_events_sorted()
        zones_final = self.get_zones_final()
        
        # Buscar agente en zona 9997
        agent_9997_events = [e for e in agent_events if e.get("zone") == 9997]
        
        if not agent_9997_events:
            errors.append("No se encontraron eventos para agente en zona 9997")
            return CaseValidationResult(
                case_name=case_name,
                overall_passed=False,
                validations=[],
                agent_events_summary=[],
                errors=errors
            )
        
        agent_id = agent_9997_events[0].get("agent_id")
        all_agent_events = [e for e in agent_events if e.get("agent_id") == agent_id]
        
        # Validación 1: Agente tiene state == "parked" inmediatamente
        enter_event = next((e for e in all_agent_events if e.get("event") == "ENTER"), None)
        if enter_event:
            enter_tick = enter_event.get("time_min")
            arrive_tick = next((e.get("time_min") for e in all_agent_events if e.get("event") == "ARRIVE"), None)
            
            if arrive_tick and enter_tick == arrive_tick:
                validations.append(ValidationResult(
                    passed=True,
                    message=f"Agente parqueó inmediatamente en tick {enter_tick}",
                    details={"tick": enter_tick}
                ))
            else:
                validations.append(ValidationResult(
                    passed=False,
                    message=f"Agente NO parqueó inmediatamente (llegó: {arrive_tick}, parqueó: {enter_tick})",
                    details={"arrive_tick": arrive_tick, "enter_tick": enter_tick}
                ))
        else:
            validations.append(ValidationResult(
                passed=False,
                message="Evento ENTER NO registrado",
                details={"events_found": [e.get("event") for e in all_agent_events]}
            ))
        
        # Validación 2: Evento ENTER registrado
        if enter_event:
            validations.append(ValidationResult(
                passed=True,
                message="Evento ENTER registrado",
                details={"event": enter_event}
            ))
        else:
            validations.append(ValidationResult(
                passed=False,
                message="Evento ENTER NO registrado",
                details={}
            ))
        
        # Validación 3: NO hay eventos QUEUE
        queue_events = [e for e in all_agent_events if e.get("event") == "QUEUE"]
        if not queue_events:
            validations.append(ValidationResult(
                passed=True,
                message="NO hay eventos QUEUE (agente no entró en cola)",
                details={}
            ))
        else:
            validations.append(ValidationResult(
                passed=False,
                message=f"Se encontraron eventos QUEUE: {len(queue_events)}",
                details={"queue_events": queue_events}
            ))
        
        # Validación 4: Agente NO está en cola de la zona
        zone_9997 = zones_final.get(9997, {})
        queue = zone_9997.get("queue", [])
        if agent_id not in queue:
            validations.append(ValidationResult(
                passed=True,
                message="Agente NO está en cola de la zona",
                details={}
            ))
        else:
            validations.append(ValidationResult(
                passed=False,
                message="Agente está en cola de la zona (no debería estar)",
                details={"queue": queue}
            ))
        
        overall_passed = all(v.passed for v in validations)
        
        return CaseValidationResult(
            case_name=case_name,
            overall_passed=overall_passed,
            validations=validations,
            agent_events_summary=all_agent_events,
            errors=errors
        )
    
    def validate_case4_entrada_cola(self) -> CaseValidationResult:
        """
        Valida Caso 4: Entrada en Cola
        - Zona 9996: capacidad limitada (2 cupos)
        - Demanda: 5 agentes Auto en zona 9996, franja 0800
        - Primeros 2 agentes: deben parquear (state == "parked")
        - Agentes 3-5: deben entrar en cola (state == "waiting")
        """
        case_name = "caso4_entrada_cola"
        validations = []
        errors = []
        
        # IMPORTANTE: Usar eventos ordenados para garantizar reproducibilidad
        agent_events = self.get_agent_events_sorted()
        zones_final = self.get_zones_final()
        
        # Buscar todos los agentes en zona 9996
        agent_9996_events = [e for e in agent_events if e.get("zone") == 9996]
        
        if not agent_9996_events:
            errors.append("No se encontraron eventos para agentes en zona 9996")
            return CaseValidationResult(
                case_name=case_name,
                overall_passed=False,
                validations=[],
                agent_events_summary=[],
                errors=errors
            )
        
        # Obtener IDs únicos de agentes
        agent_ids = list(set(e.get("agent_id") for e in agent_9996_events))
        agent_ids.sort()
        
        if len(agent_ids) < 5:
            errors.append(f"Se esperaban 5 agentes, se encontraron {len(agent_ids)}")
        
        # Validación 1: Primeros 2 agentes deben parquear (state == "parked")
        parked_agents = []
        waiting_agents = []
        
        for agent_id in agent_ids[:5]:  # Solo verificar primeros 5
            agent_events_list = [e for e in agent_events if e.get("agent_id") == agent_id]
            final_state = None
            if agent_events_list:
                # Obtener último estado
                final_event = max(agent_events_list, key=lambda e: e.get("time_min", 0))
                final_state = final_event.get("state")
            
            if final_state == "parked":
                parked_agents.append(agent_id)
            elif final_state == "waiting":
                waiting_agents.append(agent_id)
        
        if len(parked_agents) >= 2:
            validations.append(ValidationResult(
                passed=True,
                message=f"Al menos 2 agentes parquearon: {len(parked_agents)} agentes",
                details={"parked_agents": parked_agents}
            ))
        else:
            validations.append(ValidationResult(
                passed=False,
                message=f"Solo {len(parked_agents)} agente(s) parquearon (esperado: al menos 2)",
                details={"parked_agents": parked_agents, "total_agents": len(agent_ids)}
            ))
        
        # Validación 2: Agentes 3-5 deben estar en cola (state == "waiting")
        if len(waiting_agents) >= 3:
            validations.append(ValidationResult(
                passed=True,
                message=f"Al menos 3 agentes están en cola: {len(waiting_agents)} agentes",
                details={"waiting_agents": waiting_agents}
            ))
        else:
            validations.append(ValidationResult(
                passed=False,
                message=f"Solo {len(waiting_agents)} agente(s) están en cola (esperado: al menos 3)",
                details={"waiting_agents": waiting_agents, "total_agents": len(agent_ids)}
            ))
        
        # Validación 3: Agentes en cola tienen eventos QUEUE
        queue_events_count = len([e for e in agent_events if e.get("event") == "QUEUE" and e.get("zone") == 9996])
        if queue_events_count >= 3:
            validations.append(ValidationResult(
                passed=True,
                message=f"Se registraron {queue_events_count} eventos QUEUE",
                details={"queue_events_count": queue_events_count}
            ))
        else:
            validations.append(ValidationResult(
                passed=False,
                message=f"Solo se registraron {queue_events_count} eventos QUEUE (esperado: al menos 3)",
                details={"queue_events_count": queue_events_count}
            ))
        
        # Validación 4: Agentes en cola están en la cola de la zona
        zone_9996 = zones_final.get(9996, {})
        queue = zone_9996.get("queue", [])
        waiting_in_queue = [aid for aid in waiting_agents if aid in queue]
        
        if len(waiting_in_queue) >= 3:
            validations.append(ValidationResult(
                passed=True,
                message=f"Al menos 3 agentes están en la cola de la zona: {len(waiting_in_queue)}",
                details={"queue": queue, "waiting_in_queue": waiting_in_queue}
            ))
        else:
            validations.append(ValidationResult(
                passed=False,
                message=f"Solo {len(waiting_in_queue)} agente(s) están en la cola de la zona (esperado: al menos 3)",
                details={"queue": queue, "waiting_agents": waiting_agents}
            ))
        
        overall_passed = all(v.passed for v in validations)
        
        return CaseValidationResult(
            case_name=case_name,
            overall_passed=overall_passed,
            validations=validations,
            agent_events_summary=agent_9996_events,
            errors=errors
        )
    
    def validate_case5_migracion_desde_cola(self) -> CaseValidationResult:
        """
        Valida Caso 5: Migración desde Cola
        - Zona 9995: sin cupos, tarifas altas
        - Zona 9994: vecina con cupos, tarifas bajas
        - Demanda: 1 agente Auto en zona 9995, franja 0800
        - Agente debe entrar en cola inicialmente, luego migrar a zona 9994
        """
        case_name = "caso5_migracion_desde_cola"
        validations = []
        errors = []
        
        # IMPORTANTE: Usar eventos ordenados para garantizar reproducibilidad
        agent_events = self.get_agent_events_sorted()
        scheduled_relocs = self.get_scheduled_relocs()
        
        # Buscar agente en zona 9995
        agent_9995_events = [e for e in agent_events if e.get("zone") == 9995]
        
        if not agent_9995_events:
            errors.append("No se encontraron eventos para agente en zona 9995")
            return CaseValidationResult(
                case_name=case_name,
                overall_passed=False,
                validations=[],
                agent_events_summary=[],
                errors=errors
            )
        
        agent_id = agent_9995_events[0].get("agent_id")
        all_agent_events = [e for e in agent_events if e.get("agent_id") == agent_id]
        
        # Validación 1: Agente entra en cola inicialmente
        queue_events = [e for e in all_agent_events if e.get("event") == "QUEUE"]
        if queue_events:
            validations.append(ValidationResult(
                passed=True,
                message="Agente entró en cola inicialmente",
                details={"queue_events": queue_events}
            ))
        else:
            validations.append(ValidationResult(
                passed=False,
                message="Agente NO entró en cola inicialmente",
                details={"events_found": [e.get("event") for e in all_agent_events]}
            ))
        
        # Validación 2: Agente migra después de estar en cola
        migrate_events = [e for e in all_agent_events if e.get("event") in ["MIGRATE_IMMEDIATE", "RELOCATE", "RELOCATE ARRIVAL"]]
        if migrate_events:
            # Verificar que la migración ocurre después de entrar en cola
            if queue_events:
                first_queue_tick = min(e.get("time_min") for e in queue_events)
                first_migrate_tick = min(e.get("time_min") for e in migrate_events)
                
                if first_migrate_tick >= first_queue_tick:
                    validations.append(ValidationResult(
                        passed=True,
                        message=f"Agente migró después de entrar en cola (cola: {first_queue_tick}, migración: {first_migrate_tick})",
                        details={"queue_tick": first_queue_tick, "migrate_tick": first_migrate_tick}
                    ))
                else:
                    validations.append(ValidationResult(
                        passed=False,
                        message=f"Agente migró antes de entrar en cola (cola: {first_queue_tick}, migración: {first_migrate_tick})",
                        details={"queue_tick": first_queue_tick, "migrate_tick": first_migrate_tick}
                    ))
            else:
                validations.append(ValidationResult(
                    passed=True,
                    message="Agente migró (pero no se encontró evento QUEUE)",
                    details={"migrate_events": migrate_events}
                ))
        else:
            validations.append(ValidationResult(
                passed=False,
                message="Agente NO migró",
                details={"events_found": [e.get("event") for e in all_agent_events]}
            ))
        
        # Validación 3: Migración es a zona 9994
        migrated_to_9994 = False
        for event in migrate_events:
            if event.get("new_zone") == 9994 or event.get("zone") == 9994:
                migrated_to_9994 = True
                break
        
        # También verificar en scheduled_relocs
        # IMPORTANTE: Ordenar por tick para garantizar reproducibilidad
        for tick in sorted(scheduled_relocs.keys()):
            relocs = scheduled_relocs[tick]
            for reloc_tuple in relocs:
                if len(reloc_tuple) == 3:
                    aid, dest_zid, origin_zid = reloc_tuple
                    if aid == agent_id and dest_zid == 9994:
                        migrated_to_9994 = True
                        break
        
        if migrated_to_9994:
            validations.append(ValidationResult(
                passed=True,
                message="Agente migró a zona 9994",
                details={}
            ))
        else:
            validations.append(ValidationResult(
                passed=False,
                message="Agente NO migró a zona 9994",
                details={"migrate_events": migrate_events, "scheduled_relocs": scheduled_relocs}
            ))
        
        # Validación 4: Agente tiene state == "migrating" o llegó a zona 9994
        arrival_9994 = any(e.get("zone") == 9994 and e.get("event") == "RELOCATE ARRIVAL" for e in all_agent_events)
        migrating_state = any(e.get("state") == "migrating" for e in all_agent_events)
        
        if arrival_9994 or migrating_state:
            validations.append(ValidationResult(
                passed=True,
                message="Agente tiene estado migrating o llegó a zona 9994",
                details={"arrival_9994": arrival_9994, "migrating_state": migrating_state}
            ))
        else:
            validations.append(ValidationResult(
                passed=False,
                message="Agente NO tiene estado migrating ni llegó a zona 9994",
                details={"events": all_agent_events}
            ))
        
        overall_passed = all(v.passed for v in validations)
        
        return CaseValidationResult(
            case_name=case_name,
            overall_passed=overall_passed,
            validations=validations,
            agent_events_summary=all_agent_events,
            errors=errors
        )
    
    def validate_case6_cambio_ilegal(self) -> CaseValidationResult:
        """
        Valida Caso 6: Cambio a Ilegal
        - Zona 9993: sin cupos legales, con capacidad ilegal
        - Control bajo y multa baja
        - Agente entra en cola, re-evalúa y elige ilegal
        """
        case_name = "caso6_cambio_ilegal"
        validations = []
        errors = []
        
        # IMPORTANTE: Usar eventos ordenados para garantizar reproducibilidad
        agent_events = self.get_agent_events_sorted()
        agents_final = self.get_agents_final()
        
        # Buscar agente en zona 9993
        agent_9993_events = [e for e in agent_events if e.get("zone") == 9993]
        
        if not agent_9993_events:
            errors.append("No se encontraron eventos para agente en zona 9993")
            return CaseValidationResult(
                case_name=case_name,
                overall_passed=False,
                validations=[],
                agent_events_summary=[],
                errors=errors
            )
        
        agent_id = agent_9993_events[0].get("agent_id")
        all_agent_events = [e for e in agent_events if e.get("agent_id") == agent_id]
        
        # Validación 1: Agente entra en cola
        queue_events = [e for e in all_agent_events if e.get("event") == "QUEUE"]
        if queue_events:
            validations.append(ValidationResult(
                passed=True,
                message="Agente entró en cola",
                details={"queue_events": queue_events}
            ))
        else:
            validations.append(ValidationResult(
                passed=False,
                message="Agente NO entró en cola",
                details={"events_found": [e.get("event") for e in all_agent_events]}
            ))
        
        # Validación 2: Agente tiene evento RECLASS
        reclass_events = [e for e in all_agent_events if e.get("event") == "RECLASS"]
        if reclass_events:
            validations.append(ValidationResult(
                passed=True,
                message=f"Evento RECLASS registrado ({len(reclass_events)} vez/veces)",
                details={"reclass_events": reclass_events}
            ))
        else:
            validations.append(ValidationResult(
                passed=False,
                message="Evento RECLASS NO registrado",
                details={"events_found": [e.get("event") for e in all_agent_events]}
            ))
        
        # Validación 3: Agente tiene parking_class == "Unregulated"
        agent_final = agents_final.get(agent_id, {})
        parking_class = agent_final.get("parking_class")
        
        # También verificar en eventos
        unregulated_events = [e for e in all_agent_events if e.get("parking_class") == "Unregulated"]
        
        if parking_class == "Unregulated" or unregulated_events:
            validations.append(ValidationResult(
                passed=True,
                message=f"Agente tiene parking_class == 'Unregulated'",
                details={"parking_class": parking_class, "unregulated_events": len(unregulated_events)}
            ))
        else:
            validations.append(ValidationResult(
                passed=False,
                message=f"Agente NO tiene parking_class == 'Unregulated' (actual: {parking_class})",
                details={"parking_class": parking_class, "agent_final": agent_final}
            ))
        
        # Validación 4: Agente parqueó (ENTER con Unregulated)
        enter_unregulated = [e for e in all_agent_events if e.get("event") == "ENTER" and e.get("parking_class") == "Unregulated"]
        if enter_unregulated:
            validations.append(ValidationResult(
                passed=True,
                message="Agente parqueó en Unregulated",
                details={"enter_events": enter_unregulated}
            ))
        else:
            validations.append(ValidationResult(
                passed=False,
                message="Agente NO parqueó en Unregulated",
                details={"enter_events": [e for e in all_agent_events if e.get("event") == "ENTER"]}
            ))
        
        overall_passed = all(v.passed for v in validations)
        
        return CaseValidationResult(
            case_name=case_name,
            overall_passed=overall_passed,
            validations=validations,
            agent_events_summary=all_agent_events,
            errors=errors
        )
    
    def validate_case7_cambio_tipologia(self) -> CaseValidationResult:
        """
        Valida Caso 7: Cambio de Tipología
        - Zona 9992: con cupos en ambas tipologías, diferentes tarifas
        - Agente entra en cola, re-evalúa y cambia de ZER a OffStreet
        """
        case_name = "caso7_cambio_tipologia"
        validations = []
        errors = []
        
        # IMPORTANTE: Usar eventos ordenados para garantizar reproducibilidad
        agent_events = self.get_agent_events_sorted()
        agents_final = self.get_agents_final()
        
        # Buscar agente en zona 9992
        agent_9992_events = [e for e in agent_events if e.get("zone") == 9992]
        
        if not agent_9992_events:
            errors.append("No se encontraron eventos para agente en zona 9992")
            return CaseValidationResult(
                case_name=case_name,
                overall_passed=False,
                validations=[],
                agent_events_summary=[],
                errors=errors
            )
        
        agent_id = agent_9992_events[0].get("agent_id")
        all_agent_events = [e for e in agent_events if e.get("agent_id") == agent_id]
        
        # Validación 1: Agente entra en cola
        queue_events = [e for e in all_agent_events if e.get("event") == "QUEUE"]
        if queue_events:
            validations.append(ValidationResult(
                passed=True,
                message="Agente entró en cola",
                details={"queue_events": queue_events}
            ))
        else:
            validations.append(ValidationResult(
                passed=False,
                message="Agente NO entró en cola",
                details={"events_found": [e.get("event") for e in all_agent_events]}
            ))
        
        # Validación 2: Agente tiene evento RECLASS
        reclass_events = [e for e in all_agent_events if e.get("event") == "RECLASS"]
        if reclass_events:
            validations.append(ValidationResult(
                passed=True,
                message=f"Evento RECLASS registrado ({len(reclass_events)} vez/veces)",
                details={"reclass_events": reclass_events}
            ))
        else:
            validations.append(ValidationResult(
                passed=False,
                message="Evento RECLASS NO registrado",
                details={"events_found": [e.get("event") for e in all_agent_events]}
            ))
        
        # Validación 3: Agente cambió de tipología (ZER a OffStreet o viceversa)
        parking_classes = [e.get("parking_class") for e in all_agent_events if e.get("parking_class") in ["ZER", "OffStreet"]]
        unique_classes = list(set(parking_classes))
        
        if len(unique_classes) >= 2:
            validations.append(ValidationResult(
                passed=True,
                message=f"Agente cambió de tipología: {unique_classes}",
                details={"parking_classes": unique_classes}
            ))
        else:
            validations.append(ValidationResult(
                passed=False,
                message=f"Agente NO cambió de tipología (clases encontradas: {unique_classes})",
                details={"parking_classes": unique_classes}
            ))
        
        # Validación 4: Agente tiene parking_class == "OffStreet" al final (o en algún momento)
        agent_final = agents_final.get(agent_id, {})
        parking_class_final = agent_final.get("parking_class")
        offstreet_events = [e for e in all_agent_events if e.get("parking_class") == "OffStreet"]
        
        if parking_class_final == "OffStreet" or offstreet_events:
            validations.append(ValidationResult(
                passed=True,
                message="Agente tiene parking_class == 'OffStreet'",
                details={"parking_class_final": parking_class_final, "offstreet_events": len(offstreet_events)}
            ))
        else:
            validations.append(ValidationResult(
                passed=False,
                message=f"Agente NO tiene parking_class == 'OffStreet' (actual: {parking_class_final})",
                details={"parking_class_final": parking_class_final}
            ))
        
        overall_passed = all(v.passed for v in validations)
        
        return CaseValidationResult(
            case_name=case_name,
            overall_passed=overall_passed,
            validations=validations,
            agent_events_summary=all_agent_events,
            errors=errors
        )
    
    def validate_case8_zona_saturada(self) -> CaseValidationResult:
        """
        Valida Caso 8: Zona Saturada
        - Zona 9991: capacidad muy pequeña (1 cupo)
        - Demanda: 1 agente en 0800 (satura), 1 agente en 0805 (entra en cola)
        - Primer agente: state == "parked"
        - Segundo agente: state == "waiting"
        - Ocupación zona = 100%
        """
        case_name = "caso8_zona_saturada"
        validations = []
        errors = []
        
        # IMPORTANTE: Usar eventos ordenados para garantizar reproducibilidad
        agent_events = self.get_agent_events_sorted()
        zones_final = self.get_zones_final()
        
        # Buscar agentes en zona 9991
        agent_9991_events = [e for e in agent_events if e.get("zone") == 9991]
        
        if not agent_9991_events:
            errors.append("No se encontraron eventos para agentes en zona 9991")
            return CaseValidationResult(
                case_name=case_name,
                overall_passed=False,
                validations=[],
                agent_events_summary=[],
                errors=errors
            )
        
        agent_ids = list(set(e.get("agent_id") for e in agent_9991_events))
        agent_ids.sort()
        
        if len(agent_ids) < 2:
            errors.append(f"Se esperaban 2 agentes, se encontraron {len(agent_ids)}")
        
        # Validación 1: Primer agente parquea (state == "parked")
        first_agent_id = agent_ids[0] if agent_ids else None
        if first_agent_id:
            first_agent_events = [e for e in agent_events if e.get("agent_id") == first_agent_id]
            first_agent_final_state = None
            if first_agent_events:
                final_event = max(first_agent_events, key=lambda e: e.get("time_min", 0))
                first_agent_final_state = final_event.get("state")
            
            if first_agent_final_state == "parked":
                validations.append(ValidationResult(
                    passed=True,
                    message="Primer agente parqueó (state == 'parked')",
                    details={"agent_id": first_agent_id, "state": first_agent_final_state}
                ))
            else:
                validations.append(ValidationResult(
                    passed=False,
                    message=f"Primer agente NO parqueó (state: {first_agent_final_state})",
                    details={"agent_id": first_agent_id, "state": first_agent_final_state}
                ))
        else:
            validations.append(ValidationResult(
                passed=False,
                message="No se encontró primer agente",
                details={}
            ))
        
        # Validación 2: Segundo agente está en cola (state == "waiting")
        second_agent_id = agent_ids[1] if len(agent_ids) > 1 else None
        if second_agent_id:
            second_agent_events = [e for e in agent_events if e.get("agent_id") == second_agent_id]
            second_agent_final_state = None
            if second_agent_events:
                final_event = max(second_agent_events, key=lambda e: e.get("time_min", 0))
                second_agent_final_state = final_event.get("state")
            
            if second_agent_final_state == "waiting":
                validations.append(ValidationResult(
                    passed=True,
                    message="Segundo agente está en cola (state == 'waiting')",
                    details={"agent_id": second_agent_id, "state": second_agent_final_state}
                ))
            else:
                validations.append(ValidationResult(
                    passed=False,
                    message=f"Segundo agente NO está en cola (state: {second_agent_final_state})",
                    details={"agent_id": second_agent_id, "state": second_agent_final_state}
                ))
        else:
            validations.append(ValidationResult(
                passed=False,
                message="No se encontró segundo agente",
                details={}
            ))
        
        # Validación 3: Ocupación zona = 100% (1 cupo ocupado de 1)
        zone_9991 = zones_final.get(9991, {})
        occupied = zone_9991.get("occupied", 0)
        capacity = zone_9991.get("capacity", 0)
        
        if capacity > 0 and occupied >= capacity:
            validations.append(ValidationResult(
                passed=True,
                message=f"Zona saturada: {occupied}/{capacity} cupos ocupados (100%)",
                details={"occupied": occupied, "capacity": capacity}
            ))
        else:
            validations.append(ValidationResult(
                passed=False,
                message=f"Zona NO está saturada: {occupied}/{capacity} cupos ocupados",
                details={"occupied": occupied, "capacity": capacity}
            ))
        
        # Validación 4: Segundo agente tiene evento QUEUE
        if second_agent_id:
            queue_events_second = [e for e in agent_events if e.get("agent_id") == second_agent_id and e.get("event") == "QUEUE"]
            if queue_events_second:
                validations.append(ValidationResult(
                    passed=True,
                    message="Segundo agente tiene evento QUEUE",
                    details={"queue_events": queue_events_second}
                ))
            else:
                validations.append(ValidationResult(
                    passed=False,
                    message="Segundo agente NO tiene evento QUEUE",
                    details={"events": [e.get("event") for e in second_agent_events]}
                ))
        
        overall_passed = all(v.passed for v in validations)
        
        return CaseValidationResult(
            case_name=case_name,
            overall_passed=overall_passed,
            validations=validations,
            agent_events_summary=agent_9991_events,
            errors=errors
        )
    
    def validate_case9_solo_ilegal(self) -> CaseValidationResult:
        """
        Valida Caso 9: Solo Ilegal
        - Zona 9990: sin cupos legales, con capacidad ilegal
        - Agente no puede parquear legalmente, puede elegir ilegal
        """
        case_name = "caso9_solo_ilegal"
        validations = []
        errors = []
        
        # IMPORTANTE: Usar eventos ordenados para garantizar reproducibilidad
        agent_events = self.get_agent_events_sorted()
        agents_final = self.get_agents_final()
        
        # Buscar agente en zona 9990
        agent_9990_events = [e for e in agent_events if e.get("zone") == 9990]
        
        if not agent_9990_events:
            errors.append("No se encontraron eventos para agente en zona 9990")
            return CaseValidationResult(
                case_name=case_name,
                overall_passed=False,
                validations=[],
                agent_events_summary=[],
                errors=errors
            )
        
        agent_id = agent_9990_events[0].get("agent_id")
        all_agent_events = [e for e in agent_events if e.get("agent_id") == agent_id]
        
        # Validación 1: Agente NO puede parquear legalmente (no hay eventos ENTER con ZER o OffStreet)
        legal_enter = [e for e in all_agent_events if e.get("event") == "ENTER" and e.get("parking_class") in ["ZER", "OffStreet"]]
        if not legal_enter:
            validations.append(ValidationResult(
                passed=True,
                message="Agente NO parqueó legalmente (no hay ENTER con ZER o OffStreet)",
                details={}
            ))
        else:
            validations.append(ValidationResult(
                passed=False,
                message=f"Agente parqueó legalmente ({len(legal_enter)} eventos ENTER legales)",
                details={"legal_enter": legal_enter}
            ))
        
        # Validación 2: Agente puede elegir ilegal (tiene capacidad Unregulated)
        unregulated_enter = [e for e in all_agent_events if e.get("event") == "ENTER" and e.get("parking_class") == "Unregulated"]
        if unregulated_enter:
            validations.append(ValidationResult(
                passed=True,
                message="Agente eligió parquear ilegalmente (Unregulated)",
                details={"unregulated_enter": unregulated_enter}
            ))
        else:
            # Verificar si el agente salió del sistema en lugar de parquear ilegal
            exit_events = [e for e in all_agent_events if e.get("event") == "EXIT"]
            if exit_events:
                validations.append(ValidationResult(
                    passed=False,
                    message="Agente salió del sistema en lugar de parquear ilegalmente",
                    details={"exit_events": exit_events}
                ))
            else:
                validations.append(ValidationResult(
                    passed=False,
                    message="Agente NO parqueó ilegalmente ni salió del sistema",
                    details={"events": all_agent_events}
                ))
        
        # Validación 3: Si parqueó ilegal, tiene parking_class == "Unregulated"
        agent_final = agents_final.get(agent_id, {})
        parking_class = agent_final.get("parking_class")
        
        if unregulated_enter:
            if parking_class == "Unregulated":
                validations.append(ValidationResult(
                    passed=True,
                    message="Agente tiene parking_class == 'Unregulated'",
                    details={"parking_class": parking_class}
                ))
            else:
                validations.append(ValidationResult(
                    passed=False,
                    message=f"Agente NO tiene parking_class == 'Unregulated' (actual: {parking_class})",
                    details={"parking_class": parking_class}
                ))
        else:
            # Si no parqueó ilegal, esta validación no aplica
            validations.append(ValidationResult(
                passed=True,
                message="Validación no aplica (agente no parqueó ilegalmente)",
                details={"parking_class": parking_class}
            ))
        
        # Validación 4: Agente tiene evento RECLASS o ENTER con Unregulated
        reclass_events = [e for e in all_agent_events if e.get("event") == "RECLASS"]
        if reclass_events or unregulated_enter:
            validations.append(ValidationResult(
                passed=True,
                message="Agente tiene evento RECLASS o ENTER con Unregulated",
                details={"reclass_events": len(reclass_events), "unregulated_enter": len(unregulated_enter)}
            ))
        else:
            validations.append(ValidationResult(
                passed=False,
                message="Agente NO tiene evento RECLASS ni ENTER con Unregulated",
                details={"events_found": [e.get("event") for e in all_agent_events]}
            ))
        
        overall_passed = all(v.passed for v in validations)
        
        return CaseValidationResult(
            case_name=case_name,
            overall_passed=overall_passed,
            validations=validations,
            agent_events_summary=all_agent_events,
            errors=errors
        )
    
    def validate_case10_solo_una_tipologia(self) -> CaseValidationResult:
        """
        Valida Caso 10: Solo Una Tipología
        - Zona 9989: solo con ZER (sin OffStreet)
        - Agente solo puede elegir ZER
        """
        case_name = "caso10_solo_una_tipologia"
        validations = []
        errors = []
        
        # IMPORTANTE: Usar eventos ordenados para garantizar reproducibilidad
        agent_events = self.get_agent_events_sorted()
        agents_final = self.get_agents_final()
        
        # Buscar agente en zona 9989
        agent_9989_events = [e for e in agent_events if e.get("zone") == 9989]
        
        if not agent_9989_events:
            errors.append("No se encontraron eventos para agente en zona 9989")
            return CaseValidationResult(
                case_name=case_name,
                overall_passed=False,
                validations=[],
                agent_events_summary=[],
                errors=errors
            )
        
        agent_id = agent_9989_events[0].get("agent_id")
        all_agent_events = [e for e in agent_events if e.get("agent_id") == agent_id]
        
        # Validación 1: Agente tiene parking_class == "ZER"
        agent_final = agents_final.get(agent_id, {})
        parking_class = agent_final.get("parking_class")
        
        # También verificar en eventos
        zer_events = [e for e in all_agent_events if e.get("parking_class") == "ZER"]
        
        if parking_class == "ZER" or zer_events:
            validations.append(ValidationResult(
                passed=True,
                message="Agente tiene parking_class == 'ZER'",
                details={"parking_class": parking_class, "zer_events": len(zer_events)}
            ))
        else:
            validations.append(ValidationResult(
                passed=False,
                message=f"Agente NO tiene parking_class == 'ZER' (actual: {parking_class})",
                details={"parking_class": parking_class, "agent_final": agent_final}
            ))
        
        # Validación 2: Agente NO tiene parking_class == "OffStreet"
        offstreet_events = [e for e in all_agent_events if e.get("parking_class") == "OffStreet"]
        if not offstreet_events and parking_class != "OffStreet":
            validations.append(ValidationResult(
                passed=True,
                message="Agente NO tiene parking_class == 'OffStreet'",
                details={}
            ))
        else:
            validations.append(ValidationResult(
                passed=False,
                message="Agente tiene parking_class == 'OffStreet' (no debería tenerlo)",
                details={"parking_class": parking_class, "offstreet_events": offstreet_events}
            ))
        
        # Validación 3: Agente parqueó (ENTER con ZER)
        enter_zer = [e for e in all_agent_events if e.get("event") == "ENTER" and e.get("parking_class") == "ZER"]
        if enter_zer:
            validations.append(ValidationResult(
                passed=True,
                message="Agente parqueó en ZER",
                details={"enter_events": enter_zer}
            ))
        else:
            validations.append(ValidationResult(
                passed=False,
                message="Agente NO parqueó en ZER",
                details={"enter_events": [e for e in all_agent_events if e.get("event") == "ENTER"]}
            ))
        
        # Validación 4: NO hay eventos QUEUE (debe parquear directamente si hay capacidad)
        queue_events = [e for e in all_agent_events if e.get("event") == "QUEUE"]
        if not queue_events:
            validations.append(ValidationResult(
                passed=True,
                message="NO hay eventos QUEUE (agente parqueó directamente)",
                details={}
            ))
        else:
            validations.append(ValidationResult(
                passed=False,
                message=f"Se encontraron eventos QUEUE: {len(queue_events)}",
                details={"queue_events": queue_events}
            ))
        
        overall_passed = all(v.passed for v in validations)
        
        return CaseValidationResult(
            case_name=case_name,
            overall_passed=overall_passed,
            validations=validations,
            agent_events_summary=all_agent_events,
            errors=errors
        )
    
    def validate_case(self, case_name: str) -> CaseValidationResult:
        """
        Valida un caso específico según su nombre.
        
        Args:
            case_name: Nombre del caso (ej: "caso1_migracion_inmediata")
        
        Returns:
            CaseValidationResult con resultados de validación
        """
        case_map = {
            "caso1_migracion_inmediata": self.validate_case1_migracion_inmediata,
            "caso2_salida_sistema": self.validate_case2_salida_sistema,
            "caso3_parqueo_directo": self.validate_case3_parqueo_directo,
            "caso4_entrada_cola": self.validate_case4_entrada_cola,
            "caso5_migracion_desde_cola": self.validate_case5_migracion_desde_cola,
            "caso6_cambio_ilegal": self.validate_case6_cambio_ilegal,
            "caso7_cambio_tipologia": self.validate_case7_cambio_tipologia,
            "caso8_zona_saturada": self.validate_case8_zona_saturada,
            "caso9_solo_ilegal": self.validate_case9_solo_ilegal,
            "caso10_solo_una_tipologia": self.validate_case10_solo_una_tipologia,
        }
        
        validator_func = case_map.get(case_name)
        if not validator_func:
            return CaseValidationResult(
                case_name=case_name,
                overall_passed=False,
                validations=[],
                agent_events_summary=[],
                errors=[f"Validador no implementado para {case_name}"]
            )
        
        return validator_func()
