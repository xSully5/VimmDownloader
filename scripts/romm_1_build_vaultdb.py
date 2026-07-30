import os
import sqlite3
import time
from logger import setup_logging
from pathlib import Path

from config import (
    ROM_DIR,
    MASTER_VAULT_DB,
    VAULT_DB,
    CONSOLE_FOLDER_MAP,
)


# ---------------------------------------------------------
# CONFIGURATION
# ---------------------------------------------------------

NEW_VAULT_ID_START = 1000000


# ---------------------------------------------------------
# BUILD REVERSE CONSOLE MAP
# ---------------------------------------------------------

# CONSOLE_FOLDER_MAP:
#
#     "Nintendo": "nes"
#     "Super Nintendo": "snes"
#
# Reverse map:
#
#     "nes": "Nintendo"
#     "snes": "Super Nintendo"
#
# This allows the Archive folder name to be translated
# into the system name used by the master vault database.

ROMM_FOLDER_TO_SYSTEM = {
    folder_name.casefold(): system_name
    for system_name, folder_name in CONSOLE_FOLDER_MAP.items()
}


# ---------------------------------------------------------
# NAME NORMALIZATION
# ---------------------------------------------------------

def normalize_name(name):
    """
    Remove the file extension from a filename.

    Examples:
        Game.zip  -> Game
        Game.iso  -> Game
        Game.7z   -> Game
    """
    return Path(name).stem


# ---------------------------------------------------------
# TRANSLATE ROMM FOLDER TO SYSTEM NAME
# ---------------------------------------------------------

def get_system_name(folder_name):
    """
    Translate a ROMM folder name into the corresponding
    Vimm's system name.

    Example:
        nes  -> Nintendo
        snes -> Super Nintendo
        n64  -> Nintendo 64
    """

    return ROMM_FOLDER_TO_SYSTEM.get(
        folder_name.casefold()
    )


# ---------------------------------------------------------
# LOAD MASTER VAULT LOG
# ---------------------------------------------------------

def load_master_vault_log():
    """
    Load the master vault_log into a lookup dictionary.

    Matching uses:
        system
        filename without extension
    """

    conn = sqlite3.connect(MASTER_VAULT_DB)

    rows = conn.execute("""
        SELECT vault_id, system, filename
        FROM master_vault_log
    """).fetchall()

    conn.close()

    lookup = {}

    for vault_id, system, filename in rows:

        if not system or not filename:
            continue

        key = (
            system.casefold(),
            normalize_name(filename).casefold()
        )

        lookup.setdefault(key, []).append(
            (
                vault_id,
                system,
                filename
            )
        )

    return lookup


# ---------------------------------------------------------
# SCAN ARCHIVE
# ---------------------------------------------------------

def scan_archive():
    """
    Scan the Archive.

    Supported structures:

        Archive/
            nes/
                Game.zip

    OR:

        Archive/
            nes/
                Game/
                    Game.iso

    The ROMM folder name is translated into the Vimm's
    system name using CONSOLE_FOLDER_MAP.

    For a direct file:
        Match name = filename without extension
        Output filename = actual filename

    For a game folder:
        Match name = game folder name
        Output filename = first file found inside folder
    """

    archive_path = Path(ROM_DIR)

    games = []

    for system_dir in archive_path.iterdir():

        if not system_dir.is_dir():
            continue

        # -------------------------------------------------
        # TRANSLATE ROMM FOLDER NAME TO VIMM SYSTEM NAME
        # -------------------------------------------------

        romm_folder_name = system_dir.name

        system = get_system_name(
            romm_folder_name
        )

        if not system:

            print(
                f"WARNING: No system mapping found for "
                f"ROMM folder: {romm_folder_name}"
            )

            continue

        print(
            f"Scanning ROMM folder: "
            f"{romm_folder_name} "
            f"-> {system}"
        )

        for item in system_dir.iterdir():

            # -------------------------------------------------
            # DIRECT FILE
            # -------------------------------------------------

            if item.is_file():

                match_name = normalize_name(
                    item.name
                )

                games.append(
                    {
                        "system": system,
                        "match_name": match_name,
                        "filename": item.name,
                    }
                )

            # -------------------------------------------------
            # GAME SUBFOLDER
            # -------------------------------------------------

            elif item.is_dir():

                match_name = item.name

                files = [
                    file
                    for file in item.rglob("*")
                    if file.is_file()
                ]

                if not files:

                    print(
                        f"WARNING: No files found in "
                        f"game folder: {item}"
                    )

                    continue

                actual_file = files[0]

                games.append(
                    {
                        "system": system,
                        "match_name": match_name,
                        "filename": actual_file.name,
                    }
                )

    return games


# ---------------------------------------------------------
# CREATE OUTPUT DATABASE
# ---------------------------------------------------------

