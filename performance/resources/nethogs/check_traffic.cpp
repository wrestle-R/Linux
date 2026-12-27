// Link with NetHogs 0.8.8. Feed its packet callbacks deterministic socket owners.
#define main nethogs_main
#include "main.cpp"
#undef main
#include "inode2prog.h"
#include <map>
#include <fstream>
#include <ctime>

extern std::map<unsigned long, prg_node *> inodeproc;
extern std::map<std::string, unsigned long> conninode_tcp, conninode_udp;
extern local_addr *local_addrs;
extern ProcList *processes;

static long anonymousKiB() {
  std::ifstream status("/proc/self/status");
  std::string line;
  while (std::getline(status, line))
    if (line.find("RssAnon:") == 0) return std::stol(line.substr(8));
  std::abort();
}

static void packet(bool udp, bool v6, bool incoming, int second, unsigned len) {
  dpargs args = {};
  args.device = "lo";
  args.sa_family = v6 ? AF_INET6 : AF_INET;
  inet_pton(AF_INET, "192.0.2.1", &args.ip_src);
  inet_pton(AF_INET, "192.0.2.2", &args.ip_dst);
  inet_pton(AF_INET6, "2001:db8::1", &args.ip6_src);
  inet_pton(AF_INET6, "2001:db8::2", &args.ip6_dst);
  unsigned short src = htons(12345), dst = htons(443);
  if (incoming) {
    std::swap(args.ip_src, args.ip_dst);
    std::swap(args.ip6_src, args.ip6_dst);
    std::swap(src, dst);
  }
  dp_header header = {};
  header.ts.tv_sec = second;
  header.len = len;
  if (udp) {
    udphdr datagram = {};
    datagram.source = src;
    datagram.dest = dst;
    process_udp((u_char *)&args, &header, (u_char *)&datagram);
  } else {
    tcphdr segment = {};
    segment.source = src;
    segment.dest = dst;
    process_tcp((u_char *)&args, &header, (u_char *)&segment);
  }
}

static void verify(int pid, uint64_t tx, uint64_t rx) {
  for (auto it = processes; it; it = it->next) {
    Process *owner = it->getVal();
    if (owner->pid != pid) continue;
    uint64_t sent, received;
    owner->gettotal(&received, &sent);
    if (sent != tx || received != rx) {
      std::cerr << pid << " got " << sent << "/" << received
                << ", expected " << tx << "/" << rx << "\n";
      std::abort();
    }
    return;
  }
  std::abort();
}

int main(int argc, char **argv) {
  if (argc != 3) return 2;
  const std::string scenario(argv[1]);
  viewMode = std::stoi(argv[2]);
  tracemode = scenario != "interactive";
  catchall = true;
  process_init();
  in6_addr addr;
  inet_pton(AF_INET6, "2001:db8::1", &addr);
  local_addrs = new local_addr(&addr, new local_addr(inet_addr("192.0.2.1")));
  local_addr fullIPv4(inet_addr("192.168.100.101"));
  if (std::string(fullIPv4.string) != "192.168.100.101" ||
      std::string(local_addrs->string) != "2001:db8::1") return 1;
  free(fullIPv4.string);
  prg_node a{1, 41001, std::string("first\0", 6)};
  prg_node b{2, 41002, std::string("second\0", 7)};
  inodeproc[1] = &a;
  inodeproc[2] = &b;
  const std::string v4 = "192.0.2.1:12345-192.0.2.2:443";
  const std::string v6 = "2001:db8::1:12345-2001:db8::2:443";
  conninode_tcp[v4] = conninode_udp[v4] = 1;
  conninode_tcp[v6] = conninode_udp[v6] = 2;

  if (scenario == "unknown") {
    conninode_udp.clear();
    for (int i = 0; i < 20; ++i) {
      packet(true, false, false, 100 + i, 120);
      packet(true, false, true, 100 + i, 240);
    }
    uint64_t rx, tx;
    unknownudp->gettotal(&rx, &tx);
    return tx == 2400 && rx == 4800 ? 0 : 1;
  }
  if (scenario == "handoff") {
    for (int i = 0; i < 1200; ++i) {
      conninode_udp[v4] = (i / 100) % 2 + 1;
      packet(true, false, false, 100 + i, 111);
      packet(true, false, true, 100 + i, 222);
      packet(true, true, false, 100 + i, 333);
      packet(true, true, true, 100 + i, 444);
    }
    verify(a.pid, 600 * 111, 600 * 222);
    verify(b.pid, 600 * 111 + 1200 * 333, 600 * 222 + 1200 * 444);
    for (int i = 0; i < 70000; ++i)
      packet(true, false, false, 1400 + i, 65535);
    verify(b.pid, 600 * 111 + 1200 * 333 + 70000ULL * 65535, 600 * 222 + 1200 * 444);
    return 0;
  }
  if (scenario == "interactive" || scenario == "rate") {
    for (int i = 0; i < 10; ++i) {
      packet(false, false, false, 100 + i, 1024);
      packet(false, false, true, 100 + i, 2048);
    }
    viewMode = VIEWMODE_KBPS;
    float tx, rx;
    processes->getVal()->getkbps(&rx, &tx);
    if (tx != 1 || rx != 2) return 1;
    verify(a.pid, 10240, 20480);
    return 0;
  }
  bool udp = scenario == "udp";
  if (!udp && scenario != "tcp") return 2;
  const long start = anonymousKiB();
  const auto begin = std::clock();
  for (int i = 1; i <= 86400; ++i) {
    packet(udp, false, false, 100 + i, 800);
    packet(udp, false, true, 100 + i, 400);
    if (i % 600 == 0) verify(a.pid, i * 800, i * 400);
  }
  double ms = (std::clock() - begin) * 1000.0 / CLOCKS_PER_SEC;
  std::cout << ms << " " << (anonymousKiB() - start) << "\n";
}
