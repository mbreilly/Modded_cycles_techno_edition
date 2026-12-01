/*
 * Extra-knob helpers of the drum machines (Modded Cycles, MIT, see LICENSE): output stages applied to a rendered
 * block of 32 Q31 samples, used by tr808.c, ../t606/t606.c and ../t707/t707.c only when their extra knob is up (0 =
 * not called, so the machines stay bit-identical). Include after FULL, s32/u32, qm(), sat() and exp2q16() are defined.
 * Integer only, no division per sample. With -DMC_RELEASE: the accent stage only.
 */
#ifndef XDRUM_H
#define XDRUM_H
#define XFN static __attribute__((unused, noinline))

/* out x (1 + a), a Q31 0..FULL (up to +6 dB), clipped at full scale: the accent ceiling raised. On a block already
 * clipped at full scale, clip(g clip(x)) = clip(g x) for g >= 1, so this is the same as a louder hit into the clip. */
XFN void xgain_block(s32 *out, s32 a)
{
	int k;
	for (k = 0; k < 32; k++) {
		s32 t = out[k] >> 1;
		t += qm(t, a);
		out[k] = sat(t, FULL >> 1) << 1;
	}
}

#endif
