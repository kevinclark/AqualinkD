// Host test of the iAQ Touch idle poll cycle (iaqtouch.c): on a panel with more than one device page, the idle
// cycle must load Devices #2 and #3 now and then, so buttons that only those pages show get refreshed, and must keep
// reading the status page at its usual rate whatever the panel does with a Next press. It drives
// process_iaqtouch_packet() with the packets a panel sends (PageStart, PageEnd, Poll) and a small panel model that
// answers keys the way an RS-16 panel was seen to: STATUS -> Status page (whose end makes AqualinkD press HOME on
// RS 16+ panels); HOME -> Home; Home key 08 -> Devices #1; NEXT -> the next device page; other keys ignored.
// Run: test/iaqt_page_walk_test.sh
#include "../source/iaqtouch.c"
#include <assert.h>

struct aqconfig _aqconfig_;
static int errors;          // LOG_ERR lines (e.g. "Poll count too high, looks like page is stuck")
void LOG(const logmask_t from, const int msg_level, const char *format, ...) { if (msg_level == LOG_ERR) errors++; }
static int panelSize = 16;
int PANEL_SIZE() { return panelSize; }
bool isVirtualButtonEnabled() { return false; }
bool in_programming_mode(struct aqualinkdata *aqdata) { return false; }
bool in_iaqt_programming_mode(struct aqualinkdata *aqdata) { return false; }
void kick_aq_program_thread(struct aqualinkdata *aqdata, emulation_type source_type) {}
bool rssa_commands_waiting() { return false; }

// iAQ Touch command slot, as iaqtouch_aq_programmer.c: one key, first writer wins, sent on a poll while cansend.
static unsigned char slot = NUL;
static bool cansend = false;
bool iaqt_queue_cmd(unsigned char cmd) { if (slot == NUL) { slot = cmd; return true; } return false; }
void set_iaq_cansend(bool c) { cansend = c; }

#define PAGE_UNKNOWN 0x52   // a page id AqualinkD doesn't know (a 4th device page, another firmware's page 2)

static struct aqualinkdata aqdata;
static unsigned char pageIds[4];
static int npages;          // device pages the panel has
static bool staleNext;      // the last device page keeps a Next flag from an earlier load (panel ignores Next there)
static int loadPolls;       // polls the panel sends to 0x30 between PageStart and PageEnd
static unsigned char page;  // page on the panel
static long nPolls;
static long loads[256];     // page loads by page id
static long lastLoad[256];  // poll number of each page's last load
static long maxGap[256];    // longest run of polls between loads of a page (from its first load)
static char trace[4096]; static int tlen;

