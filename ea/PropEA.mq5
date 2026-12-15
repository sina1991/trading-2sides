#property strict
#include "Channel.mqh"

int OnInit(){ return Boot("prop"); }
string previous="";
ulong lastPulse=0;

// Never infer an exit from an empty position list alone.
bool Closed(const Pair &p)
{
   if(!HistorySelectByPosition(p.position)) return false;
   double out=0;
   int entries=0;
   for(int n=0;n<HistoryDealsTotal();n++)
   {
      ulong d=HistoryDealGetTicket(n);
      if(d==0 || HistoryDealGetString(d,DEAL_SYMBOL)!=sym ||
         HistoryDealGetInteger(d,DEAL_POSITION_ID)!=p.position) return false;
      long kind=HistoryDealGetInteger(d,DEAL_ENTRY);
      bool buy=HistoryDealGetInteger(d,DEAL_TYPE)==DEAL_TYPE_BUY;
      if(kind==DEAL_ENTRY_IN)
      {
         if((long)d!=p.deal || HistoryDealGetInteger(d,DEAL_ORDER)!=p.order ||
            HistoryDealGetInteger(d,DEAL_MAGIC)!=Magic || buy!=p.buy ||
            HistoryDealGetDouble(d,DEAL_VOLUME)!=p.lots) return false;
         entries++;
      }
      else if(kind==DEAL_ENTRY_OUT && buy!=p.buy) out+=HistoryDealGetDouble(d,DEAL_VOLUME);
      else return false;
   }
   return entries==1 && MathAbs(out-p.lots)<1e-8;
}

void Observe()
{
   if(!Ready()) return;
   Pair p;
   if(!LoadPair(p)) return;
   if(previous==p.key+"|CLOSED") return;
   string event="WAIT";
   if(PositionsTotal()==1 && PositionGetTicket(0)>0 &&
      PositionGetInteger(POSITION_IDENTIFIER)==p.position &&
      PositionGetInteger(POSITION_MAGIC)==Magic && PositionGetString(POSITION_SYMBOL)==sym &&
      PositionGetString(POSITION_COMMENT)==p.prefix+"prop" &&
      PositionGetInteger(POSITION_TYPE)==(p.buy ? POSITION_TYPE_BUY : POSITION_TYPE_SELL) &&
      PositionGetDouble(POSITION_VOLUME)==p.lots && PositionGetDouble(POSITION_SL)==p.sl &&
      PositionGetDouble(POSITION_TP)==p.tp && OrdersTotal()==0)
      event="OPEN";
   else if(PositionsTotal()==0 && Closed(p)) event="CLOSED";
   string msg=p.key+"|"+event;
   ulong now=GetTickCount64();
   if(msg==previous && (event=="CLOSED" || now-lastPulse<80)) return;
   if(Publish("event",msg+"|"+IntegerToString((long)now)))
   {
      previous=msg;
      lastPulse=now;
   }
}

void OnTimer(){ Observe(); }
void OnTradeTransaction(const MqlTradeTransaction &trans,const MqlTradeRequest &req,const MqlTradeResult &res)
{
   if(trans.type==TRADE_TRANSACTION_DEAL_ADD || trans.type==TRADE_TRANSACTION_POSITION) Observe();
}
