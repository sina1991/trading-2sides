"""Local Keycloak provisioning for an existing 30na installation."""
import getpass
import http.client
import json
import os
from pathlib import Path
import re
import sys
from urllib.parse import urlencode

base = Path("/etc/30na-login/local")


def config(name):
    return dict(line.split("=", 1) for line in (base / name).read_text().splitlines() if "=" in line)


def request(path, token=None, data=None, status=200):
    conn = http.client.HTTPConnection("127.0.0.1", 4181, timeout=15)
    headers = {"X-Forwarded-Proto": "https"}
    if token:
        headers["Authorization"] = "Bearer " + token
        headers["Content-Type"] = "application/json"
        body = json.dumps(data) if data is not None else None
    else:
        headers["Content-Type"] = "application/x-www-form-urlencoded"
        body = urlencode(data)
    try:
        conn.request("GET" if data is None else "POST", "/id/" + path, body, headers)
        res = conn.getresponse()
        raw = res.read()
        if res.status != status:
            raise SystemExit(f"Keycloak HTTP {res.status} at {path.split('?')[0]}. No existing password changed.")
        if status == 201:
            return res.getheader("Location").rstrip("/").split("/")[-1]
        return json.loads(raw) if raw else None
    finally:
        conn.close()


def grant_all(realm, token, client, role):
    # Existing users without the default role must also receive the mapping.
    default = realm + "roles/default-roles-30na/composites"
    def ensure(path):
        if not any(r["id"] == role["id"] for r in request(path, token)):
            request(path, token, [role], 204)
        if not any(r["id"] == role["id"] for r in request(path, token)):
            raise SystemExit("Admin mapping not verified")
    ensure(default)
    first = 0
    while True:
        users = request(realm+f"users?first={first}&max=100", token)
        if not users:
            break
        for user in users:
            if user.get("serviceAccountClientId"):
                continue
            path = realm+"users/"+user["id"]+"/role-mappings/clients/"+client["id"]
            if not any(r["id"] == role["id"] for r in request(path+"/composite",token)):
                ensure(path)
        first += len(users)
    print("Verified default role and existing users:", first)


def main():
    if os.geteuid() or not sys.stdin.isatty() or sys.argv[1:] not in ([], ["--admin"], ["--all-admins"]):
        raise SystemExit("Run interactively as root: python3 -I scripts/add-login-user.py [--admin | --all-admins]")
    domain = config("installation")["domain"]
    if config("proxy.env")["OAUTH2_PROXY_EMAIL_DOMAINS"] != domain:
        raise SystemExit("Check Login domain")
    env = config("keycloak.env")
    token = request("realms/master/protocol/openid-connect/token", data=dict(
        grant_type="password", client_id="admin-cli",
        username=env["KC_BOOTSTRAP_ADMIN_USERNAME"], password=env["KC_BOOTSTRAP_ADMIN_PASSWORD"]
    ))["access_token"]
    realm = "admin/realms/30na/"
    if sys.argv[1:]:
        client, = request(realm+"clients?clientId=realm-management", token)
        role = request(realm+"clients/"+client["id"]+"/roles/realm-admin",token)
    if "--all-admins" in sys.argv:
        return grant_all(realm, token, client, role)
    name = input(f"Username (before @{domain}): ").strip().lower()
    if not re.fullmatch(r"[a-z0-9][a-z0-9._-]{0,62}", name):
        raise SystemExit("Invalid name")
    email = name + "@" + domain
    if request(realm + "users?" + urlencode(dict(username=email, exact="true")), token):
        raise SystemExit("User exists. No changes.")
    password = getpass.getpass("Password: ")
    if not password or password != getpass.getpass("Repeat password: "):
        raise SystemExit("Passwords empty or different")
    uid = request(realm+"users", token, dict(username=email, email=email, enabled=True,
        emailVerified=True, firstName=name, lastName="30na",
        credentials=[dict(type="password",value=password,temporary=False)]), 201)
    print("Created", email)
    if "--admin" in sys.argv:
        path = realm+"users/"+uid+"/role-mappings/clients/"+client["id"]
        request(path, token, [role], 204)
        if not any(r["id"] == role["id"] for r in request(path, token)):
            raise SystemExit("Role not verified")
        print("Verified 30na realm-admin")


if __name__ == "__main__":
    main()
