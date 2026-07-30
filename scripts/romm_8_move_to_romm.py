from pathlib import Path
import shutil
import tempfile
import zipfile

import py7zr

from config import ARCHIVE_DIR, ROM_DIR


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
# CONSOLES TO PROCESS
# =========================================================
#
# Only consoles listed here will be processed.
#
# Change this list when you want to process a different
# batch of consoles.
#

CONSOLES_TO_PROCESS = [
    "Atari 2600",
    "Atari 5200",
    "Atari 7800",
]


# =========================================================
# SETTINGS
# =========================================================

SUPPORTED_ARCHIVES = {
    ".zip",
    ".7z",
}


# =========================================================
# ARCHIVE EXTRACTION
# =========================================================

def extract_archive(archive_path, extract_dir):
    """
    Extract a ZIP or 7Z archive into extract_dir.
    """

    extension = archive_path.suffix.lower()

    if extension == ".zip":

        with zipfile.ZipFile(
            archive_path,
            "r"
        ) as archive:

            archive.extractall(
                extract_dir
            )

    elif extension == ".7z":

        with py7zr.SevenZipFile(
            archive_path,
            mode="r"
        ) as archive:

            archive.extractall(
                path=extract_dir
            )

    else:

        raise ValueError(
            f"Unsupported archive format: "
            f"{archive_path.suffix}"
        )


# =========================================================
# GET EXTRACTED CONTENTS
# =========================================================

def get_extracted_contents(extract_dir):
    """
    Return the direct children of the extraction directory.
    """

    return list(
        extract_dir.iterdir()
    )


# =========================================================
# MOVE EXTRACTED CONTENTS
# =========================================================

def move_extracted_contents(
    extract_dir,
    destination_dir
):
    """
    Move extracted archive contents while preserving
    directory structures.

    Single file:
        Move directly into destination_dir.

    Single directory:
        Move the entire directory into destination_dir.

    Multiple files/directories:
        Move each item into destination_dir.

    Existing files and directories are never overwritten.

    Returns:
        True if content was successfully moved.
        False if nothing was moved.
    """

    contents = get_extracted_contents(
        extract_dir
    )

    if not contents:

        print(
            "  WARNING: Archive contained no files."
        )

        return False

    # -----------------------------------------------------
    # SINGLE EXTRACTED ITEM
    # -----------------------------------------------------

    if len(contents) == 1:

        source = contents[0]

        destination = (
            destination_dir
            / source.name
        )

        if destination.exists():

            print(
                f"  SKIP: Destination already exists: "
                f"{destination.name}"
            )

            return True

        shutil.move(
            str(source),
            str(destination)
        )

        if source.is_dir():

            print(
                f"  MOVED DIRECTORY: "
                f"{source.name}"
            )

        else:

            print(
                f"  MOVED FILE: "
                f"{source.name}"
            )

        return True

    # -----------------------------------------------------
    # MULTIPLE EXTRACTED ITEMS
    # -----------------------------------------------------

    moved_count = 0

    for source in contents:

        destination = (
            destination_dir
            / source.name
        )

        if destination.exists():

            print(
                f"  SKIP: Destination already exists: "
                f"{destination.name}"
            )

            continue

        shutil.move(
            str(source),
            str(destination)
        )

        if source.is_dir():

            print(
                f"  MOVED DIRECTORY: "
                f"{source.name}"
            )

        else:

            print(
                f"  MOVED FILE: "
                f"{source.name}"
            )

        moved_count += 1

    return moved_count > 0


# =========================================================
# PROCESS SINGLE ARCHIVE
# =========================================================

