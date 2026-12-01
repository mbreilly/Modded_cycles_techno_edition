/* TR-808 style machines (tr808.c): OS entries, one update per machine and a common render. */
#ifndef TR808_H
#define TR808_H
#include <stdint.h>
void tr808_bd_update(int32_t pmod, char *v, const char *p);
void tr808_hh_update(int32_t pmod, char *v, const char *p);
void tr808_cy_update(int32_t pmod, char *v, const char *p);
void tr808_render32(int32_t *out, char *v);
#endif
