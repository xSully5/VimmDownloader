from pathlib import Path
import subprocess
import zipfile

from config import (
    ARCHIVE_DIR,
    ROM_DIR,
    CONSOLES_FILE,
)


# =========================================================
# CONSOLE -> ROMM FOLDER MAPPING
# =========================================================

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


# =========================================================
# SETTINGS
# =========================================================

SUPPORTED_ARCHIVES = {
    ".zip",
    ".7z",
}


# =========================================================
# LOAD CONSOLES TO PROCESS
# =========================================================

def load_consoles_to_process():
    """
    Load the list of consoles to process from consoles.txt.
    """

    if not CONSOLES_FILE.exists():
        raise FileNotFoundError(
            f"Console list not found: {CONSOLES_FILE}"
        )

    consoles = []

    with CONSOLES_FILE.open(
        "r",
        encoding="utf-8"
    ) as file:

        for line in file:
            console = line.strip()

            if not console or console.startswith("#"):
                continue

            consoles.append(console)

    return consoles


# =========================================================
# ARCHIVE EXTRACTION
# =========================================================

def extract_archive(
    archive_path,
    destination_dir
):
    """
    Extract ZIP or 7Z archive directly into destination_dir.
    Existing files are preserved.
    """

    extension = archive_path.suffix.lower()

    if extension == ".zip":

        with zipfile.ZipFile(
            archive_path,
            "r"
        ) as archive:

            for member in archive.infolist():

                destination = (
                    destination_dir
                    / member.filename
                )

                if destination.exists():
                    continue

                if member.is_dir():

                    destination.mkdir(
                        parents=True,
                        exist_ok=True
                    )

                else:

                    destination.parent.mkdir(
                        parents=True,
                        exist_ok=True
                    )

                    with archive.open(member) as source, open(destination, "wb") as target:
                        target.write(source.read())

    elif extension == ".7z":

        result = subprocess.run(
            [
                "7z",
                "x",
                str(archive_path),
                f"-o{destination_dir}",
                "-aos",
                "-y",
            ],
            capture_output=True,
            text=True
        )

        if result.returncode != 0:

            raise RuntimeError(
                result.stderr
            )

    else:

        raise ValueError(
            f"Unsupported archive format: {archive_path.suffix}"
        )


# =========================================================
# PROCESS SINGLE ARCHIVE
# =========================================================

def process_archive(
    archive_path,
    destination_dir
):
    """
    Extract archive directly into destination.
    Delete archive only after successful extraction.
    """

    print()
    print(f"Processing: {archive_path.name}")
    print(f"Destination: {destination_dir}")

    destination_dir.mkdir(
        parents=True,
        exist_ok=True
    )

    try:

        print("  Extracting...")

        extract_archive(
            archive_path,
            destination_dir
        )

        print("  Extraction complete.")

    except Exception as error:

        print(
            f"  ERROR: Failed to extract {archive_path.name}: {error}"
        )

        return False

    try:

        archive_path.unlink()

        print(
            f"  DELETED ARCHIVE: {archive_path.name}"
        )

    except Exception as error:

        print(
            f"  ERROR deleting archive: {error}"
        )

        return False

    return True


# =========================================================
# PROCESS SYSTEM FOLDER
# =========================================================

def process_system(
    system_name,
    source_dir
):
    """
    Process all supported archives in a system directory.
    """

    if system_name not in CONSOLE_FOLDER_MAP:

        print(
            f"SKIP: No destination mapping for '{system_name}'"
        )

        return

    destination_dir = (
        Path(ROM_DIR)
        / CONSOLE_FOLDER_MAP[system_name]
    )

    print()
    print("=" * 60)
    print(f"SYSTEM: {system_name}")
    print(f"SOURCE: {source_dir}")
    print(f"DESTINATION: {destination_dir}")
    print("=" * 60)

    archives = [
        file
        for file in source_dir.iterdir()
        if (
            file.is_file()
            and file.suffix.lower() in SUPPORTED_ARCHIVES
        )
    ]

    if not archives:

        print("No archives found.")
        return

    successful = 0
    failed = 0

    for archive_path in sorted(archives):

        if process_archive(
            archive_path,
            destination_dir
        ):

            successful += 1

        else:

            failed += 1

    print(
        f"Finished {system_name}: "
        f"{successful} successful, "
        f"{failed} failed"
    )


# =========================================================
# MAIN
# =========================================================

def main():

    try:

        consoles_to_process = load_consoles_to_process()

    except Exception as error:

        print(
            f"ERROR: Failed to load console list: {error}"
        )

        return

    if not consoles_to_process:

        print(
            "ERROR: No consoles selected for processing."
        )

        return

    archive_root = Path(
        ARCHIVE_DIR
    )

    if not archive_root.exists():

        print(
            f"ERROR: Archive directory does not exist: {archive_root}"
        )

        return

    for system_name in consoles_to_process:

        source_dir = (
            archive_root
            / system_name
        )

        if not source_dir.exists():

            print(
                f"SKIP: Source directory does not exist: {source_dir}"
            )

            continue

        process_system(
            system_name,
            source_dir
        )

    print()
    print("=" * 60)
    print("PROCESSING COMPLETE")
    print("=" * 60)


if __name__ == "__main__":
    main()