def process_archive(
    archive_path,
    destination_dir
):
    """
    Extract and move a single archive.

    The archive is deleted only after the extracted
    contents have been successfully moved.

    If extraction or moving fails, the archive is retained.
    """

    print()
    print(
        f"Processing: "
        f"{archive_path.name}"
    )

    print(
        f"Destination: "
        f"{destination_dir}"
    )

    destination_dir.mkdir(
        parents=True,
        exist_ok=True
    )

    with tempfile.TemporaryDirectory(
        prefix="rom_extract_"
    ) as temp_dir:

        temp_path = Path(
            temp_dir
        )

        # -------------------------------------------------
        # EXTRACT
        # -------------------------------------------------

        try:

            print(
                "  Extracting..."
            )

            extract_archive(
                archive_path,
                temp_path
            )

            print(
                "  Extraction complete."
            )

        except Exception as error:

            print(
                f"  ERROR: Failed to extract "
                f"{archive_path.name}: "
                f"{error}"
            )

            return False

        # -------------------------------------------------
        # MOVE
        # -------------------------------------------------

        try:

            move_success = (
                move_extracted_contents(
                    temp_path,
                    destination_dir
                )
            )

        except Exception as error:

            print(
                f"  ERROR: Failed to move "
                f"extracted contents: "
                f"{error}"
            )

            return False

        # -------------------------------------------------
        # CHECK MOVE
        # -------------------------------------------------

        if not move_success:

            print(
                "  WARNING: Nothing was moved. "
                "Archive will NOT be deleted."
            )

            return False

        # -------------------------------------------------
        # DELETE ARCHIVE
        # -------------------------------------------------

        try:

            archive_path.unlink()

            print(
                f"  DELETED ARCHIVE: "
                f"{archive_path.name}"
            )

        except Exception as error:

            print(
                f"  ERROR: Contents were moved, "
                f"but failed to delete archive: "
                f"{error}"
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
            f"SKIP: No destination mapping for "
            f"system '{system_name}'"
        )

        return

    destination_folder = (
        CONSOLE_FOLDER_MAP[
            system_name
        ]
    )

    destination_dir = (
        Path(ROM_DIR)
        / destination_folder
    )

    print()
    print(
        "=" * 60
    )

    print(
        f"SYSTEM: "
        f"{system_name}"
    )

    print(
        f"SOURCE: "
        f"{source_dir}"
    )

    print(
        f"DESTINATION: "
        f"{destination_dir}"
    )

    print(
        "=" * 60
    )

    archives = [

        file

        for file in source_dir.iterdir()

        if (
            file.is_file()
            and file.suffix.lower()
            in SUPPORTED_ARCHIVES
        )

    ]

    if not archives:

        print(
            "No archives found."
        )

        return

    successful = 0
    failed = 0

    for archive_path in sorted(
        archives
    ):

        if process_archive(
            archive_path,
            destination_dir
        ):

            successful += 1

        else:

            failed += 1

    print()

    print(
        f"Finished {system_name}: "
        f"{successful} successful, "
        f"{failed} failed"
    )


# =========================================================
# MAIN
# =========================================================

def main():

    archive_root = Path(
        ARCHIVE_DIR
    )

    # -----------------------------------------------------
    # VALIDATE ARCHIVE DIRECTORY
    # -----------------------------------------------------

    if not archive_root.exists():

        print(
            f"ERROR: Archive directory "
            f"does not exist:\n"
            f"{archive_root}"
        )

        return

    # -----------------------------------------------------
    # DISPLAY RUN CONFIGURATION
    # -----------------------------------------------------

    print(
        "=" * 60
    )

    print(
        "ROM EXTRACTION AND MIGRATION"
    )

    print(
        "=" * 60
    )

    print(
        f"Archive directory: "
        f"{archive_root}"
    )

    print(
        f"ROM directory:     "
        f"{ROM_DIR}"
    )

    print()

    print(
        "Consoles selected for this run:"
    )

    for console in CONSOLES_TO_PROCESS:

        destination_folder = CONSOLE_FOLDER_MAP.get(
            console,
            "INVALID MAPPING"
        )

        print(
            f"  - {console} -> {destination_folder}"
        )

    print(
        "=" * 60
    )

    # -----------------------------------------------------
    # VALIDATE CONSOLE LIST
    # -----------------------------------------------------

    invalid_consoles = [

        console

        for console in CONSOLES_TO_PROCESS

        if console not in CONSOLE_FOLDER_MAP

    ]

    if invalid_consoles:

        print()

        print(
            "ERROR: The following consoles do not "
            "exist in CONSOLE_FOLDER_MAP:"
        )

        for console in invalid_consoles:

            print(
                f"  - {console}"
            )

        print()

        print(
            "Nothing was processed."
        )

        return

    # -----------------------------------------------------
    # PROCESS SELECTED CONSOLES
    # -----------------------------------------------------

    for system_name in CONSOLES_TO_PROCESS:

        source_dir = (
            archive_root
            / system_name
        )

        # -----------------------------------------------
        # SOURCE DIRECTORY DOES NOT EXIST
        # -----------------------------------------------

        if not source_dir.exists():

            print()

            print(
                f"SKIP: Source directory does not exist: "
                f"{source_dir}"
            )

            continue

        # -----------------------------------------------
        # SOURCE IS NOT A DIRECTORY
        # -----------------------------------------------

        if not source_dir.is_dir():

            print()

            print(
                f"WARNING: Expected directory but found "
                f"something else: "
                f"{source_dir}"
            )

            continue

        # -----------------------------------------------
        # PROCESS SYSTEM
        # -----------------------------------------------

        process_system(
            system_name,
            source_dir
        )

    # -----------------------------------------------------
    # COMPLETE
    # -----------------------------------------------------

    print()

    print(
        "=" * 60
    )

    print(
        "PROCESSING COMPLETE"
    )

    print(
        "=" * 60
    )


if __name__ == "__main__":
    main()