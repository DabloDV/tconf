from data.demand_loader import DemandPreprocessor, DemandLoader
from data.enforcement_loader import EnforcementLoader
from data.offer_loader import OfferLoader
from data.parameters_loader import ParametersLoader
from data.parking_times_loader import ParkingTimesLoader
from pathlib import Path

# Demand
pre = DemandPreprocessor(
    demand_path="src/demanda_llegadas.csv",
    proportions_path="src/proporciones_conductuales.csv",
    output_path="src/processed/demanda_procesada.csv"
)
pre.process()

dem = DemandLoader("src/processed/demanda_procesada.csv").load()

# Controles
enf = EnforcementLoader(Path("src/palanca_controles.csv"))
enf_data = enf.load()

# Oferta
offer = OfferLoader(
    Path("src/oferta_zer_lote.csv"),
    Path("src/oferta_via_nr.csv"),
    Path("src/oferta_tarifas.csv"),
)
offer_data = offer.load()

# Parámetros del modelo
params = ParametersLoader("src/parametros_modelo.json").load()

# Tiempos de parqueo
times = ParkingTimesLoader("src/tiempos_parqueo.csv").load()
