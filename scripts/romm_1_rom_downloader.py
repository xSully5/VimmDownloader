from playwright.sync_api import sync_playwright, TimeoutError
import os
import sqlite3
import time

from logger import setup_logging
from config import (
    ROM_DIR,
    VAULT_DB,
    VIMM_URL,
    START,
    END,
    ONLY_MISSING_VAULT_IDS,
    FINAL_STATUSES,
    RETRY_STATUSES,
    ALLOWED_REGIONS,
    CONSOLE_FILTER,
    CONSOLE_FILTER_IS_WHITELIST,
)


# =============================================================================
# DATABASE OPERATIONS
# =============================================================================

def init_db():
    '''
    Create the vault_log table if it does not already exist.

    The table stores the current processing state for each Vault ID, including:
        - vault_id: The Vimm's Lair Vault ID.
        - system: The console/system name associated with the title.
        - status: The result of processing the Vault ID.
        - filename: The downloaded filename, if a download was successful.
        - checked_at: The timestamp when the record was last written.
    '''
    conn = sqlite3.connect(VAULT_DB)

    conn.execute("""
        CREATE TABLE IF NOT EXISTS vault_log (
            vault_id INTEGER PRIMARY KEY,
            system TEXT,
            status TEXT,
            filename TEXT,
            checked_at DATETIME DEFAULT CURRENT_TIMESTAMP
        )
    """)

    conn.commit()
    conn.close()


def log_vault(vault_id, system, status, filename=None):
    '''
    Insert or update the processing record for a Vault ID.

    INSERT OR REPLACE is used so that reprocessing an existing Vault ID
    replaces its previous record with the latest status and filename.

    Args:
        vault_id: The Vimm's Lair Vault ID.
        system: The console/system name.
        status: The result of processing the Vault ID.
        filename: The downloaded filename, if applicable.
    '''
    conn = sqlite3.connect(VAULT_DB)

    conn.execute("""
        INSERT OR REPLACE INTO vault_log (vault_id, system, status, filename)
        VALUES (?, ?, ?, ?)
    """, (vault_id, system, status, filename))

    conn.commit()
    conn.close()


def get_vault_ids_to_process():
    '''
    Determine which Vault IDs should be processed during this run.

    When ONLY_MISSING_VAULT_IDS is enabled:
        Only Vault IDs that do not already exist in the database are returned.

    Otherwise:
        Vault IDs are selected based on their current status:
            - Final statuses are skipped.
            - Missing records are processed.
            - Retryable statuses are processed again.
            - Systems excluded by the console filter are skipped.

    Returns:
        A list of Vault IDs that should be processed.
    '''
    conn = sqlite3.connect(VAULT_DB)

    rows = conn.execute(
        "SELECT vault_id, system, status FROM vault_log"
    ).fetchall()

    conn.close()

    # If enabled, only process Vault IDs that have never been recorded.
    if ONLY_MISSING_VAULT_IDS:
        existing_ids = {
            vault_id
            for vault_id, status in rows
        }

        return [
            vault_id
            for vault_id in range(START, END + 1)
            if vault_id not in existing_ids
        ]

    # Build lookup dictionaries so each Vault ID's system and status
    # can be checked without repeatedly querying the database.
    status_by_id = {
        vault_id: status
        for vault_id, system, status in rows
    }

    system_by_id = {
        vault_id: system
        for vault_id, system, status in rows
    }

    vault_ids = []

    # Evaluate every Vault ID in the configured processing range.
    for vault_id in range(START, END + 1):
        system = system_by_id.get(vault_id)

        # If the system is already known and excluded by the console filter,
        # skip it before evaluating its processing status.
        if system is not None and not allowed_system(system):
            continue

        status = status_by_id.get(vault_id)

        # Do not reprocess entries that have reached a final state.
        if status in FINAL_STATUSES:
            continue

        # Process new entries and entries whose previous status is retryable.
        if status is None or any(
            status.startswith(s)
            for s in RETRY_STATUSES
        ):
            vault_ids.append(vault_id)

    return vault_ids


# =============================================================================
# SYSTEM IDENTIFICATION
# =============================================================================

def get_system_name(page):
    '''
    Read the system/console name found at the top of the vault page

    This function is intended to be the single source of truth for determining
    the system name used throughout the script.

    Returns:
        The detected system name, or "Unknown" if it cannot be determined.
    '''
    try:
        title = page.locator("div.sectionTitle").first.text_content()
        return title.strip() if title else "Unknown"

    except Exception:
        return "Unknown"


# =============================================================================
# REGION FILTERING
# =============================================================================

