#define main nethogs_main
#include "main.cpp"
#undef main

extern ProcList *processes;
int main() {
  tracemode = true;
  catchall = true;
  viewMode = VIEWMODE_TOTAL_B;
  process_init();
  auto *app = new Process(1, "lo", "/opt/fixture", "");
  app->pid = 15;
  app->setUid(1000);
  processes = new ProcList(app, processes);
  app->sent_by_closed_bytes = (1ULL << 34) + 123;
  app->rcvd_by_closed_bytes = (1ULL << 33) + 456;
  do_refresh();
  app->sent_by_closed_bytes += 80;
  app->rcvd_by_closed_bytes += 160;
  do_refresh();
}
