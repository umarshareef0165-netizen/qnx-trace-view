/* TEST-ONLY stubs for QNX Neutrino APIs used by target/*.c, so host gcc
 * can syntax-check the sample programs without a QNX install.
 *
 * These are NOT QNX headers and must never be shipped as part of the
 * submission. Declarations are minimal and only cover the APIs the
 * samples use. QNX is a registered trademark of BlackBerry Ltd.
 */
#ifndef QRT_STUB_SYS_NEUTRINO_H
#define QRT_STUB_SYS_NEUTRINO_H

#include <sys/types.h>
#include <stdint.h>
#include <time.h>

#define _NTO_CHF_FIXED_PRIORITY 0x00000001
#define _NTO_SIDE_CHANNEL       0x00000001
#define _NTO_TIMEOUT_SEND       0x00000001

struct _clockperiod {
    unsigned nsec;
    int      fract;
};

int ChannelCreate(unsigned flags);
int ChannelDestroy(int chid);
int ConnectAttach(uint32_t nd, pid_t pid, int chid, unsigned index,
                  int flags);
int ConnectDetach(int coid);
int MsgSend(int coid, const void *smsg, int sbytes, void *rmsg,
            int rbytes);
int MsgSendv(int coid, const void *smsg, int sbytes, void *rmsg,
             int rbytes);
int MsgSendnc(int coid, const void *smsg, int sbytes, void *rmsg,
              int rbytes);
int MsgReceive(int chid, void *msg, int bytes, void *info);
int MsgReply(int rcvid, int status, const void *msg, int bytes);
int TimerTimeout(clockid_t id, int flags, const struct sigevent *notify,
                 const uint64_t *ntime, uint64_t *otime);
int ClockPeriod(clockid_t id, const struct _clockperiod *new_period,
                struct _clockperiod *old_period, int reserved);

#endif /* QRT_STUB_SYS_NEUTRINO_H */
