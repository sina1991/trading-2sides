"""Root-only rotation of an existing phase-one demo binding. No trade operations."""
import hashlib
import json
import os
from pathlib import Path
import pwd
import re
import sqlite3
import subprocess
import sys
import tempfile
import time

HOME_DIR = Path("/var/lib/twosides-demo")
DROP = Path("/etc/systemd/system/twosides-lab.service.d/59-demo-test.conf")
APP = Path("/opt/twosides-lab")
SERVER = "MetaQuotes-Demo"


def need(ok, message):
    if not ok:
        raise SystemExit(message)


def digest(login):
    return hashlib.sha256(login.encode()).hexdigest()


def read_states():
    from cryptography.fernet import Fernet
    key = Fernet(Path("/etc/twosides-lab/vault").read_bytes().strip())
    pid = subprocess.check_output(
        ["systemctl", "show", "-p", "MainPID", "--value", "twosides-lab"], text=True
    ).strip()
    need(pid.isdecimal() and pid != "0", "Lab is not running.")
    environment = (Path("/proc") / pid / "environ").read_bytes().split(b"\0")
    filename = ("dashboard.sqlite" if b"TWOSIDES_CHAIN_LEDGER=dashboard.sqlite" in environment
                else "direct.sqlite")
    db = HOME_DIR / ".local/state/twosides-lab" / filename
    conn = sqlite3.connect(db.as_uri()+"?mode=ro", uri=True)
    try:
        return {i: json.loads(key.decrypt(row)) for i,row in conn.execute("SELECT id,payload FROM phases")}
    finally:
        conn.close()


def validate(states, role):
    need(set(states)=={1,2,3} and all(s["status"]=="setup" and not s.get("pair")
          for s in states.values()), "All three phases must be in setup; no changes.")
    first = states[1]
    need(first.get("trial",{}).get("state") not in ("requested","sending","paired","closing","review"),
         "Manual trial unresolved.")
    c = first["accounts"].get(role)
    need(c and c["server"]==SERVER and c["login"].isdecimal(), "Register the new demo in phase 1 first.")
    need(any(x["server"]==SERVER and x["login"]==c["login"]
             for x in states[2]["accounts"].values()), "Phase 1 login does not match a phase 2 demo. Register it in phase 1.")
    return c


WORKER = r'''
import hashlib,json,ntpath,sys
import MetaTrader5 as mt

def verify(path,allowed):
    t,a=mt.terminal_info(),mt.account_info()
    if not t or not t.connected or not a: return "OFFLINE"
    if ntpath.normcase(t.path)!=ntpath.normcase(ntpath.dirname(path)): return "WRONG_PATH"
    if a.trade_mode!=mt.ACCOUNT_TRADE_MODE_DEMO or a.server!="MetaQuotes-Demo" or a.currency!="USD": return "NOT_USD_DEMO"
    if hashlib.sha256(str(a.login).encode()).hexdigest() not in allowed: return "WRONG_IDENTITY"
    if mt.positions_get()!=() or mt.orders_get()!=(): return "EXPOSURE_OR_UNKNOWN"
    return "OK"

def run(path,old,c,running):
    new=hashlib.sha256(c["login"].encode()).hexdigest()
    options=dict(login=int(c["login"]),password=c["password"],server=c["server"])
    try:
        if not mt.initialize(path,portable=True,timeout=40000,**({} if running else options)):
            return "INIT_"+str(mt.last_error()[0])
        if running:
            status=verify(path,(old,new))
            if status!="OK": return status
            if not mt.login(options["login"],password=c["password"],server=c["server"],timeout=30000): return "LOGIN_"+str(mt.last_error()[0])
        return verify(path,(new,))
    finally:
        mt.shutdown()

print(json.dumps(run(*json.loads(sys.stdin.buffer.readline()))),flush=True)
'''


