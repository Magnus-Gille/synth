// FM-1 DX7 engine offline renderer. stdin: lines "t_sample track b0 b1 b2" ; argv: ntracks patch.vced(155 B) out.f32 n_samples [voices=8]
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
#include "synth_dx7.h"
int main(int argc,char**argv){
  int nt=atoi(argv[1]); uint8_t patch[8][156];
  FILE*pf=fopen(argv[2],"rb"); uint8_t v[155]; if(fread(v,1,155,pf)!=155) return 2; fclose(pf);
  synth_dx7_t* s[8];
  for(int t=0;t<nt;t++){ memcpy(patch[t],v,155); patch[t][155]=63;
    s[t]=synth_dx7_create(argc>5?atoi(argv[5]):8,44100,128); if(!s[t]) return 3;
    synth_dx7_set_pitch_bend_range(s[t],2,2);
    synth_dx7_set_operator_mask(s[t],63); synth_dx7_set_poly_mode(s[t],0);
    synth_dx7_set_adsr(s[t],0,0,0,100,0); synth_dx7_lfo_reset(s[t],patch[t]); }
  long long et; int tr,b0,b1,b2; int have=0; int expr[8]={127,127,127,127,127,127,127,127};
  FILE*out=fopen(argv[3],"wb"); int32_t buf[128]; float fb[128]; long long pos=0; long long end=atoll(argv[4]);
  have = scanf("%lld %d %d %d %d",&et,&tr,&b0,&b1,&b2)==5;
  while(pos<end){
    while(have && et<pos+128){ uint8_t m[3]={b0,b1,b2};
      if((b0&0xf0)==0xb0 && b1==11){ expr[tr]=b2; have = scanf("%lld %d %d %d %d",&et,&tr,&b0,&b1,&b2)==5; continue; }
      synth_dx7_midi(s[tr],patch[tr],m,((b0&0xf0)==0xc0||(b0&0xf0)==0xd0)?2:3);
      have = scanf("%lld %d %d %d %d",&et,&tr,&b0,&b1,&b2)==5; }
    memset(buf,0,sizeof buf);
    for(int t=0;t<nt;t++){ int32_t tb[128]; memset(tb,0,sizeof tb); synth_dx7_render(s[t],tb,128);
      for(int i=0;i<128;i++) buf[i]+= (int32_t)((int64_t)tb[i]*expr[t]/127); }  /* CC11 = track expression, linear, per block (as sound.c track_gain) */
    for(int i=0;i<128;i++) fb[i]=buf[i]/16777216.0f;
    fwrite(fb,4,128,out); pos+=128; }
  fclose(out); return 0; }
