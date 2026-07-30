import requests
import sqlite3
import time

from logger import setup_logging
from config import (
    RA_HASH_DB,
    RA_USERNAME,
    RA_API_KEY,
)


# =============================================================================
# DATABASE SETUP
# =============================================================================

def create_database():
    '''
    Create the RetroAchievements hash database if it does not already exist.

    The ra_hashes table stores a mapping between ROM hashes and the
    RetroAchievements game they belong to.

    Table columns:
        - hash: The MD5 hash of the ROM file.
        - game_id: The RetroAchievements game ID.
        - title: The RetroAchievements game title.
        - console_id: The RetroAchievements console/system ID.
    '''
    conn = sqlite3.connect(RA_HASH_DB)
    cursor = conn.cursor()

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS ra_hashes (
            hash TEXT PRIMARY KEY,
            game_id INTEGER,
            title TEXT,
            console_id INTEGER
        )
    """)

    conn.commit()
    conn.close()


# =============================================================================
# HASH STORAGE
# =============================================================================

def insert_hashes(cursor, game, hashes):
    '''
    Insert all hashes returned for a RetroAchievements game.

    INSERT OR IGNORE prevents duplicate hashes from causing a database error.
    This is important because the hash column is the table's primary key and
    the same ROM hash may potentially be associated with multiple API results.

    Args:
        cursor: Active SQLite database cursor.
        game: RetroAchievements game information returned by the API.
        hashes: List of hash records returned by the game hash API.
    '''
    for item in hashes:
        cursor.execute("""
            INSERT OR IGNORE INTO ra_hashes
            (
                hash,
                game_id,
                title,
                console_id
            )
            VALUES (?, ?, ?, ?)
        """, (
            item["MD5"],
            game["ID"],
            game["Title"],
            game["ConsoleID"]
        ))


# =============================================================================
# RETROACHIEVEMENTS API - CONSOLES
# =============================================================================

def get_consoles():
    '''
    Retrieve the list of consoles/systems available from RetroAchievements.

    Returns:
        A list of console records from the RetroAchievements API.

        An empty list is returned if the API request fails.
    '''
    url = "https://retroachievements.org/API/API_GetConsoleIDs.php"

    params = {
        "u": RA_USERNAME,
        "y": RA_API_KEY
    }

    response = requests.get(url, params=params)

    # Print the API response when the request fails so the error details
    # can be inspected during troubleshooting.
    if response.status_code != 200:
        print(response.text)
        return []

    return response.json()


# =============================================================================
# RETROACHIEVEMENTS API - GAMES
# =============================================================================

def get_games_by_console(console_id):
    '''
    Retrieve all games associated with a specific RetroAchievements console.

    Args:
        console_id: The RetroAchievements console/system ID.

    Returns:
        A list of game records for the specified console.

        An empty list is returned if the API request fails.
    '''
    url = "https://retroachievements.org/API/API_GetGameList.php"

    params = {
        "u": RA_USERNAME,
        "y": RA_API_KEY,
        "i": console_id
    }

    response = requests.get(url, params=params)

    # Print the API response when the request fails so the error details
    # can be inspected during troubleshooting.
    if response.status_code != 200:
        print(response.text)
        return []

    return response.json()


# =============================================================================
# RETROACHIEVEMENTS API - GAME HASHES
# =============================================================================

def get_game_hashes(game_id):
    '''
    Retrieve all known ROM hashes for a RetroAchievements game.

    The request is retried up to five times when a network or HTTP request
    error occurs. If the API rate-limits the request with HTTP 429, the
    function waits 60 seconds before retrying.

    Other request failures wait 30 seconds between attempts.

    Args:
        game_id: The RetroAchievements game ID.

    Returns:
        A list of hash records returned by the API.

        An empty list is returned if all retry attempts fail.
    '''
    url = "https://retroachievements.org/API/API_GetGameHashes.php"

    params = {
        "u": RA_USERNAME,
        "y": RA_API_KEY,
        "i": game_id
    }

    # Retry failed requests up to five total attempts.
    for attempt in range(5):
        try:
            response = requests.get(
                url,
                params=params,
                timeout=30
            )

            # RetroAchievements has temporarily rejected the request because
            # too many requests were made. Use a longer delay before retrying.
            if response.status_code == 429:
                print("Rate limited, waiting 60 seconds...")
                time.sleep(60)
                continue

            # Raise an exception for other HTTP errors so they are handled
            # by the retry logic below.
            response.raise_for_status()

            # The API stores the game hashes inside the "Results" field.
            return response.json().get("Results", [])

        except requests.exceptions.RequestException as e:
            print(
                f"Attempt {attempt + 1}/5 failed "
                f"for game {game_id}: {e}"
            )

            # Wait before retrying unless this was the final attempt.
            if attempt < 4:
                time.sleep(30)

    # All five attempts failed, so skip this game and allow the main process
    # to continue with the next game.
    print(f"Giving up on game {game_id}")
    return []


# =============================================================================
# MAIN PROCESSING LOOP
# =============================================================================

def main():
    '''
    Download and store RetroAchievements ROM hashes for all available games.

    Processing flow:
        1. Create the local hash database.
        2. Retrieve all RetroAchievements consoles.
        3. Retrieve all games for each console.
        4. Skip games that already have hashes stored locally.
        5. Retrieve hashes for new games.
        6. Store the hashes in the local SQLite database.
        7. Commit changes after each console is processed.
        8. Print progress and final processing statistics.

    Existing games are skipped based on their game_id, allowing the script
    to be safely stopped and restarted without reprocessing completed games.
    '''
    # Ensure the database and ra_hashes table exist before processing.
    create_database()

    # Retrieve the complete list of RetroAchievements consoles.
    consoles = get_consoles()

    # Track totals across all consoles processed during this run.
    total_games = 0
    total_hashes = 0

    # Keep one database connection open for the duration of the main process
    # rather than opening and closing a connection for every game.
    conn = sqlite3.connect(RA_HASH_DB)
    cursor = conn.cursor()

    # Process each RetroAchievements console individually.
    for console in consoles:

        console_id = console["ID"]

        print()
        print(
            f"Processing {console['Name']} "
            f"(ID {console_id})"
        )

        # Retrieve all games belonging to the current console.
        games = get_games_by_console(console_id)

        # ---------------------------------------------------------------------
        # GAME PROCESSING
        # ---------------------------------------------------------------------
        # Process each game returned by the console's game list.
        processed = 0
        hash_count = 0

        for game in games:

            # Check whether this game already has at least one hash stored.
            # If so, assume the game has already been processed and skip it.
            already_done = cursor.execute("""
                SELECT 1
                FROM ra_hashes
                WHERE game_id = ?
                LIMIT 1
            """, (game["ID"],)).fetchone()

            if already_done:
                continue

            # Retrieve all known ROM hashes for the current game.
            hashes = get_game_hashes(game["ID"])

            # Store the returned hashes in the local database.
            insert_hashes(
                cursor,
                game,
                hashes
            )

            # Add a short delay between API requests to reduce the likelihood
            # of triggering RetroAchievements rate limiting.
            time.sleep(0.05)

            # Update progress counters for the current console.
            processed += 1
            hash_count += len(hashes)

            # Update totals for the entire run.
            total_games += 1
            total_hashes += len(hashes)

            # Print progress every 100 newly processed games.
            if processed % 100 == 0:
                print(
                    f"Processed {processed:,}/{len(games):,} games "
                    f"| Hashes stored: {hash_count:,}"
                )

        # Commit all hash records collected for this console.
        # Committing per console provides a balance between performance and
        # data safety if the script is interrupted during a later console.
        conn.commit()

        print(
            f"Finished {console['Name']} "
            f"| Games: {processed:,} "
            f"| Hashes: {hash_count:,}"
        )

    # Close the database connection after all consoles have been processed.
    conn.close()

    # Print final statistics for this execution.
    print()
    print("Finished")
    print(f"Games processed: {total_games:,}")
    print(f"Hashes stored: {total_hashes:,}")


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