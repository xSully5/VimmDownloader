import os
import sqlite3
import re
import csv
import hashlib
import zipfile
import time

from logger import setup_logging

from config import (
    VAULT_DB,
    ROM_HASH_DB,
    ROM_DIR,
    REGIONS,
    REGION_TRANSLATIONS,
    LANGUAGE_CODES,
    DEMO_PHRASES,
    DEVELOPMENT_KEYWORDS,
    PORT_PHRASES,

    TAG_REGEX,
    GAME_TAG_REGEX,
    TRANSLATION_REGEX,
    TR_REGEX,
    DEMO_TAG_REGEX,
    REVISION_REGEX,
    DISC_REGEX,
    CLEAN_GAME_PUNCTUATION_REGEX,
    MULTIPLE_SPACE_REGEX,
    SEPARATOR_DOT_REGEX,
    SEPARATOR_HYPHEN_REGEX,
)


# =============================================================================
# DATABASE SETUP
# =============================================================================

def ensure_columns(conn):
    '''
    Ensure that all required metadata columns exist in the vault_log table.

    This function checks the current vault_log schema and adds any missing
    columns required by the ROM inventory processing script.

    Existing columns are left unchanged.

    Args:
        conn: Active SQLite connection to the Vault database.
    '''
    cursor = conn.cursor()

    # Retrieve the names of all columns currently present in vault_log.
    existing_columns = {
        row[1]
        for row in cursor.execute("PRAGMA table_info(vault_log)")
    }

    # Define all columns required by this script and their SQLite data types.
    columns_to_add = {
        "filepath": "TEXT",
        "file_size_bytes": "INTEGER",
        "Game": "TEXT",
        "disc": "TEXT",
        "revision": "TEXT",
        "regions": "TEXT",
        "languages": "TEXT",
        "demo": "TEXT",
        "beta": "TEXT",
        "port": "TEXT",
        "tag_count": "INTEGER",
        "english": "TEXT",
        "has_retro_achievements": "TEXT",
        "missing": "TEXT",
    }

    # Add any required columns that are not already present in the table.
    for column, datatype in columns_to_add.items():
        if column not in existing_columns:
            print(f"Adding column: {column}")

            cursor.execute(
                f"ALTER TABLE vault_log ADD COLUMN {column} {datatype}"
            )

    conn.commit()


# =============================================================================
# FILENAME PARSING
# =============================================================================

def parse_filename(filename):
    '''
    Parse a ROM filename into its game name and metadata.

    The filename is first analyzed for its game name and bracketed tags.
    The tags are then categorized into regions, languages, disc information,
    demo status, development/beta information, revisions, ports, and
    uncategorized tag counts.

    Demo detection is performed a second time using the complete filename
    when the tag parser did not already identify the file as a demo.

    Args:
        filename: The ROM filename to parse.

    Returns:
        A tuple containing:
            - Game name
            - Disc identifier
            - Demo status
            - Beta/development tag
            - Revision
            - Port/rerelease tag
            - Regions
            - Languages
            - Uncategorized tag count
    '''
    game_name = get_game_name(filename)

    # Extract all individual tags from the filename.
    parts = get_tag_parts(filename)

    # Categorize the extracted tags into their respective metadata fields.
    (
        regions,
        languages,
        disc,
        demo,
        beta,
        revision,
        port,
        tag_count,
    ) = extract_tag_metadata(parts)

    # If the tag parser did not identify a demo, perform a broader filename
    # search for known demo phrases.
    if demo != "yes":
        demo = detect_demo(filename)

    return (
        game_name,
        disc,
        demo,
        beta,
        revision,
        port,
        regions,
        languages,
        tag_count,
    )


def get_game_name(filename):
    '''
    Extract the base game name from a ROM filename.

    The file extension is removed first. GAME_TAG_REGEX is then used to
    identify where the game title ends and the metadata/tag section begins.

    The resulting game title is passed through clean_game_name() to remove
    download-related punctuation and normalize spacing.

    Args:
        filename: The ROM filename.

    Returns:
        The cleaned game title.
    '''
    # Remove the file extension from the filename.
    name = os.path.splitext(filename)[0]

    # Keep only the portion of the filename before the first recognized tag.
    game = GAME_TAG_REGEX.split(name, maxsplit=1)[0]

    return clean_game_name(game)


