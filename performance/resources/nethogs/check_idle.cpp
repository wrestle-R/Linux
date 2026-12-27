// Count kernel table reads at the file boundary. Use real private TCP sockets.
#define main nethogs_main
#include "main.cpp"
#undef main

enum class Stats { Real, Missing, Truncated, Malformed };
static Stats stats = Stats::Real;
static int tcp4, tcp6, udp4, udp6;

extern "C" FILE *__real_fopen(const char *, const char *);
extern "C" FILE *__wrap_fopen(const char *path, const char *mode) {
  if (!strcmp(path, "/proc/net/tcp")) ++tcp4;
  if (!strcmp(path, "/proc/net/tcp6")) ++tcp6;
  if (!strcmp(path, "/proc/net/udp")) ++udp4;
  if (!strcmp(path, "/proc/net/udp6")) ++udp6;
  if (!strcmp(path, "/proc/net/snmp") && stats != Stats::Real) {
    if (stats == Stats::Missing) return nullptr;
    static char truncated[] = "Tcp: A ActiveOpens PassiveOpens InSegs OutSegs B\n"
                              "Tcp: 0 0 0 0 0 0";
    static char malformed[] = "Tcp: A ActiveOpens PassiveOpens InSegs OutSegs B\n"
                              "Tcp: 0 0 x 0 0 0\n";
    char *data = stats == Stats::Truncated ? truncated : malformed;
    return fmemopen(data, strlen(data), "r");
  }
  return __real_fopen(path, mode);
}

static void report(bool full) {
  tcp4 = tcp6 = udp4 = udp6 = 0;
  do_refresh();
  if (tcp4 != full || tcp6 != full || udp4 != 1 || udp6 != 1)
    forceExit(false, "Unexpected table reads at report %u", refreshcount);
}

static void open_connection(int family) {
  sockaddr_storage address = {};
  socklen_t size;
  if (family == AF_INET) {
    auto *v4 = reinterpret_cast<sockaddr_in *>(&address);
    v4->sin_family = AF_INET;
    v4->sin_addr.s_addr = htonl(INADDR_LOOPBACK);
    size = sizeof(*v4);
  } else {
    auto *v6 = reinterpret_cast<sockaddr_in6 *>(&address);
    v6->sin6_family = AF_INET6;
    v6->sin6_addr = in6addr_loopback;
    size = sizeof(*v6);
  }
  auto *addr = reinterpret_cast<sockaddr *>(&address);
  int listener = socket(family, SOCK_STREAM, 0);
  int client = socket(family, SOCK_STREAM, 0);
  if (bind(listener, addr, size) || listen(listener, 1) ||
      getsockname(listener, addr, &size) || connect(client, addr, size))
    forceExit(false, "Loopback connection failed");
  int peer = accept(listener, nullptr, nullptr);
  if (peer < 0) forceExit(false, "Loopback accept failed");
  report(true);
  close(peer);
  close(client);
  close(listener);
}

int main() {
  if (getpid() != 1) return 2;
  tracemode = catchall = true;
  viewMode = VIEWMODE_TOTAL_B;
  process_init();
  report(true);
  for (int i = 0; i < 29; ++i) report(false);
  report(true);
  report(false);
  open_connection(AF_INET);
  report(true);
  report(false);
  open_connection(AF_INET6);
  for (auto failure : {Stats::Missing, Stats::Truncated, Stats::Malformed}) {
    stats = failure;
    report(true);
    report(true);
  }
  stats = Stats::Real;
  report(true);
  report(false);
  viewMode = VIEWMODE_KBPS;
  report(true);
  report(true);
}
