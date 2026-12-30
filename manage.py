# ------ [MANAGEMENT COMMANDS] ------
# Command line tool to administer users, sessions, locks and backups without the web interface.
import getpass
import sys
import time
from pathlib import Path

from backend import auth, backup, db
from backend.config import INITIAL_USER

USAGE = """MyCloud management

  python manage.py passwd [user]     change a password, or create the user; closes that user's sessions
  python manage.py users             list users
  python manage.py sessions          list open sessions
  python manage.py logout-all        close every session
  python manage.py backup [folder]   save a copy of data/ as a ZIP file
  python manage.py unlock            clear the locks caused by failed logins"""


# ------ [HELPERS] ------
# With a single account, "passwd" does not need its name.
def default_user() -> str:
    users = list(auth.load_users())
    return users[0] if len(users) == 1 else INITIAL_USER


# ------ [COMMANDS] ------
# Dispatches the first argument to its command; anything unknown prints the usage and exits with an error.
def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    arg = sys.argv[2] if len(sys.argv) > 2 else ""
    db.init()
    if cmd == "passwd":
        user = arg or default_user()
        pw = getpass.getpass(f"New password for {user}: ")
        problem = auth.password_problem(pw, user)
        if problem:
            sys.exit(problem + ".")
        if pw != getpass.getpass("Repeat the password: "):
            sys.exit("They do not match.")
        auth.set_password(user, pw)
        print(f"Password of {user} updated. Every open session of that user has been closed.")
    elif cmd == "users":
        print("\n".join(auth.load_users()) or "(no users: start the server to create the first one)")
    elif cmd == "sessions":
        with db.connect() as c:
            rows = c.execute("SELECT * FROM sessions WHERE expires > ? ORDER BY created", (int(time.time()),)).fetchall()
        for r in rows:
            since = time.strftime("%Y-%m-%d %H:%M", time.localtime(r["created"]))
            print(f"{r['user']:<12} {r['ip']:<16} since {since}  {r['agent'][:60]}")
        print(f"({len(rows)} open session(s))")
    elif cmd == "logout-all":
        with db.connect() as c:
            n = c.execute("DELETE FROM sessions").rowcount
        print(f"{n} session(s) closed.")
    elif cmd == "backup":
        out = backup.create(Path(arg).resolve()) if arg else backup.create()
        print(f"Backup created: {out}")
    elif cmd == "unlock":
        with db.connect() as c:
            n = c.execute("DELETE FROM login_fail").rowcount
        print(f"{n} failed attempt(s) deleted: nothing is locked.")
    else:
        sys.exit(USAGE)


if __name__ == "__main__":
    main()