def allowed_region(page):
    '''
    Determine whether the game has at least one allowed region.

    All region flags found on the page are collected and returned. A title is
    considered allowed if any of its region flags match ALLOWED_REGIONS.

    If no region flags are found, the title is allowed by default.

    Returns:
        Tuple containing:
            - bool: Whether the title is allowed based on its regions.
            - list: All region names detected on the page.
    '''
    try:
        flags = page.locator("img.flag")

        # If the page does not provide region information, allow the title
        # rather than incorrectly blocking it due to missing metadata.
        if flags.count() == 0:
            print("No region flags found")
            return True, []

        regions = []
        allowed = False

        # Check every region flag associated with the title.
        for flag in flags.element_handles():
            title = flag.get_attribute("title")

            if not title:
                continue

            regions.append(title)

            # A single allowed region is enough to permit the title.
            if title in ALLOWED_REGIONS:
                allowed = True

        if allowed:
            return True, regions

        return False, regions

    except Exception as e:
        # Treat a region-check failure as blocked to avoid downloading a title
        # when its region eligibility cannot be determined reliably.
        print(f"Region check failed: {e}")
        return False, []


# =============================================================================
# SYSTEM / CONSOLE FILTERING
# =============================================================================

def allowed_system(system_name):
    '''
    Determine whether a system is permitted by the configured console filter.

    CONSOLE_FILTER_IS_WHITELIST controls the meaning of CONSOLE_FILTER:
        - True:  Only systems listed in CONSOLE_FILTER are allowed.
        - False: Systems listed in CONSOLE_FILTER are blocked.

    The special value "ALL" disables console filtering entirely.

    Returns:
        True if the system is allowed; otherwise False.
    '''
    # "ALL" overrides the configured whitelist/blacklist behavior.
    if "ALL" in CONSOLE_FILTER:
        print(f"System allowed: {system_name}")
        return True

    if CONSOLE_FILTER_IS_WHITELIST:
        # Whitelist mode: only explicitly listed systems are allowed.
        allowed = system_name in CONSOLE_FILTER
    else:
        # Blacklist mode: explicitly listed systems are blocked.
        allowed = system_name not in CONSOLE_FILTER

    if allowed:
        print(f"System allowed: {system_name}")
    else:
        print(f"Skipping blocked system: {system_name}")

    return allowed


# =============================================================================
# DOWNLOAD CONTINUE HANDLER
# =============================================================================

def handle_continue(page):
    '''
    Click the "Continue" button if the download flow presents one.

    Some downloads may display an intermediate confirmation page warning about
    adblocker usage before the actual download begins. This function handles 
    that optional step.

    Any failure is intentionally ignored because the button is optional and
    the download flow may not require it.
    '''
    try:
        btn = page.locator(
            'input[type="submit"][value="Continue"]'
        )

        if btn.count() > 0 and btn.first.is_visible():
            btn.first.click(
                no_wait_after=True,
                timeout=1000
            )

    except Exception:
        # The Continue button is optional, so failure to find or click it
        # should not interrupt the overall download process.
        pass


# =============================================================================
# DOWNLOAD DIRECTORY MANAGEMENT
# =============================================================================

def get_download_folder(system_name):
    '''
    Return the download directory for a specific system.

    The system name is sanitized before being used as a folder name so that
    characters invalid in filesystem paths are replaced with underscores.

    The directory is created automatically if it does not already exist.

    Returns:
        The full path to the system-specific download directory.
    '''
    title = system_name

    # Replace characters that are invalid in Windows filenames/folder names.
    invalid = '<>:"/\\|?*'

    for ch in invalid:
        title = title.replace(ch, "_")

    folder = os.path.join(ROM_DIR, title)

    # Create the system folder and any missing parent directories.
    os.makedirs(folder, exist_ok=True)

    return folder


# =============================================================================
# DOWNLOAD FLOW
# =============================================================================

def try_download(page, system_name):
    '''
    Attempt to download the current Vault title.

    The function:
        1. Finds the Download button.
        2. Verifies that the button is actually visible.
        3. Clicks the button and waits for a download event.
        4. Handles an optional Continue confirmation.
        5. Saves the downloaded file into the system-specific folder.

    Returns:
        Tuple containing:
            - status: The result of the download attempt.
            - filename: The downloaded filename, or None if no file was saved.
    '''
    btn = page.locator(
        'button[type="submit"]:has-text("Download")'
    )

    # A matching locator may exist in the DOM without being usable.
    # Require at least one visible button before attempting the download.
    if btn.count() == 0 or not btn.first.is_visible():
        return "no_download_button", None

    try:
        # Wait for the browser's download event while clicking the button.
        # This ensures the script captures the resulting download object.
        with page.expect_download(timeout=15000) as download_info:
            btn.first.click()

            # Handle any optional confirmation step that appears after
            # clicking the Download button.
            handle_continue(page)

        download = download_info.value
        filename = download.suggested_filename

        # Save the file under the folder corresponding to its system.
        folder = get_download_folder(system_name)

        download.save_as(
            os.path.join(folder, filename)
        )

        print(f"Saved: {filename}")

        return "downloaded", filename

    except TimeoutError:
        # The Download button was clicked, but Playwright did not receive
        # a download event within the configured timeout.
        return "no_download_event", None


