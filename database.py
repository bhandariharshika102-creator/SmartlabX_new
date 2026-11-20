import mysql.connector

def get_db_connection():
    try:
        conn = mysql.connector.connect(
            host="localhost",
            user="root",
            password="Harshika2008",  # <-- yahan apna naya MySQL root password daalo
            database="smartlabx_New"
        )
        return conn
    except mysql.connector.Error as err:
        print(f"Database Error: {err}")
        return None