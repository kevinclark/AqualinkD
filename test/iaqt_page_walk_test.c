// Host test of the iAQ Touch idle poll cycle (iaqtouch.c): on a panel with more than one device page, the idle
// cycle must load Devices #2 and #3 now and then, so buttons that only those pages show get refreshed. It drives
// process_iaqtouch_packet() with the packets a panel sends (PageStart, PageEnd, Poll) and a small panel model that
// answers keys the way an RS-16 panel was seen to: STATUS -> Status page, whose end makes
// AqualinkD press HOME; HOME -> Home; Home key 08 -> Devices #1; NEXT -> the next device page.
// Run: test/iaqt_page_walk_test.sh
#include "../source/iaqtouch.c"
#include <assert.h>

struct aqconfig _aqconfig_;
void LOG(const logmask_t from, const int msg_level, const char *format, ...) {}
static int panelSize = 16;
int PANEL_SIZE() { return panelSize; }
bool isVirtualButtonEnabled() { return false; }
bool in_programming_mode(struct aqualinkdata *aqdata) { return false; }
bool in_iaqt_programming_mode(struct aqualinkdata *aqdata) { return false; }

// iAQ Touch command slot, as iaqtouch_aq_programmer.c: one key, first writer wins, sent on a poll while cansend.
static unsigned char slot = NUL;
static bool cansend = false;
bool iaqt_queue_cmd(unsigned char cmd) { if (slot == NUL) { slot = cmd; return true; } return false; }
void set_iaq_cansend(bool c) { cansend = c; }
void kick_aq_program_thread(struct aqualinkdata *aqdata, emulation_type source_type) {}

static struct aqualinkdata aqdata;
static int npages;          // device pages the panel has (1..3)
static int loadPolls;       // polls the panel sends to 0x30 between PageStart and PageEnd
static unsigned char page;  // page on the panel
static long nPolls;
static long loads[256];     // page loads by page id
static long lastLoad[256];  // poll number of each page's last load
static long maxGap[256];    // longest run of polls between loads of a page (from the first load)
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
  for (int i = 0; i < loadPolls; i++) poll();       // mid-load polls; nothing can be sent (cansend is off)
  int dp = pg == IAQ_PAGE_DEVICES ? 0 : pg == IAQ_PAGE_DEVICES2 ? 1 : pg == IAQ_PAGE_DEVICES3 ? 2 : -1;
  if (dp >= 0) _devicePageButtons[dp][16].type = (dp < npages - 1) ? 0x03 : 0x00; // button 16: Next
  packet(CMD_IAQ_PAGE_END, 0);
  if (lastLoad[pg] && nPolls - lastLoad[pg] > maxGap[pg]) maxGap[pg] = nPolls - lastLoad[pg];
  lastLoad[pg] = nPolls; loads[pg]++;
  if (tlen < (int)sizeof(trace) - 8) tlen += sprintf(trace + tlen, "%s ", iaqt_page_name(pg));
}
static void press(unsigned char key) {
  if (key == KEY_IAQTCH_STATUS) load(IAQ_PAGE_STATUS);
  else if (key == KEY_IAQTCH_HOME) load(IAQ_PAGE_HOME);
  else if (key == KEY_IAQTCH_HOMEP_KEY08 && page == IAQ_PAGE_HOME) load(IAQ_PAGE_DEVICES);
  else if (key == KEY_IAQTCH_NEXT_PAGE && page == IAQ_PAGE_DEVICES && npages > 1) load(IAQ_PAGE_DEVICES2);
  else if (key == KEY_IAQTCH_NEXT_PAGE && page == IAQ_PAGE_DEVICES2 && npages > 2) load(IAQ_PAGE_DEVICES3);
  // anything else: the panel ignores the key
}
static void poll(void) {
  nPolls++;
  packet(CMD_IAQ_POLL, 0);
  if (cansend && slot != NUL) { unsigned char k = slot; slot = NUL; press(k); }
}
static void run(int pages, int midLoadPolls, long n) {
  memset(loads, 0, sizeof(loads)); memset(lastLoad, 0, sizeof(lastLoad)); memset(maxGap, 0, sizeof(maxGap));
  memset(_devicePageButtons, 0, sizeof(_devicePageButtons));
  npages = pages; loadPolls = midLoadPolls; nPolls = 0; slot = NUL; tlen = 0; trace[0] = 0;
  _pollCnt = 0;
  load(IAQ_PAGE_HOME);                               // start-up lands on Home
  while (nPolls < n) poll();
}
static void check(bool ok, const char *what) {
  if (!ok) { printf("FAIL %s\n  pages seen: %.300s...\n", what, trace); exit(1); }
}