def clean_game_name(name):
    '''
    Clean punctuation and spacing from a parsed game name.

    Certain punctuation characters are treated as separators commonly
    introduced by ROM naming conventions. They are replaced or removed
    according to the configured regular expressions.

    If the name contains none of the characters requiring cleanup and does
    not contain multiple consecutive spaces, the original name is returned
    after trimming leading and trailing whitespace.

    Args:
        name: Raw game name extracted from the filename.

    Returns:
        A cleaned and normalized game name.
    '''
    # Avoid unnecessary regex processing when the name is already clean.
    if not any(c in name for c in "`[]{}<>~^|\\._-") and "  " not in name:
        return name.strip()

    # Normalize common separator characters to spaces.
    name = SEPARATOR_DOT_REGEX.sub(" ", name)
    name = SEPARATOR_HYPHEN_REGEX.sub(" ", name)

    # Remove remaining unwanted punctuation.
    name = CLEAN_GAME_PUNCTUATION_REGEX.sub("", name)

    # Collapse multiple consecutive spaces into a single space.
    name = MULTIPLE_SPACE_REGEX.sub(" ", name)

    return name.strip()


# =============================================================================
# TAG EXTRACTION
# =============================================================================

def get_tag_parts(filename):
    '''
    Extract individual metadata tags from a ROM filename.

    TAG_REGEX identifies groups of tags, while plus signs and commas are
    treated as separators between individual tag values.

    Args:
        filename: The ROM filename to inspect.

    Returns:
        A list containing each individual tag with surrounding whitespace
        removed.
    '''
    tags = TAG_REGEX.findall(filename)

    parts = []

    # Split each matched tag group into individual tag values.
    for tag in tags:
        parts.extend(
            x.strip()
            for x in tag.replace("+", ",").split(",")
        )

    return parts


def extract_tag_metadata(parts):
    '''
    Categorize ROM filename tags into structured metadata fields.

    Tags are processed in order and classified as:
        - Regions
        - Languages
        - Translation languages
        - Translation markers
        - Explicit English language markers
        - Disc numbers
        - Demos
        - Development/beta versions
        - Revisions
        - Ports/rereleases
        - Uncategorized tags

    Duplicate regions and languages are ignored.

    Args:
        parts: List of individual filename tags.

    Returns:
        A tuple containing:
            - Comma-separated regions
            - Comma-separated languages
            - Disc identifier
            - Demo status
            - Development/beta tag
            - Revision
            - Port/rerelease tag
            - Number of uncategorized tags
    '''
    regions = []
    languages = []

    disc = None
    demo = None
    beta = None
    revision = None
    port = None

    # Count tags that do not match any recognized metadata category.
    tag_count = 0

    for part in parts:
        lower = part.lower()

        # ---------------------------------------------------------------------
        # REGION
        # ---------------------------------------------------------------------
        if part in REGIONS:
            region = REGION_TRANSLATIONS.get(part, part)

            # Prevent the same region from being recorded more than once.
            if region not in regions:
                regions.append(region)

        # ---------------------------------------------------------------------
        # LANGUAGE
        # ---------------------------------------------------------------------
        elif part in LANGUAGE_CODES:
            # Prevent duplicate language entries.
            if part not in languages:
                languages.append(part)

        # ---------------------------------------------------------------------
        # TRANSLATION LANGUAGE
        # ---------------------------------------------------------------------
        # Match tags such as T-En, T-Fr, etc. and convert the language code
        # into the standard title-case format used by LANGUAGE_CODES.
        elif TRANSLATION_REGEX.fullmatch(part):
            lang = TRANSLATION_REGEX.fullmatch(part).group(1).title()

            if lang in LANGUAGE_CODES and lang not in languages:
                languages.append(lang)

        # ---------------------------------------------------------------------
        # TRANSLATION MARKER
        # ---------------------------------------------------------------------
        # Tr, Tr1, and Tr2 are treated as indicating an English translation.
        elif TR_REGEX.fullmatch(part):
            if "En" not in languages:
                languages.append("En")

        # ---------------------------------------------------------------------
        # EXPLICIT ENGLISH LANGUAGE
        # ---------------------------------------------------------------------
        elif "english" in lower:
            if "En" not in languages:
                languages.append("En")

        # ---------------------------------------------------------------------
        # DISC NUMBER
        # ---------------------------------------------------------------------
        elif DISC_REGEX.fullmatch(part):
            disc = part

        # ---------------------------------------------------------------------
        # DEMO
        # ---------------------------------------------------------------------
        elif DEMO_TAG_REGEX.search(part) or any(
            phrase in lower for phrase in DEMO_PHRASES
        ):
            demo = "yes"

        # ---------------------------------------------------------------------
        # DEVELOPMENT / BETA
        # ---------------------------------------------------------------------
        elif any(
            keyword in lower
            for keyword in DEVELOPMENT_KEYWORDS
        ):
            # Keep the first development/beta tag encountered.
            if beta is None:
                beta = part

        # ---------------------------------------------------------------------
        # REVISION
        # ---------------------------------------------------------------------
        elif REVISION_REGEX.fullmatch(part):
            # Keep the first revision tag encountered.
            if revision is None:
                revision = part

        # ---------------------------------------------------------------------
        # PORT / RERELEASE
        # ---------------------------------------------------------------------
        elif any(
            phrase in lower
            for phrase in PORT_PHRASES
        ):
            # Keep the first port/rerelease tag encountered.
            if port is None:
                port = part

        # ---------------------------------------------------------------------
        # UNCATEGORIZED TAG
        # ---------------------------------------------------------------------
        else:
            tag_count += 1

    return (
        ",".join(regions) if regions else None,
        ",".join(languages) if languages else None,
        disc,
        demo,
        beta,
        revision,
        port,
        tag_count,
    )


