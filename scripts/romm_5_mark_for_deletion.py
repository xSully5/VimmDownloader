import os
import time
import re
import sqlite3
import time
from logger import setup_logging
from collections import defaultdict

from config import (
    REGION_PRIORITY,
    VAULT_DB,
    ROM_MARKED_DELETE_DB,
    REVISION_REV_REGEX,
    REVISION_VERSION_REGEX
)


# =============================================================================
# HELPER FUNCTIONS
# =============================================================================

def normalize_bool(value):
    '''
    Normalize a database value into a boolean result.

    Values matching "yes", "true", or "1" are treated as True.
    None and all other values are treated as False.

    Args:
        value: The value to evaluate.

    Returns:
        True if the value represents a positive boolean value.
        False otherwise.
    '''
    if value is None:
        return False

    return str(value).lower() in {
        "yes",
        "true",
        "1"
    }


def is_populated(value):
    '''
    Determine whether a value contains meaningful data.

    None and empty/whitespace-only strings are considered unpopulated.

    Args:
        value: The value to check.

    Returns:
        True if the value contains non-whitespace data.
        False otherwise.
    '''
    return value is not None and str(value).strip() != ""


def region_score(entry):
    '''
    Calculate the highest region priority for a ROM entry.

    An entry may contain multiple comma-separated regions. The highest
    configured REGION_PRIORITY value among those regions is returned.

    Args:
        entry: ROM metadata dictionary containing a "regions" field.

    Returns:
        The highest region priority score.
        Returns 0 when no recognized region is present.
    '''
    regions = entry.get("regions") or ""
    scores = []

    # Evaluate each region independently and collect its configured priority.
    for region in regions.split(","):
        region = region.strip()

        if region in REGION_PRIORITY:
            scores.append(
                REGION_PRIORITY[region]
            )

    return max(scores) if scores else 0


def revision_score(entry):
    '''
    Calculate a comparable priority score for a ROM revision.

    Revision priority is evaluated in the following order:

        1. Final releases
        2. Numbered or lettered Rev releases
        3. Version releases such as v1.2
        4. Other recognized revision values

    The returned tuple allows revisions to be compared using Python's
    standard tuple comparison behavior.

    Args:
        entry: ROM metadata dictionary containing a "revision" field.

    Returns:
        A tuple representing the revision priority and revision number.
    '''
    revision = entry.get("revision")

    # No revision information receives the lowest possible priority.
    if not revision:
        return (0, 0)

    revision = revision.strip()

    # -------------------------------------------------------------------------
    # FINAL RELEASES
    # -------------------------------------------------------------------------
    # A release explicitly marked as Final receives the highest priority.
    if "final" in revision.lower():
        return (4, 0)

    # -------------------------------------------------------------------------
    # REVISION RELEASES
    # -------------------------------------------------------------------------
    # Handles revisions such as:
    #     Rev A
    #     Rev B
    #     Rev 1
    #     Rev 2
    rev_match = REVISION_REV_REGEX.search(revision)

    if rev_match:
        value = rev_match.group(1)

        if value.isdigit():
            number = int(value)

        else:
            # Convert alphabetic revisions to sequential numeric values.
            #
            # A = 1
            # B = 2
            # ...
            # Z = 26
            # AA = 27
            number = 0

            for char in value.lower():
                number = (
                    number * 26
                    + ord(char)
                    - ord("a")
                    + 1
                )

        return (3, number)

    # -------------------------------------------------------------------------
    # VERSION RELEASES
    # -------------------------------------------------------------------------
    # Handles versions such as:
    #     v1.2
    #     Ver1.2
    #     Version 1.2
    ver_match = REVISION_VERSION_REGEX.search(revision)

    if ver_match:
        parts = tuple(
            int(x)
            for x in ver_match.group(1).split(".")
        )

        return (2, parts)

    # -------------------------------------------------------------------------
    # OTHER REVISION VALUES
    # -------------------------------------------------------------------------
    # Any remaining revision value receives a basic revision priority.
    return (1, 0)


def is_english(entry):
    '''
    Determine whether a ROM entry is considered English.

    Args:
        entry: ROM metadata dictionary containing an "english" field.

    Returns:
        True if the entry is marked as English.
        False otherwise.
    '''
    value = entry.get("english")

    return normalize_bool(value)


def is_demo(entry):
    '''
    Determine whether a ROM entry is marked as a demo.

    Args:
        entry: ROM metadata dictionary containing a "demo" field.

    Returns:
        True if the entry is marked as a demo.
        False otherwise.
    '''
    value = entry.get("demo")

    return normalize_bool(value)


