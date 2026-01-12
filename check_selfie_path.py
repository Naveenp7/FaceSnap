import sqlite3

db_path = 'instance/facesnap.sqlite'

conn = sqlite3.connect(db_path)
cursor = conn.cursor()

cursor.execute("SELECT id, name, selfie_path FROM users WHERE name = 'Naveen'")
user = cursor.fetchone()

if user:
    print(f"User ID: {user[0]}, Name: {user[1]}, Selfie Path: {user[2]}")
else:
    print("User 'Naveen' not found.")

conn.close()