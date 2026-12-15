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

if __name__ == "__main__":
    print(json.dumps(run(*json.loads(sys.stdin.buffer.readline()))),flush=True)
