#ifndef STARTUP_PROBE_H_
#define STARTUP_PROBE_H_

#include <stdbool.h>

#include "aq_serial.h" // DEV_MASTER, CMD_PROBE, CMD_IAQ_STARTUP

// Some panels never send CMD_PROBE to the extended (iAQ Touch) ID, but keep
// sending CMD_IAQ_STARTUP to it with nobody answering.  This tracks those
// start-up frames while main_loop waits for the extended probe.
// Same rule as find_unused_address(): a frame is answered if the very next
// packet is addressed to the master (DEV_MASTER), unanswered otherwise.
// 3 matches the threshold find_unused_address() uses.
#define STARTUP_UNANSWERED_LIMIT 3

typedef struct startup_probe_state {
  bool pending;   // last packet was a start-up frame to the extended ID, not yet judged
  int  unanswered; // consecutive unanswered start-up frames
} startup_probe_state;

typedef enum {
  STARTUP_PROBE_NONE = 0,  // nothing to do
  STARTUP_PROBE_PROBE,     // panel probed the extended ID (existing branch handles it)
  STARTUP_PROBE_UNANSWERED // limit reached, caller should accept the extended ID
} startup_probe_result;

// Call once for every packet read while waiting for the extended probe.
static inline startup_probe_result startup_probe_check(startup_probe_state *s,
                                                       unsigned char ext_id,
                                                       unsigned char dest,
                                                       unsigned char cmd)
{
  if (dest == ext_id && cmd == CMD_PROBE) {
    s->pending = false;
    s->unanswered = 0;
    return STARTUP_PROBE_PROBE;
  }

  // Judge the previous start-up frame by whatever packet followed it.
  if (s->pending) {
    s->pending = false;
    if (dest == DEV_MASTER)
      s->unanswered = 0;
    else if (++s->unanswered >= STARTUP_UNANSWERED_LIMIT)
      return STARTUP_PROBE_UNANSWERED;
  }

  if (dest == ext_id && cmd == CMD_IAQ_STARTUP)
    s->pending = true;

  return STARTUP_PROBE_NONE;
}

#endif // STARTUP_PROBE_H_