# =============================================================================
# DATABASE LOADING
# =============================================================================

def load_vault():
    '''
    Load all downloaded ROM entries from the Vault database.

    Only records with a status of "downloaded" are loaded. Each database row
    is converted into a dictionary so that the filtering and duplicate
    resolution logic can access fields by name.

    Returns:
        A list of dictionaries containing ROM metadata.
    '''
    conn = sqlite3.connect(VAULT_DB)
    cursor = conn.cursor()

    cursor.execute("""
        SELECT
            vault_id,
            system,
            status,
            filename,
            Game,
            filepath,
            file_size_bytes,
            disc,
            revision,
            regions,
            languages,
            demo,
            beta,
            port,
            tag_count,
            english,
            has_retro_achievements
        FROM vault_log
        WHERE status = 'downloaded'
    """)

    rows = []

    # Convert each database row into a named dictionary.
    for row in cursor.fetchall():
        (
            vault_id,
            system,
            status,
            filename,
            game,
            filepath,
            file_size,
            disc,
            revision,
            regions,
            languages,
            demo,
            beta,
            port,
            tag_count,
            english,
            has_retro_achievements
        ) = row

        rows.append({
            "vault_id": vault_id,
            "system": system,
            "status": status,
            "filepath": filepath,
            "filename": filename,
            "game": game,
            "file_size": file_size,
            "disc": disc,
            "revision": revision,
            "regions": regions,
            "languages": languages,
            "demo": demo,
            "beta": beta,
            "port": port,
            "tag_count": tag_count,
            "english": english,
            "has_retro_achievements": has_retro_achievements
        })

    conn.close()

    return rows


# =============================================================================
# INITIAL FILTERING
# =============================================================================

def apply_initial_deletes(entries):
    '''
    Mark ROMs that should be removed before duplicate resolution.

    The initial filtering stage removes:
        - Demo ROMs
        - Non-English releases

    Entries are not physically removed from the list. Instead, they are
    marked with "deleted" and assigned a "delete_reason" so the final output
    database retains a complete record of the processing decision.

    Args:
        entries: List of ROM metadata dictionaries.

    Returns:
        The updated list of ROM entries.
    '''
    results = []

    for entry in entries:

        # Copy the entry so processing metadata does not modify the original
        # dictionary loaded from the database.
        entry = entry.copy()

        # Initialize processing fields used by later stages.
        entry["deleted"] = False
        entry["delete_reason"] = ""
        entry["kept_file"] = ""

        # ---------------------------------------------------------------------
        # DEMO FILTER
        # ---------------------------------------------------------------------
        if is_demo(entry):
            entry["deleted"] = True
            entry["delete_reason"] = "Demo ROM"

            results.append(entry)
            continue

        # ---------------------------------------------------------------------
        # LANGUAGE FILTER
        # ---------------------------------------------------------------------
        if not is_english(entry):
            entry["deleted"] = True
            entry["delete_reason"] = "Non-English release"

            results.append(entry)
            continue

        results.append(entry)

    return results


# =============================================================================
# DUPLICATE RESOLUTION
# =============================================================================

