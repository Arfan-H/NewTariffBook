import json

INPUT_JSON = r"output\siloam_tariffv23_1.json"
OUTPUT_JSON = r"output\siloamMakassar23_1.json"

with open(INPUT_JSON, "r", encoding="utf-8") as f:
    data = json.load(f)

evasari_data = [
    item for item in data
    if item.get("hospital") == "RS Siloam Makassar"
]

with open(OUTPUT_JSON, "w", encoding="utf-8") as f:
    json.dump(evasari_data, f, ensure_ascii=False, indent=2)

print(f"Data Evasari: {len(evasari_data)} item")
print(f"Disimpan ke: {OUTPUT_JSON}")