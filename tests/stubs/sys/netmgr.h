/* TEST-ONLY stub for <sys/netmgr.h>, so host gcc can syntax-check the
 * sample programs without a QNX install. See sys/neutrino.h — these
 * are NOT QNX headers and must never be shipped as part of the
 * submission.
 */
#ifndef QRT_STUB_SYS_NETMGR_H
#define QRT_STUB_SYS_NETMGR_H

#include <stdint.h>

#define ND_LOCAL_NODE 0

int netmgr_strtond(const char *nodename, char **endptr);

#endif /* QRT_STUB_SYS_NETMGR_H */