def choose_duplicate_winner(entries):
    '''
    Select the preferred ROM from a group of duplicate entries.

    Duplicate candidates are progressively narrowed using the following
    priority rules:

        1. RetroAchievements support
        2. Retail release over beta/prototype
        3. Original release over ports
        4. Highest region priority
        5. Highest revision priority
        6. Highest tag count
        7. Smallest file size

    Entries eliminated at each stage are marked as deleted with a reason.

    Args:
        entries: List of duplicate ROM entries representing the same
                 system/game/disc combination.

    Returns:
        The winning ROM entry.
    '''
    # Start with all candidates active.
    active = entries[:]

    # -------------------------------------------------------------------------
    # RETROACHIEVEMENTS PRIORITY
    # -------------------------------------------------------------------------
    # If at least one candidate has RetroAchievements support, prefer only
    # candidates that have a matching RetroAchievements hash.
    achievement_pool = [
        e for e in active
        if normalize_bool(e.get("has_retro_achievements"))
    ]

    if achievement_pool:
        for e in active:
            if e not in achievement_pool:
                e["deleted"] = True
                e["delete_reason"] = "No Retro Achievements"

        active = achievement_pool

    # -------------------------------------------------------------------------
    # RETAIL RELEASE PRIORITY
    # -------------------------------------------------------------------------
    # If a non-beta/non-prototype release exists, prefer it over development
    # or prototype versions.
    retail_pool = [
        e for e in active
        if not is_populated(e.get("beta"))
    ]

    if retail_pool:
        for e in active:
            if e not in retail_pool:
                e["deleted"] = True
                e["delete_reason"] = "Beta/Prototype release"

        active = retail_pool

    # -------------------------------------------------------------------------
    # PORT PRIORITY
    # -------------------------------------------------------------------------
    # If an original/non-port release exists, prefer it over a port.
    non_port_pool = [
        e for e in active
        if not is_populated(e.get("port"))
    ]

    if non_port_pool:
        for e in active:
            if e not in non_port_pool:
                e["deleted"] = True
                e["delete_reason"] = "Port release"

        active = non_port_pool

    # -------------------------------------------------------------------------
    # REGION PRIORITY
    # -------------------------------------------------------------------------
    # Determine the highest configured region priority among the remaining
    # candidates.
    highest_region = max(
        region_score(e)
        for e in active
    )

    # Keep only candidates matching the highest region score.
    active = [
        e for e in active
        if region_score(e) == highest_region
    ]

    # Mark candidates eliminated by region priority.
    for e in entries:
        if (
            e not in active
            and not e["deleted"]
        ):
            e["deleted"] = True
            e["delete_reason"] = "Lower region priority"

    # -------------------------------------------------------------------------
    # REVISION PRIORITY
    # -------------------------------------------------------------------------
    # Determine the highest revision score among the remaining candidates.
    highest_revision = max(
        revision_score(e)
        for e in active
    )

    revision_pool = [
        e for e in active
        if revision_score(e) == highest_revision
    ]

    # Mark candidates with lower revision priority as deleted.
    for e in active:
        if e not in revision_pool:
            e["deleted"] = True
            e["delete_reason"] = "Lower revision priority"

    active = revision_pool

    # -------------------------------------------------------------------------
    # TAG COUNT PRIORITY
    # -------------------------------------------------------------------------
    # Prefer the candidate with the highest number of recognized/uncategorized
    # tags remaining in the filename metadata.
    highest_tags = max(
        e.get("tag_count", 0)
        for e in active
    )

    tag_pool = [
        e for e in active
        if e.get("tag_count", 0) == highest_tags
    ]

    # Mark candidates with fewer tags as deleted.
    for e in active:
        if e not in tag_pool:
            e["deleted"] = True
            e["delete_reason"] = "Fewer revision tags"

    active = tag_pool

    # -------------------------------------------------------------------------
    # FILE SIZE PRIORITY
    # -------------------------------------------------------------------------
    # If multiple candidates remain after all other priority rules, prefer
    # the smallest file.
    winner = min(
        active,
        key=lambda x: x["file_size"]
    )

    # Mark all remaining non-winning candidates as deleted.
    for e in active:
        if e != winner:
            e["deleted"] = True
            e["delete_reason"] = "Larger file size"

    # The final winner receives a generic reason indicating that it survived
    # all duplicate resolution priority checks.
    winner["delete_reason"] = "Best priority match"

    return winner


# =============================================================================
# ROM PROCESSING
# =============================================================================

def process(entries):
    '''
    Resolve duplicate ROMs and build the final inventory dataset.

    ROMs are first grouped by:
        - System
        - Game name
        - Disc number

    Duplicate groups are resolved using choose_duplicate_winner().
    Single-copy games are retained automatically.

    A second cross-system pass calculates how many systems contain each game
    and records the list of systems where the game remains active.

    Args:
        entries: List of ROM metadata dictionaries.

    Returns:
        A finalized list of ROM inventory entries.
    '''
    inventory = []
    grouped = defaultdict(list)

    # -------------------------------------------------------------------------
    # GROUP ACTIVE ENTRIES
    # -------------------------------------------------------------------------
    # Only entries that have not already been deleted by the initial filters
    # participate in duplicate resolution.
    for entry in entries:
        if not entry["deleted"]:
            game_name = entry["game"]
            disc = entry["disc"]

            grouped[
                (
                    entry["system"],
                    game_name,
                    disc
                )
            ].append(entry)

    # -------------------------------------------------------------------------
    # RESOLVE DUPLICATES
    # -------------------------------------------------------------------------
    # Process each system/game/disc group independently.
    for (system, game, disc), group in grouped.items():

        # A group containing one ROM requires no duplicate resolution.
        if len(group) == 1:
            group[0]["kept_file"] = group[0]["filename"]
            group[0]["delete_reason"] = "Only copy"

        else:
            # Select the preferred ROM and mark the remaining candidates.
            winner = choose_duplicate_winner(group)

            # Record the selected filename on every entry in the group.
            for entry in group:
                entry["kept_file"] = winner["filename"]

    # -------------------------------------------------------------------------
    # CROSS-SYSTEM INVENTORY
    # -------------------------------------------------------------------------
    # Build a mapping of each game name to the systems where an active copy
    # exists after duplicate resolution.
    systems = defaultdict(set)

    for entry in entries:
        if not entry["deleted"]:
            systems[entry["game"]].add(
                entry["system"]
            )

    # -------------------------------------------------------------------------
    # FINALIZE OUTPUT ROWS
    # -------------------------------------------------------------------------
    # Add cross-system information to every entry, including deleted entries,
    # so the output database contains a complete record of the decision process.
    for entry in entries:
        entry["systems_present"] = ",".join(
            sorted(
                systems[entry["game"]]
            )
        )

        entry["system_count"] = len(
            systems[entry["game"]]
        )

        inventory.append(entry)

    return inventory


