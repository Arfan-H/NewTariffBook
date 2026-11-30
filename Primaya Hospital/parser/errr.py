import json

INPUT_JSON = r"output\primaya_tariffv27.json"
OUTPUT_JSON = r"output\primaya_PGICikini27.json"

with open(INPUT_JSON, "r", encoding="utf-8") as f:
    data = json.load(f)

evasari_data = [
    item for item in data
    if item.get("hospital") == "Primaya Hospital PGI Cikini"
]

with open(OUTPUT_JSON, "w", encoding="utf-8") as f:
    json.dump(evasari_data, f, ensure_ascii=False, indent=2)

print(f"Data Evasari: {len(evasari_data)} item")
print(f"Disimpan ke: {OUTPUT_JSON}")