import argparse
import sqlite3
import os
import time

from logger import setup_logging
from config import (
    VAULT_DB,
    ROM_MARKED_DELETE_DB,
)


# Status assigned to vault entries after the associated ROM file is deleted.
STATUS = "download_deleted"


# =============================================================================
# MAIN PROCESSING
# =============================================================================

def main(dry_run=False):
    '''
    Delete ROM files marked for deletion and update their corresponding
    vault_log status.

    When dry_run is enabled, the script reports which files would be deleted
    and which database records would be updated without making any changes.

    ROMs are identified using vault_id values from the rom_marked_deletion
    database. The corresponding filepath and vault status are retrieved from
    vault.db.
    '''

    # Open the database containing the ROM deletion decisions.
    delete_conn = sqlite3.connect(ROM_MARKED_DELETE_DB)
    delete_cursor = delete_conn.cursor()

    # Open the main vault database containing file paths and statuses.
    vault_conn = sqlite3.connect(VAULT_DB)
    vault_cursor = vault_conn.cursor()

    try:
        # ---------------------------------------------------------------------
        # FIND ROMS MARKED FOR DELETION
        # ---------------------------------------------------------------------
        # Retrieve all vault IDs that have been marked as deleted.
        delete_cursor.execute("""
            SELECT vault_id
            FROM rom_marked_deletion
            WHERE LOWER(deleted) = 'true'
        """)

        rows = delete_cursor.fetchall()

        # Exit early if there are no ROMs marked for deletion.
        if not rows:
            print("No marked ROMs found.")
            return

        deleted_count = 0
        missing_count = 0
        updated_count = 0

        # ---------------------------------------------------------------------
        # PROCESS EACH ROM
        # ---------------------------------------------------------------------
        # Process each marked ROM using its vault_id to locate the corresponding
        # entry in the main vault database.
        for (vault_id,) in rows:

            # Retrieve the file path associated with this vault ID.
            vault_cursor.execute("""
                SELECT filepath
                FROM vault_log
                WHERE vault_id = ?
            """, (vault_id,))

            result = vault_cursor.fetchone()

            # If the vault ID does not exist in vault_log, there is no file
            # information available to process.
            if not result:
                print(f"Vault ID {vault_id}: not found in vault_log")
                continue

            filepath = result[0]

            # -----------------------------------------------------------------
            # DELETE ROM FILE
            # -----------------------------------------------------------------
            # Check that a file path exists and that the file is currently
            # present on disk.
            if filepath and os.path.exists(filepath):

                if dry_run:
                    # In dry-run mode, report the action without deleting
                    # anything from the filesystem.
                    print(f"[DRY RUN] Would delete: {filepath}")

                else:
                    try:
                        # Delete the ROM file from the filesystem.
                        os.remove(filepath)
                        print(f"Deleted: {filepath}")
                        deleted_count += 1

                    except Exception as e:
                        # If deletion fails, do not update the database status
                        # because the file was not successfully deleted.
                        print(f"Failed deleting {filepath}: {e}")
                        continue

            else:
                # Track files that are already missing from the filesystem.
                print(f"Missing file: {filepath}")
                missing_count += 1

            # -----------------------------------------------------------------
            # UPDATE VAULT STATUS
            # -----------------------------------------------------------------
            # In dry-run mode, report the database change without modifying
            # vault.db.
            if dry_run:
                print(
                    f"[DRY RUN] Would update vault_id {vault_id} "
                    f"status -> {STATUS}"
                )

            else:
                # Mark the vault entry as having its downloaded file deleted.
                vault_cursor.execute("""
                    UPDATE vault_log
                    SET status = ?
                    WHERE vault_id = ?
                """, (STATUS, vault_id))

                updated_count += 1

        # Commit all status updates after every ROM has been processed.
        if not dry_run:
            vault_conn.commit()

        print()

        # ---------------------------------------------------------------------
        # SUMMARY
        # ---------------------------------------------------------------------
        if dry_run:
            print(
                "Dry run complete. No files deleted and no database changes made."
            )
        else:
            print(f"Deleted files: {deleted_count}")
            print(f"Missing files: {missing_count}")
            print(f"Statuses updated: {updated_count}")

    finally:
        # Always close both database connections when processing is complete.
        delete_conn.close()
        vault_conn.close()


# =============================================================================
# SCRIPT ENTRY POINT
# =============================================================================

if __name__ == "__main__":
    # Configure logging before starting the script.
    setup_logging()
    start_time = time.perf_counter()

    # Define the command-line interface and optional dry-run mode.
    parser = argparse.ArgumentParser(
        description="Delete ROMs marked for deletion and update vault status."
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Show what would happen without deleting files or updating the database."
    )

    args = parser.parse_args()

    # Run the deletion process using the selected dry-run mode.
    main(dry_run=args.dry_run)

    # Calculate and display the total script runtime.
    end_time = time.perf_counter()
    run_time = end_time - start_time

    hours, remainder = divmod(run_time, 3600)
    minutes, seconds = divmod(remainder, 60)

    print()
    print(
        f"Total runtime: {int(hours):02d}:{int(minutes):02d}:{seconds:05.2f}"
    )