# =============================================================================
# MAIN PROCESSING LOOP
# =============================================================================

def main():
    '''
    Process the configured range of Vimm's Lair Vault IDs.

    Each Vault ID is:
        - Loaded from the Vault URL.
        - Checked for a missing/nonexistent title.
        - Assigned a system name.
        - Checked against the allowed region list.
        - Checked against the console filter.
        - Downloaded if eligible.
        - Logged to the SQLite database.

    Existing database records are used to determine which Vault IDs need
    processing based on the configured final and retryable statuses.
    '''
    # Ensure the logging database and vault_log table exist before processing.
    init_db()

    with sync_playwright() as p:
        # Run Chromium in visible mode so the browser can be monitored during
        # the download process.
        browser = p.chromium.launch(
            headless=False
        )

        # Enable Playwright's download handling for the browser context.
        context = browser.new_context(
            accept_downloads=True
        )

        page = context.new_page()

        # Determine which Vault IDs need to be processed before starting.
        vault_ids = get_vault_ids_to_process()

        print(f"Found {len(vault_ids)} vault IDs to process")

        for i in vault_ids:
            vault_start = time.time()
            url = VIMM_URL.format(i)

            print(f"\n[{i}] Visiting {url}")

            # These values are populated during processing and used when
            # writing the final result to the database.
            status = None
            filename = None
            system_name = None

            try:
                start = time.time()

                # Load the Vault page and wait only until the initial HTML
                # document has been loaded.
                page.goto(
                    url,
                    timeout=30000,
                    wait_until="domcontentloaded"
                )

                # Detect pages where the requested Vault ID does not
                # correspond to an available game/title.
                no_game_block = page.locator(
                    "main.mainContent:has-text('Error: Title not found'), "
                    "p:has-text('Game not found.'), "
                    "h2:has-text('404 Not Found')"
                )

                if no_game_block.count() > 0:
                    status = "no_game"
                    system_name = None

                else:
                    # Read the system name once and reuse it for all subsequent
                    # filtering and download operations.
                    system_name = get_system_name(page)

                    # ---------------------------------------------------------
                    # REGION CHECK
                    # ---------------------------------------------------------
                    # Reject titles that do not contain any configured
                    # acceptable region.
                    ok_region, regions = allowed_region(page)

                    if not ok_region:
                        log_vault(
                            i,
                            system_name,
                            "region_blocked"
                        )

                        print(f"[{i}] Region not allowed")
                        print(
                            f"[{i}] Total vault time: "
                            f"{time.time() - vault_start:.2f}s"
                        )

                        continue

                    # ---------------------------------------------------------
                    # SYSTEM CHECK
                    # ---------------------------------------------------------
                    # Apply the configured console whitelist/blacklist.
                    if not allowed_system(system_name):
                        log_vault(
                            i,
                            system_name,
                            "system_blocked"
                        )

                        print(f"[{i}] System not allowed")
                        print(
                            f"[{i}] Total vault time: "
                            f"{time.time() - vault_start:.2f}s"
                        )

                        continue

                    # ---------------------------------------------------------
                    # DOWNLOAD
                    # ---------------------------------------------------------
                    download_start = time.time()

                    status, filename = try_download(
                        page,
                        system_name
                    )

                    print(
                        f"[{i}] Total Download: "
                        f"{time.time() - download_start:.2f}s"
                    )

                # Record the final processing result for this Vault ID.
                log_vault(
                    i,
                    system_name,
                    status,
                    filename
                )

            except TimeoutError:
                # Record page navigation or other Playwright timeout failures
                # separately so they can be retried on a future run.
                log_vault(
                    i,
                    system_name,
                    "timeout"
                )

                print(f"[{i}] Timeout")

            except Exception as e:
                # Catch unexpected errors so one failed Vault ID does not stop
                # the entire processing run.
                log_vault(
                    i,
                    system_name,
                    f"error: {e}"
                )

                print(f"[{i}] Error: {e}")

            # Report the total time spent processing this individual Vault ID.
            print(
                f"[{i}] Total vault time: "
                f"{time.time() - vault_start:.2f}s"
            )

        # Close the browser after all Vault IDs have been processed.
        browser.close()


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