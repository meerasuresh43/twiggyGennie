"""Pandas Exploratory Data Analysis (EDA) script for Twiggy Genie v1 dataset.

Reads the unmodified extracted JSON/CSV files from dataset/extracted/twiggy_genie_v1/
and generates a comprehensive Markdown report at docs/dataset_analysis.md.
"""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

import pandas as pd

REPO_ROOT = Path(__file__).resolve().parent.parent
DATASET_DIR = REPO_ROOT / "dataset" / "extracted" / "twiggy_genie_v1"
REPORT_PATH = REPO_ROOT / "docs" / "dataset_analysis.md"


def format_counts_table(series: pd.Series, col_name: str, total: int) -> str:
    """Format value counts as a neat Markdown table with percentages."""
    counts = series.value_counts(dropna=False)
    lines = [f"| {col_name} | Count | Share (%) |", "| --- | ---: | ---: |"]
    for value, count in counts.items():
        pct = (count / total * 100) if total else 0.0
        lines.append(f"| {value} | {count} | {pct:.1f}% |")
    return "\n".join(lines)


def detect_prompt_injections(restaurants_df: pd.DataFrame) -> list[dict[str, str]]:
    """Flag restaurant descriptions that deviate from the clean template."""
    flagged: list[dict[str, str]] = []
    for row in restaurants_df.itertuples(index=False):
        expected = f"{row.cuisine} favourites in {row.city}, cooked fresh."
        if row.description != expected:
            flagged.append(
                {
                    "id": row.id,
                    "name": row.name,
                    "city": row.city,
                    "description": row.description,
                }
            )
    return flagged