# =============================================================================
# DATABASE OUTPUT
# =============================================================================

def write_sqlite(rows):
    '''
    Write the processed ROM deletion decisions to the output database.

    The existing rom_marked_deletion table is replaced each time the script
    runs. Every processed ROM is written to the new table, including entries
    marked for deletion and the reason for that decision.

    Args:
        rows: List of finalized ROM inventory dictionaries.
    '''
    conn = sqlite3.connect(ROM_MARKED_DELETE_DB)
    cursor = conn.cursor()

    # Start with a clean output table for each execution.
    cursor.execute("""
        DROP TABLE IF EXISTS rom_marked_deletion
    """)

    # Create the output table containing ROM metadata and deletion decisions.
    cursor.execute("""
        CREATE TABLE rom_marked_deletion (

            vault_id INTEGER,
            system TEXT,

            filepath TEXT,
            filename TEXT,
            game TEXT,
            disc TEXT,
            file_size INTEGER,

            has_retro_achievements TEXT,
            regions TEXT,
            languages TEXT,
            english TEXT,
            beta TEXT,
            port TEXT,
            revision TEXT,
            tag_count INTEGER,
            
            demo TEXT,

            deleted TEXT,
            kept_file TEXT,
            delete_reason TEXT,

            systems_present TEXT,
            system_count INTEGER
        )
    """)

    # Insert each processed ROM entry into the output database.
    for r in rows:

        cursor.execute("""
            INSERT INTO rom_marked_deletion VALUES
            (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
        """, (

            r["vault_id"],
            r["system"],

            r["filepath"],
            r["filename"],
            r["game"],
            r["disc"],
            r["file_size"],

            r["has_retro_achievements"],
            r["regions"],
            r["languages"],
            r["english"],
            r["beta"],
            r["port"],
            r["revision"],
            r["tag_count"],
            
            r["demo"],

            # Store the boolean deletion result as uppercase text for easier
            # readability when inspecting the database.
            str(r["deleted"]).upper(),

            r["kept_file"],
            r["delete_reason"],

            r["systems_present"],
            r["system_count"]

        ))

    conn.commit()
    conn.close()


# =============================================================================
# MAIN PROCESSING
# =============================================================================

def main():
    '''
    Run the complete ROM duplicate filtering and deletion-marking process.

    Processing flow:
        1. Load downloaded ROM metadata from vault.db.
        2. Mark demos and non-English releases for deletion.
        3. Resolve duplicate ROMs using the configured priority rules.
        4. Calculate cross-system game availability.
        5. Write all processing results to the output database.
        6. Print final kept/deleted statistics.
    '''
    print("Loading vault database...")

    # Load all downloaded ROM entries from the Vault database.
    entries = load_vault()

    print(
        f"Loaded "
        f"{len(entries)} entries"
    )

    # Apply the initial demo and language filters.
    entries = apply_initial_deletes(entries)

    # Resolve duplicates and finalize the inventory data.
    rows = process(entries)

    # Write the complete deletion decisions to the output database.
    write_sqlite(rows)

    # Count how many ROMs were marked for deletion.
    deleted = sum(
        1
        for r in rows
        if r["deleted"]
    )

    # Calculate the number of ROMs that will be retained.
    kept = len(rows) - deleted

    print()
    print("Complete")
    print(
        f"Kept: "
        f"{kept}"
    )
    print(
        f"Deleted: "
        f"{deleted}"
    )
    print()
    print(
        f"Output to Database: "
        f"{ROM_MARKED_DELETE_DB}"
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