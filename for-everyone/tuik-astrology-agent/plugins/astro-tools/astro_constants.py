"""Astrological constants, multilingual zodiac aliases, aspects, and offline global cities."""

from __future__ import annotations

import unicodedata

# Canonical 12 zodiac signs (English-default with multilingual aliases for user-language input)
SIGNS: tuple[dict[str, str], ...] = (
    {"index": "0", "en": "Aries", "pt": "Carneiro", "abbr": "Ari", "slug_en": "aries", "slug_sapo": "carneiro", "glyph": "♈", "element": "Fire", "modality": "Cardinal", "ruler": "Mars", "dates": "Mar 21 - Apr 19"},
    {"index": "1", "en": "Taurus", "pt": "Touro", "abbr": "Tau", "slug_en": "taurus", "slug_sapo": "touro", "glyph": "♉", "element": "Earth", "modality": "Fixed", "ruler": "Venus", "dates": "Apr 20 - May 20"},
    {"index": "2", "en": "Gemini", "pt": "Gémeos", "abbr": "Gem", "slug_en": "gemini", "slug_sapo": "gemeos", "glyph": "♊", "element": "Air", "modality": "Mutable", "ruler": "Mercury", "dates": "May 21 - Jun 20"},
    {"index": "3", "en": "Cancer", "pt": "Caranguejo", "abbr": "Can", "slug_en": "cancer", "slug_sapo": "caranguejo", "glyph": "♋", "element": "Water", "modality": "Cardinal", "ruler": "Moon", "dates": "Jun 21 - Jul 22"},
    {"index": "4", "en": "Leo", "pt": "Leão", "abbr": "Leo", "slug_en": "leo", "slug_sapo": "leao", "glyph": "♌", "element": "Fire", "modality": "Fixed", "ruler": "Sun", "dates": "Jul 23 - Aug 22"},
    {"index": "5", "en": "Virgo", "pt": "Virgem", "abbr": "Vir", "slug_en": "virgo", "slug_sapo": "virgem", "glyph": "♍", "element": "Earth", "modality": "Mutable", "ruler": "Mercury", "dates": "Aug 23 - Sep 22"},
    {"index": "6", "en": "Libra", "pt": "Balança", "abbr": "Lib", "slug_en": "libra", "slug_sapo": "balanca", "glyph": "♎", "element": "Air", "modality": "Cardinal", "ruler": "Venus", "dates": "Sep 23 - Oct 22"},
    {"index": "7", "en": "Scorpio", "pt": "Escorpião", "abbr": "Sco", "slug_en": "scorpio", "slug_sapo": "escorpiao", "glyph": "♏", "element": "Water", "modality": "Fixed", "ruler": "Pluto (trad. Mars)", "dates": "Oct 23 - Nov 21"},
    {"index": "8", "en": "Sagittarius", "pt": "Sagitário", "abbr": "Sag", "slug_en": "sagittarius", "slug_sapo": "sagitario", "glyph": "♐", "element": "Fire", "modality": "Mutable", "ruler": "Jupiter", "dates": "Nov 22 - Dec 21"},
    {"index": "9", "en": "Capricorn", "pt": "Capricórnio", "abbr": "Cap", "slug_en": "capricorn", "slug_sapo": "capricornio", "glyph": "♑", "element": "Earth", "modality": "Cardinal", "ruler": "Saturn", "dates": "Dec 22 - Jan 19"},
    {"index": "10", "en": "Aquarius", "pt": "Aquário", "abbr": "Aqu", "slug_en": "aquarius", "slug_sapo": "aquario", "glyph": "♒", "element": "Air", "modality": "Fixed", "ruler": "Uranus (trad. Saturn)", "dates": "Jan 20 - Feb 18"},
    {"index": "11", "en": "Pisces", "pt": "Peixes", "abbr": "Pis", "slug_en": "pisces", "slug_sapo": "peixes", "glyph": "♓", "element": "Water", "modality": "Mutable", "ruler": "Neptune (trad. Jupiter)", "dates": "Feb 19 - Mar 20"},
)

SIGNS_PT = SIGNS

