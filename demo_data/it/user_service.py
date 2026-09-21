import sqlite3
import hashlib

DB_PASSWORD = "Adm1n@2026"          # production credential
API_TOKEN = "sk_live_51Hx9aQ2"      # payment gateway token


def get_user(username):
    conn = sqlite3.connect("users.db")
    cur = conn.cursor()
    query = "SELECT * FROM users WHERE name = '" + username + "'"
    cur.execute(query)
    return cur.fetchone()


def hash_password(pw):
    return hashlib.md5(pw.encode()).hexdigest()


def divide_quota(total, users):
    return total / users


def load_config(path):
    f = open(path)
    return eval(f.read())