static void packet(unsigned char cmd, unsigned char pg) {
  unsigned char p[16] = {0x10, 0x02, 0x33, cmd};
  p[PKT_IAQT_PAGTYPE] = pg;
  process_iaqtouch_packet(p, 9, &aqdata);
}
static void poll(void);
static void load(unsigned char pg) {
  page = pg;
  packet(CMD_IAQ_PAGE_START, pg);
  for (int i = 0; i < loadPolls; i++) poll();        // mid-load polls; nothing can be sent (cansend is off)
  for (int i = 0; i < npages && i < 3; i++)          // button 16 is Next on all but the last device page
    if (pg == pageIds[i]) _devicePageButtons[i][16].type = (i < npages - 1 || staleNext) ? 0x03 : 0x00;
  packet(CMD_IAQ_PAGE_END, 0);
  if (lastLoad[pg] && nPolls - lastLoad[pg] > maxGap[pg]) maxGap[pg] = nPolls - lastLoad[pg];
  lastLoad[pg] = nPolls; loads[pg]++;
  if (tlen < (int)sizeof(trace) - 16) tlen += sprintf(trace + tlen, "%s ", pg == PAGE_UNKNOWN ? "Unknown" : iaqt_page_name(pg));
}
static void press(unsigned char key) {
  if (key == KEY_IAQTCH_STATUS) { load(IAQ_PAGE_STATUS); return; }
  if (key == KEY_IAQTCH_HOME) { load(IAQ_PAGE_HOME); return; }
  if (key == KEY_IAQTCH_HOMEP_KEY08 && page == IAQ_PAGE_HOME) { load(pageIds[0]); return; }
  if (key == KEY_IAQTCH_NEXT_PAGE)
    for (int i = 0; i < npages - 1; i++)
      if (page == pageIds[i]) { load(pageIds[i + 1]); return; }
  // anything else: the panel ignores the key
}
static void poll(void) {
  nPolls++;
  packet(CMD_IAQ_POLL, 0);
  if (cansend && slot != NUL) { unsigned char k = slot; slot = NUL; press(k); }
}
// p1..p4: the panel's device page ids in Next order (npages of them).
static void run(int pages, unsigned char p2, unsigned char p3, unsigned char p4, bool stale, int midLoadPolls, long n) {
  memset(loads, 0, sizeof(loads)); memset(lastLoad, 0, sizeof(lastLoad)); memset(maxGap, 0, sizeof(maxGap));
  memset(_devicePageButtons, 0, sizeof(_devicePageButtons));
  pageIds[0] = IAQ_PAGE_DEVICES; pageIds[1] = p2; pageIds[2] = p3; pageIds[3] = p4;
  npages = pages; staleNext = stale; loadPolls = midLoadPolls;
  nPolls = 0; slot = NUL; tlen = 0; trace[0] = 0; errors = 0;
  _pollCnt = 0; _devicePageWalkCnt = 0; _currentPage = NUL;
  load(IAQ_PAGE_HOME);                               // start-up lands on Home
  while (nPolls < n) poll();
}
static void std3(int pages, bool stale, int mid, long n) { run(pages, IAQ_PAGE_DEVICES2, IAQ_PAGE_DEVICES3, PAGE_UNKNOWN, stale, mid, n); }
static void check(bool ok, const char *what) {
  if (!ok) { printf("FAIL %s\n  pages seen: %.300s...\n", what, trace); exit(1); }
}