TRADITIONAL_RULER: dict[str, str] = {
    "Aries": "Mars",
    "Taurus": "Venus",
    "Gemini": "Mercury",
    "Cancer": "Moon",
    "Leo": "Sun",
    "Virgo": "Mercury",
    "Libra": "Venus",
    "Scorpio": "Mars",
    "Sagittarius": "Jupiter",
    "Capricorn": "Saturn",
    "Aquarius": "Saturn",
    "Pisces": "Jupiter",
}
TRADITIONAL_RULER_PT = TRADITIONAL_RULER

PLANET_GLYPHS: dict[str, str] = {
    "Sun": "☉",
    "Moon": "☽",
    "Mercury": "☿",
    "Venus": "♀",
    "Mars": "♂",
    "Jupiter": "♃",
    "Saturn": "♄",
    "Uranus": "♅",
    "Neptune": "♆",
    "Pluto": "♇",
    "North Node": "☊",
    "South Node": "☋",
    "Chiron": "⚷",
    "Ascendant": "ASC",
    "Midheaven": "MC",
}

HOUSE_THEMES: dict[int, str] = {
    1: "Identity, physical presence, first steps, and how you meet the world",
    2: "Personal finances, resources, self-worth, and material values",
    3: "Communication, siblings, practical learning, writing, and short trips",
    4: "Home, family, emotional roots, private life, and foundation",
    5: "Creativity, romance, joy, children, and self-expression",
    6: "Daily routine, practical work, health, habits, and well-being",
    7: "Committed relationships, partnerships, marriage, and contracts",
    8: "Deep transformation, shared resources, intimacy, and psychology",
    9: "Long-distance travel, higher study, philosophy, meaning, and expansion",
    10: "Career, calling, public reputation, and long-term goals",
    11: "Friendships, community, networks, group projects, and future visions",
    12: "Unconscious patterns, rest, spirituality, behind-the-scenes work, and closure",
}
HOUSE_THEMES_PT = HOUSE_THEMES

ASPECTS_DEF: tuple[dict[str, object], ...] = (
    {"name": "Conjunction", "angle": 0.0, "orb_natal": 8.0, "orb_transit": 2.5, "orb_synastry": 6.0, "nature": "intense", "symbol": "☌"},
    {"name": "Sextile", "angle": 60.0, "orb_natal": 5.0, "orb_transit": 2.0, "orb_synastry": 4.5, "nature": "harmonic", "symbol": "⚹"},
    {"name": "Square", "angle": 90.0, "orb_natal": 7.0, "orb_transit": 2.5, "orb_synastry": 5.5, "nature": "challenging", "symbol": "□"},
    {"name": "Trine", "angle": 120.0, "orb_natal": 7.0, "orb_transit": 2.5, "orb_synastry": 6.0, "nature": "harmonic", "symbol": "△"},
    {"name": "Opposition", "angle": 180.0, "orb_natal": 8.0, "orb_transit": 2.5, "orb_synastry": 6.0, "nature": "polarized", "symbol": "☍"},
)


def strip_accents(text: str) -> str:
    return "".join(
        ch for ch in unicodedata.normalize("NFD", (text or "").strip().lower())
        if unicodedata.category(ch) != "Mn"
    )


SIGN_ALIAS_MAP: dict[str, dict[str, str]] = {}
for _s in SIGNS:
    for _alias in (
        _s["en"],
        _s["slug_en"],
        _s["pt"],
        strip_accents(_s["pt"]),
        _s["slug_sapo"],
        _s["abbr"],
    ):
        SIGN_ALIAS_MAP[_alias.lower()] = _s

# Multilingual aliases (Spanish, French, German, Italian, Portuguese variants)
_EXTRA_SIGN_ALIASES: dict[str, int] = {
    "belier": 0, "widder": 0, "ariete": 0,
    "tauro": 1, "taureau": 1, "stier": 1, "toro": 1,
    "geminis": 2, "gemeaux": 2, "zwillinge": 2, "gemelli": 2, "gemeos": 2,
    "krebs": 3, "cancro": 3,
    "lion": 4, "lowe": 4, "leone": 4,
    "vierge": 5, "jungfrau": 5, "vergine": 5,
    "balance": 6, "waage": 6, "bilancia": 6,
    "escorpio": 7, "scorpion": 7, "skorpion": 7, "scorpione": 7,
    "sagittaire": 8, "schutze": 8, "sagittario": 8,
    "capricorne": 9, "steinbock": 9, "capricorno": 9,
    "acuario": 10, "verseau": 10, "wassermann": 10, "acquario": 10,
    "piscis": 11, "poissons": 11, "fische": 11, "pesci": 11,
}
for _alias, _idx in _EXTRA_SIGN_ALIASES.items():
    SIGN_ALIAS_MAP[_alias] = SIGNS[_idx]


