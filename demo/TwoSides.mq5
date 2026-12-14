#property strict
#property version "1.10"
// Read-only telemetry. No password, trades or network requests.
int OnInit()
{
   if(!EventSetTimer(2)) return INIT_FAILED;
   return INIT_SUCCEEDED;
}
void OnDeinit(const int reason)
{
   EventKillTimer();
   FileDelete("twosides.tsv");
   Comment("");
}
void OnTimer()
{
   if(!TerminalInfoInteger(TERMINAL_CONNECTED) ||
      AccountInfoInteger(ACCOUNT_TRADE_MODE)!=ACCOUNT_TRADE_MODE_DEMO ||
      MQLInfoInteger(MQL_TESTER))
   {
      FileDelete("twosides.tsv");
      Comment("Two Sides: connected demo required");
      return;
   }
   long login=AccountInfoInteger(ACCOUNT_LOGIN);
   string server=AccountInfoString(ACCOUNT_SERVER);
   double balance=AccountInfoDouble(ACCOUNT_BALANCE);
   double equity=AccountInfoDouble(ACCOUNT_EQUITY);
   if(login<=0 || login!=AccountInfoInteger(ACCOUNT_LOGIN) ||
      AccountInfoInteger(ACCOUNT_TRADE_MODE)!=ACCOUNT_TRADE_MODE_DEMO) return;
   int h=FileOpen("twosides.tmp",FILE_WRITE|FILE_CSV|FILE_ANSI,'\t',CP_UTF8);
   if(h==INVALID_HANDLE) return;
   FileWrite(h,"DEMO",login,server,AccountInfoString(ACCOUNT_CURRENCY),
             DoubleToString(balance,2),DoubleToString(equity,2),PositionsTotal(),_Symbol);
   FileClose(h);
   if(FileMove("twosides.tmp",0,"twosides.tsv",FILE_REWRITE))
      Comment("Two Sides: demo monitoring active");
}
