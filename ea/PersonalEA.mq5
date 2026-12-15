#property strict
#include "Channel.mqh"
#include "Decision.mqh"

int OnInit(){ return Boot("personal"); }

string Claim(const Pair &p,bool closing)
{
   return IntegerToString(p.stamp)+(closing ? ".exit" : ".entry");
}

bool Matches(const Pair &p)
{
   return PositionGetInteger(POSITION_MAGIC)==Magic && PositionGetString(POSITION_SYMBOL)==sym
      && PositionGetString(POSITION_COMMENT)==p.prefix+"personal"
      && PositionGetInteger(POSITION_TYPE)==(p.buy ? POSITION_TYPE_SELL : POSITION_TYPE_BUY)
      && PositionGetDouble(POSITION_VOLUME)==p.follow
      && PositionGetDouble(POSITION_SL)==0 && PositionGetDouble(POSITION_TP)==0;
}

bool Fresh(const Pair &p,ulong tick)
{
   long now=(long)TimeGMT();
   return now>=p.stamp && now<p.deadline && GetTickCount64()-tick<=300;
}

bool EventFor(const Pair &p,string &state,ulong &tick)
{
   string parts[];
   if(StringSplit(ReadMsg("event"),'|',parts)!=3 || parts[0]!=p.key) return false;
   state=parts[1];
   tick=(ulong)StringToInteger(parts[2]);
   return tick>0 && (state=="OPEN" || state=="CLOSED");
}

void Execute(const Pair &p,bool closing,ulong ticket,ulong tick)
{
   bool buy=closing ? p.buy : !p.buy;
   MqlTradeRequest req={};
   MqlTradeCheckResult check={};
   MqlTradeResult res={};
   MqlTick quote;
   if(!SymbolInfoTick(sym,quote) || quote.bid<=0 || quote.ask<quote.bid) return;
   if(!closing && (MathAbs(AccountInfoDouble(ACCOUNT_BALANCE)-p.funds)>=0.005 ||
      MathAbs((double)(TimeTradeServer()-quote.time))>15)) return;
   req.action=TRADE_ACTION_DEAL;
   req.symbol=sym; req.volume=p.follow; req.magic=Magic;
   req.type=buy ? ORDER_TYPE_BUY : ORDER_TYPE_SELL;
   req.comment=p.prefix+"personal";
   req.deviation=p.deviation;
   if(closing) req.position=ticket;
   if(SymbolInfoInteger(sym,SYMBOL_TRADE_EXEMODE)!=SYMBOL_TRADE_EXECUTION_MARKET)
      req.price=buy ? quote.ask : quote.bid;
   long modes=SymbolInfoInteger(sym,SYMBOL_FILLING_MODE);
   if((modes & SYMBOL_FILLING_FOK)!=0) req.type_filling=ORDER_FILLING_FOK;
   else if((modes & SYMBOL_FILLING_IOC)!=0) req.type_filling=ORDER_FILLING_IOC;
   else return;
   if(!OrderCheck(req,check) || check.retcode!=0) return;
   string state;
   Pair current;
   if(!ValidAccount() || !LoadPair(current) || current.key!=p.key ||
      !EventFor(p,state,tick)) return;
   if(closing)
   {
      if(state!="CLOSED" || !PositionSelectByTicket(ticket) || !Matches(p)) return;
   }
   else if(state!="OPEN" || !Fresh(p,tick) || PositionsTotal()!=0 || OrdersTotal()!=0 ||
           MathAbs(AccountInfoDouble(ACCOUNT_BALANCE)-p.funds)>=0.005) return;
   // Exclusive, persistent reservation before sending. Never retry an uncertain result.
   if(!Publish(Claim(p,closing),p.key,false)) return;
   ulong start=GetTickCount64();
   bool sent=OrderSend(req,res);
   ulong elapsed=GetTickCount64()-start;
   string report=p.key+"|REVIEW|"+IntegerToString(res.retcode);
   if(closing)
   {
      if(sent && res.retcode==TRADE_RETCODE_DONE && res.volume==p.follow)
         report=p.key+"|SENT|"+IntegerToString((long)(start-tick))+"|"+IntegerToString((long)elapsed);
      Publish("exit",report);
      return;
   }
   if(sent && res.retcode==TRADE_RETCODE_DONE && res.volume==p.follow &&
      res.order>0 && res.deal>0 && res.price>0 && HistoryDealSelect(res.deal) &&
      HistoryDealGetInteger(res.deal,DEAL_ORDER)==(long)res.order &&
      HistoryDealGetInteger(res.deal,DEAL_ENTRY)==DEAL_ENTRY_IN &&
      HistoryDealGetInteger(res.deal,DEAL_MAGIC)==Magic &&
      HistoryDealGetString(res.deal,DEAL_SYMBOL)==sym &&
      HistoryDealGetDouble(res.deal,DEAL_VOLUME)==p.follow &&
      PositionsTotal()==1 && PositionGetTicket(0)>0 && Matches(p) &&
      PositionGetInteger(POSITION_IDENTIFIER)==HistoryDealGetInteger(res.deal,DEAL_POSITION_ID))
   {
      report=StringFormat("%s|FILLED|%I64d|%I64u|%I64u|%.8f|%.8f|%I64d|%I64u|%I64u|%s",
         p.key,PositionGetInteger(POSITION_IDENTIFIER),res.order,res.deal,res.volume,res.price,
         PositionGetInteger(POSITION_TIME_MSC),elapsed,start-tick,buy ? "BUY" : "SELL");
   }
   Publish("ack",report);
}

void OnTimer()
{
   if(!Ready()) return;
   Pair p;
   if(!LoadPair(p)) return;
   string state;
   ulong tick;
   if(!EventFor(p,state,tick)) return;
   bool entered=FileIsExist(root+Claim(p,false),FILE_COMMON);
   bool exited=FileIsExist(root+Claim(p,true),FILE_COMMON);
   if(exited || (entered && state=="OPEN")) return;
   ulong ticket=PositionsTotal()==1 ? PositionGetTicket(0) : 0;
   bool matched=ticket>0 && Matches(p) && ReadMsg(Claim(p,false))==p.key;
   int action=Decide(true,state=="CLOSED",state=="OPEN",Fresh(p,tick),
                     PositionsTotal()==0 && OrdersTotal()==0,matched,entered,exited);
   if(action!=0) Execute(p,action<0,ticket,tick);
}
