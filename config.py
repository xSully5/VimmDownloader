''' 
    RetroAchievements UserName and API Key Need to be set in .env
    
    The top 4 sections are what I would recommend verifying/editing as configurable. The rest of 
    the variables are fairly static or regex constants used by multiple scripts that were easier 
    to keep here.
'''

from pathlib import Path
import os
import re
from dotenv import load_dotenv

###############################################################################
# =============================================================================
# PROJECT FOLDER SETUP
# =============================================================================
###############################################################################

PROJECT_ROOT = Path(__file__).resolve().parent

SCRIPTS_DIR = PROJECT_ROOT / "scripts"
ROM_DIR = PROJECT_ROOT / "roms"
DATABASES_DIR = PROJECT_ROOT / "databases"
MASTERDB_DIR = PROJECT_ROOT / "masterdb"
LOGS_DIR = PROJECT_ROOT / "logs"

VAULT_DB = DATABASES_DIR / "vault.db"
RA_HASH_DB = DATABASES_DIR / "retro_achiev_hashes.db"
ROM_HASH_DB = DATABASES_DIR / "rom_ra_hashes.db"
ROM_MARKED_DELETE_DB = DATABASES_DIR / "rom_marked_deletion.db"
MASTER_VAULT_DB = MASTERDB_DIR / "master_vault.db"

# Used for rom_get_tags if you want to look at if there's any more tags you'd want cared for in your script
OUTPUT_CSV = DATABASES_DIR / "tag_breakdown.csv"
UNIQUE_TAGS_CSV = DATABASES_DIR / "unique_other_tags.csv"

load_dotenv()

# Set RetroAchievements UserName and API Key in .env
RA_USERNAME = os.getenv("RA_USERNAME")
RA_API_KEY = os.getenv("RA_API_KEY")

###############################################################################
# =============================================================================
# VERIFY YOUR INSTALL PATHS
# =============================================================================
###############################################################################

# Download from https://www.7-zip.org/download.html
if os.name == "nt":
    SEVEN_ZIP_PATH = r"C:\Program Files\7-Zip\7z.exe"
else:
    SEVEN_ZIP_PATH = r"/usr/bin/7z"

# Download from https://wit.wiimm.de/download.html
if os.name == "nt":
    WIT_PATH = r"C:\Program Files\Wiimm\WIT\wit.exe"
else:
    WIT_PATH = r"/usr/bin/Wimm/WIT/wit"

# Get RAHasher from https://github.com/RetroAchievements/RALibretro/releases, I recommend putting in a tools folder within scripts folder
if os.name == "nt":
    RAHASHER_PATH = SCRIPTS_DIR / "tools" / "RAHasher.exe"
else:
    RAHASHER_PATH = SCRIPTS_DIR / "tools" / "RAHasher"


# Number of worker processes used for parallel ROM hashing
ROM_HASH_WORKERS = 2

###############################################################################
# =============================================================================
# ROM DOWNLOADER CONFIG
# =============================================================================
###############################################################################

# Vimm's Base Vault URL
VIMM_URL = "https://vimm.net/vault/{}"

# Choose which Vault ID to start and end at. Vimm's last game currently at 128744
START = 1
END = 150000

# Choose if you want to only run on vault_ids unprocessed or run on all vault IDs
ONLY_MISSING_VAULT_IDS = False

# Choose which statuses should never be re-run
FINAL_STATUSES = {"downloaded"}

# Choose which statuses should be run on script re-run. Won't apply if ONLY_MISSING_VAULT_IDS = True
RETRY_STATUSES = {
    "timeout",
    "error",
    "no_download_button",
    "no_download_event",
    "system_blocked"
}

# Choose which regions of game you want to allow to be downloaded
ALLOWED_REGIONS = {"USA", "Europe", "World"}

# You can use console filter as a whitelist or a blacklist,
# Blacklist if you only want to prevent one or two consoles from downloading
CONSOLE_FILTER_IS_WHITELIST = True

