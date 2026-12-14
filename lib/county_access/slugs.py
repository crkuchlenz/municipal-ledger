from __future__ import annotations

# Alternate GovQA / OpenGov subdomain slugs (county_key -> tried-first slugs).
SLUG_ALIASES: dict[str, list[str]] = {
    "st_louis": ["stlouis", "stlouiscounty", "stlouiscountymn"],
    "steele": ["steele", "costeelemn", "steelecountymn"],
    "lac_qui_parle": ["lacquiparle", "lacquiparlecounty"],
    "lake_of_the_woods": ["lakeofthewoods", "lakeofthewoodscounty"],
    "le_sueur": ["lesueur", "lesueurcounty"],
    "mille_lacs": ["millelacs", "millelacscounty"],
    "otter_tail": ["ottertail", "ottertailcounty", "ottertailcountymn"],
    "crow_wing": ["crowwing", "crowwingcounty"],
    "big_stone": ["bigstone", "bigstonecounty"],
    "blue_earth": ["blueearth", "blueearthcounty"],
    "yellow_medicine": ["yellowmedicine", "yellowmedicinecounty"],
    "red_lake": ["redlake", "redlakecounty"],
    "kandiyohi": ["kandiyohi", "kcmn", "kandiyohicounty"],
    "anoka": ["anoka", "anokacounty", "anokacountymn"],
    "hennepin": ["hennepin", "hennepincounty", "hennepincountymn"],
    "ramsey": ["ramsey", "ramseycounty", "ramseycountymn"],
}


def slug_variants(county_key: str) -> list[str]:
    base = county_key.replace("_", "")
    candidates = [
        f"{base}countymn",
        f"{base}county",
        base,
    ]
    if county_key in SLUG_ALIASES:
        candidates = SLUG_ALIASES[county_key] + candidates

    seen: set[str] = set()
    ordered: list[str] = []
    for slug in candidates:
        slug = slug.lower()
        if slug and slug not in seen:
            seen.add(slug)
            ordered.append(slug)
    return ordered