int main(void) {
  for (int mid = 0; mid <= 6; mid += 3) {           // with and without polls during a page load
    char what[200];
    // 1. One device page: nothing to walk. No Next is pressed; a status read every DEVICE_STATUS_POLL_COUNT polls.
    run(1, mid, 3000);
    long base = loads[IAQ_PAGE_STATUS];
    check(loads[IAQ_PAGE_DEVICES2] == 0 && loads[IAQ_PAGE_DEVICES3] == 0, "1 page: no walk");
    sprintf(what, "1 page, %d mid-load polls: %ld status reads in 3000 polls", mid, base);
    check(base >= 3000 / (DEVICE_STATUS_POLL_COUNT + 3 * (mid + 1)) - 1, what);

    // 2. Three device pages: #2 and #3 get loaded, in order #1 -> #2 -> #3 -> Status, at least every
    //    ~FULL_STATUS_POLL_COUNT polls plus one status interval.
    run(3, mid, 3000);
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
    check(loads[IAQ_PAGE_DEVICES3] <= 3000 / FULL_STATUS_POLL_COUNT, "walk no more often than every 199 polls");
    printf("%d mid-load polls: 1 page %ld status reads; 3 pages %ld status reads, %ld walks, longest #3 gap %ld polls\n",
           mid, base, loads[IAQ_PAGE_STATUS], loads[IAQ_PAGE_DEVICES3], maxGap[IAQ_PAGE_DEVICES3]);

    // 3. Two device pages: #2 loads, and the walk goes on to Status from it.
    run(2, mid, 3000);
    check(loads[IAQ_PAGE_DEVICES2] >= 8 && loads[IAQ_PAGE_DEVICES3] == 0, "2 pages: Devices #2 refreshed, no #3");
    check(strstr(trace, "Devices #1 Devices #2 Status HOME Devices #1") != NULL, "2 pages: walk order");

    // 4. Light programming holds page loads off (delay_iaqTouch4lightProgramming sets _pollCnt to -100), also when
    //    it starts in the middle of a walk.
    run(3, mid, 0);
    while (page != IAQ_PAGE_DEVICES2) poll();
    delay_iaqTouch4lightProgramming();
    long before = nPolls, loaded = 0;
    for (int i = 0; i < 95; i++) { long l = loads[IAQ_PAGE_DEVICES3] + loads[IAQ_PAGE_STATUS]; poll(); loaded += loads[IAQ_PAGE_DEVICES3] + loads[IAQ_PAGE_STATUS] - l; }
    sprintf(what, "%d mid-load polls: %ld page loads in the %ld polls after light programming began mid-walk", mid, loaded, nPolls - before);
    check(loaded == 0, what);
    for (int i = 0; i < 300; i++) poll();
    check(loads[IAQ_PAGE_DEVICES3] >= 1, "walk resumes after the light programming delay");

    // 5. A panel under 16 circuits (device pages from virtual buttons): AqualinkD doesn't press HOME after the
    //    status page, so it sits there until _pollCnt passes FULL_STATUS_POLL_COUNT. The walk still happens.
    panelSize = 10;
    run(2, mid, 3000);
    panelSize = 16;
    sprintf(what, "10-circuit panel, 2 pages, %d mid-load polls: Devices #2 loaded %ld times", mid, loads[IAQ_PAGE_DEVICES2]);
    check(loads[IAQ_PAGE_DEVICES2] >= 8, what);
  }
  printf("PASS\n");
  return 0;
}