# =============================================================================
# LANGUAGE DETECTION
# =============================================================================

def detect_english(languages):
    '''
    Determine whether English is present in the language list.

    Games without any detected language information are assumed to contain
    English. Otherwise, the language list is checked for a language code
    beginning with "En".

    Args:
        languages: Comma-separated language codes or None.

    Returns:
        "yes" if English is detected or no languages are specified.
        "no" if languages are present but English is not detected.
    '''
    # Assume English when no language metadata is available.
    if not languages:
        return "yes"

    return "yes" if any(
        lang.startswith("En")
        for lang in languages.split(",")
    ) else "no"


def detect_demo(filename):
    '''
    Determine whether a filename contains a known demo phrase.

    This is a fallback check used when the structured tag parser did not
    already identify the ROM as a demo.

    Args:
        filename: The ROM filename to inspect.

    Returns:
        "yes" when a known demo phrase is found.
        None when no demo phrase is detected.
    '''
    lower = filename.lower()

    for phrase in DEMO_PHRASES:
        if phrase in lower:
            return "yes"

    return None


# =============================================================================
# ROM FILE LOOKUP
# =============================================================================

def build_file_lookup():
    '''
    Build an in-memory lookup table of ROM files.

    The ROM directory is scanned recursively by system folder. Each file is
    indexed using its system name and filename, allowing vault_log records
    to quickly locate their corresponding files without repeatedly scanning
    the ROM directory.

    Returns:
        A dictionary mapping:
            (system, filename) -> absolute file path
    '''
    lookup = {}

    print("Scanning ROM folders...")

    rom_root = os.path.abspath(ROM_DIR)

    # Each top-level directory under ROM_DIR is treated as a system folder.
    for system in os.listdir(rom_root):
        system_path = os.path.join(rom_root, system)

        if not os.path.isdir(system_path):
            continue

        # Recursively scan the system directory for ROM files.
        for root, _, files in os.walk(system_path):
            for file in files:
                full_path = os.path.abspath(
                    os.path.join(root, file)
                )

                lookup[(system, file)] = full_path

    print(f"Found {len(lookup):,} files")

    return lookup


# =============================================================================
# MAIN PROCESSING
# =============================================================================

