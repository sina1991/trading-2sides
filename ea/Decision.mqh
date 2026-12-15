// Shared by PersonalEA and the native decision tests. -1 = close, +1 = open.
int Decide(const bool approved,const bool full_exit,const bool live_open,
           const bool fresh,const bool flat,const bool matched,
           const bool entry_reserved,const bool exit_reserved)
{
   if(!approved || exit_reserved) return 0;
   if(full_exit) return entry_reserved && matched ? -1 : 0;
   if(live_open && fresh && flat && !entry_reserved) return 1;
   return 0;
}