# Filter to choose which consoles to download, whitelist or blacklist based on above toggle. List below from which to copy+paste
CONSOLE_FILTER = {
    # ---- Atari ----#
    "Atari 2600",
    "Atari 5200",
    "Atari 7800",
    # ---- Atari Handheld ----#
    "Lynx",
    # ---- Jaguar ----#
    "Jaguar",
    "Jaguar CD",
    # ---- Nintendo ----#
    "Nintendo",
    "Super Nintendo",
    "Nintendo 64",
    "GameCube",
    # ---- Nintendo Handhelds ----#
    "Virtual Boy",
    "Game Boy",
    "Game Boy Color",
    "Game Boy Advance",
    "Nintendo DS",
    "Nintendo 3DS",
    # ---- Sega ----#
    "Master System",
    "Genesis",
    "Sega CD",
    "Sega 32X",
    "Saturn",
    "Dreamcast",
    # ---- Sega Handheld ----#
    "Game Gear",
    # ---- TurboGrafx ----#
    "TurboGrafx-16",
    "TurboGrafx-CD",
    # ---- Phillips ----#
    "CD-i",
    # ---- Playstation ----#
    "PlayStation",
    "PlayStation 2",
    # ---- Playstation Handheld ----#
    "PlayStation Portable",

    "Unknown"
}


# -----------------------------------
# ALL CONSOLES LIST TO MOVE TO FILTER
# -----------------------------------

'''
ALL_CONSOLES = {
    # ---- Atari ----#
    "Atari 2600",
    "Atari 5200",
    "Atari 7800",
    # ---- Atari Handheld ----#
    "Lynx",
    # ---- Jaguar ----#
    "Jaguar",
    "Jaguar CD",
    # ---- Nintendo ----#
    "Nintendo",
    "Super Nintendo",
    "Nintendo 64",
    "GameCube",
    "Wii",
    "WiiWare",
    "WiiU", # Not on Vimm's
    "Nintendo Switch", # Not on Vimm's
    "Nintendo Switch 2", # Not on Vimm's
    # ---- Nintendo Handhelds ----#
    "Virtual Boy",
    "Game Boy",
    "Game Boy Color",
    "Game Boy Advance",
    "Nintendo DS",
    "Nintendo 3DS",
    # ---- Sega ----#
    "Master System",
    "Genesis",
    "Sega CD",
    "Sega 32X",
    "Saturn",
    "Dreamcast",
    # ---- Sega Handheld ----#
    "Game Gear",
    # ---- TurboGrafx ----#
    "TurboGrafx-16",
    "TurboGrafx-CD",
    # ---- Phillips ----#
    "CD-i",

    # ---- Playstation ----#
    "PlayStation",
    "PlayStation 2",
    "PlayStation 3",
    "PlayStation 4", # Not on Vimm's
    "PlayStation 5", # Not on Vimm's
    # ---- Playstation Handheld ----#
    "PlayStation Portable",
    "PlayStation Vita", # Not on Vimm's
    # ---- Xbox ----#
    "Xbox",
    "Xbox 360",
    "Xbox 360 (Digital)",
    "Xbox One", # Not on Vimm's
    "Xbox Series" # Not on Vimm's
}'''

###############################################################################
# =============================================================================
# ROM MARK FOR DELETION CONFIG
# =============================================================================
###############################################################################

# Region priority
REGION_PRIORITY = {
    "USA": 3,
    "World": 2,
    "International": 2,
    "Europe": 1
}

# =============================================================================
# MAP VIMM'S SYSTEM NAME TO ROMM FOLDER
# =============================================================================