def child():
    sys.path.insert(0,str(APP))
    from lab.broker import run_snapshot
    from lab.probe import terminal_count
    role,old,c=json.loads(sys.stdin.buffer.readline())
    n=terminal_count(1,role)
    need(n<=1,"Duplicate terminal")
    path=os.environ["MT5_1_"+role.upper()]
    need(path=="C:\\"+role.capitalize()+"\\terminal64.exe","Unexpected terminal path")
    result=run_snapshot(["/opt/wine-devel/bin/wine",r"C:\Python311\python.exe","-c",WORKER],
                        [path,old,c,n==1],timeout=85)
    need(result=="OK" and terminal_count(1,role)==1,"MT5 verification failed: "+str(result))
    print("Verified demo identity and empty account.")


def write_drop(data):
    with tempfile.NamedTemporaryFile(dir=DROP.parent,delete=False) as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    os.replace(f.name,DROP)


def main(role):
    import fcntl
    need(os.geteuid()==0 and role in ("prop","personal"),"Run as root with prop or personal")
    lock=open("/run/lock/twosides-headless.lock","a")
    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    pid=subprocess.check_output(["systemctl","show","-p","MainPID","--value","twosides-lab"],text=True).strip()
    proc=Path("/proc")/pid
    need(b"lab.chain" in (proc/"cmdline").read_bytes().split(b"\0"),"Expected active chain")
    raw=dict(os.fsdecode(x).split("=",1) for x in (proc/"environ").read_bytes().split(b"\0") if b"=" in x)
    names=("DISPLAY","XAUTHORITY","WINEPREFIX","MT5_1_PROP","MT5_1_PERSONAL")
    env={k:raw[k] for k in names}
    need(env["WINEPREFIX"]==str(HOME_DIR/".wine11"),"Unexpected Wine prefix")
    env.update(HOME=str(HOME_DIR),WINEDEBUG="-all",LANG="C.UTF-8",PATH="/opt/wine-devel/bin:/usr/bin:/bin")
    c=validate(read_states(),role)
    name="DEMO_"+role.upper()+"_SHA"
    old=raw[name]
    before=DROP.read_bytes()
    marker=("Environment="+name+"="+old).encode()
    need(re.fullmatch("[a-f0-9]{64}",old) and before.splitlines().count(marker)==1,"Unexpected demo configuration")
    user=pwd.getpwnam("twosides-demo")
    cmd=["nsenter","-t",pid,"-m","--","setpriv","--reuid",str(user.pw_uid),"--regid",str(user.pw_gid),
         "--clear-groups","--no-new-privs",str(APP/"venv/bin/python"),"-I","-B","-c",Path(__file__).read_text(),"child"]
    subprocess.run(cmd,input=json.dumps([role,old,c]).encode()+b"\n",env=env,cwd=HOME_DIR,check=True)
    if old==digest(c["login"]):
        print("Binding already current. No restart.")
        return
    need(validate(read_states(),role)==c and DROP.read_bytes()==before,"Configuration changed.")
    backup=Path(tempfile.mkdtemp(dir="/root",prefix="twosides-binding."))/DROP.name
    backup.write_bytes(before)
    backup.chmod(0o600)
    print("Backup:",backup)
    def service(action):
        subprocess.run(["systemctl",action,"twosides-lab"],check=True)
    service("stop")
    try:
        need(validate(read_states(),role)==c,"State changed; rotation cancelled.")
        write_drop(before.replace(marker,("Environment="+name+"="+digest(c["login"])).encode()))
        subprocess.run(["systemctl","daemon-reload"],check=True)
        service("start")
        for _ in range(40):
            current=subprocess.check_output(["systemctl","show","-p","MainPID","--value","twosides-lab"],text=True).strip()
            try:
                p=Path("/proc")/current
                if b"lab.chain" in (p/"cmdline").read_bytes().split(b"\0") and (name+"="+digest(c["login"])).encode() in (p/"environ").read_bytes().split(b"\0"):
                    print("Phase 1 binding verified.")
                    return
            except OSError:
                pass
            time.sleep(1)
        raise SystemExit("Service verification failed")
    except BaseException:
        write_drop(before)
        subprocess.run(["systemctl","daemon-reload"],check=True)
        service("restart")
        raise


if __name__=="__main__":
    try:
        if sys.argv[1:]==["child"]:
            child()
        else:
            main(sys.argv[1] if len(sys.argv)==2 else "")
    except Exception as exc:
        sys.exit("Stopped: "+type(exc).__name__)
