// One trusted OS user and one Wine prefix. No network or DLL imports.
input bool EnableDemo=false;
const long Magic=20301991;
int phase=0, guard=INVALID_HANDLE;
string root, role, identity;
ulong lastBeat=0;
string sym="XAUUSD";

string Digest()
{
   uchar data[],key[],hash[];
   string login=IntegerToString(AccountInfoInteger(ACCOUNT_LOGIN));
   int n=StringToCharArray(login,data,0,WHOLE_ARRAY,CP_UTF8);
   if(n<2) return "";
   ArrayResize(data,n-1);
   if(CryptEncode(CRYPT_HASH_SHA256,data,key,hash)!=32) return "";
   string out="";
   for(int i=0;i<32;i++) out+=StringFormat("%02x",(int)hash[i]);
   return out;
}

bool ValidAccount()
{
   return EnableDemo && AccountInfoInteger(ACCOUNT_TRADE_MODE)==ACCOUNT_TRADE_MODE_DEMO
      && AccountInfoString(ACCOUNT_SERVER)=="MetaQuotes-Demo"
      && AccountInfoString(ACCOUNT_CURRENCY)=="USD"
      && AccountInfoInteger(ACCOUNT_MARGIN_MODE)==ACCOUNT_MARGIN_MODE_RETAIL_HEDGING
      && TerminalInfoInteger(TERMINAL_CONNECTED) && identity==Digest()
      && TerminalInfoInteger(TERMINAL_TRADE_ALLOWED) && MQLInfoInteger(MQL_TRADE_ALLOWED)
      && AccountInfoInteger(ACCOUNT_TRADE_ALLOWED) && AccountInfoInteger(ACCOUNT_TRADE_EXPERT);
}

string ReadMsg(string file)
{
   int h=FileOpen(root+file,FILE_COMMON|FILE_READ|FILE_TXT|FILE_ANSI|FILE_SHARE_READ);
   if(h==INVALID_HANDLE) return "";
   string text="";
   if(FileSize(h)<=1024) text=FileReadString(h);
   FileClose(h);
   return text;
}

bool Publish(string file,string msg,bool replace=true)
{
   string tmp=root+role+".tmp";
   int h=FileOpen(tmp,FILE_COMMON|FILE_WRITE|FILE_TXT|FILE_ANSI);
   if(h==INVALID_HANDLE) return false;
   bool ok=(int)FileWriteString(h,msg)==StringLen(msg);
   FileFlush(h);
   FileClose(h);
   return ok && FileMove(tmp,FILE_COMMON,root+file,FILE_COMMON|(replace ? FILE_REWRITE : 0));
}

int Boot(string name)
{
   role=name;
   string path=TerminalInfoString(TERMINAL_PATH);
   string suffix=(role=="prop" ? "Prop" : "Personal");
   for(int i=1;i<=3;i++)
      if(path=="C:\\"+(i==1 ? "" : "Phase"+IntegerToString(i))+suffix) phase=i;
   identity=Digest();
   if(phase==0 || StringLen(identity)!=64 || !SymbolSelect(sym,true)) return INIT_FAILED;
   root="TwoSides15\\p"+IntegerToString(phase)+"-";
   guard=FileOpen(root+role+".lock",FILE_COMMON|FILE_WRITE|FILE_BIN);
   if(guard==INVALID_HANDLE || !EventSetMillisecondTimer(20)) return INIT_FAILED;
   return INIT_SUCCEEDED;
}

void OnDeinit(const int reason)
{
   EventKillTimer();
   if(guard!=INVALID_HANDLE)
   {
      Publish(role,"TS15|"+identity+"|OFF");
      FileClose(guard);
   }
}

// Safe relay test also works while EnableDemo=false.
string lastPing="";
void Ping()
{
   string value=ReadMsg(role=="prop" ? "ping" : "relay");
   if(StringLen(value)!=24 || value==lastPing) return;
   if(Publish(role=="prop" ? "relay" : "pong",value)) lastPing=value;
}

bool Ready()
{
   Ping();
   bool ok=ValidAccount();
   ulong now=GetTickCount64();
   if(now-lastBeat>=400)
   {
      Publish(role,"TS15|"+identity+(ok ? "|READY" : "|OFF"));
      lastBeat=now;
   }
   return ok;
}

struct Pair
{
   string key, propHash, personalHash, prefix;
   long stamp, position, order, deal, deadline;
   bool buy;
   double lots, sl, tp, follow, funds;
   int deviation;
};

bool LoadPair(Pair &p)
{
   string f[];
   if(StringSplit(ReadMsg("cmd"),'|',f)!=16 || f[0]!="TS15" || StringLen(f[1])!=24) return false;
   for(int k=0;k<24;k++)
      if(StringFind("0123456789abcdef",StringSubstr(f[1],k,1))<0) return false;
   p.key=f[1]; p.propHash=f[2]; p.personalHash=f[3];
   p.stamp=StringToInteger(f[4]); p.position=StringToInteger(f[5]);
   p.order=StringToInteger(f[6]); p.deal=StringToInteger(f[7]); p.buy=f[8]=="BUY";
   p.lots=StringToDouble(f[9]); p.sl=StringToDouble(f[10]); p.tp=StringToDouble(f[11]);
   p.follow=StringToDouble(f[12]); p.deviation=(int)StringToInteger(f[13]);
   p.funds=StringToDouble(f[14]); p.deadline=StringToInteger(f[15]);
   p.prefix=IntegerToString(phase)+":"+IntegerToString(p.stamp)+":";
   double target=phase==1 ? 0.10 : (phase==2 ? 0.18 : 0.27);
   return (role=="prop" ? p.propHash : p.personalHash)==identity
      && p.propHash!=p.personalHash && (p.buy || f[8]=="SELL")
      && p.position>0 && p.order>0 && p.deal>0 && p.stamp>0 && p.stamp%60==0
      && p.deadline>p.stamp && p.deadline<=p.stamp+60
      && p.lots>0 && p.lots<=0.8 && p.sl>0 && p.tp>0 && p.follow==target
      && p.funds>0 && p.deviation==30;
}
