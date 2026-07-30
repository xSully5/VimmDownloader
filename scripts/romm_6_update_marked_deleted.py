import argparse
import csv
import os
import sqlite3
import sys
import time

from logger import setup_logging
from config import (
    ROM_MARKED_DELETE_DB,
    DATABASES_DIR
)


# =============================================================================
# MAIN PROCESSING
# =============================================================================

def main():
    '''
    Update the deleted status of ROM entries using values from a CSV file.

    The CSV file must contain:
        - vault_id
        - deleted

    The vault_id is used to identify the corresponding database record, and
    the deleted value is updated to either True or False.

    The CSV file and output database are both expected to be located in the
    configured DATABASES_DIR directory.
    '''

    # -------------------------------------------------------------------------
    # COMMAND-LINE ARGUMENTS
    # -------------------------------------------------------------------------
    # Define the command-line interface for specifying the CSV file to import.
    parser = argparse.ArgumentParser(
        description="Update the deleted column in rom_marked_deletion from a CSV."
    )
    parser.add_argument(
        "csv_file",
        help="CSV file located in the database folder."
    )

    args = parser.parse_args()

    # Build the full paths to the CSV input file and target database.
    csv_path = os.path.join(DATABASES_DIR, args.csv_file)
    db_path = os.path.join(DATABASES_DIR, ROM_MARKED_DELETE_DB)

    # -------------------------------------------------------------------------
    # FILE VALIDATION
    # -------------------------------------------------------------------------
    # Verify that the requested CSV file exists before attempting to read it.
    if not os.path.isfile(csv_path):
        sys.exit(f"Error: CSV not found: {csv_path}")

    # Verify that the target database exists before attempting to update it.
    if not os.path.isfile(db_path):
        sys.exit(f"Error: Database not found: {db_path}")

    # -------------------------------------------------------------------------
    # DATABASE CONNECTION
    # -------------------------------------------------------------------------
    # Open the target database and create a cursor for executing updates.
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()

    try:
        # ---------------------------------------------------------------------
        # CSV IMPORT
        # ---------------------------------------------------------------------
        # Open the CSV using utf-8-sig so files exported with a UTF-8 BOM are
        # handled correctly.
        with open(csv_path, newline="", encoding="utf-8-sig") as f:
            reader = csv.DictReader(f)

            # Verify that all columns required for the database update exist.
            required = {"vault_id", "deleted"}
            missing = required - set(reader.fieldnames or [])

            if missing:
                raise ValueError(
                    f"CSV is missing required column(s): {', '.join(sorted(missing))}"
                )

            # Store validated updates in memory so the database can be updated
            # efficiently using executemany().
            updates = []

            # Start at line 2 because line 1 contains the CSV header.
            for line_num, row in enumerate(reader, start=2):
                vault_id = row["vault_id"].strip()
                deleted = row["deleted"].strip()

                # Only accept the exact True/False values expected by the
                # database update process.
                if deleted not in ("True", "False"):
                    raise ValueError(
                        f"Invalid value in 'deleted' column on line {line_num}: "
                        f"'{deleted}'. Expected 'True' or 'False'."
                    )

                # Convert vault_id from its CSV string representation into
                # an integer before sending it to SQLite.
                try:
                    vault_id = int(vault_id)
                except ValueError:
                    raise ValueError(
                        f"Invalid vault_id on line {line_num}: '{vault_id}'"
                    )

                # Store the values in the order expected by the SQL UPDATE:
                # deleted, vault_id
                updates.append((deleted, vault_id))

        # ---------------------------------------------------------------------
        # DATABASE UPDATE
        # ---------------------------------------------------------------------
        # Apply all validated CSV updates to the database in a single batch.
        cursor.executemany(
            f"""
            UPDATE rom_marked_deletion
            SET deleted = ?
            WHERE vault_id = ?
            """,
            updates,
        )

        # Commit all changes only after every update has been successfully
        # executed. This prevents a partially completed update from being
        # saved if an error occurs.
        conn.commit()

        print(f"Updated {cursor.rowcount} row(s).")

    except Exception as e:
        # Roll back any changes made during this run if an error occurs.
        conn.rollback()
        sys.exit(f"Error: {e}")

    finally:
        # Always close the database connection when processing is complete.
        conn.close()


# =============================================================================
# SCRIPT ENTRY POINT
# =============================================================================

if __name__ == "__main__":
    # Configure logging before starting the script.
    setup_logging()
    start_time = time.perf_counter()

    main()

    # Calculate and display the total script runtime.
    end_time = time.perf_counter()
    elapsed = end_time - start_time

    hours, remainder = divmod(elapsed, 3600)
    minutes, seconds = divmod(remainder, 60)

    print()
    print(
        f"Total runtime: {int(hours):02d}:{int(minutes):02d}:{seconds:05.2f}"
    )