def create_output_database(rows):

    if os.path.exists(VAULT_DB):
        os.remove(VAULT_DB)

    conn = sqlite3.connect(VAULT_DB)

    # This exactly matches the downloader's database schema.
    conn.execute("""
        CREATE TABLE IF NOT EXISTS vault_log (
            vault_id INTEGER PRIMARY KEY,
            system TEXT,
            status TEXT,
            filename TEXT,
            checked_at DATETIME DEFAULT CURRENT_TIMESTAMP
        )
    """)

    conn.executemany("""
        INSERT INTO vault_log (
            vault_id,
            system,
            status,
            filename
        )
        VALUES (?, ?, ?, ?)
    """, rows)

    conn.commit()
    conn.close()


# ---------------------------------------------------------
# MAIN
# ---------------------------------------------------------

def main():

    archive_dir = Path(
        ROM_DIR
    )

    # -----------------------------------------------------
    # VALIDATE ARCHIVE
    # -----------------------------------------------------

    if not archive_dir.exists():

        print(
            f"ERROR: Archive folder does not exist: "
            f"{archive_dir}"
        )

        return

    if not archive_dir.is_dir():

        print(
            f"ERROR: Archive path is not a directory: "
            f"{archive_dir}"
        )

        return

    # -----------------------------------------------------
    # VALIDATE MASTER DATABASE
    # -----------------------------------------------------

    if not os.path.exists(MASTER_VAULT_DB):

        print(
            f"ERROR: Master database does not exist: "
            f"{MASTER_VAULT_DB}"
        )

        return

    # -----------------------------------------------------
    # LOAD MASTER DATABASE
    # -----------------------------------------------------

    print(
        "Loading master vault_log..."
    )

    master_lookup = load_master_vault_log()

    master_count = sum(
        len(rows)
        for rows in master_lookup.values()
    )

    print(
        f"Loaded {master_count} master records."
    )

    # -----------------------------------------------------
    # SCAN ARCHIVE
    # -----------------------------------------------------

    print(
        f"Scanning archive: {archive_dir}"
    )

    archive_games = scan_archive()

    print(
        f"Found {len(archive_games)} games."
    )

    # -----------------------------------------------------
    # MATCH GAMES
    # -----------------------------------------------------

    output_rows = []

    matched_count = 0
    unmatched_count = 0

    next_new_vault_id = NEW_VAULT_ID_START

    used_vault_ids = set()

    for game in archive_games:

        system = game["system"]
        match_name = game["match_name"]
        filename = game["filename"]

        key = (
            system.casefold(),
            normalize_name(
                match_name
            ).casefold()
        )

        matches = master_lookup.get(
            key
        )

        # -------------------------------------------------
        # MATCH FOUND
        # -------------------------------------------------

        if matches:

            original_vault_id = matches[0][0]

            if original_vault_id in used_vault_ids:

                print(
                    f"WARNING: Vault ID "
                    f"{original_vault_id} already used."
                )

                continue

            vault_id = original_vault_id

            matched_count += 1

            print(
                f"MATCH: [{system}] "
                f"{match_name} "
                f"-> Vault ID {vault_id}"
            )

        # -------------------------------------------------
        # NO MATCH
        # -------------------------------------------------

        else:

            while next_new_vault_id in used_vault_ids:

                next_new_vault_id += 1

            vault_id = next_new_vault_id

            next_new_vault_id += 1

            unmatched_count += 1

            print(
                f"NEW: [{system}] "
                f"{match_name} "
                f"-> Vault ID {vault_id}"
            )

        # -------------------------------------------------
        # ADD RECORD
        # -------------------------------------------------

        output_rows.append(
            (
                vault_id,
                system,
                "downloaded",
                filename
            )
        )

        used_vault_ids.add(
            vault_id
        )

    # -----------------------------------------------------
    # CREATE OUTPUT DATABASE
    # -----------------------------------------------------

    print()
    print(
        "Creating vault.db..."
    )

    create_output_database(
        output_rows
    )

    # -----------------------------------------------------
    # SUMMARY
    # -----------------------------------------------------

    print()
    print(
        "=" * 60
    )

    print(
        "COMPLETE"
    )

    print(
        "=" * 60
    )

    print(
        f"Archive games found : "
        f"{len(archive_games)}"
    )

    print(
        f"Matched to master   : "
        f"{matched_count}"
    )

    print(
        f"New Vault IDs       : "
        f"{unmatched_count}"
    )

    print(
        f"Database created    : "
        f"{VAULT_DB}"
    )

    print(
        "=" * 60
    )


if __name__ == "__main__":
    # Configure the application's logging system before starting the run.
    setup_logging()

    # Record the total execution time for the complete script.
    start_time = time.perf_counter()

    main()

    end_time = time.perf_counter()

    elapsed = end_time - start_time

    # Convert the total runtime from seconds into HH:MM:SS format.
    hours, remainder = divmod(elapsed, 3600)
    minutes, seconds = divmod(remainder, 60)

    print()
    print(
        f"Total runtime: "
        f"{int(hours):02d}:{int(minutes):02d}:{seconds:05.2f}"
    )