int main(void) {
  char what[300];
  for (int mid = 0; mid <= 6; mid++) {               // 0..6 polls during each page load
    // 1. One device page: nothing to walk. No Next is pressed; a status read every DEVICE_STATUS_POLL_COUNT polls.
    std3(1, false, mid, 3000);
    long base = loads[IAQ_PAGE_STATUS];
    check(loads[IAQ_PAGE_DEVICES2] == 0 && loads[IAQ_PAGE_DEVICES3] == 0, "1 page: no walk");
    sprintf(what, "1 page, %d mid-load polls: %ld status reads in 3000 polls", mid, base);
    check(base >= 3000 / (DEVICE_STATUS_POLL_COUNT + 3 * (mid + 1)) - 1, what);
    check(errors == 0, "1 page: no errors logged");

    // 2. Three device pages: #2 and #3 get loaded, in order #1 -> #2 -> #3 -> Status, at least every
    //    FULL_STATUS_POLL_COUNT polls plus a couple of status intervals.
    std3(3, false, mid, 3000);
    sprintf(what, "3 pages, %d mid-load polls: Devices #2 loaded %ld, #3 %ld times in 3000 polls", mid,
            loads[IAQ_PAGE_DEVICES2], loads[IAQ_PAGE_DEVICES3]);
    check(loads[IAQ_PAGE_DEVICES2] >= 8 && loads[IAQ_PAGE_DEVICES3] >= 8, what);
    check(loads[IAQ_PAGE_DEVICES2] == loads[IAQ_PAGE_DEVICES3], "every walk reaches Devices #3");
    check(strstr(trace, "Devices #1 Devices #2 Devices #3 Status HOME Devices #1") != NULL, "walk order");
    sprintf(what, "3 pages, %d mid-load polls: longest gap between Devices #3 loads %ld polls", mid, maxGap[IAQ_PAGE_DEVICES3]);
    check(maxGap[IAQ_PAGE_DEVICES3] <= FULL_STATUS_POLL_COUNT + 2 * (DEVICE_STATUS_POLL_COUNT + 6 * (mid + 1)), what);
    // The walk rides on a status read that was due anyway: no extra status reads, and no walk more often than
    // every FULL_STATUS_POLL_COUNT polls.
    sprintf(what, "3 pages, %d mid-load polls: %ld status reads vs %ld with one page", mid, loads[IAQ_PAGE_STATUS], base);
    check(loads[IAQ_PAGE_STATUS] <= base, what);
    sprintf(what, "3 pages, %d mid-load polls: %ld walks in 3000 polls", mid, loads[IAQ_PAGE_DEVICES3]);
    check(loads[IAQ_PAGE_DEVICES3] <= 3000 / FULL_STATUS_POLL_COUNT, what);
    check(errors == 0, "3 pages: no errors logged");
    printf("%d mid-load polls: 1 page %ld status reads; 3 pages %ld status reads, %ld walks, longest #3 gap %ld polls\n",
           mid, base, loads[IAQ_PAGE_STATUS], loads[IAQ_PAGE_DEVICES3], maxGap[IAQ_PAGE_DEVICES3]);

    // 3. Two device pages: #2 loads, and the walk goes on to Status from it.
    std3(2, false, mid, 3000);
    check(loads[IAQ_PAGE_DEVICES2] >= 8 && loads[IAQ_PAGE_DEVICES3] == 0, "2 pages: Devices #2 refreshed, no #3");
    check(strstr(trace, "Devices #1 Devices #2 Status HOME Devices #1") != NULL, "2 pages: walk order");

    // 4. Walks that go astray still end at Status, and status reads keep (most of) their rate:
    //    a. a 4th device page (Next on Devices #3),
    //    b. Next from Devices #1 lands on a page id AqualinkD doesn't know,
    //    c. Devices #2 keeps a stale Next flag but is the last page (the panel ignores Next there).
    const char *name[] = {"4 pages", "unknown page 2", "stale Next on last page"};
    for (int k = 0; k < 3; k++) {
      if (k == 0) run(4, IAQ_PAGE_DEVICES2, IAQ_PAGE_DEVICES3, PAGE_UNKNOWN, false, mid, 3000);
      if (k == 1) run(2, PAGE_UNKNOWN, 0, 0, false, mid, 3000);
      if (k == 2) std3(2, true, mid, 3000);
      sprintf(what, "%s, %d mid-load polls: %ld status reads vs %ld with one page", name[k], mid, loads[IAQ_PAGE_STATUS], base);
      check(loads[IAQ_PAGE_STATUS] * 3 >= base * 2, what);
      sprintf(what, "%s, %d mid-load polls: %d errors logged", name[k], mid, errors);
      check(errors == 0, what);
      if (k == 0) check(loads[PAGE_UNKNOWN] == 0, "4 pages: no Next from Devices #3");
    }
    check(loads[IAQ_PAGE_DEVICES2] >= 8, "stale Next: Devices #2 still refreshed");

    // 5. Light programming holds page loads off (delay_iaqTouch4lightProgramming sets _pollCnt to -100), also when
    //    it starts in the middle of a walk.
    std3(3, false, mid, 0);
    while (page != IAQ_PAGE_DEVICES2) poll();
    delay_iaqTouch4lightProgramming();
    long before = nPolls, loaded = 0;
    for (int i = 0; i < 95; i++) {
      long l = loads[IAQ_PAGE_DEVICES3] + loads[IAQ_PAGE_STATUS];
      poll();
      loaded += loads[IAQ_PAGE_DEVICES3] + loads[IAQ_PAGE_STATUS] - l;
    }
    sprintf(what, "%d mid-load polls: %ld page loads in the %ld polls after light programming began mid-walk", mid, loaded, nPolls - before);
    check(loaded == 0, what);
    for (int i = 0; i < 300; i++) poll();
    check(loads[IAQ_PAGE_DEVICES3] >= 1, "walk resumes after the light programming delay");

    // 6. A panel under 16 circuits (device pages from virtual buttons): AqualinkD doesn't press HOME after the
    //    status page, so it sits there until _pollCnt passes FULL_STATUS_POLL_COUNT. The walk still happens.
    panelSize = 10;
    std3(2, false, mid, 3000);
    panelSize = 16;
    sprintf(what, "10-circuit panel, 2 pages, %d mid-load polls: Devices #2 loaded %ld times", mid, loads[IAQ_PAGE_DEVICES2]);
    check(loads[IAQ_PAGE_DEVICES2] >= 8, what);
  }
  printf("PASS\n");
  return 0;
}
