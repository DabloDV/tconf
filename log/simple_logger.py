"""
Sistema de logging híbrido con categorías por dominio funcional.
Categorías principales: INIT, LOAD, PROCESS, VALIDATE, SIM (AGENT/ZONE/TICK), PERF
Soporta colores ANSI en terminales compatibles.
"""
import logging
import sys
import os
from typing import Optional
from config import Config

# Configurar codificación UTF-8 para Windows
if sys.platform == 'win32':
    # Configurar stdout y stderr para usar UTF-8
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    if hasattr(sys.stderr, 'reconfigure'):
        sys.stderr.reconfigure(encoding='utf-8', errors='replace')
    # También configurar la variable de entorno para Python
    if sys.stdout.encoding != 'utf-8':
        os.environ['PYTHONIOENCODING'] = 'utf-8'

# Códigos de color ANSI
class Colors:
    """Códigos de color ANSI para terminales compatibles."""
    # Reset
    RESET = '\033[0m'
    BOLD = '\033[1m'
    
    # Colores básicos
    BLACK = '\033[30m'
    RED = '\033[31m'
    GREEN = '\033[32m'
    YELLOW = '\033[33m'
    BLUE = '\033[34m'
    MAGENTA = '\033[35m'
    CYAN = '\033[36m'
    WHITE = '\033[37m'
    
    # Colores brillantes
    BRIGHT_BLACK = '\033[90m'
    BRIGHT_RED = '\033[91m'
    BRIGHT_GREEN = '\033[92m'
    BRIGHT_YELLOW = '\033[93m'
    BRIGHT_BLUE = '\033[94m'
    BRIGHT_MAGENTA = '\033[95m'
    BRIGHT_CYAN = '\033[96m'
    BRIGHT_WHITE = '\033[97m'


def _supports_color() -> bool:
    """Verifica si la terminal soporta colores ANSI."""
    # Windows: verificar si es Windows Terminal o si tiene ANSI habilitado
    if sys.platform == 'win32':
        # Windows 10+ soporta ANSI si está habilitado
        # Verificar si hay variables de entorno que indiquen soporte
        if os.getenv('WT_SESSION'):  # Windows Terminal
            return True
        if os.getenv('TERM') == 'xterm-256color':
            return True
        # Por defecto, asumir que no soporta (puede fallar en cmd antiguo)
        # Pero intentar de todas formas
        return True  # Intentar siempre, fallará silenciosamente si no funciona
    else:
        # Unix/Linux/Mac: verificar si es TTY y tiene TERM configurado
        return sys.stdout.isatty() and os.getenv('TERM') is not None


# Mapeo de categorías a colores
CATEGORY_COLORS = {
    'INIT': Colors.BRIGHT_CYAN,
    'LOAD': Colors.BRIGHT_BLUE,
    'PROCESS': Colors.BRIGHT_MAGENTA,
    'VALIDATE': Colors.BRIGHT_GREEN,
    'SIM.AGENT': Colors.BRIGHT_YELLOW,
    'SIM.ZONE': Colors.CYAN,
    'SIM.TICK': Colors.WHITE,
    'PERF': Colors.BRIGHT_BLACK,
    'WARN': Colors.BRIGHT_YELLOW,
    'WARNING': Colors.BRIGHT_YELLOW,
    'ERROR': Colors.BRIGHT_RED,
}

# Variable global para controlar si usar colores
_use_colors = _supports_color()

# Estado global del logger
_logger: Optional[logging.Logger] = None
_config: Optional[Config] = None