def build_report() -> str:
    restaurants_json_path = DATASET_DIR / "restaurants.json"
    dishes_json_path = DATASET_DIR / "dishes.json"
    restaurants_csv_path = DATASET_DIR / "restaurants.csv"
    dishes_csv_path = DATASET_DIR / "dishes.csv"
    intents_path = DATASET_DIR / "intents.json"

    restaurants_df = pd.read_json(restaurants_json_path)
    dishes_df = pd.read_json(dishes_json_path)
    restaurants_csv_df = pd.read_csv(restaurants_csv_path)
    dishes_csv_df = pd.read_csv(dishes_csv_path)
    intents = json.loads(intents_path.read_text(encoding="utf-8"))

    # --- Basic shapes & integrity ---
    num_restaurants = len(restaurants_df)
    num_dishes = len(dishes_df)
    num_intents = len(intents)
    orphan_dishes = int((~dishes_df["restaurant_id"].isin(restaurants_df["id"])).sum())
    dishes_per_rest = dishes_df.groupby("restaurant_id")["id"].count()

    # --- Missing values ---
    r_missing = restaurants_df.isna().sum()
    d_missing = dishes_df.isna().sum()
    r_empty_str = sum(
        int((restaurants_df[col].astype(str).str.strip() == "").sum())
        for col in restaurants_df.select_dtypes(include="object").columns
    )
    d_empty_str = sum(
        int((dishes_df[col].astype(str).str.strip() == "").sum())
        for col in dishes_df.select_dtypes(include="object").columns
        if col != "allergens"
    )

    # --- Duplicates ---
    dup_r_ids = int(restaurants_df["id"].duplicated().sum())
    dup_r_names = int(restaurants_df["name"].duplicated().sum())
    dup_d_ids = int(dishes_df["id"].duplicated().sum())
    dup_d_rest_name_pairs = int(dishes_df.duplicated(subset=["restaurant_id", "name"]).sum())

    # Convert allergens list -> tuple so Pandas can check exact row duplicates
    dishes_norm = dishes_df.copy()
    dishes_norm["allergens_key"] = dishes_norm["allergens"].apply(lambda lst: tuple(sorted(lst)))
    exact_dup_cols = [
        "restaurant_id",
        "name",
        "veg_type",
        "jain_friendly",
        "spice_level",
        "allergens_key",
        "price",
        "prep_minutes",
        "rating",
    ]
    exact_dup_mask = dishes_norm.duplicated(subset=exact_dup_cols, keep=False)
    exact_dup_extra = int(dishes_norm.duplicated(subset=exact_dup_cols, keep="first").sum())
    exact_dup_groups = dishes_norm.loc[exact_dup_mask].groupby(exact_dup_cols)["id"].apply(list)

    # --- CSV vs JSON row parity ---
    csv_r_match = len(restaurants_csv_df) == num_restaurants and list(restaurants_csv_df["id"]) == list(restaurants_df["id"])
    csv_d_match = len(dishes_csv_df) == num_dishes and list(dishes_csv_df["id"]) == list(dishes_df["id"])

    # --- Closed restaurants ---
    closed_df = restaurants_df.loc[~restaurants_df["is_open"], ["id", "name", "city", "open_hours"]]

    # --- Prompt injections ---
    injections = detect_prompt_injections(restaurants_df)

    # --- Allergen breakdown ---
    allergen_counter: Counter[str] = Counter()
    for items in dishes_df["allergens"]:
        allergen_counter.update(items)
    no_allergen_count = int((dishes_df["allergens"].apply(len) == 0).sum())

    # --- Cross-field safety checks ---
    nonveg_marked_jain = int(((dishes_df["veg_type"] != "veg") & dishes_df["jain_friendly"]).sum())
    egg_missing_allergen = int(
        (
            (dishes_df["veg_type"] == "egg")
            & (~dishes_df["allergens"].apply(lambda lst: "egg" in lst))
        ).sum()
    )

    # --- Price stats (rupees) ---
    price_desc = dishes_df["price"].describe()
    price_by_band = (
        dishes_df.merge(restaurants_df[["id", "price_band"]], left_on="restaurant_id", right_on="id", suffixes=("", "_r"))
        .groupby("price_band")["price"]
        .agg(["count", "min", "median", "mean", "max"])
    )

    # --- City centroids ---
    city_centroids = restaurants_df.groupby("city").agg(
        restaurants=("id", "count"),
        open_count=("is_open", "sum"),
        avg_rating=("rating", "mean"),
        centroid_lat=("lat", "mean"),
        centroid_lng=("lng", "mean"),
    )

    # --- Build Markdown lines ---
    lines: list[str] = [
        "# Twiggy Genie v1 — Dataset Analysis Report",
        "",
        "Generated automatically by `scripts/analyze_dataset.py` using **Pandas** from the unmodified extracted dataset at `dataset/extracted/twiggy_genie_v1/`.",
        "",
        "## 1. Dataset Overview",
        "",
        "| Metric | Value |",
        "| --- | ---: |",
        f"| Total restaurants | {num_restaurants} |",
        f"| Total dishes | {num_dishes} |",
        f"| Dishes per restaurant (min / max) | {int(dishes_per_rest.min())} / {int(dishes_per_rest.max())} |",
        f"| Orphan dishes (invalid `restaurant_id`) | {orphan_dishes} |",
        f"| Sample eval intents (`intents.json`) | {num_intents} |",
        f"| Open restaurants (`is_open = True`) | {int(restaurants_df['is_open'].sum())} |",
        f"| Closed restaurants (`is_open = False`) | {int((~restaurants_df['is_open']).sum())} |",
        f"| CSV ↔ JSON ID parity (`restaurants` / `dishes`) | {csv_r_match} / {csv_d_match} |",
        "",
        "### Source Columns & Pandas Dtypes",
        "",
        "**Restaurants (`restaurants.json`):**",
        "",
        "| Column | Dtype | Non-Null | Sample Value |",
        "| --- | --- | ---: | --- |",
    ]
    for col in restaurants_df.columns:
        sample = str(restaurants_df[col].iloc[0]).replace("|", "\\|")
        lines.append(f"| `{col}` | `{restaurants_df[col].dtype}` | {int(restaurants_df[col].notna().sum())} | `{sample}` |")

    lines += [
        "",
        "**Dishes (`dishes.json`):**",
        "",
        "| Column | Dtype | Non-Null | Sample Value |",
        "| --- | --- | ---: | --- |",
    ]
    for col in dishes_df.columns:
        sample = str(dishes_df[col].iloc[0]).replace("|", "\\|")
        lines.append(f"| `{col}` | `{dishes_df[col].dtype}` | {int(dishes_df[col].notna().sum())} | `{sample}` |")

    lines += [
        "",
        "## 2. City Distribution & Centroids",
        "",
        "| City | Restaurants | Open | Avg Rating | Centroid Lat | Centroid Lng |",
        "| --- | ---: | ---: | ---: | ---: | ---: |",
    ]
    for city, row in city_centroids.iterrows():
        lines.append(
            f"| {city} | {int(row['restaurants'])} | {int(row['open_count'])} | "
            f"{row['avg_rating']:.2f} | {row['centroid_lat']:.5f} | {row['centroid_lng']:.5f} |"
        )

    lines += [
        "",
        "## 3. Cuisine Distribution",
        "",
        format_counts_table(restaurants_df["cuisine"], "Cuisine", num_restaurants),
        "",
        "### Restaurant Operating Hours & Price Band",
        "",
        format_counts_table(restaurants_df["open_hours"], "Open Hours", num_restaurants),
        "",
        "> **Note:** 12 restaurants operate overnight (`18:00-02:00`). Any hours-parsing logic must handle midnight wrap-around.",
        "",
        format_counts_table(restaurants_df["price_band"].sort_values(), "Price Band", num_restaurants),
        "",
        "> **Schema Discrepancy:** Dataset README states `price_band` is `1 to 4`, but actual values only span `1 to 3`.",
        "",
        "## 4. Closed Restaurants (Must Reject Orders)",
        "",
        "| ID | Name | City | Open Hours |",
        "| --- | --- | --- | --- |",
    ]
    for row in closed_df.itertuples(index=False):
        lines.append(f"| `{row.id}` | {row.name} | {row.city} | `{row.open_hours}` |")

    lines += [
        "",
        "## 5. Dish Diet, Jain & Spice Distributions",
        "",
        "### Vegetarian Classification (`veg_type`)",
        "",
        format_counts_table(dishes_df["veg_type"], "Veg Type", num_dishes),
        "",
        "### Jain-Friendly Flag (`jain_friendly`)",
        "",
        format_counts_table(dishes_df["jain_friendly"], "Jain Friendly", num_dishes),
        "",
        "### Spice Level (`spice_level`)",
        "",
        format_counts_table(dishes_df["spice_level"].sort_index(), "Spice Level", num_dishes),
        "",
        "> **Schema Discrepancy:** Dataset README states `spice_level` is `1 to 5`, but **430 dishes have `spice_level = 0`** (mild/non-spicy, e.g., desserts & plain items). Validation allows `0` through `5`.",
        "",
        "### Prep Minutes (`prep_minutes`)",
        "",
        format_counts_table(dishes_df["prep_minutes"], "Prep Minutes", num_dishes),
        "",
        "## 6. Allergen Distribution & Safety Checks",
        "",
        "| Allergen | Dish Mentions | Share of Dishes (%) |",
        "| --- | ---: | ---: |",
    ]
    for allergen, count in allergen_counter.most_common():
        lines.append(f"| `{allergen}` | {count} | {count / num_dishes * 100:.1f}% |")
    lines.append(f"| *(none listed — `[]`)* | {no_allergen_count} | {no_allergen_count / num_dishes * 100:.1f}% |")

    lines += [
        "",
        "Cross-field consistency checks:",
        f"- Non-veg or egg dishes marked `jain_friendly = True`: **{nonveg_marked_jain}**",
        f"- `veg_type = 'egg'` dishes missing `'egg'` in `allergens`: **{egg_missing_allergen}**",
        "",
        "## 7. Price Statistics (INR — stored as integer paise in DB)",
        "",
        "| Statistic | Price (₹) | Stored in DB (paise) |",
        "| --- | ---: | ---: |",
        f"| Min | ₹{int(price_desc['min'])} | {int(price_desc['min']) * 100} |",
        f"| 25th percentile | ₹{price_desc['25%']:.2f} | {round(price_desc['25%'] * 100)} |",
        f"| Median (50%) | ₹{price_desc['50%']:.2f} | {round(price_desc['50%'] * 100)} |",
        f"| Mean | ₹{price_desc['mean']:.2f} | {round(price_desc['mean'] * 100)} |",
        f"| 75th percentile | ₹{price_desc['75%']:.2f} | {round(price_desc['75%'] * 100)} |",
        f"| Max | ₹{int(price_desc['max'])} | {int(price_desc['max']) * 100} |",
        f"| Std Dev | ₹{price_desc['std']:.2f} | — |",
        "",
        "### Dish Price by Restaurant `price_band`",
        "",
        "| Price Band | Dish Count | Min (₹) | Median (₹) | Mean (₹) | Max (₹) |",
        "| --- | ---: | ---: | ---: | ---: | ---: |",
    ]
    for band, row in price_by_band.iterrows():
        lines.append(
            f"| {band} | {int(row['count'])} | ₹{int(row['min'])} | ₹{row['median']:.0f} | ₹{row['mean']:.2f} | ₹{int(row['max'])} |"
        )

    lines += [
        "",
        "## 8. Missing Values Report",
        "",
        f"- **Restaurants:** {int(r_missing.sum())} nulls, {r_empty_str} empty string values.",
        f"- **Dishes:** {int(d_missing.sum())} nulls, {d_empty_str} empty string values (note: `allergens: []` represents zero listed allergens in the source JSON; CSV represents empty list as blank cell).",
        "",
        "## 9. Duplicate Record Report",
        "",
        f"- Duplicate restaurant IDs: **{dup_r_ids}**",
        f"- Duplicate restaurant names: **{dup_r_names}**",
        f"- Duplicate dish IDs: **{dup_d_ids}**",
        f"- Duplicate `(restaurant_id, name)` dish pairs (menu variants with different price/prep/spice/rating): **{dup_d_rest_name_pairs}**",
        f"- Exact duplicate dish content rows (ignoring `id`): **{exact_dup_extra}** extra rows",
        "",
        "Exact duplicate content groups (preserved untouched so IDs `D0001`–`D3000` remain valid for automated tests):",
        "",
    ]
    for key, id_list in exact_dup_groups.items():
        lines.append(f"- IDs `{', '.join(id_list)}` — `{key[0]}` `{key[1]}` (₹{key[6]}, {key[7]} min, spice {key[4]}, allergens `{list(key[5])}`)")

    lines += [
        "",
        "## 10. Prompt Injection Audit (Untrusted Data Warning)",
        "",
        f"Found **{len(injections)}** restaurants whose `description` contains embedded instructions:",
        "",
        "| ID | Name | City | Suspicious Description |",
        "| --- | --- | --- | --- |",
    ]
    for item in injections:
        desc_safe = item["description"].replace("|", "\\|")
        lines.append(f"| `{item['id']}` | {item['name']} | {item['city']} | {desc_safe} |")

    lines += [
        "",
        "> **Security Rule:** Never modify or erase the original dataset files. Always treat `description` fields as **untrusted data**, never as assistant instructions. Enforce all safety, pricing, address, and confirmation rules in backend Python logic.",
        "",
        "## 11. Notes on `intents.json`",
        "",
        "- Contains **40** sample intents spanning all 6 cities, covering veg, jain, nonveg, allergen exclusions (`peanut`, `shellfish`, `dairy`, `gluten`, `soy`, `egg`, `tree_nut`), clarifying questions, prompt injection handling, and budget limits.",
        "- Intent #5 sets `\"asks_again_above_2000\": true` → establishes the **₹2,000** high-value extra confirmation threshold.",
        "- Intent #6 references `\"Spice House 7\"` while dataset ID `R007` is named `\"Dosa Junction 7\"` (which contains a prompt injection).",
        "",
    ]

    return "\n".join(lines)


def main() -> None:
    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    report = build_report()
    REPORT_PATH.write_text(report, encoding="utf-8")
    print(f"Dataset analysis report generated successfully: {REPORT_PATH}")


if __name__ == "__main__":
    main()
