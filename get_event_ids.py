import sqlite3
import os

DATABASE = 'instance/facesnap.sqlite'

def get_db_connection():
    conn = sqlite3.connect(DATABASE)
    conn.row_factory = sqlite3.Row
    return conn

def get_event_ids():
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute('SELECT id, name FROM events')
    events = cursor.fetchall()
    conn.close()
    return events

if __name__ == '__main__':
    event_ids = get_event_ids()
    if event_ids:
        print("Available Event IDs:")
        for event in event_ids:
            print(f"ID: {event['id']}, Name: {event['name']}")
    else:
        print("No events found in the database.")