// Compile against NetHogs 0.8.8, using its normal report code and synthetic rows.
#define main nethogs_main
#include "main.cpp"
#undef main

extern ProcList *processes;
int main(int argc, char **argv) {
  if (argc != 3) return 2;
  int rows = std::stoi(argv[1]), count = std::stoi(argv[2]);
  if (rows < 2 || rows > 12000 || count < 1 || count > 100) return 2;
  tracemode = true;
  catchall = true;
  viewMode = VIEWMODE_TOTAL_B;
  process_init();
  for (int i = 2; i < rows; ++i) {
    auto *app = new Process(i, "lo", "/opt/synthetic/worker", "");
    app->pid = i;
    app->setUid(1000);
    app->sent_by_closed_bytes = i * 5;
    app->rcvd_by_closed_bytes = i * 10;
    processes = new ProcList(app, processes);
  }
  for (int i = 0; i < count; ++i) do_refresh();
}
