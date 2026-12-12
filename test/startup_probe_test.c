#include <stdio.h>
#include <string.h>
#include "startup_probe.h"

#define EXT 0x30
#define CMD_PAGE_END_T 0x28
static int fails = 0;
static startup_probe_state st;

#define CHECK(c, msg) do { if (!(c)) { printf("FAIL: %s (line %d)\n", msg, __LINE__); fails++; } } while (0)
static startup_probe_result pkt(unsigned char dest, unsigned char cmd) { return startup_probe_check(&st, EXT, dest, cmd); }
static void reset(void) { memset(&st, 0, sizeof st); }

int main(void)
{
  startup_probe_result r = STARTUP_PROBE_NONE;
  int i;

  // probe ends wait, clears state
  reset(); pkt(EXT, CMD_IAQ_STARTUP); pkt(EXT, CMD_PAGE_END_T);
  CHECK(pkt(EXT, CMD_PROBE) == STARTUP_PROBE_PROBE, "probe reported");
  CHECK(st.unanswered == 0 && !st.pending, "probe clears state");

  // 3 unanswered start-up frames (each followed by a non-master packet) accept
  reset();
  for (i = 0; i < 3; i++) {
    CHECK(pkt(EXT, CMD_IAQ_STARTUP) == STARTUP_PROBE_NONE, "frame itself never accepts");
    r = pkt(EXT, CMD_PAGE_END_T);   // PageEnd right after: panel talking, counts as unanswered
    CHECK((i < 2) == (r == STARTUP_PROBE_NONE), "accept only on 3rd judgement");
  }
  CHECK(r == STARTUP_PROBE_UNANSWERED, "3 unanswered accepts");

  // judged on the packet after the 3rd frame: 3rd frame followed by master = not accepted
  reset(); pkt(EXT, CMD_IAQ_STARTUP); pkt(EXT, CMD_PAGE_END_T);
  pkt(EXT, CMD_IAQ_STARTUP); pkt(EXT, CMD_PAGE_END_T);
  pkt(EXT, CMD_IAQ_STARTUP);
  CHECK(pkt(DEV_MASTER, 0x01) == STARTUP_PROBE_NONE, "3rd frame answered: no accept");
  CHECK(st.unanswered == 0, "answer resets count");

  // 3rd frame unanswered, accepted on the 4th packet overall (back-to-back start-up frames)
  reset();
  CHECK(pkt(EXT, CMD_IAQ_STARTUP) == STARTUP_PROBE_NONE, "f1");
  CHECK(pkt(EXT, CMD_IAQ_STARTUP) == STARTUP_PROBE_NONE, "f2 judges f1 (count 1)");
  CHECK(pkt(EXT, CMD_IAQ_STARTUP) == STARTUP_PROBE_NONE, "f3 judges f2 (count 2)");
  CHECK(pkt(0x08, 0x11) == STARTUP_PROBE_UNANSWERED, "4th packet judges f3 (count 3)");

  // 2 unanswered, 1 answered, 2 unanswered: no accept
  reset();
  for (i = 0; i < 2; i++) { pkt(EXT, CMD_IAQ_STARTUP); CHECK(pkt(EXT, CMD_PAGE_END_T) == STARTUP_PROBE_NONE, "no accept"); }
  pkt(EXT, CMD_IAQ_STARTUP); CHECK(pkt(DEV_MASTER, 0x00) == STARTUP_PROBE_NONE, "answered");
  for (i = 0; i < 2; i++) { pkt(EXT, CMD_IAQ_STARTUP); CHECK(pkt(EXT, CMD_PAGE_END_T) == STARTUP_PROBE_NONE, "no accept after reset"); }
  CHECK(st.unanswered == 2, "count is 2");

  // non-start-up traffic neither counts nor resets
  reset(); pkt(EXT, CMD_IAQ_STARTUP); pkt(EXT, CMD_PAGE_END_T);
  pkt(0x08, 0x11); pkt(DEV_MASTER, 0x00); pkt(0x09, 0x00);
  CHECK(st.unanswered == 1 && !st.pending, "unrelated packets leave count alone");

  // start-up frames to a different ID are ignored
  reset();
  for (i = 0; i < 10; i++) { CHECK(startup_probe_check(&st, EXT, 0x31, CMD_IAQ_STARTUP) == STARTUP_PROBE_NONE, "other id"); pkt(0x08, 0x11); }
  CHECK(st.unanswered == 0 && !st.pending, "other id ignored");

  // probe to a different ID is not our probe
  reset(); CHECK(startup_probe_check(&st, EXT, 0x31, CMD_PROBE) == STARTUP_PROBE_NONE, "other-id probe");

  if (fails) { printf("%d FAILED\n", fails); return 1; }
  printf("startup_probe_test: all passed\n");
  return 0;
}
