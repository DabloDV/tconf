from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent  # raíz del repositorio
DATA_DIR = PROJECT_ROOT / "src"

def data_file(name: str) -> Path:
    return DATA_DIR / name