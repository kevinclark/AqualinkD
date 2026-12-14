// Host test of mqtt_alive_after_panel_read (net_services.c, allbutton.c): with it on, Alive is 0 at connect and goes
// to 1 only once the first panel LED status has been published; with it off, or on PDA, Alive is 1 from connect.
// Run: test/mqtt_alive_test.sh
#include "../source/net_services.c"
#include "aq_panel.h"

struct aqconfig _aqconfig_;
int mg_log_level;
void processLEDstate(struct aqualinkdata *aqdata, unsigned char *packet, logmask_t from);

static struct aqualinkdata aq;
static struct mg_connection conn;
static char sent[4096];           // Alive and Filter_Pump as published, in order: "Alive=0 Filter_Pump=1 "
static bool read_during_broadcast = false;

static void panel_status(void) {  // the first LED status, filter pump on
  unsigned char p[] = {0x10,0x02,0x0a,0x02,0x00,0x10,0x00,0x00,0x00,0x00,0x10,0x03};
  processLEDstate(&aq, p, ALLB_LOG);
}

// Mongoose and the rest of AqualinkD, as far as this path calls them.
struct mg_str mg_str_s(const char *s) { struct mg_str r = {(char *)s, s ? strlen(s) : 0}; return r; }
void mg_mqtt_sub(struct mg_connection *c, const struct mg_mqtt_opts *o) {}
uint16_t mg_mqtt_pub(struct mg_connection *c, const struct mg_mqtt_opts *o) {
  const char *name = strchr(o->topic.buf, '/') + 1;
  if (strcmp(name, MQTT_LWM_TOPIC) == 0 || strcmp(name, BTN_PUMP) == 0)
    snprintf(sent + strlen(sent), sizeof(sent) - strlen(sent), "%s=%.*s ", name, (int)o->message.len, o->message.buf);
  if (read_during_broadcast && strcmp(name, BTN_PUMP) == 0) { read_during_broadcast = false; panel_status(); }
  return 0;
}
void LOG(const logmask_t from, const int msg_level, const char *format, ...) {}
int getLogLevel(logmask_t from) { return LOG_ERR; }
void publish_mqtt_discovery(struct aqualinkdata *aqdata, struct mg_connection *nc) {}
const char *getAqualinkDStatusMessage(struct aqualinkdata *aqdata) { return ""; }
char *cleanalloc(char *str) { return strdup(str); }

static void start(bool option, bool pda) { // as after a restart: defaults in memory, nothing read
  memset(&aq, 0, sizeof(aq));
  memset(&_aqconfig_, 0, sizeof(_aqconfig_));
  _aqconfig_.mqtt_aq_topic = "aqualinkd";
  _aqconfig_.mqtt_alive_after_panel_read = option;
  aq.air_temp = aq.pool_temp = aq.spa_temp = aq.pool_htr_set_point = aq.spa_htr_set_point = aq.chiller_set_point = TEMP_UNKNOWN;
  aq.swg_percent = aq.swg_ppm = aq.ph = aq.orp = TEMP_UNKNOWN;
  aq.swg_led_state = LED_S_UNKNOWN;
  aq.ar_swg_device_status = SWG_STATUS_UNKNOWN;
  _aqualink_data = &aq;
  setPanel(&aq, !pda, pda ? 8 : 16, true, false);
  for (int i = 0; i < TOTAL_LEDS; i++) aq.aqualinkleds[i].state = OFF;
  reset_last_mqtt_status();
  _last_mqtt_alive = MQTT_ON;     // as start_mqtt() does for a new connection
  _mqtt_alive_stale = false;
  sent[0] = '\0';
}
static void connect_mqtt(void) { ev_handler(&conn, MG_EV_MQTT_OPEN, NULL); }
static void broadcast(void) { mqtt_broadcast_aqualinkstate(&conn); aq.is_dirty = false; } // the net loop clears it after

static void expect(const char *want, const char *what) {
  if (strcmp(sent, want) != 0) { printf("FAIL %s:\n  got  %s\n  want %s\n", what, sent, want); exit(1); }
  sent[0] = '\0';
}

int main(void) {
  start(false, false);
  connect_mqtt(); broadcast();
  expect("Alive=1 Filter_Pump=0 ", "option off, connect");
  panel_status(); broadcast();
  expect("Filter_Pump=1 ", "option off, first status");

  start(true, false);
  connect_mqtt(); broadcast();
  expect("Alive=0 Filter_Pump=0 ", "option on, connect");
  broadcast();
  expect("", "option on, still waiting");
  panel_status();
  if (!aq.is_dirty) { printf("FAIL first status doesn't ask for a broadcast\n"); exit(1); }
  broadcast();
  expect("Filter_Pump=1 Alive=1 ", "option on, first status");
  reset_last_mqtt_status(); _last_mqtt_alive = MQTT_ON;
  connect_mqtt(); broadcast();
  expect("Alive=1 Filter_Pump=1 ", "option on, reconnect after the panel was read");

  // All LEDs off is what the defaults already say, so nothing else asks for the broadcast.
  start(true, false);
  connect_mqtt(); broadcast(); sent[0] = '\0';
  unsigned char off[] = {0x10,0x02,0x0a,0x02,0x00,0x00,0x00,0x00,0x00,0x00,0x10,0x03};
  processLEDstate(&aq, off, ALLB_LOG);
  if (!aq.is_dirty) { printf("FAIL all-off first status doesn't ask for a broadcast\n"); exit(1); }
  broadcast();
  expect("Alive=1 ", "option on, first status all off");

  // The first broadcast can run before the MQTT connection is open.
  start(true, false);
  broadcast();
  expect("Alive=0 Filter_Pump=0 ", "option on, broadcast before connect");

  // Panel read while a broadcast is running: that one stays at 0 and another is asked for.
  start(true, false);
  connect_mqtt();
  read_during_broadcast = true;
  broadcast();
  expect("Alive=0 Filter_Pump=0 ", "option on, status during a broadcast");
  if (!_mqtt_alive_stale) { printf("FAIL status during a broadcast: no second broadcast asked for\n"); exit(1); }
  broadcast();
  expect("Filter_Pump=1 Alive=1 ", "option on, the broadcast after it");
  if (_mqtt_alive_stale) { printf("FAIL still asking for broadcasts\n"); exit(1); }

  start(true, true); // PDA never calls processLEDstate
  connect_mqtt(); broadcast();
  expect("Alive=1 Filter_Pump=0 ", "option on, PDA");

  printf("PASS\n");
  return 0;
}