def setup_logging(cfg: Config):
    """Inicializa el sistema de logging según configuración."""
    global _logger, _config
    _config = cfg
    
    # Crear logger
    _logger = logging.getLogger("simulation")
    _logger.setLevel(logging.DEBUG)  # Capturar todo, filtrar por handlers
    
    # Limpiar handlers existentes
    _logger.handlers.clear()
    
    # Handler para consola
    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setLevel(_get_console_level(cfg))
    # Formato: usar solo categoría para niveles DEBUG/INFO, levelname para WARNING/ERROR
    # Con soporte de colores ANSI
    class CustomFormatter(logging.Formatter):
        def format(self, record):
            message = record.getMessage()
            
            # Para WARNING y ERROR, usar levelname
            if record.levelno >= logging.WARNING:
                levelname = record.levelname
                # Usar color según el nivel
                if _use_colors:
                    color = CATEGORY_COLORS.get(levelname, Colors.RESET)
                    return f'{color}[{levelname}]{Colors.RESET} {message}'
                else:
                    return f'[{levelname}] {message}'
            
            # Para DEBUG/INFO, usar categoría personalizada
            category = getattr(record, 'category', 'INFO')
            if _use_colors:
                color = CATEGORY_COLORS.get(category, Colors.RESET)
                return f'{color}[{category}]{Colors.RESET} {message}'
            else:
                return f'[{category}] {message}'
    
    console_handler.setFormatter(CustomFormatter())
    _logger.addHandler(console_handler)
    
    # Handler para archivo (opcional)
    if getattr(cfg, 'LOG_TO_FILE', False):
        try:
            from logging.handlers import RotatingFileHandler
            from pathlib import Path
            
            log_file = getattr(cfg, 'LOG_FILE', 'logs/simulation.log')
            log_path = Path(log_file)
            log_path.parent.mkdir(parents=True, exist_ok=True)
            
            file_handler = RotatingFileHandler(
                log_file, maxBytes=10*1024*1024, backupCount=5
            )
            file_handler.setLevel(logging.DEBUG)
            file_handler.setFormatter(logging.Formatter(
                '%(asctime)s [%(levelname)s] [%(category)s] %(message)s'
            ))
            _logger.addHandler(file_handler)
        except Exception:
            # Si falla crear archivo, continuar sin él
            pass


def _get_console_level(cfg: Config) -> int:
    """Determina nivel de consola según configuración."""
    if not _config:
        return logging.WARNING
    
    # Si todos los debug están desactivados, solo mostrar WARNING+
    if not any([
        getattr(cfg, 'DEBUG_INIT', False),
        getattr(cfg, 'DEBUG_LOAD', False),
        getattr(cfg, 'DEBUG_PROCESS', False),
        getattr(cfg, 'DEBUG_VALIDATE', False),
        getattr(cfg, 'DEBUG_SIM_AGENT', False),
        getattr(cfg, 'DEBUG_SIM_ZONE', False),
        getattr(cfg, 'DEBUG_SIM_TICK', False),
        getattr(cfg, 'DEBUG_PERF', False),
    ]):
        return logging.WARNING
    
    return logging.DEBUG


def _should_log(category: str) -> bool:
    """Verifica si se debe loggear según categoría."""
    if not _config:
        return False  # Sin config, no loggear (usa fallback print solo si es necesario)
    
    # Mapeo de categorías a flags
    category_map = {
        'INIT': 'DEBUG_INIT',
        'LOAD': 'DEBUG_LOAD',
        'PROCESS': 'DEBUG_PROCESS',
        'VALIDATE': 'DEBUG_VALIDATE',
        'SIM.AGENT': 'DEBUG_SIM_AGENT',
        'SIM.ZONE': 'DEBUG_SIM_ZONE',
        'SIM.TICK': 'DEBUG_SIM_TICK',
        'PERF': 'DEBUG_PERF',
    }
    
    flag_name = category_map.get(category, 'DEBUG_INIT')
    return getattr(_config, flag_name, False)


# ============================================================================
# NUEVAS FUNCIONES DE LOGGING (Sistema híbrido)
# ============================================================================

def log_init(message: str, cfg: Optional[Config] = None):
    """Log para mensajes [INIT] - Inicialización y configuración del sistema."""
    if cfg and not _should_log('INIT'):
        return
    if _logger:
        _logger.debug(message, extra={'category': 'INIT'})
    elif cfg is not None:
        if _use_colors:
            print(f"{CATEGORY_COLORS['INIT']}[INIT]{Colors.RESET} {message}")
        else:
            print(f"[INIT] {message}")


def log_load(message: str, cfg: Optional[Config] = None):
    """Log para mensajes [LOAD] - Carga de archivos CSV/JSON."""
    if cfg and not _should_log('LOAD'):
        return
    if _logger:
        _logger.info(message, extra={'category': 'LOAD'})
    elif cfg is not None:
        if _use_colors:
            print(f"{CATEGORY_COLORS['LOAD']}[LOAD]{Colors.RESET} {message}")
        else:
            print(f"[LOAD] {message}")


def log_process(message: str, cfg: Optional[Config] = None):
    """Log para mensajes [PROCESS] - Procesamiento y transformación de datos."""
    if cfg and not _should_log('PROCESS'):
        return
    if _logger:
        _logger.debug(message, extra={'category': 'PROCESS'})
    elif cfg is not None:
        print(f"[PROCESS] {message}")


