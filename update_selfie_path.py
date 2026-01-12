import sqlite3

db_path = 'instance/facesnap.sqlite'

conn = sqlite3.connect(db_path)
cursor = conn.cursor()

# Fetch the current selfie_path for 'Naveen'
cursor.execute("SELECT id, selfie_path FROM users WHERE name = 'Naveen'")
user = cursor.fetchone()

if user:
    user_id = user[0]
    current_selfie_path = user[1]
    
    # Replace backslashes with forward slashes
    new_selfie_path = current_selfie_path.replace('\\', '/')
    
    # Update the database
    cursor.execute("UPDATE users SET selfie_path = ? WHERE id = ?", (new_selfie_path, user_id))
    conn.commit()
    print(f"Updated selfie_path for User ID {user_id} from '{current_selfie_path}' to '{new_selfie_path}'")
else:
    print("User 'Naveen' not found.")

conn.close()