CONSOLE_FOLDER_MAP = {
    # ---- Atari ----#
    "Atari 2600": "atari2600",
    "Atari 5200": "atari5200",
    "Atari 7800": "atari7800",

    # ---- Atari Handheld ----#
    "Lynx": "lynx",

    # ---- Jaguar ----#
    "Jaguar": "jaguar",
    "Jaguar CD": "atari-jaguar-cd",

    # ---- Nintendo ----#
    "Nintendo": "nes",
    "Super Nintendo": "snes",
    "Nintendo 64": "n64",
    "GameCube": "ngc",
    "Wii": "wii",
    "WiiWare": "wii",
    "WiiU": "wiiu",
    "Nintendo Switch": "switch",
    "Nintendo Switch 2": "switch-2",

    # ---- Nintendo Handhelds ----#
    "Virtual Boy": "virtualboy",
    "Game Boy": "gb",
    "Game Boy Color": "gbc",
    "Game Boy Advance": "gba",
    "Nintendo DS": "nds",
    "Nintendo 3DS": "3ds",

    # ---- Sega ----#
    "Master System": "sms",
    "Genesis": "genesis",
    "Sega CD": "segacd",
    "Sega 32X": "segacd32",
    "Saturn": "saturn",
    "Dreamcast": "dc",

    # ---- Sega Handheld ----#
    "Game Gear": "gamegear",

    # ---- TurboGrafx ----#
    "TurboGrafx-16": "tg16",
    "TurboGrafx-CD": "turbografx-cd",

    # ---- Phillips ----#
    "CD-i": "phillips-cd-i",

    # ---- Playstation ----#
    "PlayStation": "psx",
    "PlayStation 2": "ps2",
    "PlayStation 3": "ps3",
    "PlayStation 4": "ps4",
    "PlayStation 5": "ps5",

    # ---- Playstation Handheld ----#
    "PlayStation Portable": "psp",
    "PlayStation Vita": "psvita",

    # ---- Xbox ----#
    "Xbox": "xbox",
    "Xbox 360": "xbox360",
    "Xbox 360 (Digital)": "xbox360",
    "Xbox One": "xboxone",
    "Xbox Series": "series-x-s",
}

# =============================================================================
# ROM RA HASHER
# =============================================================================

# IDs from Systems from RetroAchievements API
SYSTEM_RA_IDS = {
    # ... unchanged ...
}


# Preferred extension for hashing by system
SYSTEM_PREFERRED_FILE_EXTENSIONS = {
    # ... unchanged ...
}

# Disc file extension for hashing
DISC_DESCRIPTOR_FILE_EXTENSIONS = {
    ".cue",
    ".gdi",
    ".ccd",
    ".m3u",
}


# =============================================================================
# ROM VAULT INVENTORY
# =============================================================================

REGIONS = frozenset({
    "USA",
    "US",
    "Europe",
    "Canada",
    "Australia",
    "Japan",
    "World",
    "Tr",
    "Peru",
    "Latin America",
    "Brazil",
    "Asia",
    "Korea",
    "Hong Kong",
    "Croatia",
    "Unknown",
})

REGION_TRANSLATIONS = {
    "Tr": "International",
}

LANGUAGE_CODES = frozenset({
    "En", "En-GB", "En-US", "Fr", "De", "It", 
    "Es", "Es-XL", "Ga", "Nl", "Sv", "No", "Da", 
    "Fi", "Pl", "Ru", "Ar", "Ja", "Ko", "Cs", "Hu", 
    "Hr", "Ca", "El", "Sl", "Sk", "Pt", "Pt-BR", 
    "He", "Ro", "Bg", "Uk", "Sr", "Lt", "Lv", "Et",
    "Id", "Ms", "Th", "Vi", "Zh", "Zh-Hant", "Zh-Hans"
})

DEMO_PHRASES = frozenset({
    "magazine demo",
    "interactive cd sampler",
    "playstation underground",
    "sega channel",
    "xbox exhibition disc",
    "jampack",
    "playable demo",
    "sampler",
    "action replay ultimate codes",
    "kiosk disc",
    "official playstation magazine",
    "interactive multi-game demo disc",
    "promotional disc",
    "bonus disc",
    "teaser disc",
    "playable teaser",
    "trial edition",
    "demo disc",
    "virtual drive"
})

DEVELOPMENT_KEYWORDS = frozenset({
    "beta",
    "proto",
    "prototype",
    "debug",
    "alpha",
    "earlier",
    "unstable"
})