def log_validate(message: str, cfg: Optional[Config] = None):
    """Log para mensajes [VALIDATE] - Validaciones y verificaciones."""
    if cfg and not _should_log('VALIDATE'):
        return
    if _logger:
        _logger.debug(message, extra={'category': 'VALIDATE'})
    elif cfg is not None:
        if _use_colors:
            print(f"{CATEGORY_COLORS['VALIDATE']}[VALIDATE]{Colors.RESET} {message}")
        else:
            print(f"[VALIDATE] {message}")


def log_sim_agent(message: str, cfg: Optional[Config] = None):
    """Log para mensajes [SIM.AGENT] - Eventos de agentes (migraciones, parqueos, colas)."""
    if cfg and not _should_log('SIM.AGENT'):
        return
    if _logger:
        _logger.debug(message, extra={'category': 'SIM.AGENT'})
    elif cfg is not None:
        if _use_colors:
            print(f"{CATEGORY_COLORS['SIM.AGENT']}[SIM.AGENT]{Colors.RESET} {message}")
        else:
            print(f"[SIM.AGENT] {message}")


def log_sim_zone(message: str, cfg: Optional[Config] = None):
    """Log para mensajes [SIM.ZONE] - Estado y cambios de zonas."""
    if cfg and not _should_log('SIM.ZONE'):
        return
    if _logger:
        _logger.debug(message, extra={'category': 'SIM.ZONE'})
    elif cfg is not None:
        if _use_colors:
            print(f"{CATEGORY_COLORS['SIM.ZONE']}[SIM.ZONE]{Colors.RESET} {message}")
        else:
            print(f"[SIM.ZONE] {message}")


def log_sim_tick(message: str, cfg: Optional[Config] = None):
    """Log para mensajes [SIM.TICK] - Eventos por tick."""
    if cfg and not _should_log('SIM.TICK'):
        return
    if _logger:
        _logger.debug(message, extra={'category': 'SIM.TICK'})
    elif cfg is not None:
        if _use_colors:
            print(f"{CATEGORY_COLORS['SIM.TICK']}[SIM.TICK]{Colors.RESET} {message}")
        else:
            print(f"[SIM.TICK] {message}")


def log_perf(message: str, cfg: Optional[Config] = None):
    """Log para mensajes [PERF] - Performance (timers, métricas)."""
    if cfg and not _should_log('PERF'):
        return
    if _logger:
        _logger.debug(message, extra={'category': 'PERF'})
    elif cfg is not None:
        if _use_colors:
            print(f"{CATEGORY_COLORS['PERF']}[PERF]{Colors.RESET} {message}")
        else:
            print(f"[PERF] {message}")


def log_warn(message: str, cfg: Optional[Config] = None):
    """Log para mensajes [WARN] - siempre se muestra si algún debug está activo."""
    # Mostrar warnings solo si algún debug está activo
    if cfg and not any([
        getattr(cfg, 'DEBUG_INIT', False),
        getattr(cfg, 'DEBUG_LOAD', False),
        getattr(cfg, 'DEBUG_PROCESS', False),
        getattr(cfg, 'DEBUG_VALIDATE', False),
        getattr(cfg, 'DEBUG_SIM_AGENT', False),
        getattr(cfg, 'DEBUG_SIM_ZONE', False),
        getattr(cfg, 'DEBUG_SIM_TICK', False),
        getattr(cfg, 'DEBUG_PERF', False),
    ]):
        # Si todos los debug están desactivados, no mostrar warnings (solo errores)
        return
    if _logger:
        _logger.warning(message, extra={'category': 'WARN'})
    elif cfg is not None:
        if _use_colors:
            print(f"{CATEGORY_COLORS['WARNING']}[WARNING]{Colors.RESET} {message}")
        else:
            print(f"[WARNING] {message}")


def log_error(message: str, cfg: Optional[Config] = None):
    """Log para mensajes [ERROR] - siempre se muestra."""
    if _logger:
        _logger.error(message, extra={'category': 'ERROR'})
    elif cfg is not None:
        if _use_colors:
            print(f"{CATEGORY_COLORS['ERROR']}[ERROR]{Colors.RESET} {message}")
        else:
            print(f"[ERROR] {message}")
