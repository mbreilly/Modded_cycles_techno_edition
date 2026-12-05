/* Host reference of the Mutable-inspired machines (Modded Cycles, MIT): <m>.c built with -DMI_HOST -DMACH=<m> (the
 * OS's amplitude chain left out, the EMAC's Q31 product reproduced bit for bit). One line per block on stdin:
 *   voice trig34 trig38 end3c pitch color shape sweep contour fine decay note x0 x1 x2 x3
 * (knobs 8.8, decay 0..127, note in semitones; x0..x3 = the extras at p + 0x30..0x36, 8.8)
 * stdout: 32 x int32 per block (Q31, before the OS's amplitude chain), little-endian.
 *   cc -O2 -DMI_HOST -DMACH=rumbl -o build/newmachines/mutable/host_rumbl host_ref_mi.c rumbl.c */
#include <stdio.h>
#include <string.h>
#include <stdint.h>

#define CAT2(a, b) a##b
#define CAT(a, b) CAT2(a, b)
void CAT(MACH, _update)(int32_t pmod, char *v, const char *p);
void CAT(MACH, _render)(int32_t *out, char *v);

char mi_voices[6 * 0x31c];
int32_t mi_lut_decay[128];
short mi_ram[6 * 16384];
static void w16(char *p, int o, int x) { *(int16_t *)(p + o) = (int16_t)x; }

int main(void)
{
	char p[0x40], ln[512];
	int t, t34, t38, t3c, k[7], dec, note, x[4];
	int32_t out[32];

	memset(p, 0, sizeof p);
	memset(mi_ram, 0x5a, sizeof mi_ram);             /* not zero at boot: the machine clears its lines */
	while (fgets(ln, sizeof ln, stdin)) {
		char *v;
		x[0] = x[1] = x[2] = x[3] = 0;
		if (sscanf(ln, "%d %d %d %d %d %d %d %d %d %d %d %d %d %d %d %d", &t, &t34, &t38, &t3c, &k[0], &k[1], &k[2],
			   &k[3], &k[4], &k[5], &dec, &note, &x[0], &x[1], &x[2], &x[3]) < 12)
			break;
		v = mi_voices + (t % 6) * 0x31c;
		w16(p, 0x14, k[0]); w16(p, 0x16, k[1]); w16(p, 0x18, k[2]); w16(p, 0x1a, k[3]);
		w16(p, 0x1c, k[4]); w16(p, 0x22, k[5]);
		w16(p, 0x30, x[0]); w16(p, 0x32, x[1]); w16(p, 0x34, x[2]); w16(p, 0x36, x[3]);
		p[0x24] = (char)dec;
		*(int32_t *)(v + 0x34) = t34;
		*(int32_t *)(v + 0x38) = t38;
		*(int32_t *)(v + 0x3c) = t3c;
		*(int32_t *)(v + 0x230) = 0x40000000;        /* OS amplitude envelope open: the voice is computed */
		CAT(MACH, _update)(note << 16, v, p);
		CAT(MACH, _render)(out, v);
		fwrite(out, 4, 32, stdout);
	}
	return 0;
}