def main():
    '''
    Update vault_log with ROM file metadata and RetroAchievements status.

    Processing flow:
        1. Open the Vault database.
        2. Ensure all required metadata columns exist.
        3. Attach the ROM hash database.
        4. Build an in-memory lookup of ROM files.
        5. Retrieve all downloaded entries from vault_log.
        6. Locate each ROM and extract filesystem metadata.
        7. Parse game metadata from each filename.
        8. Update the corresponding vault_log record.
        9. Mark missing files when a ROM cannot be located.
        10. Synchronize RetroAchievements status from rom_ra_hashes.
        11. Commit all changes and print processing statistics.
    '''
    # Open the Vault database containing the master vault_log table.
    conn = sqlite3.connect(VAULT_DB)
    cursor = conn.cursor()

    # Add any metadata columns that are missing from vault_log.
    ensure_columns(conn)

    # Attach the ROM hash database so RetroAchievements results can be
    # synchronized into vault_log.
    cursor.execute(
        "ATTACH DATABASE ? AS ra_db",
        (ROM_HASH_DB,)
    )

    # Scan the ROM directory once and build a fast file lookup dictionary.
    file_lookup = build_file_lookup()

    # Retrieve all records that were successfully downloaded.
    rows = cursor.execute("""
        SELECT vault_id, system, filename
        FROM vault_log
        WHERE status = 'downloaded'
    """).fetchall()

    print(
        f"Processing "
        f"{len(rows):,} downloaded entries"
    )

    # Track successful updates and files that could not be located.
    updated = 0
    missing = 0

    # Process each downloaded Vault entry.
    for vault_id, system, filename in rows:

        # Find the corresponding ROM file using the system and filename.
        path = file_lookup.get(
            (system, filename)
        )

        # If the file cannot be found, mark the database record as missing.
        if not path or not os.path.exists(path):
            cursor.execute("""
                UPDATE vault_log
                SET missing = 'yes'
                WHERE vault_id = ?
            """, (vault_id,))

            missing += 1
            continue

        # Retrieve the file size. If the operating system cannot access
        # the file, leave the size as NULL.
        try:
            file_size_bytes = os.path.getsize(path)
        except OSError:
            file_size_bytes = None

        filepath = path

        # Parse the filename into structured metadata fields.
        (
            game,
            disc,
            demo,
            beta,
            revision,
            port,
            regions,
            languages,
            tag_count
        ) = parse_filename(filename)

        # Determine whether English is present based on the parsed languages.
        english = detect_english(languages)

        # Update the vault record with all extracted metadata.
        cursor.execute("""
            UPDATE vault_log
            SET
                Game = ?,
                file_size_bytes = ?,
                disc = ?,
                revision = ?,
                filepath = ?,
                demo = ?,
                beta = ?,
                port = ?,
                regions = ?,
                languages = ?,
                english = ?,
                tag_count = ?,
                missing = NULL
            WHERE vault_id = ?
        """, (
            game,
            file_size_bytes,
            disc,
            revision,
            filepath,
            demo,
            beta,
            port,
            regions,
            languages,
            english,
            tag_count,
            vault_id
        ))

        updated += 1

        # Commit periodically to reduce SQLite write overhead while preventing
        # a large amount of progress from being lost if processing is stopped.
        if updated % 1000 == 0:
            conn.commit()
            print(
                f"Updated "
                f"{updated:,} entries"
            )

    # -------------------------------------------------------------------------
    # RETROACHIEVEMENTS SYNCHRONIZATION
    # -------------------------------------------------------------------------
    # Copy the RetroAchievements status from rom_ra_hashes into vault_log.
    #
    # The matching record is identified by vault_id. If no corresponding
    # record exists in rom_ra_hashes, the subquery returns NULL.
    cursor.execute("""
        UPDATE vault_log
        SET has_retro_achievements = (
            SELECT has_retro_achievements
            FROM ra_db.rom_ra_hashes
            WHERE ra_db.rom_ra_hashes.vault_id = vault_log.vault_id
        )
    """)

    # Commit all metadata and RetroAchievements updates.
    conn.commit()

    # Close the database connection.
    conn.close()

    # Print final processing statistics.
    print()
    print(
        f"Updated entries: "
        f"{updated:,}"
    )
    print(
        f"Missing files: "
        f"{missing:,}"
    )


# =============================================================================
# SCRIPT ENTRY POINT
# =============================================================================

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