def normalize_sign(raw: str) -> dict[str, str] | None:
    key = strip_accents(raw).replace("-", " ").strip()
    if key in SIGN_ALIAS_MAP:
        return SIGN_ALIAS_MAP[key]
    for alias, entry in SIGN_ALIAS_MAP.items():
        if alias and (key.startswith(alias) or alias in key.split()):
            return entry
    return None


normalize_sign_pt = normalize_sign


def lon_to_sign_info(lon: float) -> dict[str, object]:
    norm = float(lon) % 360.0
    idx = int(norm // 30) % 12
    deg_in_sign = norm % 30.0
    deg_int = int(deg_in_sign)
    minutes = int(round((deg_in_sign - deg_int) * 60))
    if minutes == 60:
        minutes = 0
        deg_int += 1
        if deg_int == 30:
            deg_int = 0
            idx = (idx + 1) % 12
    sign = SIGNS[idx]
    return {
        "sign": sign["en"],
        "sign_pt": sign["pt"],
        "sign_index": idx,
        "glyph": sign["glyph"],
        "element": sign["element"],
        "modality": sign["modality"],
        "degree": round(deg_in_sign, 2),
        "degree_dms": f"{deg_int}°{minutes:02d}'",
        "formatted": f"{deg_int}°{minutes:02d}' {sign['en']}",
        "longitude": round(norm, 4),
    }


# Offline cities catalog: normalized name -> (canonical_name, country, lat, lon, iana_tz)
OFFLINE_CITIES: dict[str, tuple[str, str, float, float, str]] = {
    # North America
    "new york": ("New York", "United States", 40.7128, -74.0060, "America/New_York"),
    "nova iorque": ("New York", "United States", 40.7128, -74.0060, "America/New_York"),
    "los angeles": ("Los Angeles", "United States", 34.0522, -118.2437, "America/Los_Angeles"),
    "san francisco": ("San Francisco", "United States", 37.7749, -122.4194, "America/Los_Angeles"),
    "sao francisco": ("San Francisco", "United States", 37.7749, -122.4194, "America/Los_Angeles"),
    "chicago": ("Chicago", "United States", 41.8781, -87.6298, "America/Chicago"),
    "miami": ("Miami", "United States", 25.7617, -80.1918, "America/New_York"),
    "boston": ("Boston", "United States", 42.3601, -71.0589, "America/New_York"),
    "austin": ("Austin", "United States", 30.2672, -97.7431, "America/Chicago"),
    "seattle": ("Seattle", "United States", 47.6062, -122.3321, "America/Los_Angeles"),
    "washington": ("Washington", "United States", 38.9072, -77.0369, "America/New_York"),
    "denver": ("Denver", "United States", 39.7392, -104.9903, "America/Denver"),
    "atlanta": ("Atlanta", "United States", 33.7490, -84.3880, "America/New_York"),
    "toronto": ("Toronto", "Canada", 43.6532, -79.3832, "America/Toronto"),
    "montreal": ("Montreal", "Canada", 45.5017, -73.5673, "America/Toronto"),
    "vancouver": ("Vancouver", "Canada", 49.2827, -123.1207, "America/Vancouver"),
    "mexico city": ("Mexico City", "Mexico", 19.4326, -99.1332, "America/Mexico_City"),
    "cidade do mexico": ("Mexico City", "Mexico", 19.4326, -99.1332, "America/Mexico_City"),
    # Europe
    "london": ("London", "United Kingdom", 51.5072, -0.1276, "Europe/London"),
    "londres": ("London", "United Kingdom", 51.5072, -0.1276, "Europe/London"),
    "manchester": ("Manchester", "United Kingdom", 53.4808, -2.2426, "Europe/London"),
    "edinburgh": ("Edinburgh", "United Kingdom", 55.9533, -3.1883, "Europe/London"),
    "edimburgo": ("Edinburgh", "United Kingdom", 55.9533, -3.1883, "Europe/London"),
    "dublin": ("Dublin", "Ireland", 53.3498, -6.2603, "Europe/Dublin"),
    "paris": ("Paris", "France", 48.8566, 2.3522, "Europe/Paris"),
    "lyon": ("Lyon", "France", 45.7640, 4.8357, "Europe/Paris"),
    "marseille": ("Marseille", "France", 43.2965, 5.3698, "Europe/Paris"),
    "marselha": ("Marseille", "France", 43.2965, 5.3698, "Europe/Paris"),
    "madrid": ("Madrid", "Spain", 40.4168, -3.7038, "Europe/Madrid"),
    "barcelona": ("Barcelona", "Spain", 41.3874, 2.1686, "Europe/Madrid"),
    "seville": ("Seville", "Spain", 37.3891, -5.9845, "Europe/Madrid"),
    "sevilha": ("Seville", "Spain", 37.3891, -5.9845, "Europe/Madrid"),
    "valencia": ("Valencia", "Spain", 39.4699, -0.3763, "Europe/Madrid"),
    "berlin": ("Berlin", "Germany", 52.5200, 13.4050, "Europe/Berlin"),
    "berlim": ("Berlin", "Germany", 52.5200, 13.4050, "Europe/Berlin"),
    "munich": ("Munich", "Germany", 48.1351, 11.5820, "Europe/Berlin"),
    "munique": ("Munich", "Germany", 48.1351, 11.5820, "Europe/Berlin"),
    "frankfurt": ("Frankfurt", "Germany", 50.1109, 8.6821, "Europe/Berlin"),
    "rome": ("Rome", "Italy", 41.9028, 12.4964, "Europe/Rome"),
    "roma": ("Rome", "Italy", 41.9028, 12.4964, "Europe/Rome"),
    "milan": ("Milan", "Italy", 45.4642, 9.1900, "Europe/Rome"),
    "milao": ("Milan", "Italy", 45.4642, 9.1900, "Europe/Rome"),
    "amsterdam": ("Amsterdam", "Netherlands", 52.3676, 4.9041, "Europe/Amsterdam"),
    "amesterdao": ("Amsterdam", "Netherlands", 52.3676, 4.9041, "Europe/Amsterdam"),
    "brussels": ("Brussels", "Belgium", 50.8503, 4.3517, "Europe/Brussels"),
    "bruxelas": ("Brussels", "Belgium", 50.8503, 4.3517, "Europe/Brussels"),
    "zurich": ("Zurich", "Switzerland", 47.3769, 8.5417, "Europe/Zurich"),
    "zurique": ("Zurich", "Switzerland", 47.3769, 8.5417, "Europe/Zurich"),
    "geneva": ("Geneva", "Switzerland", 46.2044, 6.1432, "Europe/Zurich"),
    "genebra": ("Geneva", "Switzerland", 46.2044, 6.1432, "Europe/Zurich"),
    "luxembourg": ("Luxembourg", "Luxembourg", 49.6116, 6.1319, "Europe/Luxembourg"),
    "vienna": ("Vienna", "Austria", 48.2082, 16.3738, "Europe/Vienna"),
    "viena": ("Vienna", "Austria", 48.2082, 16.3738, "Europe/Vienna"),
    "athens": ("Athens", "Greece", 37.9838, 23.7275, "Europe/Athens"),
    "stockholm": ("Stockholm", "Sweden", 59.3293, 18.0686, "Europe/Stockholm"),
    # Portugal
    "lisbon": ("Lisbon", "Portugal", 38.7223, -9.1393, "Europe/Lisbon"),
    "lisboa": ("Lisbon", "Portugal", 38.7223, -9.1393, "Europe/Lisbon"),
    "porto": ("Porto", "Portugal", 41.1579, -8.6291, "Europe/Lisbon"),
    "oporto": ("Porto", "Portugal", 41.1579, -8.6291, "Europe/Lisbon"),
    "braga": ("Braga", "Portugal", 41.5454, -8.4265, "Europe/Lisbon"),
    "coimbra": ("Coimbra", "Portugal", 40.2033, -8.4103, "Europe/Lisbon"),
    "faro": ("Faro", "Portugal", 37.0194, -7.9304, "Europe/Lisbon"),
    "aveiro": ("Aveiro", "Portugal", 40.6405, -8.6538, "Europe/Lisbon"),
    "setubal": ("Setubal", "Portugal", 38.5244, -8.8882, "Europe/Lisbon"),
    "evora": ("Evora", "Portugal", 38.5714, -7.9135, "Europe/Lisbon"),
    "viseu": ("Viseu", "Portugal", 40.6566, -7.9125, "Europe/Lisbon"),
    "leiria": ("Leiria", "Portugal", 39.7436, -8.8071, "Europe/Lisbon"),
    "guimaraes": ("Guimaraes", "Portugal", 41.4425, -8.2918, "Europe/Lisbon"),
    "sintra": ("Sintra", "Portugal", 38.8029, -9.3817, "Europe/Lisbon"),
    "cascais": ("Cascais", "Portugal", 38.6979, -9.4215, "Europe/Lisbon"),
    "funchal": ("Funchal", "Portugal", 32.6669, -16.9241, "Atlantic/Madeira"),
    "madeira": ("Funchal", "Portugal", 32.6669, -16.9241, "Atlantic/Madeira"),
    "ponta delgada": ("Ponta Delgada", "Portugal", 37.7412, -25.6756, "Atlantic/Azores"),
    # South America, Africa, Asia, Oceania
    "sao paulo": ("Sao Paulo", "Brazil", -23.5505, -46.6333, "America/Sao_Paulo"),
    "rio de janeiro": ("Rio de Janeiro", "Brazil", -22.9068, -43.1729, "America/Sao_Paulo"),
    "brasilia": ("Brasilia", "Brazil", -15.7975, -47.8919, "America/Sao_Paulo"),
    "belo horizonte": ("Belo Horizonte", "Brazil", -19.9167, -43.9345, "America/Sao_Paulo"),
    "salvador": ("Salvador", "Brazil", -12.9714, -38.5014, "America/Bahia"),
    "curitiba": ("Curitiba", "Brazil", -25.4284, -49.2733, "America/Sao_Paulo"),
    "porto alegre": ("Porto Alegre", "Brazil", -30.0346, -51.2177, "America/Sao_Paulo"),
    "buenos aires": ("Buenos Aires", "Argentina", -34.6037, -58.3816, "America/Argentina/Buenos_Aires"),
    "santiago": ("Santiago", "Chile", -33.4489, -70.6693, "America/Santiago"),
    "bogota": ("Bogota", "Colombia", 4.7110, -74.0721, "America/Bogota"),
    "lima": ("Lima", "Peru", -12.0464, -77.0428, "America/Lima"),
    "luanda": ("Luanda", "Angola", -8.8390, 13.2894, "Africa/Luanda"),
    "maputo": ("Maputo", "Mozambique", -25.9692, 32.5732, "Africa/Maputo"),
    "cape town": ("Cape Town", "South Africa", -33.9249, 18.4241, "Africa/Johannesburg"),
    "dubai": ("Dubai", "United Arab Emirates", 25.2048, 55.2708, "Asia/Dubai"),
    "mumbai": ("Mumbai", "India", 19.0760, 72.8777, "Asia/Kolkata"),
    "singapore": ("Singapore", "Singapore", 1.3521, 103.8198, "Asia/Singapore"),
    "bangkok": ("Bangkok", "Thailand", 13.7563, 100.5018, "Asia/Bangkok"),
    "seoul": ("Seoul", "South Korea", 37.5665, 126.9780, "Asia/Seoul"),
    "tokyo": ("Tokyo", "Japan", 35.6762, 139.6503, "Asia/Tokyo"),
    "toquio": ("Tokyo", "Japan", 35.6762, 139.6503, "Asia/Tokyo"),
    "sydney": ("Sydney", "Australia", -33.8688, 151.2093, "Australia/Sydney"),
    "melbourne": ("Melbourne", "Australia", -37.8136, 144.9631, "Australia/Melbourne"),
    "auckland": ("Auckland", "New Zealand", -36.8485, 174.7633, "Pacific/Auckland"),
}
