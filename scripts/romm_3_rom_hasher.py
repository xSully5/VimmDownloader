import os
import subprocess
import zipfile
import tempfile
import sqlite3
import time

from logger import setup_logging
from concurrent.futures import ProcessPoolExecutor, as_completed
from config import (
    RAHASHER_PATH,
    SEVEN_ZIP_PATH,
    WIT_PATH,
    VAULT_DB,
    RA_HASH_DB,
    ROM_HASH_DB,
    SYSTEM_RA_IDS,
    SYSTEM_PREFERRED_FILE_EXTENSIONS,
    DISC_DESCRIPTOR_FILE_EXTENSIONS,
    ROM_HASH_WORKERS
)


# =============================================================================
# WORKER DATABASE CONNECTION
# =============================================================================
# Each worker process created by ProcessPoolExecutor maintains its own
# connection and cursor for reading from the RetroAchievements hash database.
#
# SQLite connections cannot safely be shared between separate processes,
# so each worker initializes its own connection through init_worker().

worker_conn = None
worker_cursor = None


def init_worker():
    '''
    Initialize the SQLite connection used by an individual worker process.

    Each ProcessPoolExecutor worker runs this function once when the worker
    process starts. The connection is used to query the RetroAchievements
    hash database while processing ROM archives.

    WAL mode allows multiple worker processes to read from the database
    concurrently while the main process updates the separate ROM hash
    database.
    '''
    global worker_conn, worker_cursor

    worker_conn = sqlite3.connect(RA_HASH_DB)

    worker_conn.execute("PRAGMA journal_mode=WAL")
    worker_conn.execute("PRAGMA synchronous=NORMAL")

    worker_cursor = worker_conn.cursor()


# =============================================================================
# RETROACHIEVEMENTS DATABASE INDEX
# =============================================================================