PORT_PHRASES = frozenset({
    # Virtual Console
    "virtual console",
    "wii virtual console",
    "wii u virtual console",
    "usa wii virtual console",
    "3ds virtual console",

    # Subscription services
    "switch online",

    #Store Exclusives
    "best buy exclusive",
    "blockbuster flash rom",
    "nintendo power mail-order",
    "target exclusive",
    "toys'r'us",
    "toys'r'us exclusive",
    "walmart edition",
    "walmart exclusive",

    # Mini consoles
    "classic mini",
    "genesis mini",
    "genesis mini 2",
    "mega drive mini",
    "mega drive mini 2",
    "e-Reader",

    # Collections / compilations
    "collection",
    "anthology",
    "archives",
    "classic collection",
    "retro collection",

    "8-bit adventure anthology - volume i",
    "activision anthology - remix edition",
    "atari anthology",
    "atari lynx collection 1",
    "bomberman collection",
    "capcom classics mini mix",
    "castlevania advance collection",
    "castlevania anniversary collection",
    "collection of mana",
    "collection of saga",
    "contra anniversary collection",
    "cowabunga collection",
    "darius cozmic collection",
    "darius cozmic revelation",
    "disney classic games",
    "early days collection",
    "kirby's dream collection - special edition",
    "konami collector's series",
    "marvel maximum collection",
    "mega man battle network legacy collection",
    "mega man legacy collection",
    "mega man x collection",
    "mega man x legacy collection",
    "metal gear solid collection",
    "namco museum archives vol 1",
    "namco museum archives vol 2",
    "namcot collection",
    "ninja jajamaru retro collection",
    "qubyte classics",
    "retro collection",
    "sega classic collection",
    "snk 40th anniversary collection",
    "sonic classic collection",
    "sonic compilation ~ sonic classics",
    "sonic mega collection",
    "super mario all-stars - 25th anniversary",
    "the cowabunga collection",
    "the disney afternoon collection",
    "toaplan arcade garage",
    "zelda collection",

    # Alternate commercial rereleases
    "classic series",
    "evercade",

    # Modern storefront releases
    "gog",
    "steam",

    # Plug-and-play or dedicated hardware rereleases
    "mega drive playtv",
    "sega gopher",
    "retro-bit generations",
    "modretro chromatic",
})


# =============================================================================
# REGEX COMPILING
# =============================================================================

# Regex to identify a tag
TAG_REGEX = re.compile(r"\((.*?)\)")

# Regex to split off game name from tags
GAME_TAG_REGEX = re.compile(r"\s*\(")

# Regex to identify translation tags
TRANSLATION_REGEX = re.compile(
    r"T-([A-Za-z]{2}(?:-[A-Za-z]{2})?)",
    re.IGNORECASE
)

# Regex to identify "Tr" transaltions
TR_REGEX = re.compile(
    r"tr\d*",
    re.IGNORECASE
)

# Regex to identify demo tags
DEMO_TAG_REGEX = re.compile(
    r"\b(demos?|trial|virtual drive|promo|kiosk|sample|previews?|taikenban)\b",
    re.IGNORECASE
)

# Regex to identify revision tags
REVISION_REGEX = re.compile(
    r"""
    ^
    (
        Rev(?:ision)?\s+[A-Za-z0-9.-]+ |
        Ver\.?\s*[A-Za-z0-9.-]+ |
        Version\s+[A-Za-z0-9.-]+ |
        v\d[\w.-]* |
        Build\s+[A-Za-z0-9.-]+ |
        build\s+[A-Za-z0-9.-]+ |
        Final(?:\s+(?:Cut|Version))? |
        Stable |
        Later
    )
    $
    """,
    re.IGNORECASE | re.VERBOSE
)

# Regex to identify disc number
DISC_REGEX = re.compile(
    r"Disc\s+(\d+)",
    re.IGNORECASE
)

# Regex to clean game name
CLEAN_GAME_PUNCTUATION_REGEX = re.compile(
    r"[`\[\]\{\}<>~^|\\_]"
)

# Regex to clean multiple spaces
MULTIPLE_SPACE_REGEX = re.compile(
    r"\s+"
)

# Regex to separate game names with . separators
SEPARATOR_DOT_REGEX = re.compile(
    r"\s*\.\s*"
)

# Regex to separate game names with - separators
SEPARATOR_HYPHEN_REGEX = re.compile(
    r"\s+-\s+"
)

# Revision regex
REVISION_REV_REGEX = re.compile(
    r"\brev\s*([a-z]+|\d+)",
    re.IGNORECASE
)

# Version regex
REVISION_VERSION_REGEX = re.compile(
    r"(?:v|ver\.?|version\s*)\s*(\d+(?:\.\d+)*)",
    re.IGNORECASE
)