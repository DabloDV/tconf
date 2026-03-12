import pandas as pd

Z = pd.read_csv("debug_trace_zones.csv")

# 1) Check demanda vs arrivals
Z["demand_total"] = Z[["demand_car","demand_motorbike","demand_truck","demand_bus"]].sum(axis=1)
Z["diff_arrivals_demand"] = Z["arrivals"] - Z["demand_total"]

# 2) Check capacity never exceeded
Z["capacity_total"] = Z[[
    "cap_zer_car","cap_zer_motorbike",
    "cap_offstreet_car","cap_offstreet_motorbike",
    "cap_unreg_car","cap_unreg_motorbike",
]].sum(axis=1)

Z["occupied_total"] = Z[[
    "occ_zer_car","occ_zer_motorbike",
    "occ_offstreet_car","occ_offstreet_motorbike",
    "occ_unreg_car","occ_unreg_motorbike",
]].sum(axis=1)

Z["cap_violation"] = Z["occupied_total"] - Z["capacity_total"]

# 3) Check ocupación “conservación” por zona
Z = Z.sort_values(["zone_id","tick_idx"])
Z["occ_prev"] = Z.groupby("zone_id")["occupied_total"].shift(1)
Z["occ_expected"] = Z["occ_prev"] + Z["enters"] - Z["leaves"]
Z["occ_delta_err"] = (Z["occupied_total"] - Z["occ_expected"]).fillna(0).astype(int)

print("\n[CHECK 1] diff_arrivals_demand summary:")
print(Z["diff_arrivals_demand"].describe())

print("\n[CHECK 2] cap_violation (occupied - capacity) summary:")
print(Z["cap_violation"].describe())
print("cap_violation > 0 rows:", (Z["cap_violation"] > 0).sum())

bad = Z[(Z["occ_prev"].notna()) & (Z["occ_delta_err"] != 0)].copy()
print("\n[CHECK 3] occ conservation mismatches:", len(bad))
print(bad["occ_delta_err"].value_counts().sort_index())

# Export anomalies para revisar
bad_cols = ["zone_id","tick_idx","now","occupied_total","occ_prev","enters","leaves","occ_expected","occ_delta_err"]
bad[bad_cols].to_csv("trace_anomalies_occ.csv", index=False)
print("\nWrote trace_anomalies_occ.csv")