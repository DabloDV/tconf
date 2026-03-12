#!/usr/bin/env python3
"""
Generador de reportes HTML para resultados de pruebas.
Crea reportes detallados con resultados de validación por caso.
"""

from pathlib import Path
from typing import Dict, List, Optional
from datetime import datetime

# Importar desde el mismo directorio
try:
    from test_scenarios.test_validators import CaseValidationResult, ValidationResult
except ImportError:
    # Fallback si se ejecuta desde test_scenarios/
    from test_validators import CaseValidationResult, ValidationResult

def generate_html_report(validation_results: Dict[str, CaseValidationResult], 
                        output_path: str = "test_scenarios/reporte_validacion.html") -> None:
    """
    Genera reporte HTML con resultados de validación.
    
    Args:
        validation_results: Diccionario con resultados por caso {case_name: CaseValidationResult}
        output_path: Ruta donde guardar el reporte HTML
    """
    
    total_cases = len(validation_results)
    passed_cases = sum(1 for r in validation_results.values() if r.overall_passed)
    failed_cases = total_cases - passed_cases
    
    html = f"""<!DOCTYPE html>
<html lang="es">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Reporte de Validación de Pruebas - Simulador de Estacionamiento</title>
    <style>
        * {{
            margin: 0;
            padding: 0;
            box-sizing: border-box;
        }}

        body {{
            font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif;
            line-height: 1.6;
            color: #333;
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            padding: 20px;
        }}

        .container {{
            max-width: 1400px;
            margin: 0 auto;
            background: white;
            border-radius: 12px;
            box-shadow: 0 10px 40px rgba(0,0,0,0.2);
            overflow: hidden;
        }}

        header {{
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            color: white;
            padding: 40px;
            text-align: center;
        }}

        header h1 {{
            font-size: 2.5rem;
            margin-bottom: 10px;
            text-shadow: 2px 2px 4px rgba(0,0,0,0.3);
        }}

        .summary-stats {{
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
            gap: 20px;
            margin: 30px;
        }}

        .stat-card {{
            background: linear-gradient(135deg, #3498db 0%, #2980b9 100%);
            color: white;
            padding: 25px;
            border-radius: 10px;
            text-align: center;
        }}

        .stat-card.passed {{
            background: linear-gradient(135deg, #27ae60 0%, #229954 100%);
        }}

        .stat-card.failed {{
            background: linear-gradient(135deg, #e74c3c 0%, #c0392b 100%);
        }}

        .stat-number {{
            font-size: 3rem;
            font-weight: bold;
            margin-bottom: 10px;
        }}

        .case-result {{
            background: #f8f9fa;
            border-left: 5px solid #667eea;
            padding: 25px;
            margin: 25px 30px;
            border-radius: 5px;
            box-shadow: 0 2px 4px rgba(0,0,0,0.1);
        }}

        .case-result.passed {{
            border-left-color: #27ae60;
        }}

        .case-result.failed {{
            border-left-color: #e74c3c;
        }}

        .case-header {{
            display: flex;
            justify-content: space-between;
            align-items: center;
            margin-bottom: 20px;
        }}

        .case-name {{
            font-size: 1.5rem;
            font-weight: bold;
            color: #667eea;
        }}

        .case-result.passed .case-name {{
            color: #27ae60;
        }}

        .case-result.failed .case-name {{
            color: #e74c3c;
        }}

        .status-badge {{
            padding: 8px 16px;
            border-radius: 20px;
            font-weight: bold;
            font-size: 0.9rem;
        }}

        .status-badge.passed {{
            background: #27ae60;
            color: white;
        }}

        .status-badge.failed {{
            background: #e74c3c;
            color: white;
        }}

        .validation-item {{
            background: white;
            padding: 15px;
            margin: 10px 0;
            border-radius: 5px;
            border-left: 4px solid #95a5a6;
        }}

        .validation-item.passed {{
            border-left-color: #27ae60;
        }}

        .validation-item.failed {{
            border-left-color: #e74c3c;
        }}

        .validation-icon {{
            font-size: 1.2rem;
            margin-right: 10px;
        }}

        .error-box {{
            background: #ffe6e6;
            border-left: 4px solid #e74c3c;
            padding: 15px;
            margin: 15px 0;
            border-radius: 5px;
        }}

        footer {{
            background: #2d2d2d;
            color: white;
            padding: 30px;
            text-align: center;
        }}
    </style>
</head>
<body>
    <div class="container">
        <header>
            <h1>📊 Reporte de Validación de Pruebas</h1>
            <p style="font-size: 1.1rem; opacity: 0.9;">Resultados de validación automática de casos de prueba</p>
            <p style="font-size: 0.9rem; opacity: 0.8; margin-top: 10px;">Generado: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}</p>
        </header>

        <div class="summary-stats">
            <div class="stat-card">
                <div class="stat-number">{total_cases}</div>
                <div>Total de Casos</div>
            </div>
            <div class="stat-card passed">
                <div class="stat-number">{passed_cases}</div>
                <div>Exitosos</div>
            </div>
            <div class="stat-card failed">
                <div class="stat-number">{failed_cases}</div>
                <div>Fallidos</div>
            </div>
            <div class="stat-card">
                <div class="stat-number">{int((passed_cases/total_cases*100) if total_cases > 0 else 0)}%</div>
                <div>Tasa de Éxito</div>
            </div>
        </div>
"""
    
    # Agregar resultados por caso
    for case_name, result in validation_results.items():
        status_class = "passed" if result.overall_passed else "failed"
        status_badge = "✓ EXITOSO" if result.overall_passed else "✗ FALLIDO"
        
        html += f"""
        <div class="case-result {status_class}">
            <div class="case-header">
                <div>
                    <span class="case-name">{case_name.replace('_', ' ').title()}</span>
                </div>
                <span class="status-badge {status_class}">{status_badge}</span>
            </div>
"""
        
        if result.errors:
            html += f"""
            <div class="error-box">
                <strong>Errores:</strong>
                <ul style="margin-left: 20px; margin-top: 10px;">
"""
            for error in result.errors:
                html += f"                    <li>{error}</li>\n"
            html += """
                </ul>
            </div>
"""
        
        html += f"""
            <h3 style="margin-top: 20px; margin-bottom: 15px;">Verificaciones ({len(result.validations)})</h3>
"""
        
        for i, validation in enumerate(result.validations, 1):
            icon = "✓" if validation.passed else "✗"
            item_class = "passed" if validation.passed else "failed"
            html += f"""
            <div class="validation-item {item_class}">
                <span class="validation-icon">{icon}</span>
                <strong>{validation.message}</strong>
"""
            if validation.details:
                html += f"""
                <div style="margin-top: 8px; font-size: 0.9rem; color: #666;">
                    <details>
                        <summary style="cursor: pointer; color: #667eea;">Ver detalles</summary>
                        <pre style="margin-top: 8px; padding: 10px; background: #f8f9fa; border-radius: 3px; overflow-x: auto;">{str(validation.details)}</pre>
                    </details>
                </div>
"""
            html += """
            </div>
"""
        
        html += """
        </div>
"""
    
    html += """
        <footer>
            <p><strong>Reporte de Validación de Pruebas - Simulador de Estacionamiento</strong></p>
            <p style="margin-top: 10px; opacity: 0.8;">Generado automáticamente por test_report_generator.py</p>
        </footer>
    </div>
</body>
</html>
"""
    
    output_file = Path(output_path)
    output_file.parent.mkdir(parents=True, exist_ok=True)
    
    with open(output_file, "w", encoding="utf-8") as f:
        f.write(html)
    
    print(f"\n✓ Reporte HTML generado: {output_file.absolute()}")

