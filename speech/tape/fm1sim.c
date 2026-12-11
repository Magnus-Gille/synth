/* FM-1 offline renderer: the device's own voice engines from m-vave/fm1_open (DX7 web/synth, PSG emu2149),
 * one instance per track/MIDI channel, summed mono, CC11 = track expression (linear, per 128-frame block,
 * as web/engine/sound.c track_gain). No FX (reverb/delay sends assumed 0).
 * stdin: "sample track b0 b1 b2" lines, time-sorted.
 * argv: ntracks patch.vced(155 B) out.f32 n_samples [voices=8] [types e.g. DDDP] [psg_noise_period=1] */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
#include "synth_dx7.h"
#include "psg.h"
int main(int argc, char **argv) {
  int nt = atoi(argv[1]); uint8_t patch[8][156];
  FILE *pf = fopen(argv[2], "rb"); uint8_t v[155]; if (fread(v, 1, 155, pf) != 155) return 2; fclose(pf);
  int voices = argc > 5 ? atoi(argv[5]) : 8; const char *types = argc > 6 ? argv[6] : "DDDDDDDD";
  int nper = argc > 7 ? atoi(argv[7]) : 1;
  synth_dx7_t *s[8] = {0}; psg_t *p[8] = {0};
  for (int t = 0; t < nt; t++) {
    if (types[t] == 'P') {
      p[t] = aligned_alloc(32, (psg_size() + 31) & ~31UL); psg_init(p[t]);
      psg_set(p[t], 0, 2); psg_set(p[t], 1, nper); psg_set(p[t], 3, 0);   /* NOISE mode, period, fastest release */
      continue;
    }
    memcpy(patch[t], v, 155); patch[t][155] = 63;
    s[t] = synth_dx7_create(voices, 44100, 128); if (!s[t]) return 3;
    synth_dx7_set_pitch_bend_range(s[t], 2, 2);
    synth_dx7_set_operator_mask(s[t], 63); synth_dx7_set_poly_mode(s[t], 0);
    synth_dx7_set_adsr(s[t], 0, 0, 0, 100, 0); synth_dx7_lfo_reset(s[t], patch[t]);
  }
  long long et; int tr, b0, b1, b2; int expr[8] = {127, 127, 127, 127, 127, 127, 127, 127};
  FILE *out = fopen(argv[3], "wb"); int32_t buf[128]; float fb[128]; long long pos = 0, end = atoll(argv[4]);
  int have = scanf("%lld %d %d %d %d", &et, &tr, &b0, &b1, &b2) == 5;
  while (pos < end) {
    while (have && et < pos + 128) {
      uint8_t m[3] = {b0, b1, b2};
      if ((b0 & 0xf0) == 0xb0 && b1 == 11) expr[tr] = b2;
      else if (p[tr]) {
        if ((b0 & 0xf0) == 0x90 || (b0 & 0xf0) == 0x80) psg_note(p[tr], b1, (b0 & 0xf0) == 0x90 ? b2 : 0, 0);
        else psg_midi(p[tr], m);
      } else if (s[tr]) synth_dx7_midi(s[tr], patch[tr], m, ((b0 & 0xf0) == 0xc0 || (b0 & 0xf0) == 0xd0) ? 2 : 3);
      have = scanf("%lld %d %d %d %d", &et, &tr, &b0, &b1, &b2) == 5;
    }
    memset(buf, 0, sizeof buf);
    for (int t = 0; t < nt; t++) {
      int32_t tb[128]; memset(tb, 0, sizeof tb);
      if (p[t]) psg_render(p[t], tb, 128); else synth_dx7_render(s[t], tb, 128);
      for (int i = 0; i < 128; i++) buf[i] += (int32_t)((int64_t)tb[i] * expr[t] / 127);
    }
    for (int i = 0; i < 128; i++) fb[i] = buf[i] / 16777216.0f;
    fwrite(fb, 4, 128, out); pos += 128;
  }
  fclose(out); return 0;
}