def ensure_ra_index():
    '''
    Create the database index used to speed up RetroAchievements hash lookups.

    The index covers both console_id and hash because the archive processing
    logic searches for a matching hash within a specific RetroAchievements
    console/system.
    '''
    conn = sqlite3.connect(RA_HASH_DB)
    cursor = conn.cursor()

    cursor.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_ra_hashes_console_hash
        ON ra_hashes(console_id, hash)
        """
    )

    conn.commit()
    conn.close()


# =============================================================================
# DATABASE CONFIGURATION
# =============================================================================

def configure_vault_db(conn):
    '''
    Configure SQLite performance settings for the supplied database connection.

    WAL mode improves concurrent read/write behavior, while NORMAL synchronous
    mode provides a balance between write performance and database durability.
    '''
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")


# =============================================================================
# SYSTEM IDENTIFICATION
# =============================================================================

def get_system_id(system_name):
    '''
    Return the RetroAchievements console ID for a system name.

    The mapping is loaded from SYSTEM_RA_IDS in config.py.

    Args:
        system_name: The system name used by the local ROM database.

    Returns:
        The corresponding RetroAchievements console ID as an integer.
        Returns None when the system is not supported or has no configured ID.
    '''
    system_id = SYSTEM_RA_IDS.get(system_name)

    if system_id is None:
        return None

    return int(system_id)


def get_preferred_extensions(system):
    '''
    Return the preferred ROM file extensions for a given system.

    If the system does not have a dedicated extension list configured,
    the default extension list from SYSTEM_PREFERRED_FILE_EXTENSIONS is used.

    Args:
        system: The system name.

    Returns:
        A collection of preferred file extensions for the system.
    '''
    return SYSTEM_PREFERRED_FILE_EXTENSIONS.get(
        system,
        SYSTEM_PREFERRED_FILE_EXTENSIONS["default"]
    )


# =============================================================================
# CISO TO ISO CONVERSION
# =============================================================================

def convert_ciso_to_iso(path):
    '''
    Convert a CISO file to a standard ISO using Wii Backup Fusion's WIT tool.

    The conversion is only performed when the supplied path has a .ciso
    extension. The original CISO file is removed after a successful
    conversion.

    Args:
        path: Path to the CISO file.

    Returns:
        The path to the converted ISO file.
        Returns the original path if conversion is not required.
        Returns None if conversion fails.
    '''
    # Files that are not CISO images do not require conversion.
    if not path.lower().endswith(".ciso"):
        return path

    iso_path = os.path.splitext(path)[0] + ".iso"

    result = subprocess.run(
        [
            WIT_PATH,
            "COPY",
            path,
            iso_path,
            "--iso"
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        text=True
    )

    # Do not continue if WIT failed to create the ISO.
    if result.returncode != 0:
        print("wit conversion failed:")
        print(result.stderr)
        return None

    # Remove the original CISO after successful conversion.
    os.remove(path)

    return iso_path


# =============================================================================
# ROM HASHING
# =============================================================================

def get_ra_hash(system, system_id, archive_path):
    '''
    Extract a ROM from an archive and calculate its RetroAchievements hash.

    ZIP and 7Z archives are supported. The function attempts to identify the
    correct ROM file using the preferred extensions configured for the system.

    ZIP archives:
        - Ignore directories.
        - Ignore .txt files.
        - Prefer files with a configured preferred extension.
        - If no preferred extension is found, use the only remaining file when
          exactly one file is present.
        - Extract disc descriptor formats to a temporary directory.
        - Extract other ROM files to a temporary file.

    7Z archives:
        - Extract the archive to a temporary directory.
        - Recursively locate all non-.txt files.
        - Apply the same preferred-extension selection logic.

    Wii and GameCube CISO files are converted to ISO before hashing.

    Args:
        system: The system name.
        system_id: The corresponding RetroAchievements console ID.
        archive_path: Path to the ROM archive.

    Returns:
        The RetroAchievements hash as a string.
        Returns None if the ROM cannot be identified, extracted, converted,
        or hashed.
    '''
    ext = os.path.splitext(archive_path)[1].lower()
    preferred_extensions = get_preferred_extensions(system)

    # -------------------------------------------------------------------------
    # ZIP ARCHIVES
    # -------------------------------------------------------------------------
    if ext == ".zip":
        with zipfile.ZipFile(archive_path, "r") as archive:

            # Build a list of files inside the archive while excluding
            # directories and text files that are not ROM data.
            files = [
                f.filename
                for f in archive.infolist()
                if not f.is_dir()
                and not f.filename.lower().endswith(".txt")
            ]

            rom = None

            # Prefer the ROM file extension configured for this system.
            for file in files:
                if os.path.splitext(file)[1].lower() in preferred_extensions:
                    rom = file
                    break

            # If no preferred extension was found, only accept the file
            # automatically when there is exactly one candidate.
            if rom is None:
                if len(files) == 1:
                    rom = files[0]
                else:
                    print("Could not identify ROM:")

                    for f in files:
                        print("   ", f)

                    return None

            rom_ext = os.path.splitext(rom)[1].lower()

            # Disc-based formats may require additional files from the archive
            # to be present during hashing, so extract the entire archive.
            if rom_ext in DISC_DESCRIPTOR_FILE_EXTENSIONS:
                with tempfile.TemporaryDirectory() as temp_dir:
                    archive.extractall(temp_dir)

                    # Reconstruct the extracted ROM's filesystem path.
                    temp_path = os.path.join(
                        temp_dir,
                        rom.replace("/", os.sep).replace("\\", os.sep)
                    )

                    # Wii and GameCube disc images may be stored as CISO files.
                    # Convert them to ISO before passing them to RAHasher.
                    if system in ("Wii", "GameCube"):
                        temp_path = convert_ciso_to_iso(temp_path)

                    return run_rahasher(
                        system_id,
                        temp_path
                    )

            # Standard ROM files can be extracted directly to a temporary file.
            else:
                with tempfile.NamedTemporaryFile(delete=False) as temp:
                    temp_path = temp.name

                try:
                    # Extract only the selected ROM file rather than the
                    # entire archive to reduce unnecessary disk I/O.
                    with archive.open(rom) as source, open(
                        temp_path,
                        "wb"
                    ) as dest:
                        dest.write(source.read())

                    # Convert CISO files when required by the system.
                    if system in ("Wii", "GameCube"):
                        temp_path = convert_ciso_to_iso(temp_path)

                    return run_rahasher(
                        system_id,
                        temp_path
                    )

                finally:
                    # Clean up both the temporary file and any ISO generated
                    # by CISO conversion.
                    for cleanup_path in set((
                        temp_path,
                        os.path.splitext(temp_path)[0] + ".iso"
                    )):
                        if os.path.exists(cleanup_path):
                            os.remove(cleanup_path)

    # -------------------------------------------------------------------------
    # 7Z ARCHIVES
    # -------------------------------------------------------------------------
    elif ext == ".7z":
        # Extract the archive into a temporary directory. The directory and
        # all extracted contents are automatically removed when the block ends.
        with tempfile.TemporaryDirectory() as temp_dir:
            result = subprocess.run(
                [
                    SEVEN_ZIP_PATH,
                    "x",
                    archive_path,
                    f"-o{temp_dir}",
                    "-y"
                ],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=600
            )

            # Stop processing if 7-Zip was unable to extract the archive.
            if result.returncode != 0:
                print("7-Zip extraction failed:")
                print(archive_path)
                return None

            files = []

            # Recursively search the temporary extraction directory for files.
            for root, _, extracted_files in os.walk(temp_dir):
                for file in extracted_files:
                    # Ignore text files that may be included as metadata.
                    if not file.lower().endswith(".txt"):
                        files.append(
                            os.path.join(root, file)
                        )

            # The archive contained no usable files.
            if not files:
                print("No extracted files found:")
                print(archive_path)
                return None

            rom = None

            # Prefer the configured ROM extensions for this system.
            for file in files:
                if os.path.splitext(file)[1].lower() in preferred_extensions:
                    rom = file
                    break

            # If there is no preferred extension, only automatically select
            # the file when exactly one candidate was extracted.
            if rom is None:
                if len(files) == 1:
                    rom = files[0]
                else:
                    print("Could not identify ROM:")

                    for f in files:
                        print("   ", f)

                    return None

            # Convert Wii and GameCube CISO files before hashing.
            if system in ("Wii", "GameCube"):
                rom = convert_ciso_to_iso(rom)

            return run_rahasher(
                system_id,
                rom
            )

    # The archive format is not supported.
    return None


# =============================================================================
# RAHASHER EXECUTION
# =============================================================================

def run_rahasher(system_id, rom_path):
    '''
    Run RAHasher against a ROM file.

    The RAHasher executable receives the RetroAchievements console ID and
    the path to the ROM file. The resulting hash is read from standard output.

    Args:
        system_id: RetroAchievements console/system ID.
        rom_path: Path to the ROM file to hash.

    Returns:
        The hash returned by RAHasher.
        Returns None if RAHasher times out or exits with an error.
    '''
    try:
        result = subprocess.run(
            [
                RAHASHER_PATH,
                str(system_id),
                rom_path
            ],
            capture_output=True,
            text=True,
            timeout=300
        )

    except subprocess.TimeoutExpired:
        # Prevent a single problematic ROM from blocking a worker indefinitely.
        print("RAHasher timeout:")
        print(rom_path)
        return None

    # RAHasher returned a non-zero exit code, indicating a hashing failure.
    if result.returncode != 0:
        print("RAHasher Error")
        print(rom_path)
        print(result.stderr.strip())
        return None

    return result.stdout.strip()


# =============================================================================
# ARCHIVE PROCESSING
# =============================================================================

def process_archive(row):
    '''
    Process one ROM archive and determine whether it has RetroAchievements.

    The archive is hashed using RAHasher, then the resulting hash is checked
    against the local RetroAchievements hash database for the corresponding
    console/system.

    Args:
        row: Tuple containing:
            - vault_id
            - system
            - archive path

    Returns:
        Tuple containing:
            - vault_id
            - calculated RA hash, or None
            - processing/match status
    '''
    global worker_cursor

    vault_id, system, archive = row

    # Convert the local system name into its RetroAchievements console ID.
    system_id = get_system_id(system)

    # Systems without a configured RetroAchievements ID cannot be checked.
    if system_id is None:
        return vault_id, None, "Unsupported system"

    try:
        # Extract and hash the ROM archive.
        ra_hash = get_ra_hash(
            system,
            system_id,
            archive
        )

        # Hashing failed, so the archive cannot be checked for a match.
        if not ra_hash:
            return vault_id, None, "failed hashing"

        # Search the local RetroAchievements database for a matching hash
        # belonging to the same console/system.
        worker_cursor.execute(
            """
            SELECT 1
            FROM ra_hashes
            WHERE console_id = ?
              AND hash = ?
            LIMIT 1
            """,
            (
                system_id,
                ra_hash
            )
        )

        # A matching hash indicates that the ROM is recognized by
        # RetroAchievements.
        if worker_cursor.fetchone():
            return vault_id, ra_hash, "Yes"

        # The ROM was successfully hashed but no matching RA hash was found.
        return vault_id, ra_hash, "No"

    except Exception as e:
        # Catch errors for the individual archive so that one failed archive
        # does not terminate the entire multiprocessing run.
        print(f"Error processing {archive}")
        print(e)

        return vault_id, None, "processing error"


# =============================================================================
# MAIN PROCESSING LOOP
# =============================================================================

def main():
    '''
    Hash downloaded ROM archives and determine their RetroAchievements status.

    Processing flow:
        1. Ensure the RetroAchievements hash database has an efficient index.
        2. Open the ROM hash database.
        3. Attach the Vault database.
        4. Create the local rom_ra_hashes table if needed.
        5. Import newly downloaded games from vault.db.
        6. Find downloaded games that still require hashing.
        7. Process archives in parallel using multiple worker processes.
        8. Store each calculated hash and RetroAchievements match status.
        9. Print final processing statistics.

    Existing records are preserved and only records without a completed
    RetroAchievements status are selected for processing.
    '''
    # Ensure hash lookups against the RetroAchievements database are indexed.
    ensure_ra_index()

    # Open the local ROM hash database, which stores the results of this script.
    rom_conn = sqlite3.connect(ROM_HASH_DB)
    configure_vault_db(rom_conn)
    rom_cursor = rom_conn.cursor()

    # Attach the Vault database so downloaded ROM records can be imported
    # and their file paths can be retrieved using SQL joins.
    rom_cursor.execute(
        f"ATTACH DATABASE '{VAULT_DB}' AS vault"
    )

    # Create the results table if it does not already exist.
    rom_cursor.execute("""
        CREATE TABLE IF NOT EXISTS rom_ra_hashes (
            vault_id INTEGER PRIMARY KEY,
            system TEXT,
            filename TEXT,
            ra_hash TEXT,
            has_retro_achievements TEXT
        )
    """)

    # -------------------------------------------------------------------------
    # IMPORT NEW DOWNLOADS
    # -------------------------------------------------------------------------
    # Import downloaded games from vault.db that do not already exist in the
    # local rom_ra_hashes table.
    rom_cursor.execute("""
        INSERT INTO rom_ra_hashes (
            vault_id,
            system,
            filename
        )
        SELECT
            vault_id,
            system,
            filename
        FROM vault.vault_log
        WHERE status = 'downloaded'
        AND NOT EXISTS (
            SELECT 1
            FROM rom_ra_hashes r
            WHERE r.vault_id = vault.vault_log.vault_id
        )
    """)

    rom_conn.commit()

    # -------------------------------------------------------------------------
    # FIND ARCHIVES REQUIRING PROCESSING
    # -------------------------------------------------------------------------
    # Select downloaded ROMs that have not yet received a final
    # RetroAchievements result.
    rom_cursor.execute("""
    SELECT
        r.vault_id,
        r.system,
        v.filepath
    FROM rom_ra_hashes r
    JOIN vault.vault_log v
        ON r.vault_id = v.vault_id
    WHERE v.status = 'downloaded'
    AND (
        r.has_retro_achievements IS NULL
        OR r.has_retro_achievements = 'Unsupported system'
    )
    """)

    archives_to_process = rom_cursor.fetchall()

    print(
        f"Need to process "
        f"{len(archives_to_process):,} archives"
    )

    # Track progress and successful RetroAchievements matches.
    processed = 0
    matched = 0

    # Each worker initializes its own connection to RA_HASH_DB using
    # init_worker().
    with ProcessPoolExecutor(
        max_workers=ROM_HASH_WORKERS,
        initializer=init_worker
    ) as executor:

        # Submit all archives to the worker pool.
        # The dictionary maps each Future back to its Vault ID for tracking.
        futures = {
            executor.submit(
                process_archive,
                row
            ): row[0]
            for row in archives_to_process
        }

        # Process results as workers complete rather than waiting for them
        # in the original submission order.
        for future in as_completed(futures):
            vault_id, ra_hash, has_ra = future.result()

            # Track the number of ROMs whose hashes matched a known
            # RetroAchievements hash.
            if has_ra == "Yes":
                matched += 1

            # Store the hash and RetroAchievements result in the local database.
            rom_cursor.execute(
                """
                UPDATE rom_ra_hashes
                SET
                    ra_hash = ?,
                    has_retro_achievements = ?
                WHERE vault_id = ?
                """,
                (
                    ra_hash,
                    has_ra,
                    vault_id,
                ),
            )

            processed += 1

            # Commit periodically instead of after every individual archive.
            # This reduces SQLite write overhead while limiting the amount
            # of progress that could be lost if the process is interrupted.
            if processed % 10 == 0:
                rom_conn.commit()

                print(
                    f"Progress: "
                    f"{processed:,}/{len(archives_to_process):,}"
                )

    # Commit any remaining updates after all workers have completed.
    rom_conn.commit()

    # Print final processing statistics.
    print()
    print("Finished")
    print(f"Processed: {processed:,}")
    print(
        f"Matched RetroAchievements hashes: "
        f"{matched:,}"
    )

    # Close the database connection cleanly.
    rom_conn.close()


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