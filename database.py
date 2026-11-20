import os
import pymysql
import cloudinary

def get_db_connection():
    try:
        conn = pymysql.connect(
            host=os.environ.get("TIDB_HOST"),
            user=os.environ.get("TIDB_USER"),
            password=os.environ.get("TIDB_PASSWORD"),
            database=os.environ.get("TIDB_DB"),
            port=4000,
            ssl={"ca": "/etc/ssl/certs/ca-certificates.crt"},
            cursorclass=pymysql.cursors.DictCursor,
            connect_timeout=10
        )
        # app.py me dictionary=True likha hai, usko ignore karne ke liye ye fix
        _orig_cursor = conn.cursor
        def _patched_cursor(*args, **kwargs):
            kwargs.pop("dictionary", None)
            return _orig_cursor(*args, **kwargs)
        conn.cursor = _patched_cursor
        return conn
    except Exception as e:
        print(f"Database Error: {e}")
        return None

def get_db():
    return get_db_connection()

cloudinary.config(
    cloud_name=os.environ.get("CLOUD_NAME"),
    api_key=os.environ.get("CLOUD_API_KEY"),
    api_secret=os.environ.get("CLOUD_API_SECRET")
)
